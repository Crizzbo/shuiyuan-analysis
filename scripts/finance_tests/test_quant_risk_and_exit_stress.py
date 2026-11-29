# -*- coding: utf-8 -*-
"""量化风控、期权 Greeks 无套利与移动止盈棘轮压力测试."""

from __future__ import annotations

import math
from pathlib import Path
import sys
import unittest

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.forensics_and_trailing_exit_engine import ForensicsAndTrailingExitEngine  # noqa: E402
from financial_core.engines.portfolio_risk_engine import PortfolioRiskAndVaREngine  # noqa: E402
from financial_core.engines.volatility_surface_engine import VolatilitySurfaceGreeksEngine  # noqa: E402


class TestQuantRiskAndExitStress(unittest.TestCase):
    """核验金融数学边界、棘轮不可逆性与危机压力传导单调性."""

    def test_chandelier_trailing_stop_ratchet_is_monotone(self) -> None:
        engine = ForensicsAndTrailingExitEngine(chandelier_period=22, chandelier_atr_mult=3.0)
        highs = [100.0 + i * 1.2 for i in range(30)]
        lows = [97.5 + i * 1.2 for i in range(30)]
        closes = [99.0 + i * 1.2 for i in range(30)]

        step1 = engine.compute_chandelier_exit(
            ticker="NVDA",
            as_of_date="2026-11-20",
            high_series=highs,
            low_series=lows,
            close_series=closes,
        )
        self.assertFalse(step1.is_triggered)
        self.assertLess(step1.ratchet_stop_price, closes[-1])

        # 模拟盘整与波动率放大但未跌穿先前高棘轮: 棘轮止损只升不降
        highs_pull = highs + [132.0, 131.0, 130.5]
        lows_pull = lows + [125.0, 124.5, 126.0]
        closes_pull = closes + [129.0, 128.5, 129.2]
        step2 = engine.compute_chandelier_exit(
            ticker="NVDA",
            as_of_date="2026-11-23",
            high_series=highs_pull,
            low_series=lows_pull,
            close_series=closes_pull,
            prior_ratchet_stop=step1.ratchet_stop_price,
        )
        self.assertGreaterEqual(step2.ratchet_stop_price, step1.ratchet_stop_price)

        # 跌穿移动止盈线必须显式触发离场信号
        step3 = engine.compute_chandelier_exit(
            ticker="NVDA",
            as_of_date="2026-11-24",
            high_series=highs_pull + [step2.ratchet_stop_price - 0.5],
            low_series=lows_pull + [step2.ratchet_stop_price - 4.0],
            close_series=closes_pull + [step2.ratchet_stop_price - 2.0],
            prior_ratchet_stop=step2.ratchet_stop_price,
        )
        self.assertTrue(step3.is_triggered)

    def test_beneish_m_score_flags_aggressive_accrual_manipulation(self) -> None:
        engine = ForensicsAndTrailingExitEngine()
        suspect = engine.compute_beneish_m_score(
            curr_sales=1600.0,
            curr_cogs=950.0,
            curr_receivables=620.0,
            curr_current_assets=1100.0,
            curr_ppe_net=300.0,
            curr_securities=50.0,
            curr_total_assets=2600.0,
            curr_depreciation=20.0,
            curr_sga=320.0,
            curr_long_term_debt=900.0,
            curr_current_liabilities=400.0,
            curr_net_income=260.0,
            curr_cfo=-40.0,
            prev_sales=1000.0,
            prev_cogs=520.0,
            prev_receivables=180.0,
            prev_current_assets=600.0,
            prev_ppe_net=280.0,
            prev_securities=50.0,
            prev_total_assets=1400.0,
            prev_depreciation=35.0,
            prev_sga=150.0,
            prev_long_term_debt=350.0,
            prev_current_liabilities=220.0,
        )
        self.assertGreater(suspect.m_score, -1.78)
        self.assertTrue(suspect.is_manipulation_suspect)

    def test_var_cvar_tail_ordering_and_macro_stress(self) -> None:
        rng = np.random.default_rng(42)
        # 注入左尾尖峰肥尾收益率检验 Expected Shortfall >= VaR 严谨凸性不等式
        rets = rng.normal(0.0005, 0.015, size=500)
        rets[:10] = -0.075
        var_95 = PortfolioRiskAndVaREngine.compute_var_cvar(rets, 1_000_000.0, confidence_level=0.95)
        var_99 = PortfolioRiskAndVaREngine.compute_var_cvar(rets, 1_000_000.0, confidence_level=0.99)

        self.assertGreaterEqual(var_95.expected_shortfall_cvar, var_95.historical_var)
        self.assertGreaterEqual(var_99.historical_var, var_95.historical_var)

        cov_matrix, shrinkage = PortfolioRiskAndVaREngine.compute_ledoit_wolf_covariance(
            np.column_stack([rets, rets * 0.8 + rng.normal(0, 0.005, size=500)])
        )
        self.assertTrue(np.allclose(cov_matrix, cov_matrix.T))
        self.assertGreaterEqual(shrinkage, 0.0)
        self.assertLessEqual(shrinkage, 1.0)
        eigvals = np.linalg.eigvalsh(cov_matrix)
        self.assertTrue(np.all(eigvals > 0.0))

        scenarios = PortfolioRiskAndVaREngine.run_macro_stress_test(
            {"NVDA": 600_000.0, "SMH": 400_000.0},
            {"NVDA": 1.65, "SMH": 1.25},
        )
        self.assertGreater(len(scenarios), 0)
        self.assertGreater(scenarios[0].estimated_dollar_loss, 0.0)
        self.assertLess(scenarios[0].estimated_portfolio_drawdown_pct, 0.0)

    def test_option_greeks_iv_roundtrip_and_put_call_parity(self) -> None:
        spot, strike, t, r, q, sigma = 140.0, 145.0, 0.25, 0.045, 0.0, 0.38
        call_res = VolatilitySurfaceGreeksEngine.calculate_option_greeks(
            spot=spot,
            strike=strike,
            time_to_expiry_years=t,
            risk_free_rate=r,
            dividend_yield=q,
            volatility=sigma,
            option_type="call",
        )
        put_res = VolatilitySurfaceGreeksEngine.calculate_option_greeks(
            spot=spot,
            strike=strike,
            time_to_expiry_years=t,
            risk_free_rate=r,
            dividend_yield=q,
            volatility=sigma,
            option_type="put",
        )
        self.assertTrue(0.0 < call_res.delta < 1.0)
        self.assertTrue(-1.0 < put_res.delta < 0.0)
        self.assertAlmostEqual(call_res.gamma, put_res.gamma, places=5)

        solved_iv = VolatilitySurfaceGreeksEngine.solve_implied_volatility(
            market_price=call_res.theoretical_price,
            spot=spot,
            strike=strike,
            time_to_expiry_years=t,
            risk_free_rate=r,
            dividend_yield=q,
            option_type="call",
        )
        self.assertIsNotNone(solved_iv)
        self.assertLess(abs(solved_iv - sigma), 1e-3)

        parity = VolatilitySurfaceGreeksEngine.check_put_call_parity(
            call_price=call_res.theoretical_price,
            put_price=put_res.theoretical_price,
            spot=spot,
            strike=strike,
            time_to_expiry_years=t,
            risk_free_rate=r,
            dividend_yield=q,
        )
        self.assertLess(abs(parity.parity_discrepancy), 1e-3)
        self.assertEqual(parity.arbitrage_signal, "FAIR_PRICING")


if __name__ == "__main__":
    unittest.main()
