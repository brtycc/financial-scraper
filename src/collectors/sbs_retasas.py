"""Colector del portal Retasas de la SBS: tarifas REGISTRADAS por cada entidad (soles).

A diferencia de las tasas pasivas (promedios de operaciones), estas son las tasas
de tarifario que cada entidad reporta a la SBS ("información referencial registrada
por las empresas sobre la base de sus tarifarios"):

* 00049_2_15: la cuenta de ahorro CON cobro de mantenimiento que tiene más clientes
  (personas naturales) de cada entidad: monto de apertura, TREA, saldo mínimo para
  rendimiento, TEA (a veces por tramos de saldo) y comisión de mantenimiento.
* 00091_2_15: depósito a plazo de S/ 10,000 a 360 días: TEA por entidad.

OJO con la fecha: "Actualizado al" de esos archivos es un script que imprime la
fecha de HOY del navegador; el dato NO trae fecha propia. Se guarda la fecha de
consulta y así se etiqueta.
"""

import re

from bs4 import BeautifulSoup
import requests

BASE = "https://www.sbs.gob.pe/download/TipoTasa/files"
PORTAL_URL = "https://www.sbs.gob.pe/app/retasas/paginas/retasasInicio.aspx"
SOURCES = {
    "accounts": f"{BASE}/00049_2_15.htm",
    "terms": f"{BASE}/00091_2_15.htm",
}
USER_AGENT = "FinancialResearchBot/1.0"

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_TRAILING_MARKS = re.compile(r"((?:\s*\d+\s*/)+)\s*$")


def decode(raw: bytes) -> str:
    """Los archivos de Retasas vienen en cp1252, no en UTF-8."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def fetch_html(url: str) -> str:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    return decode(response.content)


def _leaf_rows(soup):
    rows = []
    for tr in soup.find_all("tr"):
        if tr.find("table"):
            continue
        cells = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)) for c in tr.find_all(["th", "td"])]
        if any(cells):
            rows.append(cells)
    return rows


def _notes(rows) -> dict:
    notes = {}
    for cells in rows:
        if len(cells) == 2 and re.fullmatch(r"\d+/", cells[0]):
            notes[int(cells[0][:-1])] = cells[1]
    return notes


def split_marks(cell: str):
    """'10 1 /' -> ('10', [1]);  '-7.44 8 /' -> ('-7.44', [8])."""
    match = _TRAILING_MARKS.search(cell)
    if not match:
        return cell.strip(), []
    return cell[: match.start()].strip(), [int(n) for n in re.findall(r"(\d+)\s*/", match.group(1))]


def _to_float(text: str):
    text = text.replace("S/.", "").replace("S/", "").replace("%", "").replace(",", "").strip()
    return float(text) if re.fullmatch(r"-?\d+(?:\.\d+)?", text) else None


def _amount(text: str) -> float:
    return float(text.replace(",", ""))


def parse_tiers(text: str):
    """'Hasta S/ 499 0.50% . Desde S/ 500 4.75%' -> [(0, 0.5), (500, 4.75)] (desde saldo, TEA)."""
    tiers = []
    for segment in text.split("%")[:-1]:
        numbers = re.findall(_NUM, segment)
        if not numbers:
            continue
        rate = _amount(numbers[-1])
        amounts = [_amount(n) for n in numbers[:-1]]
        if re.search(r"\b(hasta|menor)", segment, re.I) or not amounts:
            lower = 0.0
        else:
            lower = min(amounts)
        tiers.append((lower, rate))
    return sorted(tiers)


def pick_tea(tea_text: str, min_balance):
    """TEA numérica, o la del tramo de saldo que corresponde al saldo mínimo para rendimiento.

    Devuelve (tea | None, tramos). Se elige ese tramo (la tasa más baja que ya rinde) y
    el resto de tramos se informa aparte: nunca se presume el tramo más alto.
    """
    text, _ = split_marks(tea_text)
    value = _to_float(text)
    if value is not None:
        return value, []
    tiers = parse_tiers(text)
    if not tiers:
        return None, []
    base = min_balance or 0
    chosen = [t for t in tiers if t[0] <= base]
    return (chosen[-1][1] if chosen else tiers[0][1]), tiers


_FEE_THRESHOLDS = [
    # (regex, inclusivo): el cargo se cobra por debajo del umbral
    (re.compile(r"(?:hasta|menor o igual a|igual o menor a)\s*(?:S/\.?\s*)?(" + _NUM + ")", re.I), True),
    (re.compile(r"(?:menos de|menor(?:es)? a|menor(?:es)? de|inferior(?:es)? a)\s*(?:S/\.?\s*)?(" + _NUM + ")", re.I), False),
    (re.compile(r"no te cobra(?:n)? mantenimiento si mantienes un saldo(?: promedio(?: mensual)?)? de\s*(?:S/\.?\s*)?(" + _NUM + ")", re.I), False),
]
_CONDITIONAL_WORDS = re.compile(r"\b(si|para|en caso|saldo|menor|menos|hasta|aplica)\b", re.I)


def parse_fee(cell: str, notes: dict):
    """Comisión mensual: {"amount", "waived_from", "raw", "conditional_unparsed", "notes"}.

    waived_from = saldo desde el cual NO se cobra (None = se cobra siempre o no se sabe).
    Lee el texto de la celda y, si trae marcas, también sus notas al pie.
    """
    text, marks = split_marks(cell)
    note_texts = [notes[m] for m in marks if m in notes]
    amount = None
    first = re.search(r"(?:S/\.?\s*)?(\d+(?:[.,]\d+)?)", text)
    if first and text.strip() != "-":
        amount = float(first.group(1).replace(",", "."))

    waived_from = None
    for source in [text] + note_texts:
        for pattern, inclusive in _FEE_THRESHOLDS:
            match = pattern.search(source)
            if match:
                waived_from = _amount(match.group(1)) + (0.01 if inclusive else 0)
                break
        if waived_from is not None:
            break

    rest = text[first.end():] if first else text
    conditional = waived_from is None and bool(_CONDITIONAL_WORDS.search(rest + " " + " ".join(note_texts)))
    return {
        "amount": amount,
        "waived_from": waived_from,
        "raw": text,
        "conditional_unparsed": bool(amount) and conditional,
        "notes": note_texts,
    }


ACCOUNT_HEADER_KEYS = [
    "nombre del producto",
    "monto mínimo de apertura",
    "tarjeta de débito",
    "rendimiento efectivo anual",
    "saldo mínimo para obtener rendimiento",
    "tasa de interés efectiva anual",
    "mantenimiento",
]


def parse_accounts(html: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    rows = _leaf_rows(soup)
    notes = _notes(rows)

    header = next((r for r in rows if len(r) == 13 and r[0] == "Empresas"), None)
    if header is None:
        raise ValueError("No se encontró el encabezado de la tabla de cuentas de ahorro")
    for i, key in enumerate(ACCOUNT_HEADER_KEYS, start=1):
        if key not in header[i].lower():
            raise ValueError(f"Columna inesperada en cuentas de ahorro: {header[i]!r} (se esperaba {key!r})")

    products = []
    for cells in rows:
        if len(cells) != 20 or cells[0] == "Empresas":
            continue
        entity = cells[0]
        name, _ = split_marks(cells[1])
        opening, _ = split_marks(cells[2])
        min_balance, _ = split_marks(cells[5])
        trea, _ = split_marks(cells[4])
        min_balance_value = _to_float(min_balance)
        tea, tiers = pick_tea(cells[6], min_balance_value)
        _, tea_marks = split_marks(cells[6])
        products.append(
            {
                "entity": entity,
                "product": name,
                "opening_amount": _to_float(opening),
                "trea": _to_float(trea),
                "min_balance": min_balance_value,
                "tea": tea,
                "tea_raw": split_marks(cells[6])[0],
                "tiers": [list(t) for t in tiers],
                "fee": parse_fee(cells[7], notes),
                "tea_notes": [notes[m] for m in tea_marks if m in notes],
            }
        )
    if not products:
        raise ValueError("La tabla de cuentas de ahorro no trajo productos")
    return products


TERM_HEADER_KEYS = ["tasa de interés efectiva anual", "total intereses", "monto final", "rendimiento efectivo anual"]


def parse_terms(html: str) -> list:
    """Depósito a plazo de S/ 10,000 a 360 días, una fila por entidad."""
    soup = BeautifulSoup(html, "html.parser")
    rows = _leaf_rows(soup)
    notes = _notes(rows)

    header = next((r for r in rows if len(r) == 5 and r[0] == "Empresas"), None)
    if header is None:
        raise ValueError("No se encontró el encabezado de la tabla de depósitos a plazo")
    for i, key in enumerate(TERM_HEADER_KEYS, start=1):
        if key not in header[i].lower():
            raise ValueError(f"Columna inesperada en depósitos a plazo: {header[i]!r} (se esperaba {key!r})")
    title = " ".join(r[0] for r in rows if len(r) == 1)
    if "10 000" not in title.replace(",", " ") and "10,000" not in title and "10000" not in title.replace(" ", ""):
        raise ValueError("El monto de referencia del depósito a plazo cambió (se esperaba S/ 10,000)")
    if "360" not in title:
        raise ValueError("El plazo de referencia del depósito a plazo cambió (se esperaba 360 días)")

    terms = []
    for cells in rows:
        if len(cells) != 5 or cells[0] == "Empresas":
            continue
        tea_text, tea_marks = split_marks(cells[1])
        tea = _to_float(tea_text)
        if tea is None:
            continue
        marks = set(tea_marks) | set(split_marks(cells[4])[1]) | set(split_marks(cells[3])[1]) | set(split_marks(cells[2])[1])
        terms.append(
            {
                "entity": cells[0],
                "tea": tea,
                "trea": _to_float(split_marks(cells[4])[0]),
                "notes": [notes[m] for m in sorted(marks) if m in notes],
            }
        )
    if not terms:
        raise ValueError("La tabla de depósitos a plazo no trajo entidades")
    return terms
