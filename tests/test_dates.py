import unittest

from src.utils.dates import to_iso_date


class DatesTest(unittest.TestCase):
    def test_dmy_to_iso(self):
        # 11/12/2026 es 11 de diciembre; JS lo leería como 12 de noviembre.
        self.assertEqual(to_iso_date("11/12/2026"), "2026-12-11")

    def test_iso_is_idempotent(self):
        self.assertEqual(to_iso_date("2026-12-11"), "2026-12-11")

    def test_invalid_date_raises(self):
        with self.assertRaises(ValueError):
            to_iso_date("31/02/2026")
        with self.assertRaises(ValueError):
            to_iso_date("ayer")


if __name__ == "__main__":
    unittest.main()
