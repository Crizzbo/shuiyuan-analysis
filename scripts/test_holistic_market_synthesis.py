# -*- coding: utf-8 -*-
"""全盘六维协同研判引擎与 Dashboard 端到端集成测试."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.holistic_market_synthesis_engine import synthesize_holistic_market_thinking
from financial_reporting.daily_briefing_engine import DailyBriefingEngine
from financial_reporting.market_breadth_reading import load_breadth_params
from financial_reporting.market_regime_rules import load_regime_rules, reading_band, validate_regime_rules
from financial_reporting.watersource_terminal_service import WatersourceTerminalService


RULES = load_regime_rules()


def _calm_inputs() -> dict:
    """各方面都有数据、整体偏有利的一组输入；用例在此基础上拿掉某一项。"""
    return {
        "macro_gauges": [{"id": "^VIX", "value": "16.0"}, {"id": "^TNX", "value": "4.0"}],
        "benchmark_indices": [{"ticker": "SPY", "is_up": True}],
        "macro_multi_assets": [{"ticker": "SPY", "above_ma50": True}],
        "market_stats": {
            "advance_decline": {"us": {"ad_ratio": 1.6}},
            "ma_penetration": {"above_50d_pct": 62.0, "high_low": {"net_expansion": 80}},
            "sepa_funnel": {"total_screened": 10000, "stage_4_vcp_candidates": 15},
        },
        "qualified_meta": {"tier0_pivot_ready_count": 12, "tier1_watchlist_count": 20},
        "events_summary": {"total_events": 40, "recent_7d_p0_count": 0, "recent_7d_p1_count": 1},
    }


def _pillar(result: dict, pillar_id: str) -> dict:
    return next(p for p in result["pillars"] if p["id"] == pillar_id)


class TestMissingDataIsNotEvidence(unittest.TestCase):
    """缺数据的方面不计入结论，也不能被当成利空或中性的证据。"""

    def test_market_without_screening_result_is_not_scored_as_having_no_candidates(self) -> None:
        full = synthesize_holistic_market_thinking(rules=RULES, **_calm_inputs())
        inputs = _calm_inputs()
        inputs["qualified_meta"] = {}
        inputs["market_stats"]["sepa_funnel"] = {"total_screened": 14892, "stage_4_vcp_candidates": 0}
        unscreened = synthesize_holistic_market_thinking(rules=RULES, **inputs)

        funnel = _pillar(unscreened, "sepa_value_funnel")
        self.assertFalse(funnel["available"])
        self.assertIsNone(funnel["score"])
        self.assertEqual(funnel["status"], "UNAVAILABLE")
        self.assertIn(funnel["name_zh"], unscreened["missing_pillars_zh"])
        self.assertEqual(unscreened["evidence_weight_pct"], 85)
        # 其余四个方面的读数没变：综合分是这四个方面按权重折算的结果，没有被缺的那一项拉低
        used = [p for p in unscreened["pillars"] if p.get("available") and not p.get("is_conclusion")]
        weights = {spec["id"]: spec["weight"] for spec in RULES["pillars"]}
        expected = sum(p["score"] * weights[p["id"]] for p in used) / sum(weights[p["id"]] for p in used)
        self.assertAlmostEqual(unscreened["composite_score"], round(expected, 3))
        self.assertEqual(unscreened["overall_stance"], full["overall_stance"])

    def test_high_low_without_history_is_not_counted_as_zero(self) -> None:
        inputs = _calm_inputs()
        inputs["market_stats"]["ma_penetration"] = {
            "above_50d_pct": None,
            "high_low": {"net_expansion": 0, "status_code": "NO_DATA"},
        }
        breadth = _pillar(synthesize_holistic_market_thinking(rules=RULES, **inputs), "market_breadth")
        self.assertTrue(breadth["available"])  # 涨跌家数还在
        self.assertEqual(len(breadth["evidence_zh"]), 1)
        self.assertEqual(len(breadth["missing_zh"]), 2)

    def test_too_little_evidence_gives_no_conclusion(self) -> None:
        result = synthesize_holistic_market_thinking(
            rules=RULES, macro_gauges=[], benchmark_indices=[], macro_multi_assets=[], market_stats={},
            qualified_meta={}, events_summary={"total_events": 12, "recent_7d_p0_count": 0, "recent_7d_p1_count": 0},
        )
        self.assertTrue(result["data_insufficient"])
        self.assertEqual(result["overall_stance"], "DATA_INSUFFICIENT")
        self.assertIsNone(result["suggested_equity_exposure_pct"])
        self.assertIsNone(result["composite_score"])
        self.assertIsNone(result["recommended_strategy_model"])
        self.assertEqual(len(result["pillars"]), 6)
        self.assertTrue(_pillar(result, "event_radar")["available"])

    def test_crisis_without_volatility_reading_keeps_the_base_cap(self) -> None:
        inputs = _calm_inputs()
        inputs["macro_gauges"] = [{"id": "^TNX", "value": "4.9"}]
        inputs["macro_multi_assets"] = [{"ticker": "SPY", "above_ma50": False}, {"ticker": "SMH", "momentum_20d_pct": -9.0}]
        inputs["market_stats"]["advance_decline"] = {"us": {"ad_ratio": 0.4}}
        inputs["market_stats"]["ma_penetration"] = {"above_50d_pct": 20.0, "high_low": {"net_expansion": -300}}
        result = synthesize_holistic_market_thinking(rules=RULES, **inputs)
        self.assertEqual(result["overall_stance"], "CRISIS_CAPITAL_PRESERVATION")
        # 仓位降到零需要“波动率指数极高”这条证据，缺这个读数时用本档的基础上限
        self.assertEqual(result["suggested_equity_exposure_pct"], RULES["routing"]["crisis"]["exposure_pct"])


class TestRegimeRules(unittest.TestCase):
    """判定分界只有一份：研判、首页单项卡片、市场广度参数之间不出现两种说法。"""

    def test_same_reading_gets_the_same_label_everywhere(self) -> None:
        inputs = _calm_inputs()
        inputs["macro_gauges"] = [{"id": "^VIX", "value": "23.25"}, {"id": "^TNX", "value": "4.88"}]
        macro = _pillar(synthesize_holistic_market_thinking(rules=RULES, **inputs), "macro_liquidity")
        self.assertTrue(any(reading_band(RULES, "vix", 23.25)["label"] in line for line in macro["evidence_zh"]))
        self.assertTrue(any(reading_band(RULES, "us_10y", 4.88)["label"] in line for line in macro["evidence_zh"]))

        source = (PROJECT_ROOT / "financial_reporting" / "terminal_mixins" / "dashboard_mixin.py").read_text(encoding="utf-8")
        for stale in ("vix_val >= 25.0", "vix_num >= 22.0", "tnx_val >= 4.0"):
            self.assertNotIn(stale, source)
        engine = (PROJECT_ROOT / "financial_core" / "engines" / "holistic_market_synthesis_engine.py").read_text(encoding="utf-8")
        for number in ("28.0", "22.0", "4.75", "106.0", "0.25", "-0.45"):
            self.assertNotIn(number, engine)

    def test_high_low_bounds_match_the_breadth_card(self) -> None:
        breadth = load_breadth_params()["high_low"]
        net_hl = next(i for p in RULES["pillars"] for i in p["inputs"] if i["id"] == "net_hl")
        self.assertEqual(net_hl["bands"][0]["min"], breadth["strong_net"])
        self.assertEqual(net_hl["bands"][1]["gt"], breadth["weak_net"])

    def test_broken_rules_fail_on_load(self) -> None:
        import copy

        def broken(mutate) -> dict:
            rules = copy.deepcopy(RULES)
            mutate(rules)
            return rules

        cases = [
            lambda r: r["pillars"][0].update(weight=0.5),
            lambda r: r["pillars"][0]["inputs"][0]["bands"].pop(),
            lambda r: r["pillars"][0]["inputs"][0]["bands"][0].pop("signal"),
            lambda r: r["stances"].pop("insufficient"),
            lambda r: r["routing"].pop("crisis"),
            lambda r: r.update(min_evidence_weight=0),
        ]
        for mutate in cases:
            with self.assertRaises((ValueError, KeyError)):
                validate_regime_rules(broken(mutate))


class TestHolisticMarketSynthesis(unittest.TestCase):
    """验证六维孤立数据归口为单一全盘思考的行为契约."""

    def test_offensive_expansion_vs_crisis_defense_routing(self) -> None:
        # 1. 多头共振环境：低VIX + 利率温和 + SPY站稳MA50 + 广度健康 + 充足VCP标的 -> 积极多头
        bull = synthesize_holistic_market_thinking(
            rules=RULES,
            macro_gauges=[
                {"id": "vix", "value": "14.5"},
                {"id": "tnx", "value": "3.95"},
                {"id": "dxy", "value": "100.2"},
            ],
            benchmark_indices=[{"ticker": "SPY", "is_up": True}, {"ticker": "QQQ", "is_up": True}],
            macro_multi_assets=[
                {"ticker": "SPY", "above_ma50": True, "momentum_20d_pct": 4.2},
                {"ticker": "SMH", "momentum_20d_pct": 6.5},
                {"ticker": "GLD", "momentum_20d_pct": 0.5},
            ],
            market_stats={
                "advance_decline": {"us": {"ad_ratio": 1.85}, "jp": {"ad_ratio": 1.45}},
                "ma_penetration": {"above_50d_pct": 68.0, "high_low": {"net_expansion": 120}},
                "sepa_funnel": {"total_screened": 10000, "stage_4_vcp_candidates": 24},
            },
            qualified_meta={"tier0_pivot_ready_count": 15, "tier1_watchlist_count": 30},
            events_summary={"total_events": 12, "severity_counts": {"P0": 0, "P1": 1}, "verification_counts": {}},
        )
        self.assertEqual(bull["overall_stance"], "OFFENSIVE_EXPANSION")
        self.assertEqual(bull["recommended_strategy_model"], "MOMENTUM_SEPA")
        self.assertGreaterEqual(bull["suggested_equity_exposure_pct"], 70)
        self.assertEqual(len(bull["pillars"]), 6)

        # 2. 危机避险环境：VIX>=28 + SPY破MA50 + 广度跌破45% + P0事件爆发 -> 危机防守
        crisis = synthesize_holistic_market_thinking(
            rules=RULES,
            macro_gauges=[
                {"id": "vix", "value": "31.5"},
                {"id": "tnx", "value": "4.85"},
                {"id": "dxy", "value": "106.5"},
            ],
            benchmark_indices=[{"ticker": "SPY", "is_up": False}],
            macro_multi_assets=[
                {"ticker": "SPY", "above_ma50": False, "momentum_20d_pct": -5.8},
                {"ticker": "SMH", "momentum_20d_pct": -7.2},
                {"ticker": "GLD", "momentum_20d_pct": 5.4},
            ],
            market_stats={
                "advance_decline": {"us": {"ad_ratio": 0.45}, "jp": {"ad_ratio": 0.55}},
                "ma_penetration": {"above_50d_pct": 28.0, "high_low": {"net_expansion": -210}},
                "sepa_funnel": {"total_screened": 10000, "stage_4_vcp_candidates": 1},
            },
            qualified_meta={"tier0_pivot_ready_count": 0, "tier1_watchlist_count": 2},
            events_summary={"total_events": 25, "severity_counts": {"P0": 3, "P1": 5}, "verification_counts": {"Unverified_Rumor": 4}},
        )
        self.assertEqual(crisis["overall_stance"], "CRISIS_CAPITAL_PRESERVATION")
        self.assertEqual(crisis["recommended_strategy_model"], "VAR_TAIL_RISK")
        self.assertLessEqual(crisis["suggested_equity_exposure_pct"], 25)
        self.assertGreater(len(crisis["divergences"]), 0)

    def test_divergence_detection_index_up_breadth_weak(self) -> None:
        div = synthesize_holistic_market_thinking(
            rules=RULES,
            macro_gauges=[{"id": "vix", "value": "18.0"}, {"id": "tnx", "value": "4.60"}],
            benchmark_indices=[{"ticker": "SPY", "is_up": True}],
            macro_multi_assets=[{"ticker": "SPY", "above_ma50": True}],
            market_stats={
                "advance_decline": {"us": {"ad_ratio": 0.85}},
                "ma_penetration": {"above_50d_pct": 38.0, "high_low": {"net_expansion": -80}},
                "sepa_funnel": {"total_screened": 10000, "stage_4_vcp_candidates": 8},
            },
            qualified_meta={"tier0_pivot_ready_count": 6, "tier1_watchlist_count": 12},
            events_summary={"total_events": 5, "severity_counts": {"P0": 0, "P1": 1}, "verification_counts": {}},
        )
        self.assertTrue(any("指数与多数股票不同步" in d for d in div["divergences"]))
        self.assertNotEqual(div["overall_stance"], "OFFENSIVE_EXPANSION")

    def test_live_terminal_dashboard_includes_holistic_synthesis(self) -> None:
        svc = WatersourceTerminalService(PROJECT_ROOT)
        env = svc.get_dashboard_summary()
        self.assertTrue(env.get("ok"))
        hs = env["data"].get("holistic_synthesis")
        self.assertIsInstance(hs, dict)
        self.assertEqual(len(hs["pillars"]), 6)
        self.assertTrue(hs.get("executive_thesis_zh"))
        if hs.get("data_insufficient"):
            # 2026-12-12：没有任何通过时效核验的行情时，不输出仓位建议、置信分与模型路由
            self.assertEqual(hs["overall_stance"], "DATA_INSUFFICIENT")
            self.assertIsNone(hs["recommended_strategy_model"])
            self.assertIsNone(hs["suggested_equity_exposure_pct"])
            self.assertIsNone(hs["composite_score"])
            self.assertEqual(env["data"]["market_regime"]["regime_status"], "DATA_INSUFFICIENT")
        else:
            self.assertIn(hs["recommended_strategy_model"], ("FULL_QUANTAMENTAL", "MOMENTUM_SEPA", "MOAT_VALUE", "VAR_TAIL_RISK"))
            self.assertGreaterEqual(hs["suggested_equity_exposure_pct"], 0)
            self.assertLessEqual(hs["suggested_equity_exposure_pct"], 95)

    def test_recent_7d_event_window_and_position_budget_coupling(self) -> None:
        # 1. 历史 P0 累计 30 条但近 7 日活跃 P0=0 时，不应永久锁定 -0.75 极危惩罚
        calm_ev = synthesize_holistic_market_thinking(
            rules=RULES,
            macro_gauges=[{"id": "^VIX", "value": "16.0"}, {"id": "^TNX", "value": "4.0"}],
            benchmark_indices=[{"ticker": "SPY", "is_up": True}],
            macro_multi_assets=[{"ticker": "SPY", "above_ma50": True}],
            market_stats={
                "advance_decline": {"us": {"ad_ratio": 1.6}},
                "ma_penetration": {"above_50d_pct": 62.0, "high_low": {"net_expansion": 80}},
                "sepa_funnel": {"total_screened": 10000, "stage_4_vcp_candidates": 15},
            },
            qualified_meta={"tier0_pivot_ready_count": 12, "tier1_watchlist_count": 20},
            events_summary={
                "total_events": 600,
                "severity_counts": {"P0": 30, "P1": 200},
                "recent_7d_p0_count": 0,
                "recent_7d_p1_count": 2,
                "verification_counts": {},
            },
        )
        ev_pillar = next(p for p in calm_ev["pillars"] if p["id"] == "event_radar")
        self.assertGreater(ev_pillar["score"], 0.0)

        # 2. 单股仓位接口自动携带全盘协同仓位上限预算
        svc = WatersourceTerminalService(PROJECT_ROOT)
        code, resp = svc.calculate_position_size_api({
            "account_capital": 100000,
            "risk_budget_pct": 1.0,
            "entry_price": 100.0,
            "stop_price": 93.0,
            "market": "US",
        })
        self.assertEqual(code, 200)
        dash = svc.get_dashboard_summary()["data"]
        hs = dash["holistic_synthesis"]
        mr = dash["market_regime"]
        budget = resp["data"].get("holistic_regime_budget")
        if hs.get("data_insufficient"):
            # 行情不足时全盘不给仓位上限，单股仓位接口也不附带预算
            self.assertIsNone(budget)
        else:
            self.assertIsInstance(budget, dict)
            self.assertIn("suggested_equity_exposure_pct", budget)
            self.assertIn("regime_equity_cap_amount", budget)

        # 3. 每日投委会晨报渲染支持六维协同研判输出，且仪表盘 market_regime 与之同向无矛盾
        if hs.get("overall_stance") in ("CRISIS_CAPITAL_PRESERVATION", "DEFENSIVE_CASH_RESERVE"):
            self.assertEqual(mr.get("regime_tone"), hs.get("stance_tone"))
            self.assertNotEqual(mr.get("regime_status"), "NORMAL")
        memo = DailyBriefingEngine().render_committee_memo_markdown({
            "header": {"report_date": "2026-11-30", "market_name_zh": "美股"},
            "macro_and_liquidity": {},
            "market_sentiment_and_options": {},
            "market_moving_news": [],
            "ai_executive_summary": "测试总论",
            "holistic_synthesis": hs,
            "recommended_stocks": [],
        })
        self.assertIn("大盘综合研判", memo)
        self.assertIn(hs["executive_thesis_zh"], memo)
        # 晨报与总览页同一种说法：不打印内部综合分与模型代号
        self.assertNotIn("置信分", memo)
        for model_code in ("FULL_QUANTAMENTAL", "MOMENTUM_SEPA", "MOAT_VALUE", "VAR_TAIL_RISK"):
            self.assertNotIn(model_code, memo)
        if hs.get("data_insufficient"):
            self.assertIn("依据不足", memo)
            self.assertNotIn("股票仓位上限", memo)
        else:
            self.assertIn(f"{hs['suggested_equity_exposure_pct']}%", memo)


if __name__ == "__main__":
    unittest.main()
