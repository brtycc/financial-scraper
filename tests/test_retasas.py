import unittest
from pathlib import Path

from src.collectors import sbs_retasas as r

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return r.decode((FIX / name).read_bytes())


class RetasasParserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.accounts = {a["entity"]: a for a in r.parse_accounts(load("sbs_retasas_ahorros_pen.htm"))}
        cls.terms = {t["entity"]: t for t in r.parse_terms(load("sbs_retasas_plazo_pen.htm"))}

    def test_counts(self):
        self.assertEqual((len(self.accounts), len(self.terms)), (18, 30))

    def test_ripley_account_matches_its_published_rate(self):
        a = self.accounts["BANCO RIPLEY"]
        self.assertEqual((a["product"], a["tea"], a["min_balance"], a["opening_amount"]), ("Ahorro Plus", 4.5, 500.0, 500.0))
        # S/ 8 al mes SOLO con saldo menor a S/ 500
        self.assertEqual((a["fee"]["amount"], a["fee"]["waived_from"]), (8.0, 500.0))

    def test_fee_threshold_can_live_in_the_footnote(self):
        # BBVA: la celda dice "8.00 12 /"; la condición está en la nota 12.
        self.assertEqual(self.accounts["BBVA"]["fee"]["waived_from"], 1500.0)
        # BCP: nota 1, "menos de 1,000 soles".
        self.assertEqual(self.accounts["BANCO DE CREDITO"]["fee"]["waived_from"], 1000.0)

    def test_inclusive_thresholds_add_one_cent(self):
        # Santander: "hasta S/ 499.99" -> no se cobra desde S/ 500.
        self.assertEqual(self.accounts["BN. SANTANDER CONS."]["fee"]["waived_from"], 500.0)
        # Ica: "menor o igual a S/ 30.00" -> no se cobra desde 30.01.
        self.assertEqual(self.accounts["CMAC ICA"]["fee"]["waived_from"], 30.01)

    def test_unconditional_fee_has_no_threshold(self):
        f = self.accounts["BANCOM"]["fee"]
        self.assertEqual((f["amount"], f["waived_from"]), (7.0, None))

    def test_no_fee_text_is_unparsed_only_when_it_has_conditions(self):
        self.assertTrue(all(not a["fee"]["conditional_unparsed"] for a in self.accounts.values()))
        self.assertIsNone(self.accounts["FINANCIERA SURGIR"]["fee"]["amount"])  # "-"

    def test_tiered_rate_uses_the_tier_of_the_minimum_balance(self):
        bcp = self.accounts["BANCO DE CREDITO"]
        self.assertEqual(bcp["tea"], 0.25)            # tramo de S/ 1,500, no el 0 % ni el 0.75 %
        self.assertEqual(len(bcp["tiers"]), 5)
        self.assertEqual(self.accounts["BN. SANTANDER CONS."]["tea"], 4.75)  # "Desde S/ 500: 4.75 %"
        self.assertEqual(self.accounts["FINANCIERA QAPAQ"]["tea"], 3.0)      # no el 6.25 % del tramo alto

    def test_negative_trea_never_becomes_the_rate(self):
        # BBVA y Bancom publican TREA negativa (por comisiones); la tasa es la TEA.
        self.assertEqual(self.accounts["BBVA"]["tea"], 0.0)
        self.assertEqual(self.accounts["BANCOM"]["tea"], 1.0)
        self.assertLess(self.accounts["BANCOM"]["trea"], 0)

    def test_term_deposit_rates(self):
        self.assertEqual(self.terms["BANCO RIPLEY"]["tea"], 4.25)
        self.assertEqual(self.terms["CMAC HUANCAYO"]["tea"], 2.85)
        self.assertNotIn("BANCO DE CREDITO", self.terms)   # BCP no figura en esa tabla

    def test_marks_and_numbers(self):
        self.assertEqual(r.split_marks("10 1 /"), ("10", [1]))
        self.assertEqual(r.split_marks("-7.44 8 /"), ("-7.44", [8]))
        self.assertEqual(r.split_marks("S/ 8.00 para saldos menores a S/ 500"), ("S/ 8.00 para saldos menores a S/ 500", []))
        self.assertEqual(r.parse_tiers("Hasta S/ 499.00 0.50% . Desde S/ 500.00 4.75%"), [(0.0, 0.5), (500.0, 4.75)])

    def test_changed_columns_fail_loudly(self):
        broken = load("sbs_retasas_ahorros_pen.htm").replace("Saldo Mínimo para Obtener Rendimiento", "Otra cosa", 1)
        with self.assertRaises(ValueError):
            r.parse_accounts(broken)
        broken = load("sbs_retasas_plazo_pen.htm").replace("360 DÍAS", "180 DÍAS", 1)
        with self.assertRaises(ValueError):
            r.parse_terms(broken)


if __name__ == "__main__":
    unittest.main()
