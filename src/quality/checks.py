"""Controles de calidad previos a publicar.

Devuelven (errores, advertencias). Un error detiene la publicación salvo que se
use --force; una advertencia solo se informa.
"""

MAX_RECORD_DROP = 0.20      # caída máxima de registros vs. la corrida anterior
MAX_CREDIT_DROP = 0.30      # caída máxima de productos vs. el catálogo anterior
RATE_JUMP_PP = 15.0         # salto de tasa (puntos porcentuales) que se advierte
MAX_JUMP_SHARE = 0.10       # si más de este % de tasas salta, probable desalineación
HIGH_TEA_WARNING = 60.0


def _rate_map(records):
    return {
        (r["currency"], r["category"], r["credit_type"], r["entity"]): r["annual_rate_percent"]
        for r in records
        if not r["is_average"] and r["annual_rate_percent"] is not None
    }


def check_staging(records, previous_records):
    errors, warnings = [], []

    if not records:
        return ["La SBS no devolvió registros."], warnings
    if not previous_records:
        return errors, warnings

    if len(records) < len(previous_records) * (1 - MAX_RECORD_DROP):
        errors.append(
            f"Los registros cayeron de {len(previous_records)} a {len(records)} "
            f"(más de {MAX_RECORD_DROP:.0%}): probable cambio de estructura en la SBS."
        )

    now, before = _rate_map(records), _rate_map(previous_records)
    common = now.keys() & before.keys()
    jumps = [(k, before[k], now[k]) for k in common if abs(now[k] - before[k]) > RATE_JUMP_PP]

    if common and len(jumps) / len(common) > MAX_JUMP_SHARE:
        errors.append(
            f"{len(jumps)} de {len(common)} tasas cambiaron más de {RATE_JUMP_PP:g} puntos: "
            "probable desalineación de columnas."
        )
    else:
        for (currency, category, credit_type, entity), old, new in sorted(jumps):
            warnings.append(
                f"Salto de tasa {entity} | {currency} | {credit_type or category}: "
                f"{old}% -> {new}%"
            )

    return errors, warnings


MAX_PASSIVE_TEA = 30.0       # ninguna tasa de depósito razonable pasa de esto
STALE_DAYS = {"30_dias_utiles": 20, "mes": 75}


def check_passive(passive, previous_passive, collected_at):
    """Controles sobre las tasas pasivas ya parseadas: {"banks": {...}, "cajas": {...}}."""
    from datetime import date

    errors, warnings = [], []
    for key, report in passive.items():
        records = report["records"]
        rates = [r["annual_rate_percent"] for r in records if r["annual_rate_percent"] is not None]
        if not rates:
            errors.append(f"[{key}] La SBS no devolvió ninguna tasa pasiva.")
            continue
        too_high = [r for r in records if (r["annual_rate_percent"] or 0) > MAX_PASSIVE_TEA]
        if too_high:
            errors.append(f"[{key}] {len(too_high)} tasas pasivas superan {MAX_PASSIVE_TEA:g} %: probable desalineación.")

        before = (previous_passive or {}).get(key)
        if before and len(records) < len(before["records"]) * (1 - MAX_RECORD_DROP):
            errors.append(f"[{key}] Los registros pasivos cayeron de {len(before['records'])} a {len(records)}.")

        age = (date.fromisoformat(collected_at) - date.fromisoformat(report["period"]["as_of"])).days
        limit = STALE_DAYS.get(report["period"]["kind"], 75)
        if age > limit * 3:
            errors.append(
                f"[{key}] Las tasas pasivas tienen {age} días de antigüedad (más de 3 veces lo normal): "
                "la lectura de la SBS lleva tiempo fallando."
            )
        elif age > limit:
            warnings.append(f"[{key}] Las tasas pasivas tienen {age} días de antigüedad (periodo: {report['period']['label']}).")
    return errors, warnings


def check_retasas(staged, previous, collected_at, entities_cfg=None):
    """Tarifas registradas (Retasas). staged = {"accounts": {"consulted_at", "items"}, "terms": {...}}."""
    from datetime import date

    errors, warnings = [], []
    for key, label in (("accounts", "cuentas de ahorro"), ("terms", "depósitos a plazo")):
        block = (staged or {}).get(key)
        if not block:
            continue
        items = block["items"]
        if not items:
            errors.append(f"[retasas] La tabla de {label} no trajo filas.")
            continue
        absurd = [i["entity"] for i in items if i.get("tea") is not None and not 0 <= i["tea"] <= MAX_PASSIVE_TEA]
        if absurd:
            errors.append(f"[retasas] TEA fuera de 0-{MAX_PASSIVE_TEA:g} % en {label}: {', '.join(absurd)}.")
        before = ((previous or {}).get(key) or {}).get("items")
        if before and len(items) < len(before) * (1 - MAX_RECORD_DROP):
            errors.append(f"[retasas] Las filas de {label} cayeron de {len(before)} a {len(items)}.")
        age = (date.fromisoformat(collected_at) - date.fromisoformat(block["consulted_at"])).days
        if age > 90:
            errors.append(f"[retasas] Los datos de {label} tienen {age} días: la lectura lleva tiempo fallando.")
        elif age > 30:
            warnings.append(f"[retasas] Los datos de {label} tienen {age} días de antigüedad.")
        if key == "accounts":
            odd = [i["entity"] for i in items if i["fee"]["conditional_unparsed"]]
            if odd:
                warnings.append(f"[retasas] Comisión con condición sin interpretar (se cobra siempre): {', '.join(odd)}.")
        if entities_cfg:
            names = {i["entity"].strip().upper() for i in items}
            missing = [e["short_name"] for e in entities_cfg.values()
                       if e.get("retasas_name") and e["retasas_name"].strip().upper() not in names]
            if missing:
                warnings.append(f"[retasas] Sin tarifa registrada de {label} para: {', '.join(missing)} (usan el promedio).")
    return errors, warnings


def check_catalog(catalog, previous_catalog):
    errors, warnings = [], []

    if not catalog["credits"] and not catalog["savings"]:
        errors.append("El catálogo no tiene productos.")

    if previous_catalog:
        before = len(previous_catalog.get("credits", []))
        if before and len(catalog["credits"]) < before * (1 - MAX_CREDIT_DROP):
            errors.append(
                f"Los créditos cayeron de {before} a {len(catalog['credits'])} "
                f"(más de {MAX_CREDIT_DROP:.0%})."
            )

    unverified = [p for p in catalog["credits"] if not p["source"]["verifiedAt"]]
    if unverified:
        warnings.append(
            f"{len(unverified)} de {len(catalog['credits'])} productos tienen los términos "
            "sin verificar (verifiedAt = null); la app los marcará como desactualizados."
        )

    if previous_catalog and previous_catalog.get("savings") and not catalog["savings"]:
        errors.append("El catálogo anterior tenía ahorros y el nuevo no: ¿falló la lectura de tasas pasivas?")
    averages = [p for p in catalog["savings"] if p.get("rateBasis") != "published_tariff"]
    tariffs = len(catalog["savings"]) - len(averages)
    if catalog["savings"]:
        warnings.append(
            f"Ahorros: {tariffs} con tarifa registrada en la SBS y {len(averages)} con promedio de la SBS; "
            "ninguno está verificado contra el sitio de la entidad."
        )

    for p in catalog["credits"]:
        if p["tea"] > HIGH_TEA_WARNING:
            warnings.append(f"{p['id']}: TEA muy alta ({p['tea']}%). Revisa que sea correcta.")

    return errors, warnings
