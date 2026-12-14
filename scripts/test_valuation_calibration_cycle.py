# -*- coding: utf-8 -*-
"""估值校准回归（参数 2026-12-05.1 / 日报参数 2026-12-05.3）：
- 周期行业不外推商品价格带来的营收增长；保守用周期中位现金流，中性用当前与周期中位的加权；
- 反推现价要求的 5 年现金流增速，并放到三种情景之间说明；
- 账本评级按现价落在估值区间哪一段；
- 排除清单列明的预测不计成绩；巴里克改用代码 B。
只用内存数据与项目配置，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import copy
import sys
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.governance_and_pipeline.service import calculate  # noqa: E402
from finance_tools.governance_and_pipeline.universe_definitions import REPLENISHMENT_UNIVERSE  # noqa: E402
from financial_core.engines import valuation_corridor_builder as vcb  # noqa: E402
from financial_core.engines.prediction_contract import (  # noqa: E402
    REVIEW_LISTED_EXCLUSION, ReviewRow, build_review_scorecard,
)
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from scripts import settle_predictions as settle  # noqa: E402


def _scenarios(industry_id="mining", rev_cagr=0.24, mid_cycle=None, diagnostics=None):
    return vcb.build_growth_and_discount_scenarios(
        clean_ticker="TEST", market="US", industry_id=industry_id, rev=1e10, op_inc=3e9, net_debt=0.0,
        market_equity=5e10, risk_free_rate=0.04, base_wacc=0.08, long_run_wacc=0.09, base_terminal_wacc=0.08,
        long_run_terminal_wacc=0.09, raw_growth=None, raw_rev_cagr=rev_cagr, raw_fcf_cagr=None,
        adj_discount_rate=None, adj_terminal_growth=None, diagnostics=diagnostics if diagnostics is not None else [],
        start_conversion=None, mid_cycle_cash_flow=mid_cycle,
    )


def _corridor(scenarios, fcf=1e9, price=20.0):
    return vcb.execute_corridor_valuation(
        calculate, use_residual_income=False, cur_price=price, currency_symbol="$", shares=1e9, equity=1e10,
        net_inc=1e9, fcf=fcf, net_debt=0.0, ke_val_dec=0.09, long_run_ke_dec=0.10, adj_discount_rate=None,
        scenarios=scenarios,
    )["corridor_block"]


class TestCyclicalRule(unittest.TestCase):
    def test_commodity_revenue_growth_not_extrapolated(self):
        cyc = load_valuation_params()["cyclical"]
        diag = []
        # 按行业增速修正（2026-12-14.28）另有测试；这里只看周期行业不外推，故关掉修正再比
        no_bias = copy.deepcopy(load_valuation_params())
        no_bias["growth"]["industry_bias_correction"]["enabled"] = False
        with patch.object(vcb, "load_valuation_params", return_value=no_bias):
            mining = _scenarios(diagnostics=diag)
            same_as_flat = _scenarios(industry_id="general", rev_cagr=cyc["assumed_trailing_cagr"])
        self.assertTrue(mining["is_cyclical"])
        self.assertEqual(mining["base_growth_rates"], same_as_flat["base_growth_rates"])
        self.assertTrue(any("周期行业不外推价格周期" in d for d in diag))
        self.assertFalse(_scenarios(industry_id="software")["is_cyclical"])

    def test_mid_cycle_drives_floor_and_half_of_neutral(self):
        plain = _corridor(_scenarios())
        cyc = _corridor(_scenarios(mid_cycle=4e8))
        weight = load_valuation_params()["cyclical"]["current_weight_in_base"]
        # 估值对现金流基数成正比（净负债为 0），保守与中性按各自基数缩放，乐观不变
        self.assertAlmostEqual(cyc["conservative_floor"]["value_per_share"],
                               plain["conservative_floor"]["value_per_share"] * 0.4, delta=0.02)
        self.assertAlmostEqual(cyc["base_fair_value"]["value_per_share"],
                               plain["base_fair_value"]["value_per_share"] * (weight + (1 - weight) * 0.4), delta=0.02)
        self.assertEqual(cyc["optimistic_target"]["value_per_share"], plain["optimistic_target"]["value_per_share"])
        self.assertIn("周期中位", cyc["conservative_floor"]["description"])

    def test_mid_cycle_ignored_for_non_cyclical(self):
        sc = _scenarios(industry_id="software", rev_cagr=0.10, mid_cycle=4e8)
        self.assertIsNone(sc["cons_cash_flow"])


class TestImpliedGrowth(unittest.TestCase):
    def test_solver_recovers_known_growth(self):
        kw = dict(cash_flow=1e9, discount_rate=0.09, terminal_discount_rate=0.09, shares=1e9, net_debt=0.0)
        price = vcb._dcf_value(calculate, vcb._implied_path(0.12, 0.025, 10), terminal_growth=0.025, **kw)
        g, status = vcb.solve_implied_growth(calculate, cur_price=price, horizon=10, terminal_growth=0.025, **kw)
        self.assertEqual(status, "SOLVED")
        self.assertAlmostEqual(g, 0.12, places=3)
        _, above = vcb.solve_implied_growth(calculate, cur_price=price * 1000, horizon=10, terminal_growth=0.025, **kw)
        self.assertEqual(above, "ABOVE_RANGE")

    def test_bands_follow_price_position(self):
        values = {"conservative": 50.0, "base": 100.0, "optimistic": 170.0}
        eq = {"conservative": 0.01, "base": 0.06, "optimistic": 0.12}
        bands = [vcb.describe_implied_growth(0.05, "SOLVED", p, values, eq, True)["band"] for p in (40, 80, 150, 200)]
        self.assertEqual(bands, ["BELOW_CONSERVATIVE", "CONSERVATIVE_TO_BASE", "BASE_TO_OPTIMISTIC", "ABOVE_OPTIMISTIC"])
        text = vcb.describe_implied_growth(None, "ABOVE_RANGE", 999, values, {**eq, "conservative": None}, True)["text"]
        self.assertIn("超出测算范围", text)
        self.assertNotIn("保守", text.split("按同一口径")[1])  # 底价为 0 时不列等效增速

    def test_equivalent_growth_ordered_like_prices(self):
        # 回归：MELI 类路径前低后高时，5 年平均增速与价格排序不一致；等效增速与价格同序，且与现价分档一致
        block = _corridor(_scenarios(industry_id="general", rev_cagr=0.10), price=30.0)["market_implied_growth"]
        eq = block["scenario_equivalent_growth_pct"]
        self.assertLess(eq["conservative"], eq["base"])
        self.assertLess(eq["base"], eq["optimistic"])
        g = block["cash_flow_growth_5y_pct"]
        expected = ("ABOVE_OPTIMISTIC" if g > eq["optimistic"] else "BASE_TO_OPTIMISTIC" if g > eq["base"]
                    else "CONSERVATIVE_TO_BASE" if g > eq["conservative"] else "BELOW_CONSERVATIVE")
        self.assertEqual(block["band"], expected)
        self.assertIn("现价要求", block["text"])


class TestLedgerHygiene(unittest.TestCase):
    def test_listed_exclusions_not_scored(self):
        listed = settle.listed_exclusions()
        self.assertIn("PRED-20261204-US-GOLD", listed)
        row = ReviewRow(prediction_id="PRED-20261204-US-GOLD", ticker="GOLD", market="US", prediction_date="2026-12-04",
                        baseline_price=41.23, rating="BUY", realized_return_pct=1.0, excess_alpha_pct=0.5,
                        corridor_hit=False, data_quality=REVIEW_LISTED_EXCLUSION, baseline_source="x",
                        settlement_rule="settlement.v1")
        card = build_review_scorecard([row], lambda *_: 41.23)
        self.assertEqual(card["verified_reviews"], 0)
        self.assertEqual(card["excluded"][0]["reason"], REVIEW_LISTED_EXCLUSION)

    def test_barrick_uses_ticker_b(self):
        self.assertIn("B", REPLENISHMENT_UNIVERSE)
        self.assertNotIn("GOLD", REPLENISHMENT_UNIVERSE)


if __name__ == "__main__":
    unittest.main()
