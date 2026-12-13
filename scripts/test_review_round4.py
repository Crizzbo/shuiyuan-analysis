# -*- coding: utf-8 -*-
"""第四轮：分界单一来源与输入防护的回归检查。"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.market_regime_rules import load_regime_rules, reading_band


class TestBreadthRegimeUsesSharedBands(unittest.TestCase):
    def test_mixin_has_no_private_ad_ratio_cutoffs(self) -> None:
        text = (ROOT / "financial_reporting/terminal_mixins/_dashboard_stats_mixin.py").read_text(encoding="utf-8")
        self.assertNotIn("ad_r >= 1.5", text)
        self.assertNotIn("ad_r <= 0.7", text)
        self.assertIn('reading_band(load_regime_rules(), "us_ad"', text)

    def test_band_labels_match_synthesis(self) -> None:
        rules = load_regime_rules()
        self.assertEqual(reading_band(rules, "us_ad", 1.45)["label"], "上涨明显占优")
        self.assertEqual(reading_band(rules, "us_ad", 0.72)["label"], "下跌明显占优")
        self.assertEqual(reading_band(rules, "us_ad", 1.0)["label"], "涨跌大致相当")


class TestUserTerminalGrowthKeepsGap(unittest.TestCase):
    def _run(self, **kw):
        from financial_core.engines.valuation_corridor_builder import build_growth_and_discount_scenarios
        diag = []
        args = dict(clean_ticker="TEST", market="US", industry_id="software", rev=1000.0, op_inc=200.0,
                    net_debt=0.0, market_equity=5000.0, risk_free_rate=0.04, base_wacc=0.09, long_run_wacc=0.09,
                    base_terminal_wacc=0.09, long_run_terminal_wacc=0.09, raw_growth=[0.05] * 5,
                    raw_rev_cagr=0.05, raw_fcf_cagr=0.05, adj_discount_rate=None, adj_terminal_growth=None,
                    diagnostics=diag)
        args.update(kw)
        return build_growth_and_discount_scenarios(**args), diag

    def _terminal(self, res):
        return res["base_terminal_growth"]

    def test_too_close_user_inputs_are_capped_and_explained(self) -> None:
        res, diag = self._run(adj_discount_rate=0.05, adj_terminal_growth=0.045)
        self.assertAlmostEqual(self._terminal(res), 0.035, places=4)
        self.assertTrue(any("相差不足" in d for d in diag), diag)

    def test_default_path_unchanged(self) -> None:
        res, diag = self._run()
        self.assertAlmostEqual(self._terminal(res), 0.025, places=4)
        self.assertFalse(any("相差不足" in d for d in diag))


class TestCollectionProgressHasNoMadeUpNumbers(unittest.TestCase):
    def test_no_default_hundred_batches_and_no_file_path(self) -> None:
        text = (ROOT / "web/src/components/collection/BatchQuotesWorkbench.tsx").read_text(encoding="utf-8")
        self.assertNotIn("?? 100", text)
        self.assertNotIn("|| 100", text)
        self.assertNotIn("data/google-finance", text)
        self.assertNotIn("next_chunk_to_process ?? 1", text)

    def test_kline_card_has_no_made_up_universe_or_green_default(self) -> None:
        text = (ROOT / "web/src/components/collection/KlineCalibrationPanel.tsx").read_text(encoding="utf-8")
        self.assertNotIn("10445", text)
        self.assertNotIn("4447", text)
        self.assertNotIn("is_balanced !== false", text)
        self.assertNotIn("调度器", text)


if __name__ == "__main__":
    unittest.main()
