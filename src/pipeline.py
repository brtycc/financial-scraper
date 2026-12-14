"""Orquestación: colectar -> normalizar -> validar -> mapear -> publicar."""

import gzip
import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from src.analytics.statistics import generate_sbs_summary
from src.collectors import sbs_active, sbs_passive, sbs_retasas
from src.config import load_entities, load_products, load_savings
from src.mapping.to_catalog import build_catalog
from src.mapping.to_savings import build_savings
from src.models.catalog import validate_catalog
from src.processors.normalizer import normalize_sbs_records
from src.publish.exporter import export_json
from src.quality.checks import check_catalog, check_passive, check_retasas, check_staging
from src.utils.dates import to_iso_date
from src.validators.catalog import validate_sbs_records

STAGING_PATH = Path("data/processed/sbs_active_rates.json")
STATS_PATH = Path("data/catalog/sbs_statistics.json")
CATALOG_PATH = Path("data/catalog/catalog.json")
RAW_PATH = Path("data/raw/sbs_active_latest.html.gz")
PASSIVE_STAGING_PATH = Path("data/processed/sbs_passive_rates.json")
RETASAS_STAGING_PATH = Path("data/processed/sbs_retasas.json")


@dataclass
class RunOptions:
    from_file: Optional[Path] = None   # reutiliza un staging existente (sin red)
    force: bool = False                # publica aunque haya errores de calidad
    dry_run: bool = False              # no escribe archivos
    collected_at: Optional[str] = None # fecha de corrida (ISO); por defecto hoy UTC
    passive_banks: Optional[Path] = None  # HTML guardado de tasas pasivas (bancos)
    passive_cajas: Optional[Path] = None  # HTML guardado de tasas pasivas (cajas)
    retasas_accounts: Optional[Path] = None  # HTML guardado de Retasas: cuentas de ahorro
    retasas_terms: Optional[Path] = None     # HTML guardado de Retasas: depósitos a plazo


def _load_json(path: Path):
    if path.exists():
        with path.open(encoding="utf-8") as f:
            return json.load(f)
    return None


def _collect(options: RunOptions):
    """Devuelve (registros normalizados, fecha ISO del reporte, html crudo | None)."""
    if options.from_file:
        data = _load_json(options.from_file)
        if not data:
            raise FileNotFoundError(f"No existe {options.from_file}")
        return data["records"], to_iso_date(data["report_date"]), None

    print("Conectando con la SBS...")
    html = sbs_active.fetch_html()
    raw_records, report_date = sbs_active.parse_html(html)
    return normalize_sbs_records(raw_records), report_date, html


def _collect_passive(options: RunOptions, previous=None):
    """Tasas pasivas -> (datos, html crudo, advertencias).

    datos = {"banks": {...}, "cajas": {...}}; html crudo = {clave: html} (solo en vivo).

    Prioridad: HTML guardado (--passive-*) > staging previo (con --from-file) > SBS en vivo.
    """
    files = {"banks": options.passive_banks, "cajas": options.passive_cajas}
    if any(files.values()):
        return {
            key: sbs_passive.parse_html(Path(path).read_text(encoding="utf-8"))
            for key, path in files.items()
            if path
        }, {}, []
    if options.from_file:
        return (_load_json(PASSIVE_STAGING_PATH) or {}), {}, []

    passive, raws, warnings = {}, {}, []
    for key, url in sbs_passive.SOURCES.items():
        print(f"Conectando con la SBS (tasas pasivas, {key})...")
        try:
            raws[key] = sbs_passive.fetch_html(url)
            passive[key] = sbs_passive.parse_html(raws[key])
        except Exception as exc:  # red, bloqueo o cambio de estructura
            raws.pop(key, None)
            if previous and key in previous:
                passive[key] = previous[key]
                warnings.append(
                    f"[{key}] No se pudo leer la SBS ({type(exc).__name__}: {exc}). "
                    f"Se reutilizan los últimos datos guardados ({previous[key]['period']['label']})."
                )
            else:
                raise
    return passive, raws, warnings


_RETASAS_PARSERS = {"accounts": sbs_retasas.parse_accounts, "terms": sbs_retasas.parse_terms}


def _collect_retasas(options: RunOptions, collected_at: str, previous=None):
    """Tarifas registradas -> (staged, html crudo, advertencias).

    staged = {"accounts": {"consulted_at", "items"}, "terms": {...}}. Misma prioridad que las
    pasivas: HTML guardado > staging previo (con --from-file) > SBS en vivo con respaldo.
    """
    files = {"accounts": options.retasas_accounts, "terms": options.retasas_terms}
    if any(files.values()):
        return {
            key: {"consulted_at": collected_at,
                  "items": _RETASAS_PARSERS[key](sbs_retasas.decode(Path(path).read_bytes()))}
            for key, path in files.items() if path
        }, {}, []
    if options.from_file:
        return (_load_json(RETASAS_STAGING_PATH) or {}), {}, []

    staged, raws, warnings = {}, {}, []
    for key, url in sbs_retasas.SOURCES.items():
        print(f"Conectando con la SBS (tarifas registradas, {key})...")
        try:
            raws[key] = sbs_retasas.fetch_html(url)
            staged[key] = {"consulted_at": collected_at, "items": _RETASAS_PARSERS[key](raws[key])}
        except Exception as exc:
            raws.pop(key, None)
            if previous and key in previous:
                staged[key] = previous[key]
                warnings.append(
                    f"[retasas:{key}] No se pudo leer la SBS ({type(exc).__name__}: {exc}). "
                    f"Se reutilizan los datos consultados el {previous[key]['consulted_at']}."
                )
            else:
                raise
    return staged, raws, warnings


def _report(title, items):
    if items:
        print(f"\n{title}")
        for item in items:
            print(f"  - {item}")


def run(options: RunOptions) -> int:
    collected_at = options.collected_at or datetime.now(timezone.utc).date().isoformat()
    date.fromisoformat(collected_at)

    # Estado previo (para comparar). Si se reusa el mismo archivo, no hay "antes".
    same_file = options.from_file and options.from_file.resolve() == STAGING_PATH.resolve()
    previous_staging = None if same_file else _load_json(STAGING_PATH)
    previous_records = previous_staging["records"] if previous_staging else None
    previous_catalog = _load_json(CATALOG_PATH)

    previous_passive = _load_json(PASSIVE_STAGING_PATH)
    records, report_date, html = _collect(options)
    print(f"Fecha del reporte SBS: {report_date} | registros: {len(records)}")

    validate_sbs_records(records)

    errors, warnings = check_staging(records, previous_records)

    passive, passive_raws, passive_notes = _collect_passive(options, previous_passive)
    for key, report in passive.items():
        print(f"Tasas pasivas [{key}]: {report['period']['label']} | registros: {len(report['records'])}")
    p_errors, p_warnings = check_passive(passive, previous_passive, collected_at)
    errors += p_errors
    warnings += passive_notes + p_warnings

    entities_cfg = load_entities()
    previous_retasas = _load_json(RETASAS_STAGING_PATH)
    retasas, retasas_raws, retasas_notes = _collect_retasas(options, collected_at, previous_retasas)
    for key, block in retasas.items():
        print(f"Tarifas registradas [{key}]: {len(block['items'])} filas (consultadas el {block['consulted_at']})")
    r_errors, r_warnings = check_retasas(retasas, previous_retasas, collected_at, entities_cfg)
    errors += r_errors
    warnings += retasas_notes + r_warnings
    retasas_for_mapping = {
        "accounts": retasas.get("accounts", {}).get("items", []),
        "terms": retasas.get("terms", {}).get("items", []),
        "dates": {k: v["consulted_at"] for k, v in retasas.items()},
    }
    savings = build_savings(passive, collected_at, entities_cfg, load_savings(), retasas_for_mapping)
    savings_meta = {key: report["period"]["as_of"] for key, report in passive.items()} or None
    catalog = build_catalog(
        records, report_date, collected_at, entities_cfg, load_products(), savings, savings_meta
    )
    schema_errors = validate_catalog(catalog)
    if schema_errors:
        errors.append("El catálogo no cumple el contrato de la app:")
        errors.extend(f"    {e}" for e in schema_errors[:20])

    cat_errors, cat_warnings = check_catalog(catalog, previous_catalog)
    errors += cat_errors
    warnings += cat_warnings

    print(
        f"Catálogo: {len(catalog['entities'])} entidades, "
        f"{len(catalog['credits'])} créditos, {len(catalog['savings'])} ahorros"
    )
    _report("ADVERTENCIAS", warnings)
    _report("ERRORES", errors)

    if errors and not options.force:
        print("\nPublicación detenida. Usa --force solo si revisaste los errores.")
        return 1

    if options.dry_run:
        print("\n--dry-run: no se escribió ningún archivo.")
        return 0

    if html is not None:
        RAW_PATH.parent.mkdir(parents=True, exist_ok=True)
        RAW_PATH.write_bytes(gzip.compress(html.encode("utf-8")))

    for key, raw in passive_raws.items():
        path = RAW_PATH.with_name(f"sbs_passive_{key}_latest.html.gz")
        path.write_bytes(gzip.compress(raw.encode("utf-8")))
    for key, raw in retasas_raws.items():
        path = RAW_PATH.with_name(f"sbs_retasas_{key}_latest.html.gz")
        path.write_bytes(gzip.compress(raw.encode("utf-8")))
    if retasas:
        export_json(retasas, RETASAS_STAGING_PATH)
    if passive:
        export_json(passive, PASSIVE_STAGING_PATH)
    export_json(
        {"source": "SBS", "report_date": report_date, "records": records}, STAGING_PATH
    )
    summary = generate_sbs_summary(records)
    export_json(
        {"source": "SBS", "report_date": report_date, **summary},
        STATS_PATH,
    )
    export_json(catalog, CATALOG_PATH)
    print(f"\nListo: {CATALOG_PATH}")
    return 0
