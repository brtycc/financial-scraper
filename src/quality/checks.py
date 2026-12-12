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

    for p in catalog["credits"]:
        if p["tea"] > HIGH_TEA_WARNING:
            warnings.append(f"{p['id']}: TEA muy alta ({p['tea']}%). Revisa que sea correcta.")

    return errors, warnings
