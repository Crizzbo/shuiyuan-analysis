"""营业利润等核心科目只认同一结账日（financial_basis.core_lines_same_period_only）."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector
from financial_core.engines.valuation_params import load_valuation_params

DEERE = ROOT / "data" / "official_filings" / "sec" / "CIK0000315189.json"


class CoreLinesSamePeriodTests(unittest.TestCase):
    def setUp(self):
        if not DEERE.exists():
            self.skipTest("本机没有迪尔的 SEC 底账")
        self.facts = json.loads(DEERE.read_text(encoding="utf-8"))
        self.basis = load_valuation_params()["financial_basis"]
        self.saved = self.basis.get("core_lines_same_period_only")

    def tearDown(self):
        if hasattr(self, "basis"):
            self.basis["core_lines_same_period_only"] = self.saved

    def test_default_does_not_borrow_prior_year_operating_income(self):
        self.assertTrue(self.basis["core_lines_same_period_only"])
        f = OfficialSecEdgarCollector.extract_aligned_financial_facts(self.facts)
        self.assertNotEqual(f.operating_income, 9_039_000_000.0)  # 2024 财年的数
        self.assertEqual(f.operating_income_basis, "PRETAX_PLUS_INTEREST")

    def test_switch_off_restores_old_lookup(self):
        self.basis["core_lines_same_period_only"] = False
        f = OfficialSecEdgarCollector.extract_aligned_financial_facts(self.facts)
        self.assertEqual(f.operating_income, 9_039_000_000.0)


if __name__ == "__main__":
    unittest.main()
