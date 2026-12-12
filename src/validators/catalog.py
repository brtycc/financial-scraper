
def validate_sbs_records(records):
    """
    Valida los registros estadísticos extraídos de la SBS.
    """

    errors = []

    required_fields = {
        "currency",
        "category",
        "credit_type",
        "row_label",
        "entity",
        "annual_rate_percent",
        "is_average",
    }

    for index, record in enumerate(records):

        missing = required_fields - record.keys()

        if missing:
            errors.append(
                f"Registro {index}: faltan campos {missing}"
            )
            continue

        if record["currency"] not in {"PEN", "FOREIGN"}:
            errors.append(
                f"Registro {index}: moneda inválida"
            )

        rate = record["annual_rate_percent"]

        if rate is not None and rate < 0:
            errors.append(
                f"Registro {index}: tasa negativa"
            )

        if not record["entity"]:
            errors.append(
                f"Registro {index}: entidad vacía"
            )

    if errors:
        raise ValueError(
            "\n".join(errors[:20])
        )

    return True


def validate_commercial_products(products):
    """
    Valida productos financieros comerciales.
    No confunde datos desconocidos con valores iguales a cero.
    """

    errors = []

    required_fields = {
        "id",
        "entity_id",
        "name",
        "currency",
        "source",
    }

    valid_currencies = {"PEN", "USD"}

    for index, product in enumerate(products):

        missing = required_fields - product.keys()

        if missing:
            errors.append(
                f"Producto {index}: faltan campos {missing}"
            )
            continue

        if not product["id"]:
            errors.append(
                f"Producto {index}: ID vacío"
            )

        if not product["entity_id"]:
            errors.append(
                f"Producto {index}: entidad vacía"
            )

        if not product["name"]:
            errors.append(
                f"Producto {index}: nombre vacío"
            )

        if product["currency"] not in valid_currencies:
            errors.append(
                f"Producto {index}: moneda inválida"
            )

        source = product["source"]

        if not isinstance(source, dict):
            errors.append(
                f"Producto {index}: fuente inválida"
            )
            continue

        if not source.get("url"):
            errors.append(
                f"Producto {index}: falta URL de fuente"
            )

        if not source.get("collectedAt"):
            errors.append(
                f"Producto {index}: falta fecha de recopilación"
            )

    if errors:
        raise ValueError(
            "\n".join(errors[:20])
        )

    return True
