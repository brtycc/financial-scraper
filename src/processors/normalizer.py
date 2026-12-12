
def normalize_sbs_records(records):
    """
    Limpia y normaliza los registros extraídos de la SBS.
    """

    normalized = []

    for record in records:

        currency = record["currency_type"]

        # Normalizar moneda
        if currency == "Mn":
            currency = "PEN"
        elif currency == "Mex":
            currency = "FOREIGN"

        normalized_record = {
            "currency": currency,
            "category": record["category"],
            "credit_type": (
                " ".join(record["credit_type"].split())
                if record["credit_type"]
                else None
            ),
            "row_label": " ".join(record["row_label"].split()),
            "entity": record["entity"].strip(),
            "annual_rate_percent": record["annual_rate_percent"],
            "is_average": record["is_average"],
        }

        normalized.append(normalized_record)

    return normalized
