"""Utilidades de fechas.

La SBS publica fechas como dd/mm/yyyy. JavaScript interpreta "11/12/2026" como
12 de noviembre, así que todo lo que sale hacia la app debe estar en ISO 8601
(yyyy-mm-dd).
"""

import re
from datetime import date

_DMY = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")


def to_iso_date(value: str) -> str:
    """Convierte dd/mm/yyyy (o una fecha ISO ya válida) a yyyy-mm-dd."""
    value = value.strip()
    match = _DMY.match(value)
    if match:
        day, month, year = (int(g) for g in match.groups())
        return date(year, month, day).isoformat()  # ValueError si es inválida
    return date.fromisoformat(value).isoformat()
