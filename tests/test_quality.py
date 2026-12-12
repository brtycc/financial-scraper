import json
import unittest
from pathlib import Path

from src.models.catalog import validate_catalog
from src.quality.checks import check_catalog, check_staging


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
