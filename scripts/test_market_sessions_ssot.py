# -*- coding: utf-8 -*-
"""交易时段统一口径回归：时刻只写在 config/market_sessions.json，由交易所日历作答。

打样范围（2026-12-15）：页头时段条与每条报价的时段标注都问日历，任一时刻两处说法一致。
全部为纯计算，不读项目数据、不访问网络。
"""

import inspect
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine, load_market_sessions
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from financial_reporting.quote_freshness_label import load_freshness_labels
from financial_reporting.terminal_mixins.dashboard_mixin import TerminalDashboardMixin

ROOT = Path(__file__).resolve().parents[1]
TRADING_PHASES = ("PRE_MARKET", "REGULAR_TRADING", "LUNCH_BREAK", "AFTER_HOURS")
ALL_PHASES = TRADING_PHASES + ("CLOSED_NIGHT", "CLOSED_WEEKEND", "CLOSED_HOLIDAY")


def _local(market: str, text: str) -> datetime:
    """交易所当地时间 "2026-12-15T09:30" → 带时区的时刻。"""
    return datetime.fromisoformat(text).replace(tzinfo=ExchangeCalendarEngine.get_market_tz(market))


def _phase(market: str, text: str) -> str:
    return ExchangeCalendarEngine.get_session_status(market, _local(market, text)).session_phase


def _header(now: datetime) -> dict:
    """页头时段条的数据（该方法不使用实例状态）。"""
    return TerminalDashboardMixin._build_trading_sessions(None, {}, now)


class TestSessionTable(unittest.TestCase):
    """配置表本身自洽。"""

    def test_each_market_has_ordered_times(self):
        for market, hours in load_market_sessions()["markets"].items():
            with self.subTest(market=market):
                ZoneInfo(hours["timezone"])
                self.assertLess(hours["pre_open"], hours["open"])
                self.assertLess(hours["open"], hours["close"])
                self.assertLess(hours["close"], hours["post_close"])
                if "lunch" in hours:
                    self.assertLess(hours["open"], hours["lunch"][0])
                    self.assertLess(hours["lunch"][0], hours["lunch"][1])
                    self.assertLess(hours["lunch"][1], hours["close"])
                if "early_close" in hours:
                    self.assertLess(hours["open"], hours["early_close"])
                    self.assertLess(hours["early_close"], hours["close"])

    def test_every_phase_has_a_name_and_a_tone(self):
        phases = load_market_sessions()["phases"]
        self.assertEqual(set(phases), set(ALL_PHASES))
        for phase, display in phases.items():
            self.assertTrue(display["label_zh"], phase)
            self.assertIn(display["tone"], ("good", "accent", "info"), phase)

    def test_unregistered_market_is_rejected(self):
        with self.assertRaises(ValueError):
            ExchangeCalendarEngine.market_hours("XX")
        self.assertFalse(ExchangeCalendarEngine.has_market("XX"))


class TestCalendarAnswers(unittest.TestCase):
    """日历对各时刻的回答（交易所当地时间）。"""

    def test_us_regular_day(self):
        for clock, expected in (
            ("03:59", "CLOSED_NIGHT"), ("04:00", "PRE_MARKET"), ("09:29", "PRE_MARKET"),
            ("09:30", "REGULAR_TRADING"), ("16:00", "REGULAR_TRADING"), ("16:01", "AFTER_HOURS"),
            ("20:00", "AFTER_HOURS"), ("20:01", "CLOSED_NIGHT"),
        ):
            with self.subTest(clock=clock):
                self.assertEqual(_phase("US", f"2026-12-15T{clock}"), expected)

    def test_jp_regular_day(self):
        for clock, expected in (
            ("07:59", "CLOSED_NIGHT"), ("08:00", "PRE_MARKET"), ("08:59", "PRE_MARKET"),
            ("09:00", "REGULAR_TRADING"), ("11:30", "REGULAR_TRADING"), ("11:31", "LUNCH_BREAK"),
            ("12:29", "LUNCH_BREAK"), ("12:30", "REGULAR_TRADING"), ("15:30", "REGULAR_TRADING"),
            ("15:31", "AFTER_HOURS"), ("17:00", "AFTER_HOURS"), ("17:01", "CLOSED_NIGHT"),
        ):
            with self.subTest(clock=clock):
                self.assertEqual(_phase("JP", f"2026-12-15T{clock}"), expected)

    def test_cn_regular_day(self):
        for clock, expected in (
            ("08:59", "CLOSED_NIGHT"), ("09:00", "PRE_MARKET"), ("09:30", "REGULAR_TRADING"),
            ("11:31", "LUNCH_BREAK"), ("13:00", "REGULAR_TRADING"), ("15:00", "REGULAR_TRADING"),
            ("15:01", "AFTER_HOURS"), ("15:31", "CLOSED_NIGHT"),
        ):
            with self.subTest(clock=clock):
                self.assertEqual(_phase("CN", f"2026-12-15T{clock}"), expected)

    def test_us_early_close_day_ends_at_one(self):
        # 2026-12-24：纽约证券交易所官网列出的提前收盘日，13:00 收盘
        self.assertEqual(_phase("US", "2026-12-24T13:00"), "REGULAR_TRADING")
        self.assertEqual(_phase("US", "2026-12-24T13:01"), "AFTER_HOURS")
        self.assertEqual(_phase("US", "2026-12-24T15:00"), "AFTER_HOURS")

    def test_holidays_and_weekends_have_no_session(self):
        for market, day in (("US", "2026-12-25"), ("US", "2026-11-26"), ("JP", "2026-12-31"), ("JP", "2026-11-23")):
            for clock in ("05:00", "10:00", "14:00", "16:30"):
                with self.subTest(market=market, day=day, clock=clock):
                    self.assertEqual(_phase(market, f"{day}T{clock}"), "CLOSED_HOLIDAY")
        for market in ("US", "JP"):
            self.assertEqual(_phase(market, "2026-12-19T10:00"), "CLOSED_WEEKEND")

    def test_close_clock_comes_from_the_table(self):
        from datetime import date
        self.assertEqual(ExchangeCalendarEngine.regular_close_clock("US", date(2026, 12, 15)), 1600)
        self.assertEqual(ExchangeCalendarEngine.regular_close_clock("US", date(2026, 12, 24)), 1300)
        self.assertEqual(ExchangeCalendarEngine.regular_close_clock("JP", date(2026, 12, 15)), 1530)
        self.assertEqual(ExchangeCalendarEngine.regular_close_clock("CN", date(2026, 12, 15)), 1500)


class TestHeaderAndQuoteLabelAgree(unittest.TestCase):
    """页头与行情标注问的是同一个日历：任一时刻说法一致。"""

    DAYS = (
        ("US", "2026-12-15"), ("US", "2026-07-01"), ("US", "2026-12-24"), ("US", "2026-12-25"),
        ("US", "2026-11-26"), ("US", "2026-12-19"),
        ("JP", "2026-12-15"), ("JP", "2026-12-31"), ("JP", "2027-01-04"), ("JP", "2026-12-19"),
    )

    def test_every_quarter_hour(self):
        for market, day in self.DAYS:
            start = _local(market, f"{day}T00:00")
            for step in range(96):
                moment = start + timedelta(minutes=15 * step)
                header = _header(moment)[market.lower()]["session_status"]
                label = QuoteFreshnessGateway._clock_session(moment, market)
                expected = "closed" if header.startswith("CLOSED") else header.lower()
                with self.subTest(market=market, moment=moment.isoformat()):
                    self.assertEqual(label, expected)

    def test_quote_sampled_on_a_holiday_is_not_intraday(self):
        # 圣诞节 10:00 美东：此前只按钟点判成“盘中”，现在由日历判为休市日
        result = QuoteFreshnessGateway.verify_quote(
            100.0, "$", "2026-12-25T15:00:00Z", market="US", current_time_iso="2026-12-25T15:05:00Z",
        )
        self.assertEqual(result.session_status, "previous_close_baseline")
        self.assertFalse(result.is_fresh_today)

    def test_quote_on_early_close_day_after_one_is_not_intraday(self):
        # 2026-12-24 13:00 收盘，13:30 取到的 13:00 收盘价是收盘基准
        result = QuoteFreshnessGateway.verify_quote(
            100.0, "$", "2026-12-24T18:00:00Z", market="US", current_time_iso="2026-12-24T18:30:00Z",
        )
        self.assertEqual(result.session_status, "previous_close_baseline")

    def test_quote_inside_session_keeps_its_session(self):
        result = QuoteFreshnessGateway.verify_quote(
            100.0, "$", "2026-12-15T15:00:00Z", market="US", current_time_iso="2026-12-15T15:05:00Z",
        )
        self.assertEqual(result.session_status, "regular_trading")

    def test_unregistered_market_has_no_session(self):
        moment = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
        self.assertEqual(QuoteFreshnessGateway._clock_session(moment, "XX"), "closed")


class TestHeaderPayload(unittest.TestCase):
    """页头时段条显示的内容。"""

    def test_jp_lunch_break_is_shown_as_lunch_break(self):
        # 此前页头的对照表漏了午休，午休时显示成“前收盘基准 (闭市)”
        jp = _header(_local("JP", "2026-12-15T12:00"))["jp"]
        self.assertEqual(jp["session_status"], "LUNCH_BREAK")
        self.assertEqual(jp["session_status_zh"], "午间休市")
        self.assertEqual(jp["status_tone"], "accent")
        self.assertFalse(jp["is_open"])

    def test_us_pre_market_starts_at_four(self):
        self.assertEqual(_header(_local("US", "2026-12-15T04:30"))["us"]["session_status_zh"], "盘前")
        self.assertEqual(_header(_local("US", "2026-12-15T03:30"))["us"]["session_status_zh"], "闭市")

    def test_open_market_is_marked_open(self):
        us = _header(_local("US", "2026-12-15T10:00"))["us"]
        self.assertTrue(us["is_open"])
        self.assertEqual((us["session_status_zh"], us["status_tone"]), ("盘中", "good"))
        self.assertEqual(us["timezone"], "America/New_York")

    def test_holiday_and_weekend_names(self):
        self.assertEqual(_header(_local("US", "2026-12-25T10:00"))["us"]["session_status_zh"], "假期休市")
        self.assertEqual(_header(_local("JP", "2026-12-19T10:00"))["jp"]["session_status_zh"], "周末休市")

    def test_note_uses_the_same_names(self):
        data = _header(_local("JP", "2026-12-15T12:00"))  # 东京午休，纽约前一晚 22:00
        self.assertIn("午间休市", data["benchmark_note"])
        self.assertIn("闭市", data["benchmark_note"])


class TestOneSourceOfNames(unittest.TestCase):
    """时段叫法：页头与行情时效标签用词一致；打样的两处代码里不再写时刻。"""

    def test_header_names_match_quote_label_names(self):
        phases = load_market_sessions()["phases"]
        labels = load_freshness_labels()
        for phase in TRADING_PHASES:
            status = labels["session_statuses"][phase.lower()]
            with self.subTest(phase=phase):
                self.assertEqual(labels["statuses"][status]["label_zh"], phases[phase]["label_zh"])

    def test_quote_label_code_holds_no_clock_times(self):
        source = inspect.getsource(QuoteFreshnessGateway._clock_session)
        code = "\n".join(line.split("#")[0] for line in source.split('"""')[-1].splitlines())
        self.assertNotRegex(code, r"\d")

    def test_header_code_holds_no_private_phase_table(self):
        source = inspect.getsource(TerminalDashboardMixin._build_trading_sessions)
        self.assertNotIn("phase_map", source)
        for word in ("盘前", "盘中", "盘后", "闭市", "休市"):
            self.assertNotIn(word, source.split('"""')[-1])

    def test_calendar_code_holds_no_clock_times(self):
        source = inspect.getsource(ExchangeCalendarEngine.get_session_status)
        code = "\n".join(line.split("#")[0] for line in source.split('"""')[-1].splitlines())
        # 100 是把“时:分”换成整数时用的乘数，不是时刻；除此之外不应出现三四位数字
        self.assertNotRegex(code, r"\b(?!100\b)\d{3,4}\b")


if __name__ == "__main__":
    unittest.main()
