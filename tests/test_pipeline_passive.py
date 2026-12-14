import unittest
from pathlib import Path
from unittest import mock

from src import pipeline
from src.collectors import sbs_passive, sbs_retasas
from src.pipeline import RunOptions

FIX = Path(__file__).parent / "fixtures"


class PassiveFallbackTest(unittest.TestCase):
    def setUp(self):
        self.previous = {
            key: sbs_passive.parse_html((FIX / name).read_text(encoding="utf-8"))
            for key, name in (("banks", "sbs_pasivas_bancos.html"), ("cajas", "sbs_pasivas_cajas.html"))
        }
        self.bank_html = (FIX / "sbs_pasivas_bancos.html").read_text(encoding="utf-8")

    def _fetch(self, url):
        if url.endswith("tip=B"):
            return self.bank_html
        raise ConnectionError("bloqueado por la SBS")

    def test_failed_source_reuses_previous_data_with_warning(self):
        with mock.patch.object(sbs_passive, "fetch_html", side_effect=self._fetch):
            passive, raws, warnings = pipeline._collect_passive(RunOptions(), self.previous)
        self.assertEqual(set(passive), {"banks", "cajas"})
        self.assertEqual(set(raws), {"banks"})  # solo se guarda el HTML de lo que se leyó
        self.assertEqual(len(warnings), 1)
        self.assertIn("cajas", warnings[0])
        self.assertIn("se reutilizan", warnings[0].lower())

    def test_failure_without_previous_data_raises(self):
        with mock.patch.object(sbs_passive, "fetch_html", side_effect=self._fetch):
            with self.assertRaises(ConnectionError):
                pipeline._collect_passive(RunOptions(), None)


class RetasasFallbackTest(unittest.TestCase):
    def test_failed_read_reuses_previous_data_with_its_own_date(self):
        previous = {"accounts": {"consulted_at": "2026-12-01", "items": [{"entity": "X"}]},
                    "terms": {"consulted_at": "2026-12-01", "items": [{"entity": "X"}]}}
        terms_html = sbs_retasas.decode((FIX / "sbs_retasas_plazo_pen.htm").read_bytes())

        def fetch(url):
            if url.endswith("00091_2_15.htm"):
                return terms_html
            raise ConnectionError("bloqueado")

        with mock.patch.object(sbs_retasas, "fetch_html", side_effect=fetch):
            staged, raws, warnings = pipeline._collect_retasas(RunOptions(), "2026-12-14", previous)
        self.assertEqual(staged["accounts"]["consulted_at"], "2026-12-01")   # conserva SU fecha
        self.assertEqual(staged["terms"]["consulted_at"], "2026-12-14")
        self.assertEqual(set(raws), {"terms"})
        self.assertTrue(any("accounts" in w and "2026-12-01" in w for w in warnings))

    def test_failure_without_previous_data_raises(self):
        with mock.patch.object(sbs_retasas, "fetch_html", side_effect=ConnectionError("x")):
            with self.assertRaises(ConnectionError):
                pipeline._collect_retasas(RunOptions(), "2026-12-14", None)


if __name__ == "__main__":
    unittest.main()
