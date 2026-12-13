# -*- coding: utf-8 -*-
"""永续期再投资上限（估值参数 2026-12-14.9，terminal_reinvestment）：

永续增长需要持续投入。终值所用现金流不高于末年税后营业利润 ×（1 − 永续增速 ÷ 新增投资回报率），
新增投资回报率取永续期折现率与公司现有投入资本回报率中较高者（价值驱动公式）。
此前终值直接用第 10 年现金流，多数公司那一年现金流高于税后营业利润，等于永远增长却永远不用投入。

覆盖：计算器的上限公式与边界；估值区间三个情景、回落参考价、反推增速同一规则；
综合分析页固定期限折现与蒙特卡洛按中性情景同一比例下调终值。只用合成输入，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.governance_and_pipeline.service import calculate  # noqa: E402
from financial_core.engines import valuation_corridor_builder as vcb  # noqa: E402
from financial_core.engines.monte_carlo_engine import MonteCarloDCFInput, MonteCarloValuationEngine  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from financial_reporting.valuation_anchor import apply_terminal_cash_flow_ratio, corridor_anchor  # noqa: E402

BASE = dict(cash_flow=100.0, growth_rates=[0.05] * 10, discount_rate=0.08, terminal_growth=0.02, shares=10.0, scope="FCFF")


def _dcf(**kw):
    return calculate("multistage_dcf", dict(BASE, **kw))["result"]


def _manual(terminal_cash_flow, rate=0.08, g=0.02, years=10, growth=0.05, cf=100.0, shares=10.0):
    pv, flow = 0.0, cf
    for t in range(1, years + 1):
        flow *= 1 + growth
        pv += flow / (1 + rate) ** t
    tv = terminal_cash_flow * (1 + g) / (rate - g)
    return (pv + tv / (1 + rate) ** years) / shares


class TestCalculator(unittest.TestCase):
    def test_no_nopat_unchanged(self):
        out = _dcf()
        self.assertIsNone(out["terminal_reinvestment"])
        self.assertAlmostEqual(out["value_per_share"], _manual(100.0 * 1.05 ** 10), places=6)

    def test_ceiling_formula(self):
        out = _dcf(nopat=100.0, return_on_capital=0.15)
        nopat_n = 100.0 * 1.05 ** 10
        ceiling = nopat_n * (1 - 0.02 / 0.15)
        info = out["terminal_reinvestment"]
        self.assertAlmostEqual(info["cash_flow_ceiling"], ceiling, places=6)
        self.assertAlmostEqual(info["terminal_cash_flow_ratio"], 1 - 0.02 / 0.15, places=9)
        self.assertAlmostEqual(out["terminal_cash_flow"], ceiling, places=6)
        self.assertAlmostEqual(out["value_per_share"], _manual(ceiling), places=6)
        # 预测期现金流不受影响
        self.assertEqual(out["forecast"], _dcf()["forecast"])

    def test_return_below_cost_of_capital_uses_terminal_rate(self):
        out = _dcf(nopat=100.0, return_on_capital=0.03)
        self.assertAlmostEqual(out["terminal_reinvestment"]["return_on_new_capital"], 0.08)
        out2 = _dcf(nopat=100.0, terminal_discount_rate=0.09, return_on_capital=0.03)
        self.assertAlmostEqual(out2["terminal_reinvestment"]["return_on_new_capital"], 0.09)
        # 不传现有回报时按永续期折现率
        self.assertAlmostEqual(_dcf(nopat=100.0)["terminal_reinvestment"]["return_on_new_capital"], 0.08)

    def test_ceiling_above_cash_flow_no_change(self):
        out = _dcf(nopat=200.0, return_on_capital=0.15)
        self.assertAlmostEqual(out["terminal_reinvestment"]["terminal_cash_flow_ratio"], 1.0)
        self.assertAlmostEqual(out["value_per_share"], _dcf()["value_per_share"], places=9)

    def test_separate_nopat_path(self):
        out = _dcf(nopat=100.0, nopat_growth_rates=[0.0] * 10, return_on_capital=0.10)
        self.assertAlmostEqual(out["terminal_reinvestment"]["final_year_nopat"], 100.0)
        self.assertAlmostEqual(out["terminal_cash_flow"], 100.0 * (1 - 0.02 / 0.10))

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            _dcf(nopat=100.0, nopat_growth_rates=[0.0] * 9)
        # 末年税后营业利润不为正时不设上限
        self.assertIsNone(_dcf(nopat=-5.0)["terminal_reinvestment"])

    def test_fixed_dcf_ratio(self):
        kw = dict(cash_flow=100.0, growth_rate=0.05, discount_rate=0.08, terminal_growth=0.02,
                  cash=0.0, debt=0.0, shares=10.0, years=5)
        plain = calculate("fixed_dcf", kw)["result"]
        cut = apply_terminal_cash_flow_ratio(plain, kw, 0.8)
        tv_pv = 100.0 * 1.05 ** 5 * 1.02 / 0.06 / 1.08 ** 5
        self.assertAlmostEqual(plain["enterprise_value"] - cut["enterprise_value"], 0.2 * tv_pv, places=6)
        self.assertAlmostEqual(cut["value_per_share"], cut["equity_value"] / 10.0, places=9)
        # 计算器自己的终值公式与这里一致：比例为 1 时不变
        self.assertEqual(apply_terminal_cash_flow_ratio(plain, kw, 1.0), plain)

    def test_monte_carlo_ratio(self):
        engine = MonteCarloValuationEngine()

        def mean(ratio):
            res = engine.run_monte_carlo_dcf(ticker="T", params=MonteCarloDCFInput(
                base_cash_flow=100.0, current_price=10.0, shares_outstanding=10.0, net_debt=0.0,
                growth_mean=0.05, wacc_mean=0.08, terminal_g_mean=0.02, terminal_cash_flow_ratio=ratio,
            ), iterations=2000, random_seed=7)
            return res.mean_fair_value

        self.assertLess(mean(0.8), mean(1.0))

    def test_monte_carlo_growth_path_not_decayed_again(self):
        """传入逐年路径时均值按路径，不再每年递减 12%：平坦路径的均值高于按同一均值递减的旧算法。"""
        engine = MonteCarloValuationEngine()

        def mean(path):
            return engine.run_monte_carlo_dcf(ticker="T", params=MonteCarloDCFInput(
                base_cash_flow=100.0, current_price=10.0, shares_outstanding=10.0, net_debt=0.0,
                growth_mean=0.10, growth_std=0.0, wacc_mean=0.08, wacc_std=0.0, terminal_g_mean=0.02,
                terminal_g_std=0.0, growth_path=path,
            ), iterations=200, random_seed=7).mean_fair_value

        flat = mean((0.10,) * 5)
        decayed = mean(None)
        same_as_decay = mean(tuple(0.10 * (1 - 0.12 * t) for t in range(5)))
        self.assertGreater(flat, decayed)
        self.assertAlmostEqual(same_as_decay, decayed, places=2)
        expected = (sum(100 * 1.1 ** t / 1.08 ** t for t in range(1, 6))
                    + 100 * 1.1 ** 5 * 1.02 / 0.06 / 1.08 ** 5) / 10.0
        self.assertAlmostEqual(flat, expected, delta=0.02)
        with self.assertRaises(ValueError):
            mean((0.1,) * 4)


def _scenarios():
    return vcb.build_growth_and_discount_scenarios(
        clean_ticker="TEST", market="US", industry_id="software", rev=1e10, op_inc=2e9, net_debt=0.0,
        market_equity=5e10, risk_free_rate=0.04, base_wacc=0.08, long_run_wacc=0.09, base_terminal_wacc=0.08,
        long_run_terminal_wacc=0.09, raw_growth=None, raw_rev_cagr=0.06, raw_fcf_cagr=None,
        adj_discount_rate=None, adj_terminal_growth=None, diagnostics=[], start_conversion=1.1,
    )


def _corridor(scenarios, reinvest=None):
    return vcb.execute_corridor_valuation(
        calculate, use_residual_income=False, cur_price=20.0, currency_symbol="$", shares=1e9, equity=1e10,
        net_inc=1.5e9, fcf=1.7e9, net_debt=0.0, ke_val_dec=0.09, long_run_ke_dec=0.10, adj_discount_rate=None,
        scenarios=scenarios, terminal_reinvestment=reinvest,
    )["corridor_block"]


class TestCorridor(unittest.TestCase):
    def test_config_enabled(self):
        cfg = load_valuation_params()["terminal_reinvestment"]
        self.assertTrue(cfg["enabled"])
        self.assertIn("价值驱动公式", cfg["说明"])

    def test_all_scenarios_lowered_and_recorded(self):
        sc = _scenarios()
        plain = _corridor(sc)
        capped = _corridor(sc, {"nopat": 1.58e9, "return_on_capital": 0.12})
        for key in ("conservative_floor", "base_fair_value", "optimistic_target"):
            self.assertLess(capped[key]["value_per_share"], plain[key]["value_per_share"], key)
        info = capped["base_fair_value"]["terminal_reinvestment"]
        self.assertLess(info["terminal_cash_flow_ratio"], 1.0)
        self.assertAlmostEqual(info["return_on_new_capital_pct"], 12.0)
        self.assertIsNone(plain["base_fair_value"]["terminal_reinvestment"])
        if plain["market_normalized_value"] and capped["market_normalized_value"]:
            self.assertLessEqual(capped["market_normalized_value"]["value_per_share"],
                                 plain["market_normalized_value"]["value_per_share"])
        # 反推增速用同一规则：同一现价要求的增速更高
        self.assertGreater(capped["market_implied_growth"]["cash_flow_growth_5y_pct"],
                           plain["market_implied_growth"]["cash_flow_growth_5y_pct"])

    def test_anchor_carries_ratio(self):
        capped = _corridor(_scenarios(), {"nopat": 1.58e9, "return_on_capital": 0.12})
        anchor = corridor_anchor({"valuation_mode": "DCF", "valuation_corridor": capped}, scale=1e6)
        self.assertAlmostEqual(anchor["terminal_cash_flow_ratio"],
                               capped["base_fair_value"]["terminal_reinvestment"]["terminal_cash_flow_ratio"])
        plain = _corridor(_scenarios())
        self.assertEqual(corridor_anchor({"valuation_mode": "DCF", "valuation_corridor": plain})["terminal_cash_flow_ratio"], 1.0)


if __name__ == "__main__":
    unittest.main()
