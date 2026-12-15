"""Mapeo: tasas SBS (automáticas) + capa manual (products.yaml) -> catálogo de la app.

Reglas:
- Una tasa ausente en la SBS ("-", None) significa "la entidad no reporta":
  no se genera producto. Nunca se interpreta como 0.
- El promedio general de la SBS (entidad "Promedio") nunca se publica como producto.
- Solo se publican productos definidos en `product_types` para entidades
  definidas en entities.yaml.
- Lo que la SBS no publica (montos, plazos, seguro, requisitos) viene de la
  plantilla o de un override manual, y queda advertido en `conditions`.
"""

from src.collectors.sbs_active import SBS_ACTIVE_URL

CURRENCY_MAP = {"PEN": "PEN", "FOREIGN": "USD"}
# Identificador heredado (la app lo valida): en realidad son promedios de las operaciones
# de los últimos 30 días útiles, no de la cartera total. Solo cambia el texto visible.
RATE_BASIS = "sbs_portfolio_average"


def _index_rates(records):
    """(entidad SBS, moneda SBS, categoría, tipo) -> tasa, solo con tasa real."""
    index = {}
    for r in records:
        if r["is_average"] or r["annual_rate_percent"] is None:
            continue
        index[(r["entity"], r["currency"], r["category"], r["credit_type"])] = r[
            "annual_rate_percent"
        ]
    return index


def _spanish_date(iso: str) -> str:
    year, month, day = iso.split("-")
    return f"{day}/{month}/{year}"


def build_catalog(
    records, report_date, collected_at, entities_cfg, products_cfg, savings=None, savings_meta=None
):
    """Construye el catálogo con el formato exacto que valida la app."""
    rates = _index_rates(records)
    overrides = products_cfg.get("overrides", {})
    links = products_cfg.get("product_links", {})
    credits = []
    used_entities = set()

    for type_key, spec in products_cfg["product_types"].items():
        for entity_id, entity in entities_cfg.items():
            if "credits" not in entity.get("scopes", ["credits", "savings"]):
                continue
            for sbs_currency, currency in CURRENCY_MAP.items():
                rate = rates.get(
                    (
                        entity["sbs_name"],
                        sbs_currency,
                        spec["sbs"]["category"],
                        spec["sbs"]["credit_type"],
                    )
                )
                if rate is None:
                    continue

                product_id = f"{entity_id}-{type_key.replace('_', '-')}"
                if currency == "USD":
                    product_id += "-usd"

                override = overrides.get(product_id, {})
                if override.get("enabled") is False:
                    continue

                terms_verified_at = override.get("terms_verified_at")
                amount_range = override.get("amount_range") or spec["amount_range"][currency]
                month_range = override.get("month_range") or spec["month_range"]

                conditions = list(
                    override["conditions"] if "conditions" in override else spec["conditions"]
                )
                conditions.insert(
                    0,
                    f"Tasa: promedio de las operaciones de {entity['short_name']} de los últimos "
                    f"30 días útiles para este tipo de crédito, según la SBS al "
                    f"{_spanish_date(report_date)}. No es una oferta personalizada ni una tasa "
                    "publicada por la entidad.",
                )
                if not terms_verified_at:
                    conditions.append(
                        "Rangos de monto y plazo, seguro, comisiones y requisitos NO están "
                        "verificados con la entidad: la compatibilidad se evalúa solo por "
                        "monto y plazo."
                    )

                product = {
                    "id": product_id,
                    "entityId": entity_id,
                    "name": spec["name"],
                    "currency": currency,
                    "tea": rate,
                    "minAmount": amount_range[0],
                    "maxAmount": amount_range[1],
                    "minMonths": month_range[0],
                    "maxMonths": month_range[1],
                    "conditions": conditions,
                    "source": {
                        "url": SBS_ACTIVE_URL,
                        "publishedAt": report_date,
                        "collectedAt": collected_at,
                        "verifiedAt": terms_verified_at,
                        "demo": False,
                    },
                    "category": spec["category"],
                    "publishedTcea": override.get("published_tcea"),
                    "monthlyInsurancePercent": override.get(
                        "monthly_insurance_percent", spec["monthly_insurance_percent"]
                    ),
                    "monthlyFee": override.get("monthly_fee", spec["monthly_fee"]),
                    "upfrontFee": override.get("upfront_fee", spec["upfront_fee"]),
                    "requirements": override.get("requirements", []),
                    "simulatorUrl": override.get("simulator_url"),
                    # Campos extra opcionales que la app usa para mostrar la base de la
                    # tasa y el enlace de solicitud (source.url apunta a la SBS).
                    "rateBasis": RATE_BASIS,
                    # Dónde solicitarlo: página del producto > sitio oficial de la entidad.
                    "productUrl": override.get("product_url")
                    or links.get(f"{entity_id}:{spec['category']}")
                    or entity["url"],
                }
                credits.append(product)
                used_entities.add(entity_id)

    savings = savings or []
    used_entities |= {p["entityId"] for p in savings}

    entities = [
        {
            "id": eid,
            "name": e["name"],
            "shortName": e["short_name"],
            "kind": e["kind"],
            "url": e["url"],
        }
        for eid, e in entities_cfg.items()
        if eid in used_entities
    ]

    return {
        "version": 1,
        "meta": {
            "reportDate": report_date,
            "collectedAt": collected_at,
            "source": "SBS",
            **({"savings": savings_meta} if savings_meta else {}),
        },
        "entities": entities,
        "credits": sorted(credits, key=lambda p: p["id"]),
        "savings": savings,
    }
