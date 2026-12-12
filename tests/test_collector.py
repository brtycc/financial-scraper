import unittest

from src.collectors.sbs_active import parse_html


def _table(currency, labels, headers, rows):
    outer = "".join(f"<tr><td>{label}</td></tr>" for label in labels)
    head = "<tr>" + "".join(f"<th>{h}</th>" for h in headers) + "</tr>"
    body = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in r) + "</tr>" for r in rows)
    return (
        f'<table id="ctl00_cphContent_rpgActual{currency}_OT">{outer}</table>'
        f'<table id="ctl00_cphContent_rpgActual{currency}_ctl00_DataZone_DT">{head}{body}</table>'
    )


def _page(date="al 11/12/2026", mex_rows=None):
    labels = ["Consumo", "Préstamos Revolventes"]
    headers = ["BBVA", "Promedio"]
    mn = _table("Mn", labels, headers, [["20.5", "18.0"], ["-", "40.1"]])
    mex = _table("Mex", labels, headers, mex_rows or [["5.5", "5.0"], ["-", "-"]])
    return f"<html><body><p>Tasas {date}</p>{mn}{mex}</body></html>"


class CollectorTest(unittest.TestCase):
    def test_parses_records_and_iso_date(self):
        records, report_date = parse_html(_page())
        self.assertEqual(report_date, "2026-12-11")
        self.assertEqual(len(records), 8)  # 2 monedas x 2 filas x 2 columnas

        first = records[0]
        self.assertEqual(first["category"], "Consumo")
        self.assertIsNone(first["credit_type"])  # fila de categoría
        self.assertEqual(first["annual_rate_percent"], 20.5)

        missing = [r for r in records if r["annual_rate_percent"] is None]
        self.assertEqual(len(missing), 3)  # "-" es None, nunca 0
        self.assertTrue(all(r["is_average"] == (r["entity"] == "Promedio") for r in records))

    def test_missing_date_fails(self):
        with self.assertRaises(ValueError):
            parse_html(_page(date="sin fecha"))

    def test_row_mismatch_fails_loudly(self):
        with self.assertRaises(ValueError):
            parse_html(_page(mex_rows=[["5.5", "5.0"]]))


if __name__ == "__main__":
    unittest.main()
