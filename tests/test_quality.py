import json
import unittest
from pathlib import Path

from src.models.catalog import validate_catalog
from src.quality.checks import check_catalog, check_passive, check_retasas, check_staging


def rec(entity, rate, credit_type="X"):
    return {
        "currency": "PEN",
        "category": "Consumo",
        "credit_type": credit_type,
        "row_label": credit_type,
        "entity": entity,
        "annual_rate_percent": rate,
        "is_average": False,
    }


class QualityTest(unittest.TestCase):
    def test_no_previous_run_is_ok(self):
        errors, warnings = check_staging([rec("A", 10.0)], None)
        self.assertEqual((errors, warnings), ([], []))

    def test_big_record_drop_is_error(self):
        before = [rec(f"E{i}", 10.0) for i in range(10)]
        errors, _ = check_staging(before[:5], before)
        self.assertTrue(any("cayeron" in e for e in errors))

    def test_column_shift_is_error(self):
        before = [rec(f"E{i}", 10.0 + i) for i in range(10)]
        shifted = [rec(f"E{i}", 50.0 + i) for i in range(10)]
        errors, _ = check_staging(shifted, before)
        self.assertTrue(any("desalineación" in e for e in errors))

    def test_single_jump_is_only_warning(self):
        before = [rec(f"E{i}", 10.0) for i in range(20)]
        now = [rec(f"E{i}", 10.0) for i in range(19)] + [rec("E19", 40.0)]
        errors, warnings = check_staging(now, before)
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)

    def test_empty_catalog_is_error(self):
        errors, _ = check_catalog({"credits": [], "savings": []}, None)
        self.assertTrue(errors)

    def _passive(self, rates, kind="30_dias_utiles", as_of="2026-12-11"):
        records = [
            {"currency": "PEN", "entity": f"E{i}", "product": "ahorro", "bucket": None,
             "annual_rate_percent": r, "is_average": False}
            for i, r in enumerate(rates)
        ]
        return {"banks": {"period": {"kind": kind, "as_of": as_of, "label": "x"}, "records": records}}

    def test_passive_absurd_rate_is_error(self):
        errors, _ = check_passive(self._passive([1.0, 2.0, 250.0]), None, "2026-12-14")
        self.assertTrue(any("superan" in e for e in errors))

    def test_passive_record_drop_is_error(self):
        before = self._passive([1.0] * 10)
        errors, _ = check_passive(self._passive([1.0] * 5), before, "2026-12-14")
        self.assertTrue(any("cayeron" in e for e in errors))

    def test_passive_staleness_depends_on_period_kind(self):
        # Un mes con 44 días de rezago es normal; una ventana de 30 días útiles con 44 días, no.
        _, w_month = check_passive(self._passive([1.0], "mes", "2026-10-31"), None, "2026-12-14")
        _, w_window = check_passive(self._passive([1.0], "30_dias_utiles", "2026-10-31"), None, "2026-12-14")
        self.assertEqual(w_month, [])
        self.assertTrue(any("antigüedad" in w for w in w_window))

    def test_very_stale_passive_data_is_error(self):
        errors, _ = check_passive(self._passive([1.0], "30_dias_utiles", "2026-09-01"), None, "2026-12-14")
        self.assertTrue(any("lleva tiempo fallando" in e for e in errors))

    def _retasas(self, teas, consulted="2026-12-14", unparsed=False):
        items = [{"entity": f"E{i}", "tea": t, "fee": {"conditional_unparsed": unparsed}} for i, t in enumerate(teas)]
        return {"accounts": {"consulted_at": consulted, "items": items}}

    def test_retasas_absurd_rate_is_error(self):
        errors, _ = check_retasas(self._retasas([1.0, 99.0]), None, "2026-12-14")
        self.assertTrue(any("fuera de 0-" in e for e in errors))

    def test_retasas_row_drop_is_error(self):
        errors, _ = check_retasas(self._retasas([1.0] * 3), self._retasas([1.0] * 10), "2026-12-14")
        self.assertTrue(any("cayeron" in e for e in errors))

    def test_retasas_staleness_warns_then_fails(self):
        _, warn = check_retasas(self._retasas([1.0], "2026-11-01"), None, "2026-12-14")   # 43 días
        self.assertTrue(any("antigüedad" in w for w in warn))
        errors, _ = check_retasas(self._retasas([1.0], "2026-08-01"), None, "2026-12-14")  # 135 días
        self.assertTrue(any("lleva tiempo fallando" in e for e in errors))

    def test_retasas_unparsed_fee_is_reported(self):
        _, warn = check_retasas(self._retasas([1.0], unparsed=True), None, "2026-12-14")
        self.assertTrue(any("sin interpretar" in w for w in warn))

    def test_losing_savings_is_error(self):
        previous = {"credits": [1], "savings": [1, 2]}
        errors, _ = check_catalog({"credits": [{"tea": 10, "source": {"verifiedAt": "2026-01-01"}}], "savings": []}, previous)
        self.assertTrue(any("ahorros" in e for e in errors))

    def test_validator_rejects_bad_dates_and_orphans(self):
        catalog = json.loads(Path("data/catalog/catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_catalog(catalog), [])

        catalog["credits"][0]["source"]["publishedAt"] = "11/12/2026"
        catalog["credits"][1]["entityId"] = "no-existe"
        catalog["credits"][2]["tea"] = 120
        errors = validate_catalog(catalog)
        self.assertEqual(len(errors), 3)


if __name__ == "__main__":
    unittest.main()
