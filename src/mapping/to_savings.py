"""Mapeo: tasas pasivas SBS + plantillas (savings.yaml) -> productos de ahorro de la app.

Reglas (las mismas que en créditos):
- Tasa ausente ("-") = la entidad no reporta: no se genera producto. Nunca 0.
- "Promedio" no se publica. Solo entidades definidas en entities.yaml.
- Depósitos a plazo: se usa la tasa de PERSONAS NATURALES (la de "todos los
  depositantes" la dominan los depósitos de empresas, con montos mucho mayores).
- Lo que la SBS no publica (comisión, saldo mínimo, capitalización, retiro
  anticipado) viene de plantilla/override y queda advertido en `conditions`.
"""

from src.collectors.sbs_passive import BUCKETS, SOURCES

CURRENCY_MAP = {"PEN": "PEN", "FOREIGN": "USD"}
KIND_TO_SOURCE = {"bank": "banks", "caja": "cajas"}
RATE_BASIS = "sbs_portfolio_average"  # identificador heredado; ver README: son operaciones recientes


def _spanish_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}/{m}/{y}"


def _rates(records):
    out = {}
    for r in records:
        if r["is_average"] or r["annual_rate_percent"] is None:
            continue
        out[(r["entity"], r["currency"], r["product"], r["bucket"])] = r["annual_rate_percent"]
    return out


def build_savings(passive, collected_at, entities_cfg, savings_cfg):
    """passive: {"banks": {"period", "records"}, "cajas": {...}} (puede faltar alguna)."""
    overrides = savings_cfg.get("overrides", {})
    products = []

    # Falla fuerte si savings.yaml y el colector no hablan de los mismos tramos
    # (p. ej. YAML lee 31_90 sin comillas como el número 3190 y se perderían datos).
    configured = list(savings_cfg["term"]["buckets"])
    if configured != BUCKETS:
        raise ValueError(f"Tramos de savings.yaml {configured!r} no coinciden con los de la SBS {BUCKETS!r}")

    for entity_id, entity in entities_cfg.items():
        source_key = KIND_TO_SOURCE.get(entity["kind"])
        report = (passive or {}).get(source_key)
        if not report:
            continue
        rates = _rates(report["records"])
        period = report["period"]
        sbs_name = entity["sbs_name"]

        for sbs_currency, currency in CURRENCY_MAP.items():
            suffix = "-usd" if currency == "USD" else ""

            variants = [("account", "ahorro", None, f"{entity_id}-ahorro{suffix}", savings_cfg["account"], None)]
            for bucket, bcfg in savings_cfg["term"]["buckets"].items():
                variants.append(
                    ("term", "plazo_naturales", bucket,
                     f"{entity_id}-plazo-{str(bucket).replace('_', '-')}{suffix}",
                     savings_cfg["term"], bcfg)
                )

            for kind, product, bucket, product_id, tpl, bcfg in variants:
                rate = rates.get((sbs_name, sbs_currency, product, bucket))
                if rate is None:
                    continue
                ov = overrides.get(product_id, {})
                if ov.get("enabled") is False:
                    continue

                verified_at = ov.get("terms_verified_at")
                amount = ov.get("amount_range") or tpl["amount_range"][currency]
                months = ov.get("month_range") or (bcfg["month_range"] if bcfg else tpl["month_range"])

                if kind == "account":
                    name = tpl["name"]
                    what = "las cuentas de ahorro (todos los depositantes)"
                else:
                    name = f"Depósito a plazo ({bcfg['label']})"
                    what = f"los depósitos a plazo de personas naturales de {bcfg['label']}"
                conditions = list(ov["conditions"]) if "conditions" in ov else []
                conditions.insert(
                    0,
                    f"Tasa: promedio de {entity['short_name']} para {what} según la SBS "
                    f"({period['label']}). No es la tarifa publicada por la entidad ni la que te "
                    "darían: depende del monto y del cliente.",
                )
                if not verified_at:
                    conditions.append(
                        "Comisión de mantenimiento, saldo mínimo, capitalización y condiciones de "
                        "retiro anticipado NO están verificados con la entidad."
                    )

                products.append(
                    {
                        "id": product_id,
                        "entityId": entity_id,
                        "name": name,
                        "currency": currency,
                        "tea": rate,
                        "minAmount": amount[0],
                        "maxAmount": amount[1],
                        "minMonths": months[0],
                        "maxMonths": months[1],
                        "conditions": conditions,
                        "source": {
                            "url": SOURCES[source_key],
                            "publishedAt": period["as_of"],
                            "collectedAt": collected_at,
                            "verifiedAt": verified_at,
                            "demo": False,
                        },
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
                        # Extras opcionales para la app (Zod descarta los que no conozca).
                        "rateBasis": RATE_BASIS,
                        "productUrl": ov.get("product_url") or entity["url"],
                    }
                )

    return sorted(products, key=lambda p: p["id"])
