"""Orquestación: colectar -> normalizar -> validar -> mapear -> publicar."""

import gzip
import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from src.analytics.statistics import generate_sbs_summary
from src.collectors import sbs_active
from src.config import load_entities, load_products
from src.mapping.to_catalog import build_catalog
from src.models.catalog import validate_catalog
from src.processors.normalizer import normalize_sbs_records
from src.publish.exporter import export_json
from src.quality.checks import check_catalog, check_staging
from src.utils.dates import to_iso_date
from src.validators.catalog import validate_sbs_records

STAGING_PATH = Path("data/processed/sbs_active_rates.json")
STATS_PATH = Path("data/catalog/sbs_statistics.json")
CATALOG_PATH = Path("data/catalog/catalog.json")
RAW_PATH = Path("data/raw/sbs_active_latest.html.gz")


@dataclass
class RunOptions:
    from_file: Optional[Path] = None   # reutiliza un staging existente (sin red)
    force: bool = False                # publica aunque haya errores de calidad
    dry_run: bool = False              # no escribe archivos
    collected_at: Optional[str] = None # fecha de corrida (ISO); por defecto hoy UTC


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

    records, report_date, html = _collect(options)
    print(f"Fecha del reporte SBS: {report_date} | registros: {len(records)}")

    validate_sbs_records(records)

    errors, warnings = check_staging(records, previous_records)

    catalog = build_catalog(
        records, report_date, collected_at, load_entities(), load_products()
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
