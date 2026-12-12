"""Colector de tasas activas (créditos) de la SBS, banca múltiple.

Solo descarga y parsea. No valida, no mapea y no escribe archivos.
"""

import re

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.utils.dates import to_iso_date

SBS_ACTIVE_URL = (
    "https://www.sbs.gob.pe/app/pp/"
    "EstadisticasSAEEPortal/Paginas/"
    "TIActivaTipoCreditoEmpresa.aspx?tip=B"
)

USER_AGENT = "FinancialResearchBot/1.0"

CATEGORIAS = {
    "Corporativos",
    "Grandes Empresas",
    "Medianas Empresas",
    "Pequeñas Empresas",
    "Microempresas",
    "Consumo",
    "Hipotecarios",
}


def fetch_html(url: str = SBS_ACTIVE_URL) -> str:
    """Descarga la página con reintentos y espera exponencial."""
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=2,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    response = session.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    return response.text


def get_rows(table):
    return [
        [
            cell.get_text(" ", strip=True)
            for cell in row.find_all(["th", "td"], recursive=False)
        ]
        for row in table.find_all("tr")
    ]


def extract_labels(outer_table):
    labels = []
    for row in outer_table.find_all("tr"):
        cells = row.find_all(["th", "td"], recursive=False)
        if len(cells) == 1:
            label = cells[0].get_text(" ", strip=True)
            if label and len(label) < 150:
                labels.append(label)
    return labels


def extract_currency(soup, currency):
    outer_id = f"ctl00_cphContent_rpgActual{currency}_OT"
    data_id = f"ctl00_cphContent_rpgActual{currency}_ctl00_DataZone_DT"

    outer_table = soup.find("table", id=outer_id)
    data_table = soup.find("table", id=data_id)

    if outer_table is None or data_table is None:
        raise ValueError(f"No se encontraron las tablas de {currency}")

    labels = extract_labels(outer_table)
    rows = get_rows(data_table)

    headers = rows[0]
    rate_rows = rows[1:]

    if len(labels) != len(rate_rows):
        raise ValueError(
            f"Desajuste en {currency}: "
            f"{len(labels)} etiquetas y {len(rate_rows)} filas"
        )

    records = []
    current_category = None

    for label, values in zip(labels, rate_rows):
        if len(values) != len(headers):
            raise ValueError(f"Fila incompleta: {label}")

        if label in CATEGORIAS:
            current_category = label
            credit_type = None
        else:
            credit_type = label

        for entity, raw_value in zip(headers, values):
            records.append(
                {
                    "currency_type": currency,
                    "category": current_category,
                    "credit_type": credit_type,
                    "row_label": label,
                    "entity": entity,
                    "annual_rate_percent": None if raw_value == "-" else float(raw_value),
                    "is_average": entity == "Promedio",
                }
            )

    return records


def parse_report_date(soup) -> str:
    """Devuelve la fecha del reporte en ISO. Falla si no la encuentra."""
    text = soup.get_text(" ", strip=True)
    match = re.search(r"al\s+(\d{2}/\d{2}/\d{4})", text)
    if not match:
        raise ValueError("No se encontró la fecha del reporte SBS en la página.")
    return to_iso_date(match.group(1))


def parse_html(html: str):
    """HTML -> (registros crudos, fecha ISO del reporte)."""
    soup = BeautifulSoup(html, "html.parser")
    report_date = parse_report_date(soup)
    records = []
    for currency in ("Mn", "Mex"):
        records.extend(extract_currency(soup, currency))
    return records, report_date
