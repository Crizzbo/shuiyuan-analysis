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


if __name__ == "__main__":
    unittest.main()
