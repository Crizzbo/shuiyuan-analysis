# -*- coding: utf-8 -*-
"""总览页如实显示的回归：缺数据不写成读数，页面不自带名单、数量与结论。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting.terminal_mixins import _dashboard_stats_mixin as stats_module
from financial_reporting.watersource_terminal_service import WatersourceTerminalService

DASHBOARD_DIR = PROJECT_ROOT / "web" / "src" / "components" / "dashboard"


def _quote(change_percent: float) -> dict:
    return {"is_valid": True, "price": 100.0, "previous_close": 100.0, "change_percent": change_percent}


class TestWatchGroups(unittest.TestCase):
    """重点标的分组：名单在配置里，没有行情的组不给读数。"""

    def setUp(self) -> None:
        self.svc = WatersourceTerminalService(PROJECT_ROOT)
        group = stats_module.load_watch_groups()[0]
        self.group_id = group["id"]
        first, second, third = group["members"][:3]
        # 只给第一组的三个成员行情，且故意让名单里排后面的成员涨得最多
        quotes = {first: _quote(1.0), second: _quote(-2.0), third: _quote(3.0)}
        self.expected_leaders = [third, first, second]
        self.svc._read_latest_raw_quotes = lambda: (quotes, "2026-12-11T21:00:00Z")
        self.svc._load_ohlcv_archive_index = lambda: {}
        self.sectors = {s["id"]: s for s in self.svc.get_market_statistics()["sectors"]}

    def test_group_without_quotes_has_no_reading(self) -> None:
        empty = [s for s in self.sectors.values() if s["id"] != self.group_id]
        self.assertTrue(empty)
        for sector in empty:
            self.assertEqual(sector["sample_count"], 0)
            self.assertIsNone(sector["return_pct"])
            self.assertIsNone(sector["advancers_pct"])
            self.assertIsNone(sector["is_up"])
            self.assertEqual(sector["return_formatted"], "暂无行情")
            self.assertEqual(sector["top_driver_tickers"], [])

    def test_group_with_quotes_lists_real_leaders_and_sorts_first(self) -> None:
        sector = self.sectors[self.group_id]
        self.assertEqual(sector["sample_count"], 3)
        self.assertEqual(sector["top_driver_tickers"], self.expected_leaders)
        self.assertEqual(sector["return_pct"], 0.67)
        self.assertEqual(sector["advancers_pct"], 66.7)
        self.assertEqual(sector["strength_rank"], 1)  # 有行情的组排在没有行情的组前面

    def test_group_list_lives_in_config_only(self) -> None:
        source = Path(stats_module.__file__).read_text(encoding="utf-8")
        members = {m for g in stats_module.load_watch_groups() for m in g["members"]}
        self.assertGreater(len(members), 30)
        self.assertNotIn("sector_specs", source)
        for name in (g["name"] for g in stats_module.load_watch_groups()):
            self.assertNotIn(name, source)


class TestScreeningFunnelAndRegimeFacts(unittest.TestCase):
    def setUp(self) -> None:
        self.svc = WatersourceTerminalService(PROJECT_ROOT)

    def test_funnel_says_whether_a_screening_result_exists(self) -> None:
        funnel = self.svc.get_market_statistics()["sepa_funnel"]
        result_file = self.svc.data_dir / "screening" / "qualified_candidates.json"
        self.assertEqual(funnel["screened"], result_file.is_file() and result_file.stat().st_size > 2)

    def test_regime_strip_repeats_the_synthesis_and_admits_missing_history(self) -> None:
        synthesis = {"overall_stance_zh": "结论甲", "stance_short_zh": "短名", "regime_code": "NORMAL",
                     "stance_tone": "good", "executive_thesis_zh": "说明乙"}
        stats = {
            "advance_decline": {"us": {"ad_ratio": 1.2, "median_return_pct": "+0.10%"}, "jp": {"ad_ratio": None}},
            "ma_penetration": {"high_low": {"net_expansion": 0, "status_code": "NO_DATA"}},
        }
        regime = self.svc._build_market_regime(stats, holistic_synthesis=synthesis)
        self.assertEqual(
            (regime["regime_title"], regime["regime_status_zh"], regime["regime_status"], regime["regime_tone"]),
            ("结论甲", "短名", "NORMAL", "good"),
        )
        self.assertEqual(regime["strategy_guidance"], "说明乙")
        self.assertEqual(regime["net_highs_52w"], "暂无")   # 历史不足不写成“净差为零”
        self.assertEqual(regime["adr_jp"], "暂无")
        self.assertIn("1.2", regime["adr_us"])

    def test_recent_major_news_is_counted_over_the_whole_store(self) -> None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        original = self.svc._read_radar_events_and_cycles

        def fake(**kwargs):
            radar = original(**kwargs)
            # 近七天计数在整个消息库里数（不带等级筛选），按事件本身等级 market_severity 计
            if kwargs.get("severity") is None and int(kwargs.get("limit") or 0) >= 100000:
                radar = {**radar, "events": [{"severity": "P0", "market_severity": "P1", "published_at_iso": today}] * 20}
            # 消息库当天有采集，不算过期
            return {**radar, "cycles": [{"cycle_timestamp": today}],
                    "total_events": max(int(radar.get("total_events") or 0), 20)}

        self.svc._read_radar_events_and_cycles = fake
        synthesis = self.svc._build_dashboard_summary_uncached(state_key="test")["data"]["holistic_synthesis"]
        pillar = next(p for p in synthesis["pillars"] if p["id"] == "event_radar")
        # 首页只取回几条最新消息；近七天的重大消息要在整个消息库里数
        self.assertIn("次高级别 20 条", pillar["summary_zh"])

    def test_status_entry_no_longer_dispatches_tasks(self) -> None:
        code, body = self.svc.ensure_daily_full_market_analysis(force=True)
        self.assertEqual((code, body["error"]["code"]), (409, "MODE_RETIRED"))
        code, body = self.svc.ensure_daily_full_market_analysis()
        self.assertEqual(code, 200)
        self.assertNotIn("run_ids", body["data"])
        self.assertNotIn("triggered", body["data"])
        source = (PROJECT_ROOT / "financial_reporting" / "terminal_mixins" / "pipeline_mixin.py").read_text(encoding="utf-8")
        start = source.index("def ensure_daily_full_market_analysis")
        body_text = source[start:source.index("\n    def ", start + 10)]
        self.assertNotIn("scheduler.submit", body_text)
        self.assertNotIn('"US_DAILY"', body_text)


class TestDashboardPageCarriesNoClaimsOfItsOwn(unittest.TestCase):
    """页面组件里不出现写死的覆盖数量、行业分类口径、内部代号与已撤掉的操作。"""

    BANNED = ("10,000+", "4,400+", "GICS", "VAR_TAIL_RISK", "置信分", "路由模型", "强制重扫", "即时抽取", "样本标的")

    def test_no_hard_coded_claims(self) -> None:
        files = [p for p in DASHBOARD_DIR.glob("*.tsx")] + [PROJECT_ROOT / "web" / "src" / "components" / "DashboardTab.tsx"]
        self.assertGreater(len(files), 8)
        for path in files:
            text = path.read_text(encoding="utf-8")
            for phrase in self.BANNED:
                self.assertNotIn(phrase, text, f"{path.name} 里出现了 {phrase}")



class TestOldDailyHistoryIsNotCompared(unittest.TestCase):
    """日线过旧时，不拿它算均线、涨幅、参考价去和当前价格比较。"""

    def test_recency_rule(self) -> None:
        from datetime import date
        from financial_reporting.market_regime_rules import daily_history_is_current, load_regime_rules, validate_regime_rules

        rules = load_regime_rules()
        limit = rules["daily_history_max_age_days"]
        today = date(2026, 12, 13)
        self.assertTrue(daily_history_is_current(rules, "2026-12-11", today))
        self.assertTrue(daily_history_is_current(rules, date.fromordinal(today.toordinal() - limit).isoformat(), today))
        self.assertFalse(daily_history_is_current(rules, date.fromordinal(today.toordinal() - limit - 1).isoformat(), today))
        self.assertFalse(daily_history_is_current(rules, "2024-12-31", today))
        self.assertFalse(daily_history_is_current(rules, None, today))
        self.assertFalse(daily_history_is_current(rules, "不是日期", today))
        with self.assertRaises(ValueError):
            validate_regime_rules({**rules, "daily_history_max_age_days": 0})

    def test_benchmark_rows_leave_trend_readings_empty(self) -> None:
        svc = WatersourceTerminalService(PROJECT_ROOT)
        rows = svc.get_dashboard_summary()["data"]["macro_multi_assets"]
        self.assertTrue(rows)
        for row in rows:
            if not row["daily_history_current"]:
                self.assertIsNone(row["momentum_20d_pct"], row["ticker"])
                self.assertIsNone(row["above_ma50"], row["ticker"])

    def test_watchlist_rows_leave_trend_readings_empty(self) -> None:
        svc = WatersourceTerminalService(PROJECT_ROOT)
        data = svc.get_watchlist_monitor(["NVDA", "AAPL", "MSFT", "8035", "7203", "SPY", "QQQ"])["data"]
        rows = data.get("rows") or data.get("items") or data
        self.assertTrue(rows)
        for row in rows:
            if not row["daily_history_current"]:
                for key in ("ma50", "above_ma50", "vol_ratio"):
                    self.assertIsNone(row[key], (row["ticker"], key))
                if row["pivot_basis"] != "screening":
                    self.assertIsNone(row["pivot_price"], row["ticker"])
                if row["daily_history_as_of"]:
                    self.assertEqual(row["sparkline_data"], [], row["ticker"])

    def test_watchlist_card_says_when_history_is_old(self) -> None:
        text = (DASHBOARD_DIR / "WatchlistMonitorCard.tsx").read_text(encoding="utf-8")
        self.assertIn("日线止于", text)
        self.assertIn("daily_history_current === false", text)


class TestRiskDisciplineMatchesTheStopActuallyUsed(unittest.TestCase):
    """风险纪律的文字必须与仓位测算实际使用的跟踪止损参数一致。"""

    def test_text_carries_the_engine_parameters(self) -> None:
        from financial_core.engines.forensics_and_trailing_exit_engine import ForensicsAndTrailingExitEngine
        from financial_reporting.market_regime_rules import load_regime_rules

        stop = ForensicsAndTrailingExitEngine()
        text = load_regime_rules()["risk_discipline"]
        self.assertIn(f"近 {stop.chandelier_period} 个交易日", text)
        self.assertIn(f"{stop.chandelier_atr_mult:g} 倍", text)
        self.assertNotIn("{", text)

    def test_callers_do_not_carry_their_own_stop_parameters(self) -> None:
        for rel in ("financial_reporting/watersource_terminal_service.py", "financial_core/engines/trade_execution_engine.py"):
            self.assertNotIn("chandelier_atr_mult=", (PROJECT_ROOT / rel).read_text(encoding="utf-8"), rel)


class TestNoDirectionWithoutAChange(unittest.TestCase):
    """没有涨跌读数的指数与资产不带涨跌方向，页面不给它着红或着蓝。"""

    def test_rows_without_change_have_no_direction(self) -> None:
        data = WatersourceTerminalService(PROJECT_ROOT).get_dashboard_summary()["data"]
        for row in data["benchmark_indices"]:
            if row["change_pct"] == "—":
                self.assertIsNone(row["is_up"], row["ticker"])
            else:
                self.assertEqual(row["is_up"], not row["change_pct"].startswith("-"), row["ticker"])
        for row in data["macro_multi_assets"]:
            if row["change_pct"] is None:
                self.assertIsNone(row["is_up"], row["ticker"])
            else:
                self.assertEqual(row["is_up"], row["change_pct"] >= 0, row["ticker"])

    def test_page_handles_missing_direction(self) -> None:
        text = (PROJECT_ROOT / "web/src/components/dashboard/MacroCompassCard.tsx").read_text(encoding="utf-8")
        self.assertNotIn("is_up ?? true", text)
        # 方向统一由 directionFromFlag 判断：没有涨跌读数（is_up 为空）时返回 null，不着涨跌色
        self.assertIn("directionFromFlag(idx.is_up", text)
        fmt = (PROJECT_ROOT / "web/src/utils/format.ts").read_text(encoding="utf-8")
        self.assertRegex(fmt, r"export function directionFromFlag[\s\S]{0,400}isUp === null")


if __name__ == "__main__":
    unittest.main()
