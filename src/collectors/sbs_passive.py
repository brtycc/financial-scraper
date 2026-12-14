"""Colector de tasas pasivas (depósitos) de la SBS: bancos (tip=B) y cajas municipales (tip=C).

Solo descarga y parsea. Cada página trae, por moneda, dos tablas:

* "PrimTabla": Ahorro | Plazo por tramo (5 columnas, todos los depositantes) |
  Plazo total | CTS.
* "Mn"/"Mex" (sin "Prim"): Plazo por tramo para Personas Naturales (5) y para
  Personas Jurídicas (5).

Los encabezados se validan al pie de la letra: si la SBS cambia el orden o los
textos de las columnas, el lector falla en vez de mezclar tasas en silencio.
"""

import re
from calendar import monthrange
from datetime import date

from bs4 import BeautifulSoup

from src.collectors.sbs_active import fetch_html  # noqa: F401  (se reexporta)

PASSIVE_BASE_URL = (
    "https://www.sbs.gob.pe/app/pp/EstadisticasSAEEPortal/Paginas/TIPasivaDepositoEmpresa.aspx"
)
SOURCES = {
    "banks": f"{PASSIVE_BASE_URL}?tip=B",   # banca múltiple
    "cajas": f"{PASSIVE_BASE_URL}?tip=C",   # cajas municipales
}

BUCKETS = ["hasta_30", "31_90", "91_180", "181_360", "mas_360"]
BUCKET_LABELS = ["Hasta 30 días", "31-90 días", "91-180 días", "181-360 días", "Más de 360 días"]

CURRENCIES = {"Mn": "PEN", "Mex": "FOREIGN"}

PRIM_HEADER = ["Depósitos de Ahorro", "Depósitos a Plazo", "Depósitos a Plazo", "Depósitos CTS"]
SPLIT_HEADER = [
    "Depósitos a Plazo para Personas Naturales",
    "Depósitos a Plazo para Personas Jurídicas",
]

MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "setiembre": 9, "septiembre": 9, "octubre": 10, "noviembre": 11,
    "diciembre": 12,
}


def _cells(row):
    return [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"], recursive=False)]


def _rate(raw: str):
    raw = raw.strip()
    if raw in ("", "-"):
        return None
    return float(raw)


def parse_period(soup) -> dict:
    """Periodo al que corresponden las tasas.

    * Bancos: "... Últimos 30 Días Útiles ... al dd/mm/yyyy"
    * Cajas:  "... Durante el Mes ... a <Mes> del <año>"
    """
    text = soup.get_text(" ", strip=True)

    m = re.search(
        r"Tasas Pasivas Anuales.{0,120}?Últimos\s+30\s+Días\s+Útiles.{0,80}?al\s+(\d{2})/(\d{2})/(\d{4})",
        text,
    )
    if m:
        d, mo, y = (int(g) for g in m.groups())
        as_of = date(y, mo, d).isoformat()
        return {"kind": "30_dias_utiles", "as_of": as_of, "label": f"últimos 30 días útiles al {d:02d}/{mo:02d}/{y}"}

    m = re.search(
        r"Tasas Pasivas Anuales.{0,120}?Durante el Mes.{0,80}?\sa\s+([A-Za-zñÑáéíóú]+)\s+del\s+(\d{4})",
        text,
    )
    if m:
        month = MONTHS.get(m.group(1).lower())
        if month is None:
            raise ValueError(f"Mes desconocido en la página de la SBS: {m.group(1)!r}")
        y = int(m.group(2))
        as_of = date(y, month, monthrange(y, month)[1]).isoformat()
        return {"kind": "mes", "as_of": as_of, "label": f"operaciones del mes de {m.group(1).lower()} de {y}"}

    raise ValueError("No se encontró el periodo de las tasas pasivas en la página de la SBS.")


def _table(soup, base_id):
    outer = soup.find("table", id=f"{base_id}_OT")
    data = soup.find("table", id=f"{base_id}_ctl00_DataZone_DT")
    if outer is None or data is None:
        raise ValueError(f"No se encontraron las tablas {base_id}")
    entities = []
    for row in outer.find_all("tr"):
        cells = row.find_all(["th", "td"], recursive=False)
        if len(cells) == 1:
            name = cells[0].get_text(" ", strip=True)
            if name:
                entities.append(name)
    rows = [_cells(r) for r in data.find_all("tr")]
    if len(rows) != len(entities) + 2:
        raise ValueError(
            f"Desajuste en {base_id}: {len(entities)} entidades y {len(rows)} filas "
            "(se esperaban 2 filas de encabezado + 1 por entidad)"
        )
    return entities, rows[0], rows[1], rows[2:]


def _record(currency, entity, product, bucket, raw):
    return {
        "currency": currency,
        "entity": entity,
        "product": product,
        "bucket": bucket,
        "annual_rate_percent": _rate(raw),
        "is_average": entity == "Promedio",
    }


def parse_html(html: str) -> dict:
    """HTML -> {"period": {...}, "records": [...]}. Falla ante cualquier cambio de estructura."""
    soup = BeautifulSoup(html, "html.parser")
    period = parse_period(soup)
    records = []

    for suffix, currency in CURRENCIES.items():
        # --- Ahorro, plazo (todos), total plazo, CTS
        entities, head0, head1, rows = _table(soup, f"ctl00_cphContent_rpgActualPrimTabla{suffix}")
        if head0 != PRIM_HEADER or head1 != BUCKET_LABELS:
            raise ValueError(f"Encabezados inesperados en la tabla general ({suffix}): {head0} / {head1}")
        for entity, row in zip(entities, rows):
            if len(row) != 8:
                raise ValueError(f"Fila de {entity} ({suffix}) con {len(row)} columnas, se esperaban 8")
            records.append(_record(currency, entity, "ahorro", None, row[0]))
            for bucket, raw in zip(BUCKETS, row[1:6]):
                records.append(_record(currency, entity, "plazo_todos", bucket, raw))
            records.append(_record(currency, entity, "plazo_total", None, row[6]))
            records.append(_record(currency, entity, "cts", None, row[7]))

        # --- Plazo: personas naturales vs jurídicas
        entities, head0, head1, rows = _table(soup, f"ctl00_cphContent_rpgActual{suffix}")
        if head0 != SPLIT_HEADER or head1 != BUCKET_LABELS * 2:
            raise ValueError(f"Encabezados inesperados en la tabla naturales/jurídicas ({suffix})")
        for entity, row in zip(entities, rows):
            if len(row) != 10:
                raise ValueError(f"Fila de {entity} ({suffix}) con {len(row)} columnas, se esperaban 10")
            for bucket, raw in zip(BUCKETS, row[0:5]):
                records.append(_record(currency, entity, "plazo_naturales", bucket, raw))
            for bucket, raw in zip(BUCKETS, row[5:10]):
                records.append(_record(currency, entity, "plazo_juridicas", bucket, raw))

    return {"period": period, "records": records}
