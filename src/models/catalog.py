"""Validación del catálogo final.

Replica el `catalogSchema` (Zod) de la app: lo que no pase aquí tampoco pasaría
allá, y en la app un solo registro inválido rechaza TODO el catálogo. Además
exige fechas ISO, que Zod no comprueba pero `isStale` necesita.
"""

import math
import re
from datetime import date

CURRENCIES = {"PEN", "USD"}
ENTITY_KINDS = {"bank", "caja"}
OPERATORS = {"min", "max", "in"}
SEVERITIES = {"required", "observation"}
CAPITALIZATIONS = {"monthly", "quarterly", "annual", "maturity"}
LIQUIDITIES = {"available", "restricted"}
SAVINGS_KINDS = {"account", "term"}

_URL = re.compile(r"^https?://\S+$")


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _url(x):
    return isinstance(x, str) and bool(_URL.match(x))


def _iso(x):
    if not isinstance(x, str):
        return False
    try:
        return date.fromisoformat(x).isoformat() == x
    except ValueError:
        return False


def _check_source(source, where, errors):
    if not isinstance(source, dict):
        errors.append(f"{where}: source inválido")
        return
    if not _url(source.get("url")):
        errors.append(f"{where}: source.url inválida")
    if source.get("publishedAt") is not None and not _iso(source.get("publishedAt")):
        errors.append(f"{where}: source.publishedAt no es fecha ISO")
    if not _iso(source.get("collectedAt")):
        errors.append(f"{where}: source.collectedAt no es fecha ISO")
    if source.get("verifiedAt") is not None and not _iso(source.get("verifiedAt")):
        errors.append(f"{where}: source.verifiedAt no es fecha ISO")
    if not isinstance(source.get("demo"), bool):
        errors.append(f"{where}: source.demo debe ser booleano")


def _check_common(p, entity_ids, where, errors):
    for key in ("id", "entityId", "name"):
        if not isinstance(p.get(key), str) or not p.get(key):
            errors.append(f"{where}: {key} vacío o inválido")
    if p.get("entityId") not in entity_ids:
        errors.append(f"{where}: entityId '{p.get('entityId')}' no existe en entities")
    if p.get("currency") not in CURRENCIES:
        errors.append(f"{where}: moneda inválida")
    tea = p.get("tea")
    if not _num(tea) or not 0 <= tea <= 100:
        errors.append(f"{where}: tea fuera de 0-100")
    if not _num(p.get("minAmount")) or p["minAmount"] < 0:
        errors.append(f"{where}: minAmount inválido")
    if not _num(p.get("maxAmount")) or p["maxAmount"] <= 0:
        errors.append(f"{where}: maxAmount inválido")
    elif _num(p.get("minAmount")) and p["minAmount"] > p["maxAmount"]:
        errors.append(f"{where}: minAmount > maxAmount")
    for key in ("minMonths", "maxMonths"):
        if not _int(p.get(key)) or p[key] <= 0:
            errors.append(f"{where}: {key} debe ser entero positivo")
    if _int(p.get("minMonths")) and _int(p.get("maxMonths")) and p["minMonths"] > p["maxMonths"]:
        errors.append(f"{where}: minMonths > maxMonths")
    conditions = p.get("conditions")
    if not isinstance(conditions, list) or not all(isinstance(c, str) for c in conditions):
        errors.append(f"{where}: conditions debe ser lista de textos")
    _check_source(p.get("source"), where, errors)


def _check_credit(p, where, errors):
    if not isinstance(p.get("category"), str) or not p.get("category"):
        errors.append(f"{where}: category inválida")
    if p.get("publishedTcea") is not None and not _num(p.get("publishedTcea")):
        errors.append(f"{where}: publishedTcea inválida")
    for key in ("monthlyInsurancePercent", "monthlyFee", "upfrontFee"):
        if not _num(p.get(key)) or p[key] < 0:
            errors.append(f"{where}: {key} inválido")
    if p.get("simulatorUrl") is not None and not _url(p.get("simulatorUrl")):
        errors.append(f"{where}: simulatorUrl inválida")
    requirements = p.get("requirements")
    if not isinstance(requirements, list):
        errors.append(f"{where}: requirements debe ser lista")
        return
    for i, r in enumerate(requirements):
        w = f"{where}.requirements[{i}]"
        if not isinstance(r, dict):
            errors.append(f"{w}: inválido")
            continue
        if not isinstance(r.get("field"), str) or not isinstance(r.get("label"), str):
            errors.append(f"{w}: field/label inválidos")
        if r.get("operator") not in OPERATORS:
            errors.append(f"{w}: operator inválido")
        if r.get("severity") not in SEVERITIES:
            errors.append(f"{w}: severity inválida")
        value = r.get("value")
        if not (_num(value) or (isinstance(value, list) and all(isinstance(v, str) for v in value))):
            errors.append(f"{w}: value inválido")


def _check_savings(p, where, errors):
    if p.get("kind") not in SAVINGS_KINDS:
        errors.append(f"{where}: kind inválido")
    for key in ("monthlyFee", "minBalance", "earlyWithdrawalTea", "earlyPenalty"):
        if not _num(p.get(key)) or p[key] < 0:
            errors.append(f"{where}: {key} inválido")
    if not _num(p.get("maxRemuneratedBalance")) or p["maxRemuneratedBalance"] <= 0:
        errors.append(f"{where}: maxRemuneratedBalance inválido")
    if p.get("promoTea") is not None and not _num(p.get("promoTea")):
        errors.append(f"{where}: promoTea inválida")
    if not _int(p.get("promoMonths")) or p["promoMonths"] < 0:
        errors.append(f"{where}: promoMonths inválido")
    if p.get("capitalization") not in CAPITALIZATIONS:
        errors.append(f"{where}: capitalization inválida")
    if p.get("liquidity") not in LIQUIDITIES:
        errors.append(f"{where}: liquidity inválida")
    waived = p.get("feeWaivedFrom")
    if waived is not None and (not _num(waived) or waived < 0):
        errors.append(f"{where}: feeWaivedFrom inválido")
    if not isinstance(p.get("renewable"), bool):
        errors.append(f"{where}: renewable debe ser booleano")


def validate_catalog(catalog: dict) -> list:
    """Devuelve la lista de errores (vacía si el catálogo es válido)."""
    errors = []

    if catalog.get("version") != 1:
        errors.append("version debe ser 1")

    entities = catalog.get("entities")
    credits = catalog.get("credits")
    savings = catalog.get("savings")
    for name, value in (("entities", entities), ("credits", credits), ("savings", savings)):
        if not isinstance(value, list):
            errors.append(f"{name} debe ser una lista")
    if errors:
        return errors

    entity_ids = set()
    for i, e in enumerate(entities):
        where = f"entities[{i}]"
        if not isinstance(e.get("id"), str) or not e.get("id"):
            errors.append(f"{where}: id inválido")
        elif e["id"] in entity_ids:
            errors.append(f"{where}: id duplicado '{e['id']}'")
        entity_ids.add(e.get("id"))
        for key in ("name", "shortName"):
            if not isinstance(e.get(key), str) or not e.get(key):
                errors.append(f"{where}: {key} inválido")
        if e.get("kind") not in ENTITY_KINDS:
            errors.append(f"{where}: kind inválido")
        if not _url(e.get("url")):
            errors.append(f"{where}: url inválida")

    seen = set()
    for collection, products, extra in (
        ("credits", credits, _check_credit),
        ("savings", savings, _check_savings),
    ):
        for i, p in enumerate(products):
            where = f"{collection}[{p.get('id', i)}]"
            if p.get("id") in seen:
                errors.append(f"{where}: id duplicado")
            seen.add(p.get("id"))
            _check_common(p, entity_ids, where, errors)
            extra(p, where, errors)

    return errors
