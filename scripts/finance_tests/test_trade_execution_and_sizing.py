# -*- coding: utf-8 -*-
"""金融核心交易执行、日线 MA 技术结构与美/日双市场仓位风控专项测试."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.trade_execution_engine import (  # noqa: E402
    build_technical_series_with_mas,
    build_trading_execution_plan,
    calculate_position_sizing_plan,
)


def _make_stage2_uptrend_bars(num_bars: int = 260, start_price: float = 80.0, step: float = 0.35):
    """构造满足 Stage-2 主升浪 8 项趋势模板与尾盘收窄特征的标准 OHLCV 序列."""
    bars = []
    d0 = date(2025, 1, 2)
    for i in range(num_bars):
        dt = d0 + timedelta(days=i)
        base = start_price + i * step
        # 末段 15 日构筑收敛小平台 (VCP 紧缩与缩量)
        if i >= num_bars - 15:
            wave = ((i % 4) - 1.5) * 0.25
            px = start_price + (num_bars - 15) * step + wave
            vol = 420_000.0
            span = 0.6
        else:
            wave = ((i % 7) - 3) * 0.6
            px = max(5.0, base + wave)
            vol = 1_100_000.0 + (i % 5) * 120_000.0
            span = 1.8
        bars.append({
            "date": dt.isoformat(),
            "open": round(px - span * 0.25, 2),
            "high": round(px + span, 2),
            "low": round(max(1.0, px - span), 2),
            "close": round(px, 2),
            "volume": vol,
        })
    return bars


def _make_stage4_downtrend_bars(num_bars: int = 240, start_price: float = 200.0, drop: float = 0.45):
    """构造跌破均线空头排列序列."""
    bars = []
    d0 = date(2025, 1, 2)
    for i in range(num_bars):
        dt = d0 + timedelta(days=i)
        px = max(12.0, start_price - i * drop)
        bars.append({
            "date": dt.isoformat(),
            "open": round(px + 0.8, 2),
            "high": round(px + 1.5, 2),
            "low": round(max(1.0, px - 1.5), 2),
            "close": round(px, 2),
            "volume": 950_000.0,
        })
    return bars


class TestTradeExecutionAndSizing(unittest.TestCase):
    """验证 K 线均线序列合成、美/日手数风控与 SEPA/Chandelier 联动计划."""

    def test_technical_series_mas_and_truncation(self) -> None:
        empty = build_technical_series_with_mas([])
        self.assertEqual(empty["bars"], [])
        self.assertFalse(empty["has_ohlc"])
        self.assertEqual(empty["total_input_bars"], 0)

        bars = _make_stage2_uptrend_bars(280)
        res = build_technical_series_with_mas(bars, max_bars=250)
        self.assertTrue(res["has_ohlc"])
        self.assertTrue(res["has_volume"])
        self.assertEqual(res["total_input_bars"], 280)
        self.assertEqual(len(res["bars"]), 250)

        last_bar = res["bars"][-1]
        for key in ("ma20", "ma50", "ma150", "ma200", "vol_ma50", "vol_ratio"):
            self.assertIsNotNone(last_bar[key], f"Missing rolling metric {key} on tail bar")

        summary = res["summary"]
        self.assertGreater(summary["ma50"], summary["ma150"])
        self.assertGreater(summary["ma150"], summary["ma200"])
        self.assertIsNotNone(summary["atr14_pct"])
        self.assertGreater(summary["atr14_pct"], 0.0)

    def test_position_sizing_us_vs_jpx_lot_rules(self) -> None:
        # 美股: 1 股起买, $100,000 本金, 1% 预算 ($1,000), 买 $100 止损 $93 -> 单股风险 $7 -> 142 股
        us_plan = calculate_position_sizing_plan(
            account_capital=100_000.0,
            risk_budget_pct=1.0,
            entry_price=100.0,
            stop_price=93.0,
            market="US",
            target_price=121.0,
            profile="Standard_Institutional",
        )
        self.assertEqual(us_plan["lot_size"], 1)
        self.assertEqual(us_plan["shares"], 142)
        self.assertEqual(us_plan["lots"], 142)
        self.assertTrue(us_plan["is_executable"])
        self.assertEqual(us_plan["reward_risk_ratio"], 3.0)
        self.assertEqual(sum(t["shares"] for t in us_plan["tranches"]), us_plan["shares"])
        self.assertLessEqual(us_plan["actual_risk_amount"], 1000.0)
        self.assertLessEqual(us_plan["position_value"], 100_000.0)

        # 日股: JPX 単元株数 100 股整数手, ¥10,000,000 本金, 1% 预算 (¥100,000), 买 ¥2,500 止损 ¥2,350 (单股风险 ¥150 -> 666 股 -> 取整 600 股 = 6 手)
        jp_plan = calculate_position_sizing_plan(
            account_capital=10_000_000.0,
            risk_budget_pct=1.0,
            entry_price=2500.0,
            stop_price=2350.0,
            market="JP",
            target_price=2950.0,
            profile="Standard_Institutional",
        )
        self.assertEqual(jp_plan["lot_size"], 100)
        self.assertEqual(jp_plan["lots"], 6)
        self.assertEqual(jp_plan["shares"], 600)
        self.assertEqual(jp_plan["shares"] % 100, 0)
        self.assertTrue(jp_plan["is_executable"])
        self.assertEqual(sum(t["shares"] for t in jp_plan["tranches"]), 600)

        # 本金过小不足 100 股时触发东证一手门槛阻断说明
        jp_blocked = calculate_position_sizing_plan(
            account_capital=200_000.0,
            risk_budget_pct=1.0,
            entry_price=2500.0,
            stop_price=2350.0,
            market="JP",
        )
        self.assertFalse(jp_blocked["is_executable"])
        self.assertEqual(jp_blocked["shares"], 0)
        self.assertIn("100", jp_blocked["blocked_reason"])

        # 止损 >= 买价应返回不可执行与阻断文案
        bad_stop = calculate_position_sizing_plan(
            account_capital=100_000.0,
            risk_budget_pct=1.0,
            entry_price=100.0,
            stop_price=105.0,
            market="US",
        )
        self.assertFalse(bad_stop["is_executable"])
        self.assertEqual(bad_stop["shares"], 0)
        self.assertIsNotNone(bad_stop["blocked_reason"])

    def test_position_sizing_rejects_nonpositive_inputs(self) -> None:
        with self.assertRaises(ValueError):
            calculate_position_sizing_plan(
                account_capital=-10_000.0,
                risk_budget_pct=1.0,
                entry_price=100.0,
                stop_price=95.0,
            )
        with self.assertRaises(ValueError):
            calculate_position_sizing_plan(
                account_capital=100_000.0,
                risk_budget_pct=0.0,
                entry_price=100.0,
                stop_price=95.0,
            )
        with self.assertRaises(ValueError):
            calculate_position_sizing_plan(
                account_capital=100_000.0,
                risk_budget_pct=1.0,
                entry_price=0.0,
                stop_price=95.0,
            )

    def test_build_trading_execution_plan_stage2_vs_stage4(self) -> None:
        bars_up = _make_stage2_uptrend_bars(260)
        plan_up = build_trading_execution_plan(
            ticker="TEST_UP",
            market="US",
            bars=bars_up,
            sepa_record={"rs_rank": 92.0, "pivot_price": bars_up[-1]["close"]},
        )
        self.assertEqual(plan_up["status"], "READY")
        self.assertTrue(plan_up["trend_template_passed"])
        self.assertEqual(plan_up["trend_passed_count"], 8)
        self.assertEqual(len(plan_up["trend_criteria_checks"]), 8)
        lv = plan_up["price_levels"]
        self.assertLess(lv["hard_stop_loss_price"], lv["pivot_price"])
        self.assertGreater(lv["target_profit_price"], lv["pivot_price"])
        self.assertIsNotNone(plan_up["chandelier_exit"])
        self.assertLess(plan_up["chandelier_exit"]["ratchet_stop_price"], lv["high_52w"])
        self.assertIn("institutional", plan_up["default_sizing"])
        self.assertIn("aggressive", plan_up["default_sizing"])

        bars_down = _make_stage4_downtrend_bars(240)
        plan_down = build_trading_execution_plan(
            ticker="TEST_DN",
            market="US",
            bars=bars_down,
            sepa_record={"rs_rank": 18.0},
        )
        self.assertEqual(plan_down["status"], "READY")
        self.assertFalse(plan_down["trend_template_passed"])
        self.assertLess(plan_down["trend_passed_count"], 5)


if __name__ == "__main__":
    unittest.main()
