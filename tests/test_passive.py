import unittest
from pathlib import Path

from src.collectors.sbs_passive import parse_html, parse_period
from bs4 import BeautifulSoup

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return (FIX / name).read_text(encoding="utf-8")


def rate(report, entity, currency, product, bucket=None):
    for r in report["records"]:
        if (r["entity"], r["currency"], r["product"], r["bucket"]) == (entity, currency, product, bucket):
            return r["annual_rate_percent"]
    raise KeyError((entity, currency, product, bucket))


class PassiveParserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.banks = parse_html(load("sbs_pasivas_bancos.html"))
        cls.cajas = parse_html(load("sbs_pasivas_cajas.html"))

    def test_periods_differ_between_banks_and_cajas(self):
        # Bancos: ventana móvil de 30 días útiles. Cajas: un mes calendario, con rezago.
        self.assertEqual(self.banks["period"]["kind"], "30_dias_utiles")
        self.assertEqual(self.banks["period"]["as_of"], "2026-12-11")
        self.assertEqual(self.cajas["period"]["kind"], "mes")
        self.assertEqual(self.cajas["period"]["as_of"], "2026-10-31")  # fin de mes

    def test_known_values_from_the_real_page(self):
        # Valores leídos a mano de la página guardada.
        self.assertEqual(rate(self.banks, "BBVA", "PEN", "ahorro"), 0.19)
        self.assertEqual(rate(self.banks, "BBVA", "PEN", "plazo_naturales", "hasta_30"), 2.10)
        self.assertEqual(rate(self.banks, "BBVA", "PEN", "plazo_juridicas", "hasta_30"), 3.79)
        self.assertEqual(rate(self.banks, "BBVA", "PEN", "cts"), 1.37)
        self.assertEqual(rate(self.cajas, "CMAC Huancayo", "PEN", "ahorro"), 1.99)

    def test_missing_rate_is_none_never_zero(self):
        self.assertIsNone(rate(self.banks, "Interbank", "PEN", "plazo_naturales", "hasta_30"))

    def test_total_plazo_is_within_the_range_of_its_buckets(self):
        # Valida la posición de las columnas: un promedio ponderado nunca sale del rango de sus tramos.
        for report in (self.banks, self.cajas):
            by = {}
            for r in report["records"]:
                if r["product"] in ("plazo_todos", "plazo_total") and r["annual_rate_percent"] is not None:
                    by.setdefault((r["currency"], r["entity"]), []).append(r)
            for key, rows in by.items():
                total = [r["annual_rate_percent"] for r in rows if r["product"] == "plazo_total"]
                buckets = [r["annual_rate_percent"] for r in rows if r["product"] == "plazo_todos"]
                if total and buckets:
                    self.assertTrue(min(buckets) - 0.011 <= total[0] <= max(buckets) + 0.011, key)

    def test_average_row_is_flagged(self):
        flagged = {r["entity"] for r in self.banks["records"] if r["is_average"]}
        self.assertEqual(flagged, {"Promedio"})

    def test_header_change_fails_loudly(self):
        broken = load("sbs_pasivas_bancos.html").replace("Depósitos CTS", "Depósitos XYZ", 1)
        with self.assertRaises(ValueError):
            parse_html(broken)

    def test_missing_period_fails(self):
        with self.assertRaises(ValueError):
            parse_period(BeautifulSoup("<p>sin periodo</p>", "html.parser"))


if __name__ == "__main__":
    unittest.main()
