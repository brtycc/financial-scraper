import copy
import unittest

from src.config import load_entities, load_products
from src.mapping.to_catalog import build_catalog
from src.models.catalog import validate_catalog

PERSONAL_CORTO = "Préstamos no Revolventes para libre disponibilidad hasta 360 días"
PERSONAL_LARGO = "Préstamos no Revolventes para libre disponibilidad a más de 360 días"
HIPOTECARIO = "Préstamos hipotecarios para vivienda"


def rec(currency, category, credit_type, entity, rate):
    return {
        "currency": currency,
        "category": category,
        "credit_type": credit_type,
        "row_label": credit_type or category,
        "entity": entity,
        "annual_rate_percent": rate,
        "is_average": entity == "Promedio",
    }


RECORDS = [
    rec("PEN", "Consumo", PERSONAL_CORTO, "Crédito", 90.97),
    rec("PEN", "Consumo", PERSONAL_LARGO, "Crédito", 22.5),
    rec("FOREIGN", "Consumo", PERSONAL_LARGO, "Crédito", 5.35),
    rec("PEN", "Consumo", PERSONAL_LARGO, "BBVA", None),          # no reporta
    rec("PEN", "Hipotecarios", HIPOTECARIO, "Promedio", 7.81),    # promedio SBS
    rec("PEN", "Hipotecarios", HIPOTECARIO, "Mibanco", 9.0),      # entidad no configurada
]


def build(overrides=None):
    products = copy.deepcopy(load_products())
    products["overrides"] = overrides or {}
    return build_catalog(RECORDS, "2026-12-11", "2026-12-12", load_entities(), products)


class MappingTest(unittest.TestCase):
    def test_personal_loans_split_by_term(self):
        catalog = build()
        by_id = {p["id"]: p for p in catalog["credits"]}
        self.assertEqual(by_id["bcp-personal-corto"]["tea"], 90.97)
        self.assertEqual(by_id["bcp-personal-corto"]["maxMonths"], 12)
        self.assertEqual(by_id["bcp-personal-largo"]["tea"], 22.5)
        self.assertEqual(by_id["bcp-personal-largo"]["minMonths"], 13)

    def test_missing_rate_creates_no_product_and_never_zero(self):
        catalog = build()
        ids = {p["id"] for p in catalog["credits"]}
        self.assertNotIn("bbva-personal-largo", ids)
        self.assertTrue(all(p["tea"] > 0 for p in catalog["credits"]))

    def test_average_and_unconfigured_entities_are_not_published(self):
        catalog = build()
        self.assertFalse(any("hipotecario" in p["id"] for p in catalog["credits"]))
        self.assertEqual([e["id"] for e in catalog["entities"]], ["bcp"])

    def test_foreign_currency_becomes_usd(self):
        catalog = build()
        usd = next(p for p in catalog["credits"] if p["id"] == "bcp-personal-largo-usd")
        self.assertEqual(usd["currency"], "USD")
        self.assertEqual(usd["tea"], 5.35)

    def test_unverified_products_have_null_verified_at_and_warning(self):
        catalog = build()
        for p in catalog["credits"]:
            self.assertIsNone(p["source"]["verifiedAt"])
            self.assertFalse(p["source"]["demo"])
            self.assertTrue(any("NO están verificados" in c for c in p["conditions"]))

    def test_override_verifies_and_replaces_terms(self):
        catalog = build(
            {
                "bcp-personal-largo": {
                    "terms_verified_at": "2026-12-01",
                    "amount_range": [2000, 90000],
                    "requirements": [
                        {"field": "income", "operator": "min", "value": 2000,
                         "label": "Ingreso mínimo", "severity": "required"}
                    ],
                },
                "bcp-personal-corto": {"enabled": False},
            }
        )
        by_id = {p["id"]: p for p in catalog["credits"]}
        largo = by_id["bcp-personal-largo"]
        self.assertEqual(largo["source"]["verifiedAt"], "2026-12-01")
        self.assertEqual((largo["minAmount"], largo["maxAmount"]), (2000, 90000))
        self.assertEqual(len(largo["requirements"]), 1)
        self.assertFalse(any("NO están verificados" in c for c in largo["conditions"]))
        self.assertNotIn("bcp-personal-corto", by_id)

    def test_product_url_prefers_product_page_then_entity_site(self):
        records = RECORDS + [rec("PEN", "Consumo", PERSONAL_LARGO, "Interbank", 20.0)]
        catalog = build_catalog(
            records, "2026-12-11", "2026-12-12", load_entities(), load_products()
        )
        by_id = {p["id"]: p for p in catalog["credits"]}
        # BCP tiene página verificada; USD comparte la misma página.
        self.assertTrue(by_id["bcp-personal-largo"]["productUrl"].startswith("https://www.viabcp.com/"))
        self.assertEqual(
            by_id["bcp-personal-largo-usd"]["productUrl"], by_id["bcp-personal-largo"]["productUrl"]
        )
        # Interbank no tiene página verificada: cae al sitio de la entidad, nunca a la SBS.
        self.assertEqual(by_id["interbank-personal-largo"]["productUrl"], "https://interbank.pe")
        for p in catalog["credits"]:
            self.assertNotIn("sbs.gob.pe", p["productUrl"])
            self.assertIn("sbs.gob.pe", p["source"]["url"])

    def test_output_satisfies_app_contract(self):
        self.assertEqual(validate_catalog(build()), [])


if __name__ == "__main__":
    unittest.main()
