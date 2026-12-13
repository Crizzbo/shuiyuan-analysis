# -*- coding: utf-8 -*-
"""复查第三轮（估值部分）回归：同一页面只有一个市场隐含增速。"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.governance_and_pipeline.service import calculate  # noqa: E402
from financial_core.engines import valuation_corridor_builder as vcb  # noqa: E402
from financial_reporting import valuation_anchor as va  # noqa: E402
from scripts.test_valuation_calibration_cycle import _corridor, _scenarios  # noqa: E402


def _valuation(price: float) -> dict:
    block = _corridor(_scenarios(industry_id="general", rev_cagr=0.10), price=price)
    return {"valuation_mode": "DCF", "valuation_corridor": block}


class SingleImpliedGrowthTest(unittest.TestCase):
    def test_model_card_reads_corridor_number(self):
        valuation = _valuation(30.0)
        corridor_pct = valuation["valuation_corridor"]["market_implied_growth"]["cash_flow_growth_5y_pct"]
        self.assertIsNotNone(corridor_pct)
        anchor = va.corridor_anchor(valuation, scale=1e6)
        res = va.implied_growth(30.0, anchor, 1000.0, 0.0)
        self.assertEqual(res["status"], "converged")
        self.assertAlmostEqual(res["implied_growth"] * 100, corridor_pct, places=6)
        self.assertEqual(res["source"], "valuation_corridor")

    def test_price_outside_range_keeps_direction(self):
        valuation = _valuation(5000.0)
        anchor = va.corridor_anchor(valuation, scale=1e6)
        res = va.implied_growth(5000.0, anchor, 1000.0, 0.0)
        self.assertEqual(res["status"], "outside_bounds")
        self.assertEqual(res["direction"], "above")
        self.assertIsNone(res["implied_growth"])

    def test_no_corridor_block_means_unavailable(self):
        valuation = _valuation(30.0)
        valuation["valuation_corridor"]["market_implied_growth"] = None
        anchor = va.corridor_anchor(valuation, scale=1e6)
        self.assertEqual(va.implied_growth(30.0, anchor, 1000.0, 0.0)["status"], "unavailable")

    def test_search_range_is_shared(self):
        self.assertIs(va.IMPLIED_GROWTH_BOUNDS, vcb.IMPLIED_GROWTH_BOUNDS)


if __name__ == "__main__":
    unittest.main()
