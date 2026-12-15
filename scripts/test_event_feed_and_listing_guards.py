# -*- coding: utf-8 -*-
"""消息库过期、大盘消息等级、优先股拦截三处修正（2026-12-14）。

- 消息库超过 event_levels.stale_after_days 天没更新时，大盘“重大消息冲击”不打分，不能当作“没有冲击”；
- 大盘消息计数只看事件本身等级（market_severity），不随个人自选股升级；
- 优先股、权证、单位、认购权不按普通股现金流估值，返回 422 并指向普通股；开关关闭时保持旧行为。
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.holistic_market_synthesis_engine import synthesize_holistic_market_thinking  # noqa: E402
from financial_reporting.market_regime_rules import load_regime_rules  # noqa: E402
from financial_reporting.terminal_mixins import valuation_mixin  # noqa: E402
from financial_reporting.terminal_mixins.event_mixin import TerminalEventMixin  # noqa: E402

RULES = load_regime_rules()


def _inputs(events_summary: dict) -> dict:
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
        "events_summary": events_summary,
    }


def _event_pillar(events_summary: dict) -> dict:
    result = synthesize_holistic_market_thinking(rules=RULES, **_inputs(events_summary))
    return next(p for p in result["pillars"] if p["id"] == "event_radar")


class TestStaleEventFeed(unittest.TestCase):
    def test_config_has_threshold(self) -> None:
        self.assertEqual(RULES["event_levels"]["stale_after_days"], 3)

    def test_stale_feed_is_not_scored_as_calm(self) -> None:
        summary = {"total_events": 40, "recent_7d_p0_count": 0, "recent_7d_p1_count": 0, "feed_age_days": 10}
        pillar = _event_pillar(summary)
        self.assertFalse(pillar["available"])
        self.assertIsNone(pillar["score"])

    def test_stale_feed_note_says_how_to_refresh(self) -> None:
        summary = {"total_events": 40, "recent_7d_p0_count": 0, "recent_7d_p1_count": 0, "feed_age_days": 23}
        text = str(_event_pillar(summary))
        self.assertIn("23 天没有更新", text)
        self.assertIn("采集最新消息", text)

    def test_fresh_feed_still_scored(self) -> None:
        summary = {"total_events": 40, "recent_7d_p0_count": 0, "recent_7d_p1_count": 0, "feed_age_days": 1}
        pillar = _event_pillar(summary)
        self.assertTrue(pillar["available"])
        self.assertIsNotNone(pillar["score"])

    def test_unknown_age_keeps_old_behaviour(self) -> None:
        pillar = _event_pillar({"total_events": 40, "recent_7d_p0_count": 0, "recent_7d_p1_count": 0})
        self.assertTrue(pillar["available"])

    def test_feed_age_from_cycle_or_latest_event(self) -> None:
        ten_days_ago = (datetime.now(timezone.utc) - timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
        age = TerminalEventMixin._event_feed_age_days({"cycles": [{"cycle_timestamp": ten_days_ago}], "events": []})
        self.assertAlmostEqual(age, 10.0, delta=0.1)
        age = TerminalEventMixin._event_feed_age_days({"cycles": [], "events": [{"published_at_iso": ten_days_ago}]})
        self.assertAlmostEqual(age, 10.0, delta=0.1)
        self.assertIsNone(TerminalEventMixin._event_feed_age_days({"cycles": [], "events": []}))
        self.assertEqual(TerminalEventMixin._event_stale_after_days(), 3.0)


class TestMarketSeverityIndependentOfWatchlist(unittest.TestCase):
    def test_every_event_carries_market_severity(self) -> None:
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        svc = WatersourceTerminalService(ROOT)
        if not (svc.data_dir / "ledger" / "event_radar.sqlite3").exists():
            self.skipTest("本地没有消息库")
        radar = svc._read_radar_events_and_cycles(limit=50)
        for ev in radar["events"]:
            self.assertIn(ev["market_severity"], ("P0", "P1", "P2", "P3"))
            # 2026-12-14 起每条消息另标对大盘的方向，近期冲击只数坏消息与方向不明的
            self.assertIn(ev["market_direction"], ("negative", "uncertain", "routine", "positive"))

    def test_shock_counts_only_bad_or_unclear_directions(self) -> None:
        self.assertEqual(RULES["event_levels"]["count_directions"], ["negative", "uncertain"])


class TestNonCommonSecuritiesBlocked(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        cls.svc = WatersourceTerminalService(ROOT)

    def test_preferred_returns_422_pointing_to_common(self) -> None:
        code, resp = self.svc.auto_calculate_company_valuation("BAC-PB")
        self.assertEqual(code, 422)
        self.assertEqual(resp["error"]["code"], "VALUATION_NOT_APPLICABLE_NON_COMMON")
        self.assertIn("优先股", resp["error"]["message"])
        self.assertIn("BAC", resp["error"]["message"])

    def test_switch_off_keeps_old_behaviour(self) -> None:
        real = valuation_mixin.load_valuation_params()
        params = {**real, "listing": {**real.get("listing", {}), "block_non_common_securities": False}}
        with patch.object(valuation_mixin, "load_valuation_params", return_value=params):
            code, resp = self.svc.auto_calculate_company_valuation("BAC-PB")
        self.assertNotEqual((resp.get("error") or {}).get("code"), "VALUATION_NOT_APPLICABLE_NON_COMMON")

    def test_common_stock_not_blocked(self) -> None:
        code, resp = self.svc.auto_calculate_company_valuation("BAC")
        self.assertNotEqual((resp.get("error") or {}).get("code"), "VALUATION_NOT_APPLICABLE_NON_COMMON")


if __name__ == "__main__":
    unittest.main()
