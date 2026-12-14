import copy
import unittest
from pathlib import Path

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


def build(overrides=None, passive=PASSIVE):
    cfg = copy.deepcopy(load_savings())
    cfg["overrides"] = overrides or {}
    return build_savings(passive, "2026-12-14", load_entities(), cfg)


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


if __name__ == "__main__":
    unittest.main()
