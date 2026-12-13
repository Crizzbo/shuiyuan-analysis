# -*- coding: utf-8 -*-
"""第五轮：综合分析页与财报历史的税率、永续增速、折现率间隔与个股估值同一来源。"""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import sec_edgar_collector
from financial_core.engines.valuation_params import load_valuation_params


class TestSuiteReadsValuationParams(unittest.TestCase):
    def test_no_private_tax_or_growth_constants(self) -> None:
        text = (ROOT / "financial_reporting/comprehensive_finance_suite.py").read_text(encoding="utf-8")
        self.assertNotIn("max(0.05, min(0.45, raw_eff_tax))", text)
        self.assertNotIn("terminal_growth = 0.015 if is_jp else 0.025", text)
        self.assertNotIn("terminal_growth + 0.015", text)
        self.assertIn('vp["discount"]["terminal_growth"][vp_market]', text)
        models = (ROOT / "financial_reporting/_suite_models_valuation.py").read_text(encoding="utf-8")
        self.assertNotIn("ke - 0.015", models)

    def test_history_uses_shared_tax_rule(self) -> None:
        text = (ROOT / "financial_core/engines/sec_history_extractor.py").read_text(encoding="utf-8")
        self.assertNotIn("min(0.40, tax_e / pre_i)", text)
        self.assertIn("effective_tax_rate(tax_e, pre_i)", text)


class TestEffectiveTaxBoundsFromConfig(unittest.TestCase):
    def test_bounds_follow_config(self) -> None:
        lo, hi = load_valuation_params()["cost_of_capital"]["effective_tax_rate_bounds"]
        self.assertEqual(sec_edgar_collector.effective_tax_rate(1.0, 100.0), lo)
        self.assertEqual(sec_edgar_collector.effective_tax_rate(55.0, 100.0), hi)
        self.assertIsNone(sec_edgar_collector.effective_tax_rate(70.0, 100.0))
        params = load_valuation_params()
        narrowed = dict(params, cost_of_capital=dict(params["cost_of_capital"], effective_tax_rate_bounds=[0.10, 0.30]))
        with patch.object(sec_edgar_collector, "load_valuation_params", return_value=narrowed):
            self.assertEqual(sec_edgar_collector.effective_tax_rate(40.0, 100.0), 0.30)


if __name__ == "__main__":
    unittest.main()
