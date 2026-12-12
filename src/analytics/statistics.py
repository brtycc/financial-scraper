
from collections import defaultdict


def generate_sbs_summary(records):
    """
    Genera tres niveles de análisis:
    1. Resumen por categoría.
    2. Resumen por tipo de crédito.
    3. Comparación individual de entidades contra el promedio oficial SBS.
    """

    category_grouped = defaultdict(list)
    credit_type_grouped = defaultdict(list)

    official_averages = []
    official_lookup = {}

    # --------------------------------------------------
    # 1. Identificar los promedios oficiales de la SBS
    # --------------------------------------------------

    for record in records:
        if not record["is_average"]:
            continue

        key = (
            record["currency"],
            record["category"],
            record["credit_type"],
        )

        rate = record["annual_rate_percent"]

        official_lookup[key] = rate

        official_averages.append({
            "currency": record["currency"],
            "category": record["category"],
            "credit_type": record["credit_type"],
            "average_rate": rate,
        })

    # --------------------------------------------------
    # 2. Agrupar las tasas de las entidades financieras
    # --------------------------------------------------

    entity_records = []

    for record in records:

        if record["is_average"]:
            continue

        rate = record["annual_rate_percent"]

        if rate is None:
            continue

        currency = record["currency"]
        category = record["category"]
        credit_type = record["credit_type"]
        entity = record["entity"]

        if credit_type is None:
            category_grouped[(currency, category)].append(rate)
        else:
            credit_type_grouped[
                (currency, category, credit_type)
            ].append(rate)

        entity_records.append({
            "currency": currency,
            "category": category,
            "credit_type": credit_type,
            "entity": entity,
            "annual_rate": rate,
        })

    # --------------------------------------------------
    # 3. Crear resumen por categoría
    # --------------------------------------------------

    category_summary = []

    for key, rates in sorted(category_grouped.items()):

        currency, category = key

        category_summary.append({
            "currency": currency,
            "category": category,
            "records_count": len(rates),
            "average_rate": round(sum(rates) / len(rates), 2),
            "minimum_rate": min(rates),
            "maximum_rate": max(rates),
        })

    # --------------------------------------------------
    # 4. Crear resumen por tipo de crédito
    # --------------------------------------------------

    credit_type_summary = []

    for key, rates in sorted(credit_type_grouped.items()):

        currency, category, credit_type = key

        credit_type_summary.append({
            "currency": currency,
            "category": category,
            "credit_type": credit_type,
            "records_count": len(rates),
            "average_rate": round(sum(rates) / len(rates), 2),
            "minimum_rate": min(rates),
            "maximum_rate": max(rates),
        })

    # --------------------------------------------------
    # 5. Comparar cada entidad con el promedio oficial SBS
    # --------------------------------------------------

    entity_comparison = []

    for record in entity_records:

        key = (
            record["currency"],
            record["category"],
            record["credit_type"],
        )

        official_rate = official_lookup.get(key)
        entity_rate = record["annual_rate"]

        if official_rate is None:
            difference = None
            comparison = "no_official_average"

        else:
            difference = round(entity_rate - official_rate, 2)

            if difference < 0:
                comparison = "below_sbs"
            elif difference > 0:
                comparison = "above_sbs"
            else:
                comparison = "equal_to_sbs"

        entity_comparison.append({
            **record,
            "official_average_rate": official_rate,
            "difference_vs_sbs_pp": difference,
            "comparison": comparison,
        })

    # Ordenar por moneda, categoría, tipo de crédito y tasa
    entity_comparison.sort(
        key=lambda item: (
            item["currency"],
            item["category"],
            item["credit_type"] or "",
            item["annual_rate"],
        )
    )

    return {
        "category_summary": category_summary,
        "credit_type_summary": credit_type_summary,
        "official_averages": official_averages,
        "entity_comparison": entity_comparison,
    }

