# -*- coding: utf-8 -*-
"""评审第三轮第 9 条：日股流动性门槛按日元口径，美股口径不变。"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.amihud_liquidity_engine import (
    AmihudLiquidityEngine,
    load_liquidity_thresholds,
)


def _bars(price: float, volume: float, n: int = 30, step: float = 0.005):
    out = []
    for i in range(n):
        p = price * (1.0 + (i % 3) * step)
        out.append({"date": f"2024-01-{i + 1:02d}", "open": p, "high": p * 1.01,
                    "low": p * 0.99, "close": p, "volume": volume})
    return out


class TestLiquidityByMarketCurrency(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = AmihudLiquidityEngine(lookback_days=20)
        self.cfg = load_liquidity_thresholds()

    def test_config_jp_is_us_times_fx(self) -> None:
        us, jp = self.cfg["US"], self.cfg["JP"]
        fx = jp["usd_to_local"]
        self.assertEqual(jp["currency"], "JPY")
        self.assertAlmostEqual(jp["min_avg_daily_turnover"], us["min_avg_daily_turnover"] * fx, delta=1.0)
        for t_us, t_jp in zip(us["tiers"], jp["tiers"]):
            self.assertEqual(t_us["tier"], t_jp["tier"])
            self.assertAlmostEqual(t_jp["min_avg_daily_turnover"], t_us["min_avg_daily_turnover"] * fx, delta=1.0)
            self.assertAlmostEqual(t_jp["max_amihud"] * fx, t_us["max_amihud"], delta=t_us["max_amihud"] * 0.01)

    def test_us_defaults_unchanged(self) -> None:
        self.assertEqual(self.engine.min_adv_us, 1_000_000.0)
        self.assertEqual(self.engine.max_amihud, 5.0)

    def test_jp_mid_turnover_in_yen_is_not_mega(self) -> None:
        # 日均成交约 2 亿日元（约 130 万美元）：以前按美元门槛会被当成超大流动性
        res = self.engine.evaluate_liquidity("7777.T", _bars(1000.0, 200_000), market="JP")
        self.assertNotEqual(res.capacity_tier, "MEGA_LIQUID")
        self.assertNotEqual(res.capacity_tier, "LARGE_CAP")
        self.assertFalse(res.is_illiquid_trap)

    def test_same_dollar_value_same_tier(self) -> None:
        # 同样约 30 亿美元的日成交，美股和日股应得到同一档
        us = self.engine.evaluate_liquidity("BIG", _bars(150.0, 20_000_000), market="US")
        jp = self.engine.evaluate_liquidity("BIG.T", _bars(150.0 * 150, 20_000_000), market="JP")
        self.assertEqual(us.capacity_tier, "MEGA_LIQUID")
        self.assertEqual(jp.capacity_tier, us.capacity_tier)
        self.assertAlmostEqual(jp.bid_ask_spread_estimate_bps, us.bid_ask_spread_estimate_bps, delta=0.5)
        self.assertAlmostEqual(jp.market_impact_penalty_bps, us.market_impact_penalty_bps, delta=0.5)

    def test_jp_below_yen_floor_is_trap(self) -> None:
        # 日均成交约 5000 万日元，低于 1.5 亿日元门槛
        res = self.engine.evaluate_liquidity("TINY.T", _bars(500.0, 100_000), market="JP")
        self.assertTrue(res.is_illiquid_trap)
        self.assertEqual(res.capacity_tier, "ILLIQUID_TRAP")


class TestLiquidityInterpretationByCurrency(unittest.TestCase):
    def test_jp_ratio_judged_on_dollar_basis(self) -> None:
        from financial_reporting._model_interpreters_quant import _interpret_amihud_liquidity
        # 日股比率 0.004（每百万日元）约等于美股 0.6（每百万美元）：应为“中等”，不能算“很高”
        d = {"capacity_tier": "MID_CAP", "amihud_ratio": 0.004, "impact_penalty_bps": 10.0,
             "recommended_max_order_size": 9_000_000.0, "impact_order_value": 7_500_000.0, "usd_to_local": 150.0}
        out = _interpret_amihud_liquidity(d, "7777.T")
        rows = {r.get("param_key"): r for r in out.get("parameter_interpretations", [])}
        ratio_row = rows.get("amihud_ratio")
        self.assertIsNotNone(ratio_row, out)
        self.assertIn("日元", ratio_row["economic_intuition"])
        self.assertIn("大额交易宜分批", ratio_row["decision_implication"])
        self.assertEqual(ratio_row["status_level"], "info")


if __name__ == "__main__":
    unittest.main()
