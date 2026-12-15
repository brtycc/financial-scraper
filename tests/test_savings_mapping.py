import copy
import unittest
from pathlib import Path

from src.collectors import sbs_retasas
from src.collectors.sbs_passive import parse_html
from src.config import load_entities, load_savings
from src.mapping.to_catalog import build_catalog
from src.mapping.to_savings import build_savings
from src.config import load_products
from src.models.catalog import validate_catalog

FIX = Path(__file__).parent / "fixtures"
PASSIVE = {
    "banks": parse_html((FIX / "sbs_pasivas_bancos.html").read_text(encoding="utf-8")),
    "cajas": parse_html((FIX / "sbs_pasivas_cajas.html").read_text(encoding="utf-8")),
}


RETASAS = {
    "accounts": sbs_retasas.parse_accounts(sbs_retasas.decode((FIX / "sbs_retasas_ahorros_pen.htm").read_bytes())),
    "terms": sbs_retasas.parse_terms(sbs_retasas.decode((FIX / "sbs_retasas_plazo_pen.htm").read_bytes())),
    "dates": {"accounts": "2026-12-14", "terms": "2026-12-14"},
}


def build(overrides=None, passive=PASSIVE, retasas=None):
    cfg = copy.deepcopy(load_savings())
    cfg["overrides"] = overrides or {}
    return build_savings(passive, "2026-12-14", load_entities(), cfg, retasas)


class SavingsMappingTest(unittest.TestCase):
    def test_account_and_term_products(self):
        by_id = {p["id"]: p for p in build()}
        acc = by_id["bbva-ahorro"]
        self.assertEqual((acc["kind"], acc["tea"], acc["liquidity"]), ("account", 0.19, "available"))
        term = by_id["bbva-plazo-hasta-30"]
        # Plazo: tasa de PERSONAS NATURALES (2.10), no la de jurídicas (3.79).
        self.assertEqual((term["kind"], term["tea"]), ("term", 2.10))
        self.assertEqual((term["minMonths"], term["maxMonths"]), (1, 1))
        self.assertEqual(by_id["bbva-plazo-181-360"]["minMonths"], 7)
        self.assertEqual(by_id["bbva-plazo-mas-360"]["maxMonths"], 60)

    def test_term_buckets_cover_every_month_without_overlap(self):
        covered = []
        for p in build():
            if p["id"].startswith("bbva-plazo-") and p["currency"] == "PEN":
                covered += list(range(p["minMonths"], p["maxMonths"] + 1))
        self.assertEqual(sorted(covered), list(range(1, 61)))
        self.assertEqual(len(covered), len(set(covered)))

    def test_bucket_config_mismatch_fails_loudly(self):
        cfg = copy.deepcopy(load_savings())
        cfg["term"]["buckets"][3190] = cfg["term"]["buckets"].pop("31_90")  # lo que haría YAML sin comillas
        with self.assertRaises(ValueError):
            build_savings(PASSIVE, "2026-12-14", load_entities(), cfg)

    def test_missing_rate_creates_no_product(self):
        ids = {p["id"] for p in build()}
        self.assertNotIn("interbank-plazo-hasta-30", ids)   # "-" en la SBS
        self.assertIn("interbank-plazo-31-90", ids)

    def test_cajas_and_banks_come_from_their_own_pages(self):
        by_id = {p["id"]: p for p in build()}
        self.assertTrue(by_id["bbva-ahorro"]["source"]["url"].endswith("tip=B"))
        self.assertTrue(by_id["huancayo-ahorro"]["source"]["url"].endswith("tip=C"))
        self.assertEqual(by_id["huancayo-ahorro"]["source"]["publishedAt"], "2026-10-31")
        self.assertEqual(by_id["bbva-ahorro"]["source"]["publishedAt"], "2026-12-11")

    def test_only_banks_when_cajas_missing(self):
        kinds = {p["entityId"] for p in build(passive={"banks": PASSIVE["banks"]})}
        self.assertNotIn("huancayo", kinds)
        self.assertIn("bbva", kinds)

    def test_unverified_terms_are_flagged(self):
        for p in build():
            self.assertIsNone(p["source"]["verifiedAt"])
            self.assertTrue(any("NO están verificados" in c for c in p["conditions"]))
            self.assertIn("rateBasis", p)
            self.assertTrue(p["productUrl"].startswith("https://"))

    def test_override_verifies_and_replaces_assumptions(self):
        by_id = {
            p["id"]: p
            for p in build({"bbva-ahorro": {"terms_verified_at": "2026-12-01", "monthly_fee": 8, "min_balance": 100}})
        }
        p = by_id["bbva-ahorro"]
        self.assertEqual((p["source"]["verifiedAt"], p["monthlyFee"], p["minBalance"]), ("2026-12-01", 8, 100))
        self.assertFalse(any("NO están verificados" in c for c in p["conditions"]))

    def test_catalog_with_savings_satisfies_app_contract(self):
        catalog = build_catalog([], "2026-12-11", "2026-12-14", load_entities(), load_products(), build())
        self.assertEqual(validate_catalog(catalog), [])
        self.assertEqual(len(catalog["savings"]), len(build()))
        used = {p["entityId"] for p in catalog["savings"]}
        self.assertEqual({e["id"] for e in catalog["entities"]}, used)


class PublishedTariffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.by_id = {p["id"]: p for p in build(retasas=RETASAS)}

    def test_published_account_replaces_the_average(self):
        # Ripley: el promedio de la SBS (0.11 %) mezcla todas sus cuentas; la tarifa es la de Ahorro Plus.
        p = self.by_id["ripley-ahorro"]
        self.assertEqual((p["tea"], p["rateBasis"]), (4.5, "published_tariff"))
        self.assertIn("Ahorro Plus", p["name"])
        # El rótulo aclara que es LA cuenta con más clientes, no "la tasa del banco".
        self.assertIn("más usada", p["name"])
        self.assertEqual((p["minAmount"], p["minBalance"]), (500.0, 500.0))
        self.assertEqual((p["monthlyFee"], p["feeWaivedFrom"]), (8.0, 500.0))
        # ...pero en dólares no hay tarifa registrada: sigue el promedio.
        self.assertEqual(self.by_id["ripley-ahorro-usd"]["rateBasis"], "sbs_portfolio_average")

    def test_no_duplicate_account_for_the_same_currency(self):
        ids = [p["id"] for p in build(retasas=RETASAS)]
        self.assertEqual(len(ids), len(set(ids)))

    def test_entities_without_tariff_keep_the_average(self):
        self.assertEqual(self.by_id["huancayo-ahorro"]["rateBasis"], "sbs_portfolio_average")

    def test_published_term_covers_exactly_twelve_months(self):
        t = self.by_id["ripley-plazo-360"]
        self.assertEqual((t["tea"], t["minMonths"], t["maxMonths"], t["kind"]), (4.25, 12, 12, "term"))
        # El promedio de 181-360 días ya no pisa el mes 12 de las entidades con tarifa.
        self.assertEqual(self.by_id["ripley-plazo-181-360"]["maxMonths"], 11)

    def test_bcp_has_account_tariff_but_term_stays_average(self):
        self.assertEqual(self.by_id["bcp-ahorro"]["rateBasis"], "published_tariff")
        self.assertNotIn("bcp-plazo-360", self.by_id)
        self.assertEqual(self.by_id["bcp-plazo-181-360"]["maxMonths"], 12)  # sin tarifa: conserva 7-12

    def test_months_stay_fully_covered_without_overlap(self):
        covered = []
        for p in build(retasas=RETASAS):
            if p["entityId"] == "ripley" and p["kind"] == "term" and p["currency"] == "PEN":
                covered += list(range(p["minMonths"], p["maxMonths"] + 1))
        self.assertEqual(sorted(covered), list(range(1, 61)))

    def test_conditions_explain_the_source_and_fee_rule(self):
        text = " ".join(self.by_id["ripley-ahorro"]["conditions"])
        self.assertIn("registrada por la entidad en la SBS", text)
        self.assertIn("no se cobra", text)
        self.assertIn("Solo rinde intereses con un saldo desde", text)

    def test_tiers_are_disclosed_not_assumed(self):
        text = " ".join(self.by_id["bcp-ahorro"]["conditions"])
        self.assertIn("depende del saldo", text)
        self.assertIn("la más baja que ya rinde", text)

    def test_consultation_date_comes_from_the_table_not_from_today(self):
        old = dict(RETASAS, dates={"accounts": "2026-10-01", "terms": "2026-10-01"})
        p = {x["id"]: x for x in build(retasas=old)}["ripley-ahorro"]
        self.assertEqual(p["source"]["collectedAt"], "2026-10-01")

    def test_savings_only_entities_get_accounts_but_no_credits(self):
        # Falabella y Compartamos: entre las mejores tasas de ahorro de la SBS.
        self.assertEqual((self.by_id["falabella-ahorro"]["tea"], self.by_id["falabella-ahorro"]["rateBasis"]), (3.75, "published_tariff"))
        self.assertEqual(self.by_id["compartamos-ahorro"]["tea"], 4.0)
        self.assertEqual(self.by_id["falabella-plazo-360"]["tea"], 4.0)
        self.assertEqual(self.by_id["compartamos-plazo-360"]["tea"], 3.3)
        records = [  # un crédito de Falabella en la SBS: no debe publicarse (scopes = solo ahorros)
            {"currency": "PEN", "category": "Consumo", "row_label": "x", "entity": "Falabella", "is_average": False,
             "credit_type": "Préstamos no Revolventes para libre disponibilidad a más de 360 días", "annual_rate_percent": 30.0},
        ]
        catalog = build_catalog(records, "2026-12-11", "2026-12-14", load_entities(), load_products(), build(retasas=RETASAS))
        self.assertEqual([p for p in catalog["credits"] if p["entityId"] == "falabella"], [])
        self.assertIn("falabella", {e["id"] for e in catalog["entities"]})

    def test_contract(self):
        catalog = build_catalog([], "2026-12-11", "2026-12-14", load_entities(), load_products(), build(retasas=RETASAS))
        self.assertEqual(validate_catalog(catalog), [])


if __name__ == "__main__":
    unittest.main()
