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
from finance_tools.governance_and_pipeline.data_readiness_tracker import DataReadinessTracker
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


class TestLatestSession(unittest.TestCase):
    """“此刻最近一个有行情的时刻”由日历推出：休市日、提前收盘日、节后开盘前都取对交易日。"""

    @staticmethod
    def _latest(market: str, text: str):
        return QuoteFreshnessGateway.resolve_latest_market_session(market, _local(market, text))

    def test_holiday_points_to_the_last_completed_day(self):
        # 此前只认周末：圣诞节白天答“盘中、交易日 12-25”。12-24 是提前收盘日，收盘时刻 13:00
        info = self._latest("US", "2026-12-25T10:00")
        self.assertEqual((info.trading_date, info.session_status), ("2026-12-24", "previous_close_baseline"))
        self.assertEqual(info.timestamp_iso, "2026-12-24T18:00:00Z")
        info = self._latest("JP", "2026-12-31T10:00")
        self.assertEqual((info.trading_date, info.session_status), ("2026-12-30", "previous_close_baseline"))
        self.assertEqual(info.timestamp_iso, "2026-12-30T06:30:00Z")

    def test_morning_after_a_holiday_skips_the_holiday(self):
        # 此前按“周一退三天、其余退一天”：节后开盘前会把休市日当成应有交易日
        for market, moment, expected in (
            ("US", "2026-11-27T08:00", "2026-11-25"),   # 感恩节次日
            ("US", "2026-04-06T08:00", "2026-04-02"),   # 耶稣受难日后的周一
            ("JP", "2027-01-04T07:30", "2026-12-30"),   # 新年首个交易日开盘前
            ("JP", "2026-11-24T08:30", "2026-11-20"),   # 勤労感謝の日（周一）之后
        ):
            with self.subTest(market=market, moment=moment):
                self.assertEqual(self._latest(market, moment).trading_date, expected)

    def test_early_close_day_is_after_hours_once_closed(self):
        # 此前收盘时刻写死 16:00：提前收盘日 13:00 之后仍答“盘中”
        info = self._latest("US", "2026-12-24T14:00")
        self.assertEqual((info.trading_date, info.session_status), ("2026-12-24", "after_hours"))

    def test_regular_day(self):
        for market, moment, expected in (
            ("US", "2026-12-15T03:00", ("2026-12-14", "previous_close_baseline")),
            ("US", "2026-12-15T08:00", ("2026-12-14", "previous_close_baseline")),  # 盘前仍以上一收盘为基准
            ("US", "2026-12-15T10:00", ("2026-12-15", "regular_trading")),
            ("US", "2026-12-15T17:00", ("2026-12-15", "after_hours")),
            ("US", "2026-12-15T21:00", ("2026-12-15", "previous_close_baseline")),
            ("US", "2026-12-19T10:00", ("2026-12-18", "previous_close_baseline")),  # 周六
            ("US", "2026-12-21T08:00", ("2026-12-18", "previous_close_baseline")),  # 周一开盘前
            ("JP", "2026-12-15T12:00", ("2026-12-15", "lunch_break")),
            ("JP", "2026-12-15T16:00", ("2026-12-15", "after_hours")),
            ("JP", "2026-12-15T18:00", ("2026-12-15", "previous_close_baseline")),
        ):
            with self.subTest(market=market, moment=moment):
                info = self._latest(market, moment)
                self.assertEqual((info.trading_date, info.session_status), expected)

    def test_baseline_timestamp_is_that_days_close(self):
        self.assertEqual(self._latest("US", "2026-12-15T21:00").timestamp_iso, "2026-12-15T21:00:00Z")   # 16:00 EST
        self.assertEqual(self._latest("US", "2026-07-01T08:00").timestamp_iso, "2026-06-30T20:00:00Z")   # 16:00 EDT
        self.assertEqual(self._latest("JP", "2026-12-15T18:00").timestamp_iso, "2026-12-15T06:30:00Z")   # 15:30 JST
        self.assertIn("前收盘基准", self._latest("JP", "2026-12-15T18:00").formatted_label)

    def test_calendar_answer_carries_both_days(self):
        status = ExchangeCalendarEngine.get_session_status("US", _local("US", "2026-12-15T10:00"))
        self.assertEqual((status.target_trading_day, status.latest_session_day, status.in_session_now),
                         ("2026-12-14", "2026-12-15", True))
        status = ExchangeCalendarEngine.get_session_status("US", _local("US", "2026-12-25T10:00"))
        self.assertEqual((status.target_trading_day, status.latest_session_day, status.in_session_now),
                         ("2026-12-24", "2026-12-24", False))

    def test_session_close_follows_early_close(self):
        self.assertEqual(ExchangeCalendarEngine.session_close("US", "2026-12-24").strftime("%H:%M %Z"), "13:00 EST")
        self.assertEqual(ExchangeCalendarEngine.session_close("US", "2026-07-01").strftime("%H:%M %Z"), "16:00 EDT")
        self.assertEqual(ExchangeCalendarEngine.session_close("JP", "2026-12-15").strftime("%H:%M %Z"), "15:30 JST")

    def test_latest_session_code_holds_no_clock_times(self):
        # 不再自己按钟点、星期几推算：这些都由日历作答
        source = inspect.getsource(QuoteFreshnessGateway.resolve_latest_market_session)
        code = "\n".join(line.split("#")[0] for line in source.split('"""')[-1].splitlines())
        self.assertNotRegex(code, r"hour|minute|weekday|days_back")


class TestReadinessOnClosedDays(unittest.TestCase):
    """完备度的“此刻应有的最新交易日”：休市日不应把所有股票判成落后。"""

    def test_holiday_does_not_mark_everything_as_lagging(self):
        # 圣诞节 10:00 美东；股票的最新报价是 12-24 的收盘（13:00 EST = 18:00Z）
        newest = {"AAPL": datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc),
                  "NVDA": datetime(2026, 12, 23, 21, 0, tzinfo=timezone.utc)}
        us = DataReadinessTracker._summarize_markets(newest, _local("US", "2026-12-25T10:00"))["US"]
        self.assertEqual(us["expected_trading_date"], "2026-12-24")
        self.assertTrue(us["is_current"])
        self.assertEqual((us["completed"], us["lagging"]), (["AAPL"], ["NVDA"]))

    def test_morning_after_holiday_expects_the_last_trading_day(self):
        newest = {"7203": datetime(2026, 12, 30, 6, 30, tzinfo=timezone.utc)}
        jp = DataReadinessTracker._summarize_markets(newest, _local("JP", "2027-01-04T07:30"))["JP"]
        self.assertEqual(jp["expected_trading_date"], "2026-12-30")
        self.assertEqual(jp["lagging"], [])


class TestBriefingQuoteTimes(unittest.TestCase):
    """每日研报的行情时间由日历给出：盘中取此刻，其余取最近一个交易日的收盘时刻。"""

    @staticmethod
    def _times(report_date: str, now_local_ny: str) -> dict:
        from scripts.run_daily_briefing_and_deep_dossiers_pipeline import briefing_quote_times
        return briefing_quote_times(report_date, _local("US", now_local_ny).astimezone(timezone.utc))

    def test_during_us_trading_the_quote_time_is_now(self):
        # 此前美股一律写成当天“16:00 EST”：盘中时那是未来时刻，会被时效门禁当作未来行情拦下
        times = self._times("2026-12-15", "2026-12-15T10:00")
        self.assertEqual(times["us_label_status"], "2026-12-15 10:00 EST 盘中")
        self.assertEqual(times["jp_label_status"], "2026-12-15 15:30 JST 收盘基准")

    def test_outside_trading_the_quote_time_is_the_close(self):
        times = self._times("2026-12-15", "2026-12-15T17:30")          # 美股盘后
        self.assertEqual(times["us_label_status"], "2026-12-15 16:00 EST 收盘基准")
        times = self._times("2026-12-25", "2026-12-25T10:00")          # 圣诞节：上一交易日 13:00 提前收盘
        self.assertEqual(times["us_label_status"], "2026-12-24 13:00 EST 收盘基准")

    def test_jp_lunch_break(self):
        times = self._times("2026-12-16", "2026-12-15T22:00")          # 东京 12-16 12:00
        self.assertEqual(times["jp_label_status"], "2026-12-16 12:00 JST 午间休市")

    def test_past_report_day_uses_that_days_closes(self):
        times = self._times("2026-07-01", "2026-12-15T10:00")          # 夏令时：此前写死“16:00 EST”与 21:00 UTC
        self.assertEqual(times["current_time_iso"], "2026-07-01T20:00:00Z")
        self.assertEqual(times["us_quote_ts"], "2026-07-01 16:00 EDT")
        self.assertEqual(times["jp_quote_ts"], "2026-07-01 15:30 JST")
        times = self._times("2026-12-24", "2026-12-28T10:00")          # 提前收盘日
        self.assertEqual(times["us_quote_ts"], "2026-12-24 13:00 EST")

    def test_every_time_passes_the_freshness_gate(self):
        for report_date, now in (("2026-12-15", "2026-12-15T10:00"), ("2026-12-15", "2026-12-15T17:30"),
                                 ("2026-12-16", "2026-12-15T22:00"), ("2026-12-25", "2026-12-25T10:00"),
                                 ("2026-07-01", "2026-12-15T10:00"), ("2026-12-24", "2026-12-28T10:00")):
            times = self._times(report_date, now)
            for market in ("US", "JP"):
                with self.subTest(report_date=report_date, now=now, market=market):
                    result = QuoteFreshnessGateway.verify_quote(
                        100.0, "$", times[f"{market.lower()}_quote_ts"], market=market,
                        current_time_iso=times["current_time_iso"],
                    )
                    self.assertTrue(result.is_valid, result.message)

    def test_briefing_code_holds_no_clock_times(self):
        from scripts import run_daily_briefing_and_deep_dossiers_pipeline as pipeline
        source = inspect.getsource(pipeline.briefing_quote_times) + inspect.getsource(pipeline.main)
        for literal in ("16:00", "15:30", "11:30", ".hour", "T21:00"):
            self.assertNotIn(literal, source)


class TestDialogueGatewaySessions(unittest.TestCase):
    """对话入口的报价核验：时段由日历判断，不再自带钟点表和节假日名单。"""

    @staticmethod
    def _snapshot(ticker: str, market: str, quote_local: str, now_local: str):
        from skill_gateway.freshness import QuoteFreshnessVerifier
        return QuoteFreshnessVerifier.verify_and_build_snapshot(
            ticker=ticker, price=100.0, quote_timestamp_str=_local(market, quote_local).isoformat(),
            market_session="regular_trading", market_hint=market, clock_override=_local(market, now_local),
        )

    def test_thanksgiving_is_closed(self):
        # 自带的节假日名单只有四个固定日期，没有感恩节：此前这一天 10:00 的报价算实时行情
        snap = self._snapshot("NVDA", "US", "2026-11-26T10:00", "2026-11-26T10:05")
        self.assertEqual((snap.freshness_grade, snap.is_live), ("PREVIOUS_CLOSE", False))
        self.assertIn("假期休市", snap.session_notice)

    def test_live_quote_inside_the_same_session(self):
        snap = self._snapshot("NVDA", "US", "2026-12-15T10:00", "2026-12-15T10:05")
        self.assertEqual((snap.freshness_grade, snap.market_session), ("LIVE_REALTIME", "regular_trading"))
        snap = self._snapshot("NVDA", "US", "2026-12-15T10:00", "2026-12-15T11:00")
        self.assertEqual(snap.freshness_grade, "DELAYED_QUOTE")

    def test_close_price_seen_after_the_close_is_the_baseline(self):
        # 收盘整点的报价属于盘中；收盘后看到的是当日收盘价，不是“延迟了几百分钟的盘中行情”
        for ticker, market, quote, now in (
            ("NVDA", "US", "2026-12-15T16:00", "2026-12-15T16:10"),
            ("NVDA", "US", "2026-12-15T16:00", "2026-12-15T21:00"),
            ("7203", "JP", "2026-12-15T15:30", "2026-12-15T15:45"),
            ("NVDA", "US", "2026-12-24T13:00", "2026-12-24T13:20"),   # 提前收盘日
        ):
            with self.subTest(market=market, quote=quote, now=now):
                snap = self._snapshot(ticker, market, quote, now)
                self.assertEqual((snap.freshness_grade, snap.is_live), ("PREVIOUS_CLOSE", False))
                self.assertIn("前收盘基准", snap.display_badge)

    def test_lunch_break_is_not_a_trading_session(self):
        snap = self._snapshot("7203", "JP", "2026-12-15T11:25", "2026-12-15T11:45")
        self.assertEqual(snap.freshness_grade, "PREVIOUS_CLOSE")

    def test_winter_pre_market(self):
        snap = self._snapshot("NVDA", "US", "2026-12-15T08:00", "2026-12-15T08:05")
        self.assertEqual((snap.freshness_grade, snap.market_session), ("LIVE_REALTIME", "pre_market"))

    def test_dialogue_gateway_holds_no_clock_times(self):
        from skill_gateway.freshness import QuoteFreshnessVerifier
        source = inspect.getsource(QuoteFreshnessVerifier.get_actual_market_session)
        code = "\n".join(line.split("#")[0] for line in source.split('"""')[-1].splitlines())
        self.assertNotRegex(code, r"\d")
        self.assertFalse(hasattr(QuoteFreshnessVerifier, "MARKET_TIMEZONES"))


class TestNewsPollingSessions(unittest.TestCase):
    """消息巡检的频率档位：时段由日历判断，冬令时不再差一小时。"""

    @staticmethod
    def _session(now_local_ny: str, config=None):
        from finance_tools.events_and_verification.event_radar_collector import EventRadarCollector
        collector = EventRadarCollector.__new__(EventRadarCollector)
        collector.config = config or {}
        return collector.determine_trading_session(_local("US", now_local_ny).astimezone(timezone.utc))

    def test_winter_hours(self):
        # 此前时差写死夏令时：冬令时 15:30 被当成盘后、08:45 被当成盘中
        self.assertEqual(self._session("2026-12-15T15:30"), ("regular_market", 15))
        self.assertEqual(self._session("2026-12-15T08:45"), ("pre_market", 5))
        self.assertEqual(self._session("2026-12-15T19:30"), ("after_hours", 30))
        self.assertEqual(self._session("2026-12-15T03:30"), ("market_closed", 60))

    def test_summer_hours(self):
        self.assertEqual(self._session("2026-07-01T15:30"), ("regular_market", 15))
        self.assertEqual(self._session("2026-07-01T08:45"), ("pre_market", 5))

    def test_holiday_weekend_and_early_close(self):
        self.assertEqual(self._session("2026-12-25T10:00")[0], "market_closed")
        self.assertEqual(self._session("2026-12-19T10:00")[0], "market_closed")
        self.assertEqual(self._session("2026-12-24T14:00")[0], "after_hours")   # 13:00 已提前收盘

    def test_interval_comes_from_config(self):
        config = {"scheduler": {"polling_intervals_minutes": {"regular_market": 7}}}
        self.assertEqual(self._session("2026-12-15T10:00", config), ("regular_market", 7))

    def test_polling_code_holds_no_clock_times(self):
        from finance_tools.events_and_verification.event_radar_collector import EventRadarCollector
        source = inspect.getsource(EventRadarCollector.determine_trading_session)
        # 不再自己取小时、分钟、星期几来推算（配置键名 polling_intervals_minutes 不算）
        self.assertNotRegex(source, r"\.hour|\.minute\b|weekday|edt_")


class TestArchiveDoesNotGuessSessions(unittest.TestCase):
    """行情归档不再按世界时小时数猜时段来改滞后门槛：允许的最长滞后由门禁按日历决定。"""

    def test_archive_leaves_the_staleness_limit_to_the_gateway(self):
        from finance_tools.governance_and_pipeline.market_quote_verifier import MarketQuoteVerifier
        source = inspect.getsource(MarketQuoteVerifier.archive_verified_quote)
        for word in ("inspect_session", "max_staleness_hours", "is_weekend"):
            self.assertNotIn(word, source)

    def test_gateway_allows_the_last_close_across_a_long_holiday(self):
        # 日股 12-30 收盘价在 2027-01-04 开盘前（约 112 小时后）仍是最近一个交易日的收盘
        result = QuoteFreshnessGateway.verify_quote(
            1000.0, "¥", "2026-12-30T06:30:00Z", market="JP",
            current_time_iso=_local("JP", "2027-01-04T08:00").astimezone(timezone.utc).isoformat(),
        )
        self.assertTrue(result.is_valid, result.message)
        self.assertEqual(result.session_status, "previous_close_baseline")

    def test_gateway_still_blocks_an_older_close(self):
        # 更早一个交易日（12-29）的收盘价在同一时刻已不是最近的收盘，按 24 小时门槛拦下
        result = QuoteFreshnessGateway.verify_quote(
            1000.0, "¥", "2026-12-29T06:30:00Z", market="JP",
            current_time_iso=_local("JP", "2027-01-04T08:00").astimezone(timezone.utc).isoformat(),
        )
        self.assertFalse(result.is_valid)


class TestSchedulerWindowAndTimezones(unittest.TestCase):
    """调度器的开盘前采集窗口、行情标签与表格采集器用的时区，都取自交易所日历。"""

    def test_collection_window_ends_at_the_open(self):
        from scripts._scheduler_config import DAILY_COLLECT_WINDOW_START, MARKET_SESSIONS
        self.assertEqual(set(MARKET_SESSIONS), set(DAILY_COLLECT_WINDOW_START))
        for market, (zone, start, end) in MARKET_SESSIONS.items():
            with self.subTest(market=market):
                self.assertEqual(end, ExchangeCalendarEngine.regular_open_clock(market))
                self.assertEqual(str(zone), ExchangeCalendarEngine.market_hours(market)["timezone"])
                self.assertEqual(start, DAILY_COLLECT_WINDOW_START[market])
                self.assertLess(start, end)

    def test_daily_collection_is_due_only_before_the_open_on_trading_days(self):
        from scripts._scheduler_config import due_slots

        def due(market: str, local_text: str) -> bool:
            return f"{market}_DAILY" in dict(due_slots(_local(market, local_text)))

        self.assertTrue(due("US", "2026-12-15T08:00"))
        self.assertTrue(due("US", "2026-12-15T09:29"))
        self.assertFalse(due("US", "2026-12-15T07:59"))
        self.assertFalse(due("US", "2026-12-15T09:30"))    # 开盘即止
        self.assertFalse(due("US", "2026-12-25T08:30"))    # 圣诞节
        self.assertTrue(due("JP", "2027-01-04T07:30"))     # 年初第一个交易日
        self.assertFalse(due("JP", "2026-12-31T08:00"))    # 年末休业日

    def test_task_description_states_the_same_window(self):
        # 任务清单里给人看的排程说明是一句话，写着窗口的起止时刻；它要与实际窗口一致
        from financial_reporting.task_registry import load_task_registry
        from scripts._scheduler_config import MARKET_SESSIONS
        registry = load_task_registry()
        for market, (_zone, start, end) in MARKET_SESSIONS.items():
            with self.subTest(market=market):
                window = f"{start // 100:02d}:{start % 100:02d}–{end // 100:02d}:{end % 100:02d}"
                self.assertIn(window, registry.get(f"{market}_DAILY").schedule)

    def test_every_market_names_its_timezone(self):
        for market, hours in load_market_sessions()["markets"].items():
            with self.subTest(market=market):
                self.assertTrue(hours["name_zh"] and hours["timezone_zh"])
                ZoneInfo(hours["timezone"])

    def test_quote_label_timezone_comes_from_the_calendar(self):
        from financial_reporting.quote_freshness_label import freshness_label
        labels = load_freshness_labels()
        self.assertNotIn("market_timezones", labels)
        self.assertEqual(freshness_label("FRESH", "2026-12-15T15:00:00Z", "US", labels)["text_zh"],
                         "盘中 · 2026-12-15 10:00 美东时间")
        self.assertEqual(freshness_label("FRESH", "2026-12-15T01:00:00Z", "JP", labels)["text_zh"],
                         "盘中 · 2026-12-15 10:00 东京时间")

    def test_sheet_time_without_zone_is_read_as_exchange_local_time(self):
        from finance_tools.governance_and_pipeline import concurrent_sheets_quote_collector as collector
        source = inspect.getsource(collector)
        self.assertNotIn("timedelta(hours=-5)", source)    # 此前时区库不可用时退回固定的冬令时时差
        self.assertNotIn('ZoneInfo("', source)


class TestStalenessLimitFollowsTheCalendar(unittest.TestCase):
    """允许的最长滞后只按日历决定：来自最近一个已收盘交易日的报价放宽，其余 24 小时。"""

    @staticmethod
    def _check(market: str, quote_local: str, now_local: str):
        return QuoteFreshnessGateway.verify_quote(
            100.0, "$" if market == "US" else "¥",
            _local(market, quote_local).astimezone(timezone.utc).isoformat(), market=market,
            current_time_iso=_local(market, now_local).astimezone(timezone.utc).isoformat(),
        )

    def test_last_close_stays_valid_over_weekends_and_holidays(self):
        for market, quote, now in (
            ("US", "2026-12-11T16:00", "2026-12-12T12:00"),    # 周五收盘价，周六看
            ("US", "2026-12-11T16:00", "2026-12-14T08:30"),    # 周五收盘价，周一开盘前看
            ("US", "2026-11-25T16:00", "2026-11-26T12:00"),    # 感恩节看周三收盘价
            ("JP", "2026-12-30T15:30", "2027-01-03T12:00"),    # 年末年始连休
        ):
            with self.subTest(market=market, quote=quote, now=now):
                result = self._check(market, quote, now)
                self.assertTrue(result.is_valid, result.message)
                self.assertEqual(result.session_status, "previous_close_baseline")

    def test_quote_older_than_the_last_close_is_blocked(self):
        self.assertFalse(self._check("US", "2026-12-10T16:00", "2026-12-12T12:00").is_valid)   # 周四收盘价，周六看
        self.assertFalse(self._check("US", "2026-12-14T16:00", "2026-12-16T10:00").is_valid)   # 周中隔了一个交易日

    def test_limit_rule_reads_no_clock(self):
        source = inspect.getsource(QuoteFreshnessGateway.verify_quote)
        self.assertNotRegex(source, r"\.hour\b|\.minute\b|weekday")


class TestClockLiteralGuard(unittest.TestCase):
    """架构巡检第五项：日历之外出现钟点写法即报出。"""

    @staticmethod
    def _gate():
        import importlib
        import os
        from unittest.mock import patch
        # 巡检脚本被直接运行时会换用项目自带的解释器重跑；作为模块引入时跳过这一步
        with patch.dict(os.environ, {"_VENV_BOOTSTRAPPED": "1"}):
            return importlib.import_module("scripts.verify_architecture_integrity")

    def test_project_holds_session_times_in_one_place(self):
        self.assertEqual(self._gate().check_session_times_single_source(), [])

    def test_guard_catches_a_private_clock_table(self):
        from scripts.test_support.fixtures import project_temp
        gate = self._gate()
        root = project_temp(self, "clock_guard_")
        for top in gate.CLOCK_SCAN_DIRS:
            (root / top).mkdir()
        samples = {
            "financial_core/a.py": "if 570 <= minutes < 960:\n    pass\n",
            "finance_tools/b.py": "if now.hour >= 16:\n    pass\n",
            "financial_reporting/c.py": "clock = local.hour * 100 + local.minute\n",
            "skill_gateway/d.py": "close = moment.replace(hour=16, minute=0)\n",
            "data_ingestion/e.py": "CLOSE = time(15, 30)\n",
            "scripts/f.py": "open_clock = 930\n",
        }
        clean = {
            "financial_core/ok.py": "hours = 24.0\nif delay_hours > 24:\n    pass\n# if now.hour >= 16: 注释里的写法不算\n",
            "scripts/test_x.py": "if now.hour >= 16:\n    pass\n",    # 测试文件不扫
        }
        for rel, text in {**samples, **clean}.items():
            (root / rel).write_text(text, encoding="utf-8")
        self.assertEqual(sorted(gate.find_clock_literals(root)), sorted(samples))


if __name__ == "__main__":
    unittest.main()
