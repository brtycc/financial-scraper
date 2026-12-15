"""Mapeo a productos de ahorro de la app. Dos fuentes, de más a menos fiable:

1. TARIFAS REGISTRADAS (Retasas, solo soles): la tasa que la propia entidad registra
   en la SBS. Cuenta de ahorro (la de más clientes) y depósito a plazo a 360 días.
   Traen monto de apertura, saldo mínimo para rendir y comisión con su umbral.
2. PROMEDIOS de operaciones (tasas pasivas): para lo que no cubre la anterior (dólares,
   otros plazos, entidades sin tarifa registrada). No son tarifas.

Si hay tarifa registrada, REEMPLAZA al promedio de la misma cuenta, porque el promedio
mezcla todas las cuentas del banco (p. ej. Ripley: 0.11 % de promedio vs 4.5 % de su
cuenta Ahorro Plus). Reglas comunes: tasa ausente = no hay producto (nunca 0); "Promedio"
no se publica; solo entidades de entities.yaml.
"""

from src.collectors.sbs_passive import BUCKETS, SOURCES
from src.collectors.sbs_retasas import PORTAL_URL

CURRENCY_MAP = {"PEN": "PEN", "FOREIGN": "USD"}
KIND_TO_SOURCE = {"bank": "banks", "caja": "cajas"}
RATE_BASIS_AVERAGE = "sbs_portfolio_average"  # identificador heredado: promedio de operaciones recientes
RATE_BASIS_TARIFF = "published_tariff"


def _fmt_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}/{m}/{y}"


def _money(x: float) -> str:
    return f"S/ {x:,.2f}".replace(".00", "")


def _rates(records):
    out = {}
    for r in records:
        if r["is_average"] or r["annual_rate_percent"] is None:
            continue
        out[(r["entity"], r["currency"], r["product"], r["bucket"])] = r["annual_rate_percent"]
    return out


def _by_name(items):
    return {i["entity"].strip().upper(): i for i in (items or [])}


def _base(product_id, entity_id, name, currency, tea, amount, months, conditions, source, kind, tpl, ov, entity):
    return {
        "id": product_id,
        "entityId": entity_id,
        "name": name,
        "currency": currency,
        "tea": tea,
        "minAmount": amount[0],
        "maxAmount": amount[1],
        "minMonths": months[0],
        "maxMonths": months[1],
        "conditions": conditions,
        "source": source,
        "kind": kind,
        "monthlyFee": ov.get("monthly_fee", tpl["monthly_fee"]),
        "minBalance": ov.get("min_balance", tpl["min_balance"]),
        "maxRemuneratedBalance": tpl["max_remunerated_balance"][currency],
        "promoTea": None,
        "promoMonths": 0,
        "capitalization": ov.get("capitalization", tpl["capitalization"]),
        "liquidity": tpl["liquidity"],
        "earlyWithdrawalTea": ov.get("early_withdrawal_tea", tpl["early_withdrawal_tea"]),
        "earlyPenalty": ov.get("early_penalty", tpl["early_penalty"]),
        "renewable": ov.get("renewable", tpl["renewable"]),
        "feeWaivedFrom": None,
        "rateBasis": RATE_BASIS_AVERAGE,
        "productUrl": ov.get("product_url") or entity["url"],
    }


def _published_account(entity_id, entity, acc, collected_at, savings_cfg, overrides):
    product_id = f"{entity_id}-ahorro"
    ov = overrides.get(product_id, {})
    tpl = savings_cfg["account"]
    fee = acc["fee"]
    verified_at = ov.get("terms_verified_at")

    conditions = list(ov["conditions"]) if "conditions" in ov else []
    head = (
        f"Tasa: tarifa de la cuenta «{acc['product']}», la de mayor número de clientes de "
        f"{entity['short_name']}, registrada por la entidad en la SBS (consultada el {_fmt_date(collected_at)}). "
        "Otras cuentas de la entidad pueden tener tasas distintas."
    )
    conditions.insert(0, head)
    if acc["tiers"]:
        steps = "; ".join(f"desde {_money(lo)}: {rate:g} %" for lo, rate in acc["tiers"])
        conditions.append(
            f"La tasa depende del saldo ({steps}). Se muestra la del tramo de {_money(acc['min_balance'] or 0)}, "
            "la más baja que ya rinde: con saldos mayores puede ser más alta."
        )
    if acc["min_balance"]:
        conditions.append(f"Solo rinde intereses con un saldo desde {_money(acc['min_balance'])}.")
    if acc["opening_amount"]:
        conditions.append(f"Monto mínimo de apertura: {_money(acc['opening_amount'])}.")
    if fee["amount"]:
        if fee["waived_from"] is not None:
            conditions.append(
                f"Comisión de mantenimiento: {_money(fee['amount'])} al mes si el saldo promedio es menor a "
                f"{_money(fee['waived_from'])}; con saldo desde ese monto no se cobra."
            )
        elif fee["conditional_unparsed"]:
            conditions.append(
                f"Comisión de mantenimiento de {_money(fee['amount'])} al mes con condiciones que no se pudieron "
                f"interpretar (\"{fee['raw']}\"); la simulación la cobra siempre."
            )
        else:
            conditions.append(f"Comisión de mantenimiento: {_money(fee['amount'])} al mes.")
    elif fee["amount"] == 0:
        conditions.append("Sin comisión de mantenimiento según su tarifa.")
    else:
        conditions.append("La tarifa no informa comisión de mantenimiento.")
    for note in acc["tea_notes"][:1]:
        conditions.append(f"Nota de la entidad: {note[:180]}")
    if not verified_at:
        conditions.append("La capitalización de intereses y otras condiciones no están verificadas con la entidad.")

    product = _base(
        product_id, entity_id, f"Cuenta de ahorro más usada ({acc['product']})", "PEN", acc["tea"],
        [ov.get("amount_range", [acc["opening_amount"] or 0])[0], tpl["amount_range"]["PEN"][1]],
        tpl["month_range"], conditions,
        {"url": PORTAL_URL, "publishedAt": collected_at, "collectedAt": collected_at,
         "verifiedAt": verified_at, "demo": False},
        "account", tpl, ov, entity,
    )
    product["monthlyFee"] = ov.get("monthly_fee", fee["amount"] or 0)
    product["feeWaivedFrom"] = fee["waived_from"]
    product["minBalance"] = ov.get("min_balance", acc["min_balance"] or 0)
    product["rateBasis"] = RATE_BASIS_TARIFF
    return product


def _published_term(entity_id, entity, term, collected_at, savings_cfg, overrides):
    product_id = f"{entity_id}-plazo-360"
    ov = overrides.get(product_id, {})
    tpl = savings_cfg["term"]
    verified_at = ov.get("terms_verified_at")
    conditions = list(ov["conditions"]) if "conditions" in ov else []
    conditions.insert(
        0,
        f"Tasa: tarifa registrada por {entity['short_name']} en la SBS para un depósito a plazo de S/ 10,000 "
        f"a 360 días (consultada el {_fmt_date(collected_at)}). Otros montos y plazos pueden tener otra tasa.",
    )
    for note in term["notes"][:3]:
        conditions.append(f"Nota de la entidad: {note[:180]}")
    if not verified_at:
        conditions.append("Condiciones de retiro anticipado y renovación no están verificadas con la entidad.")
    product = _base(
        product_id, entity_id, "Depósito a plazo (360 días)", "PEN", term["tea"],
        ov.get("amount_range") or tpl["amount_range"]["PEN"], [12, 12], conditions,
        {"url": PORTAL_URL, "publishedAt": collected_at, "collectedAt": collected_at,
         "verifiedAt": verified_at, "demo": False},
        "term", tpl, ov, entity,
    )
    product["rateBasis"] = RATE_BASIS_TARIFF
    return product


def build_savings(passive, collected_at, entities_cfg, savings_cfg, retasas=None):
    """passive: {"banks": {...}, "cajas": {...}}; retasas: {"accounts": [...], "terms": [...]}."""
    overrides = savings_cfg.get("overrides", {})
    products = []

    # Falla fuerte si savings.yaml y el colector no hablan de los mismos tramos
    # (p. ej. YAML lee 31_90 sin comillas como el número 3190 y se perderían datos).
    configured = list(savings_cfg["term"]["buckets"])
    if configured != BUCKETS:
        raise ValueError(f"Tramos de savings.yaml {configured!r} no coinciden con los de la SBS {BUCKETS!r}")

    accounts = _by_name((retasas or {}).get("accounts"))
    terms = _by_name((retasas or {}).get("terms"))
    dates = (retasas or {}).get("dates", {})   # fecha en que se leyó cada tabla (puede ser anterior a hoy)

    for entity_id, entity in entities_cfg.items():
        if "savings" not in entity.get("scopes", ["credits", "savings"]):
            continue
        source_key = KIND_TO_SOURCE.get(entity["kind"])
        report = (passive or {}).get(source_key)
        rates = _rates(report["records"]) if report else {}
        rname = (entity.get("retasas_name") or "").strip().upper()

        acc = accounts.get(rname)
        pub_acc = acc if acc and acc["tea"] is not None and overrides.get(f"{entity_id}-ahorro", {}).get("enabled") is not False else None
        term = terms.get(rname)
        pub_term = term if term and overrides.get(f"{entity_id}-plazo-360", {}).get("enabled") is not False else None

        if pub_acc:
            products.append(
                _published_account(entity_id, entity, pub_acc, dates.get("accounts", collected_at), savings_cfg, overrides)
            )
        if pub_term:
            products.append(
                _published_term(entity_id, entity, pub_term, dates.get("terms", collected_at), savings_cfg, overrides)
            )

        if not report:
            continue
        period = report["period"]
        sbs_name = entity["sbs_name"]

        for sbs_currency, currency in CURRENCY_MAP.items():
            suffix = "-usd" if currency == "USD" else ""
            variants = [("account", "ahorro", None, f"{entity_id}-ahorro{suffix}", savings_cfg["account"], None)]
            for bucket, bcfg in savings_cfg["term"]["buckets"].items():
                variants.append(
                    ("term", "plazo_naturales", bucket,
                     f"{entity_id}-plazo-{str(bucket).replace('_', '-')}{suffix}", savings_cfg["term"], bcfg)
                )

            for kind, product, bucket, product_id, tpl, bcfg in variants:
                if kind == "account" and currency == "PEN" and pub_acc:
                    continue  # la tarifa registrada reemplaza al promedio de la misma cuenta
                rate = rates.get((sbs_name, sbs_currency, product, bucket))
                if rate is None:
                    continue
                ov = overrides.get(product_id, {})
                if ov.get("enabled") is False:
                    continue

                verified_at = ov.get("terms_verified_at")
                amount = ov.get("amount_range") or tpl["amount_range"][currency]
                months = ov.get("month_range") or (bcfg["month_range"] if bcfg else tpl["month_range"])
                if bucket == "181_360" and currency == "PEN" and pub_term and not ov.get("month_range"):
                    months = [months[0], months[1] - 1]  # los 12 meses exactos los cubre la tarifa registrada

                if kind == "account":
                    name = tpl["name"]
                    what = "las cuentas de ahorro (todos los depositantes)"
                else:
                    name = f"Depósito a plazo ({bcfg['label']})"
                    what = f"los depósitos a plazo de personas naturales de {bcfg['label']}"
                conditions = list(ov["conditions"]) if "conditions" in ov else []
                conditions.insert(
                    0,
                    f"Tasa: promedio de {entity['short_name']} para {what} según la SBS ({period['label']}). "
                    "No es la tarifa publicada por la entidad ni la que te darían: depende del monto, del tipo "
                    "de cuenta y del cliente.",
                )
                if not verified_at:
                    conditions.append(
                        "Comisión de mantenimiento, saldo mínimo, capitalización y condiciones de "
                        "retiro anticipado NO están verificados con la entidad."
                    )
                products.append(
                    _base(
                        product_id, entity_id, name, currency, rate, amount, months, conditions,
                        {"url": SOURCES[source_key], "publishedAt": period["as_of"], "collectedAt": collected_at,
                         "verifiedAt": verified_at, "demo": False},
                        kind, tpl, ov, entity,
                    )
                )

    return sorted(products, key=lambda p: p["id"])
