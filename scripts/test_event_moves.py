# -*- coding: utf-8 -*-
"""财报前后两天通常涨跌多少：发布日登记表校验、事件日的取法、两天涨跌与“平时”的算法、缺口与拆股的处理，
以及期权核算里“权利金给财报留了多大的涨跌”。

除“登记表本身”一组读项目里的 config/event_calendar.json 外，全部用手工构造的日线与事实包，不读行情、不联网。
"""

from __future__ import annotations

import copy
import math
import sys
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scripts.test_event_calendar as cal  # noqa: E402  借用最小登记表
import scripts.test_stock_analysis_trunk as trunk  # noqa: E402  借用事实包样板与交易日
from financial_core.stock_analysis import (  # noqa: E402
    Bar, BarsFact, FactState, OptionContract, ReadingState, ReleasesFact, ReportFiling, ReportsFact, analyze, check_option,
    load_calendar, load_rules, parse_calendar, release_fact,
)
from financial_core.stock_analysis.calendar import CALENDAR_PATH  # noqa: E402
from financial_core.stock_analysis.event_moves import (  # noqa: E402
    MEAN_ABS, RELEASE_LABEL, implied_event_move, summarize, trading_days_between, typical_two_days,
)

RULES = load_rules()
DAYS = trunk.trading_days(300)  # 截至 2026-12-11 的 300 个美股交易日
BASE = 0.01                      # 平时每天涨跌 1%（一天涨、一天跌）
JUMP = 0.05                      # 事件窗口里两天各涨 5%
EVENTS = (60, 120, 180, 240)     # 事件日在日线里的位置


def bars_with_jumps(events=EVENTS, days=DAYS) -> BarsFact:
    """平时一天涨 1%、一天跌 1%；事件日当天与后一天各涨 5%（对数涨跌），两天合计约涨 10.5%。"""
    window = {k for i in events for k in (i, i + 1)}
    closes, price = [], 100.0
    for k in range(len(days)):
        if k:
            price *= math.exp(JUMP if k in window else (BASE if k % 2 else -BASE))
        closes.append(price)
    bars = tuple(Bar(d, c, c, c, c, 1000.0) for d, c in zip(days, closes))
    return BarsFact(FactState.AVAILABLE, bars=bars, as_of=days[-1], source="测试日线")


def releases(*positions: int) -> ReleasesFact:
    return ReleasesFact(FactState.AVAILABLE, tuple(DAYS[i] for i in positions), "测试发布方：测试列表", "https://example.gov/list")


def pack(**changes):
    base = {"bars": bars_with_jumps(), "releases": releases(*EVENTS), "reports": ReportsFact(FactState.MISSING)}
    return trunk.make_pack(**{**base, **changes})


def reading(p):
    return next(r for r in analyze(p, RULES).readings if r.id == "earnings_moves")


class RegistryTests(unittest.TestCase):
    def test_project_registry_has_nvidia_releases(self):
        book = load_calendar()
        nvda = release_fact(book, "NVDA")
        self.assertEqual(nvda.state, FactState.AVAILABLE)
        self.assertEqual((len(nvda.dates), nvda.dates[0], nvda.dates[-1]), (48, "2015-02-11", "2026-11-17"))
        self.assertTrue(nvda.url.startswith("https://www.sec.gov/"))
        self.assertEqual(nvda.off_cycle, 2)
        raw = book.companies["NVDA"]["releases"]
        self.assertFalse({x["date"] for x in raw["off_cycle"]} & set(nvda.dates))
        self.assertEqual(release_fact(book, "ANT").state, FactState.MISSING)
        self.assertEqual(release_fact(book, "ZZZZ").state, FactState.MISSING)

    def test_broken_release_entries_are_rejected(self):
        good = {"source": cal.SRC, "dates": ["2026-02-25", "2026-05-20"],
                "off_cycle": [{"date": "2026-01-28", "why": "预告", "url": "https://example.gov/x"}]}
        base = cal.raw_book()
        parse_calendar({**base, "companies": {"X": {"releases": good}}})  # 只有发布日、没有今后事件也可以
        breakers = [
            lambda r: r.update(dates=["2026-05-20", "2026-02-25"]),
            lambda r: r.update(dates=["2026-02-25", "2026-02-25"]),
            lambda r: r.update(dates=["2026-12-31"]),  # 晚于核对日
            lambda r: r.update(dates=[]),
            lambda r: r.pop("source"),
            lambda r: r["off_cycle"][0].update(date="2026-02-25"),
            lambda r: r["off_cycle"][0].update(why=""),
            lambda r: r["off_cycle"][0].update(url="http://example.gov/x"),
        ]
        for breaker in breakers:
            broken = copy.deepcopy(good)
            breaker(broken)
            with self.assertRaises(ValueError):
                parse_calendar({**base, "companies": {"X": {"releases": broken}}})
        with self.assertRaises(ValueError):
            parse_calendar({**base, "companies": {"X": {}}})


class MeasureTests(unittest.TestCase):
    def test_two_day_move_and_typical_move(self):
        s = summarize(pack(), RULES)
        self.assertEqual([m.date for m in s.moves], [DAYS[i] for i in EVENTS])
        self.assertAlmostEqual(s.moves[0].move, math.exp(2 * JUMP) - 1)
        self.assertAlmostEqual(s.average, math.exp(2 * JUMP) - 1)
        # 平时：60 个一涨一跌的日涨跌，标准差略高于 1%，折算成两天的平均涨跌幅
        self.assertAlmostEqual(s.typical, BASE * math.sqrt(60 / 59) * math.sqrt(2) * MEAN_ABS, places=4)
        self.assertGreater(s.multiple, 9)
        self.assertTrue(s.by_release)
        self.assertEqual(s.skipped, ())
        self.assertAlmostEqual(s.daily_now, BASE * math.sqrt(60 / 59), places=4)

    def test_reading_text_and_detail(self):
        r = reading(pack())
        self.assertEqual(r.state, ReadingState.COMPUTED)
        self.assertIn("最近 4 次财报前后两天平均涨跌 10.5%", r.verdict_text)
        self.assertIn("4 次涨、0 次跌", r.verdict_text)
        d = r.detail["event_moves"]
        self.assertEqual([e["date"] for e in d["events"]], [DAYS[i] for i in reversed(EVENTS)])  # 新的在前
        self.assertTrue(d["by_release"])
        self.assertEqual(d["source_url"], "https://example.gov/list")
        self.assertIn("次数少", r.caveat)  # 不到规则里的最近 8 次
        self.assertNotIn("定期报告的申报日", r.caveat)

    def test_labels_come_from_the_next_periodic_report(self):
        filed = (ReportFiling(DAYS[62], "10-Q", "Q1"), ReportFiling(DAYS[125], "10-Q", "Q2"), ReportFiling(DAYS[244], "10-K", "FY"))
        s = summarize(pack(reports=ReportsFact(FactState.AVAILABLE, filed, "测试财报底账")), RULES)
        self.assertEqual([m.label for m in s.moves], ["第一季报", "第二季报", RELEASE_LABEL, "年报"])

    def test_filing_dates_are_used_when_no_release_is_registered(self):
        filed = tuple(ReportFiling(DAYS[i], "10-Q", "Q1") for i in EVENTS)
        p = pack(releases=ReleasesFact(FactState.MISSING), reports=ReportsFact(FactState.AVAILABLE, filed, "测试财报底账"))
        s = summarize(p, RULES)
        self.assertFalse(s.by_release)
        self.assertEqual(len(s.moves), 4)
        r = reading(p)
        self.assertIn("定期报告的申报日", r.caveat)
        self.assertIn("定期报告申报日", r.explanation)

    def test_gaps_and_splits_drop_the_window(self):
        holed = bars_with_jumps()
        gone = {DAYS[EVENTS[1] + 1]}  # 第二次事件后一天的日线缺了
        holed = replace(holed, bars=tuple(b for b in holed.bars if b.date not in gone), splits=(DAYS[EVENTS[2]],))
        s = summarize(pack(bars=holed), RULES)
        self.assertEqual([m.date for m in s.moves], [DAYS[EVENTS[0]], DAYS[EVENTS[3]]])
        self.assertEqual(s.skipped, (DAYS[EVENTS[1]], DAYS[EVENTS[2]]))
        r = reading(pack(bars=holed))
        self.assertEqual(r.state, ReadingState.MISSING_INPUT)  # 只剩 2 次，不到 3 次
        self.assertIn("现有 2 次", r.missing[0])

    def test_older_history_joins_the_recent_bars(self):
        full = bars_with_jumps()
        old, new = full.bars[:150], full.bars[140:]  # 两段重叠 10 天
        p = pack(bars=replace(full, bars=new), history=BarsFact(FactState.AVAILABLE, bars=old, as_of=old[-1].date, source="测试归档"))
        self.assertEqual(len(summarize(p, RULES).moves), 4)
        early = summarize(pack(releases=releases(10, *EVENTS)), RULES)  # 第 10 个交易日之前不够算“平时”
        self.assertEqual((len(early.moves), early.skipped), (4, (DAYS[10],)))
        self.assertIsNone(summarize(pack(releases=ReleasesFact(FactState.MISSING)), RULES))  # 没有事件日

    def test_missing_inputs(self):
        self.assertEqual(reading(pack(bars=BarsFact(FactState.MISSING))).state, ReadingState.MISSING_INPUT)
        self.assertEqual(reading(pack(releases=ReleasesFact(FactState.MISSING))).state, ReadingState.MISSING_INPUT)


class OptionRoomTests(unittest.TestCase):
    def test_trading_days_between(self):
        # 12-25、1-1 休市：12 月 21–24、28–31 共 8 天，1 月 4–8、11–15 共 10 天
        self.assertEqual(trading_days_between("US", date(2026, 12, 18), date(2027, 1, 15)), 18)
        self.assertEqual(trading_days_between("US", date(2026, 12, 18), date(2026, 12, 18)), 0)

    def test_room_left_for_each_report(self):
        daily, event_sd, trading, calendar = 0.01, 0.05, 60, 84
        total = daily ** 2 * (trading - 2) + event_sd ** 2
        implied = math.sqrt(total * 365 / calendar)
        self.assertAlmostEqual(implied_event_move(implied, calendar, trading, daily, 1), event_sd * MEAN_ABS)
        flat = math.sqrt(daily ** 2 * trading * 365 / calendar)  # 只够平时的波动：财报两天也只剩平时的幅度
        self.assertAlmostEqual(implied_event_move(flat, calendar, trading, daily, 1), typical_two_days(daily))
        thin = math.sqrt(daily ** 2 * (trading - 3) * 365 / calendar)  # 连其余交易日都不够
        self.assertIsNone(implied_event_move(thin, calendar, trading, daily, 1))

    def test_option_check_compares_with_past_reports(self):
        filed = tuple(ReportFiling(d, "10-Q", "Q1") for d in ("2025-12-18", "2026-03-18", "2026-06-18", "2026-09-18"))
        p = pack(reports=ReportsFact(FactState.AVAILABLE, filed, "测试财报底账"))
        out = check_option(p, OptionContract("put", 100.0, "2027-01-29", 6.0, None), RULES)
        room = out["earnings_moves"]
        self.assertIsNotNone(room)
        self.assertEqual(room["reports"], 1)
        self.assertIn("权利金给每次财报那两天留的涨跌", room["text"])
        self.assertIn("过去 4 次财报前后两天平均涨跌 10.5%", room["text"])
        self.assertIn(room["text"], out["summary"])
        cheap = check_option(p, OptionContract("put", 100.0, "2027-01-29", 1.0, None), RULES)["earnings_moves"]
        self.assertIn("没给到期前的财报额外留涨跌", cheap["text"])
        none_before = check_option(p, OptionContract("put", 100.0, "2026-12-16", 1.0, None), RULES)  # 推算的下次财报在 12-18
        self.assertIsNone(none_before["earnings_moves"])


class FileTests(unittest.TestCase):
    def test_files_use_lf(self):
        for rel in ("financial_core/stock_analysis/event_moves.py", "config/event_calendar.json",
                    "web/src/components/stock/EventMoves.tsx", "scripts/test_event_moves.py"):
            self.assertNotIn(b"\r\n", (ROOT / rel).read_bytes(), rel)
        self.assertTrue(CALENDAR_PATH.is_file())


if __name__ == "__main__":
    unittest.main()
