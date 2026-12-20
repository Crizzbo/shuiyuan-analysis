# -*- coding: utf-8 -*-
"""事件日历：登记表校验、月度期权到期日推算、按股票挑出今后的事件、个股页与期权核算里的排法。

除“登记表本身”一组读项目里的 config/event_calendar.json 外，全部用手工构造的登记表与事实包，不读行情、不联网。
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scripts.test_stock_analysis_trunk as trunk  # noqa: E402  只借用事实包样板
from financial_core.stock_analysis import (  # noqa: E402
    OptionContract, calendar_fact, check_option, event_calendar, load_calendar, load_rules, parse_calendar,
)
from financial_core.stock_analysis.calendar import CALENDAR_PATH, monthly_expiries  # noqa: E402

RULES = load_rules()
TODAY = date(2026, 12, 13)  # 与事实包样板的今天一致
SRC = {"name": "测试发布方", "title": "测试原文", "date": "2026-12-01", "url": "https://example.gov/schedule"}


def raw_book() -> dict:
    """最小登记表：一类公司事件、财报、两类全市场日程（其中一类只适用美股）、按规则推算的月度到期。"""
    return {
        "version": "test", "checked_on": "2026-12-10", "covered_until": "2027-03-31", "market_days": 30,
        "kinds": {
            "lockup": {"label": "限售股解禁", "scope": "company", "knowledge": "mm-ipo-lockup-expiry", "hint": "解禁提示"},
            "earnings": {"label": "定期财报", "scope": "company", "knowledge": "mm-earnings-implied-volatility", "hint": "财报提示"},
            "cpi": {"label": "通胀数据", "scope": "market", "markets": ["US", "JP"], "knowledge": "mm-cpi-jobs-releases",
                    "when": "上午 8:30", "hint": "数据提示", "source": SRC,
                    "schedule": [{"date": "2026-12-10", "title": "11 月"}, {"date": "2027-01-13", "title": "12 月"},
                                 {"date": "2027-02-11", "title": "1 月"}]},
            "short_interest": {"label": "卖空余额公布", "scope": "market", "markets": ["US"], "knowledge": "mm-short-interest-squeeze",
                               "when": "第 7 个营业日", "hint": "卖空提示", "source": SRC,
                               "schedule": [{"date": "2026-12-24", "title": "A"}, {"date": "2027-01-12", "title": "B"}]},
            "options_expiry": {"label": "月度期权到期", "scope": "market", "markets": ["US"], "knowledge": "mm-options-expiration",
                               "rule": "third_friday", "when": "第三个星期五", "hint": "到期提示"},
        },
        "companies": {"TEST": {"note": "测试说明", "events": [
            {"date": "2026-12-01", "kind": "lockup", "title": "已经过去的一批", "source": SRC},
            {"date": "2027-01-05", "kind": "lockup", "title": "一月一批", "when": "早上 6 点起", "source": SRC},
            {"date": "2027-03-01", "kind": "lockup", "title": "三月一批", "source": SRC},
            {"date": None, "kind": "lockup", "title": "业绩后一批", "when": "业绩发布后第二个交易日", "source": SRC},
        ]}},
    }


BOOK = parse_calendar(raw_book())
REPORTS = [{"date": "2027-02-20", "label": "第一季度财报", "basis": "按去年 2026-02-20 的申报日推算"}]


def pack_with(ticker="TEST", market="US", reports=REPORTS):
    """事实包样板（今天 2026-12-13）配上按登记表挑出的事件；页面排法只读事实包里的事件，不看代码与市场。"""
    return trunk.make_pack(calendar=calendar_fact(BOOK, ticker, market, TODAY, reports))


class RegistryTests(unittest.TestCase):
    """项目里的登记表本身：能通过校验，知识卡片都存在，原文都有地址。"""

    def test_project_calendar_parses_and_links_to_existing_cards(self):
        book = load_calendar()
        docs = {d["id"] for d in json.loads((ROOT / "config" / "knowledge_display_rules.json").read_text(encoding="utf-8"))["documents"]}
        self.assertTrue({k["knowledge"] for k in book.kinds.values()} <= docs)
        self.assertGreaterEqual(book.covered_until, book.checked_on)

    def test_ant_dates_come_with_source_and_conflict_disclosure(self):
        book = load_calendar()
        ant = book.companies["ANT"]
        self.assertIn("利益关系", ant["note"])
        self.assertTrue(all(e["source"]["url"].startswith("https://www.sec.gov/") or e["source"]["url"].startswith("https://ir.nasdaq.com/")
                            for e in ant["events"]))
        fact = calendar_fact(book, "ANT", "US", date(2026, 12, 20))
        first = fact.items[0]
        self.assertEqual((first.date, first.kind), ("2026-12-21", "index_change"))
        self.assertIn("2027-01-05", [e.date for e in fact.items if e.kind == "lockup"])
        self.assertIsNone(fact.items[-1].date)  # 日期未定的在最后

    def test_rejects_broken_entries(self):
        def broken(change):
            raw = copy.deepcopy(raw_book())
            change(raw)
            with self.assertRaises(ValueError):
                parse_calendar(raw)
        broken(lambda r: r["companies"]["TEST"]["events"][1].update(kind="nope"))
        broken(lambda r: r["companies"]["TEST"]["events"][1].update(kind="earnings"))
        broken(lambda r: r["companies"]["TEST"]["events"][1]["source"].update(url="http://example.gov"))
        broken(lambda r: r["companies"]["TEST"]["events"][3].pop("when"))
        broken(lambda r: r["companies"]["TEST"]["events"][1].update(date="2027/01/05"))
        broken(lambda r: r["kinds"]["cpi"]["schedule"].append({"date": "2027-06-10", "title": "超出录入范围"}))
        broken(lambda r: r["kinds"]["cpi"]["schedule"].reverse())
        broken(lambda r: r["kinds"]["options_expiry"].update(schedule=[{"date": "2027-01-15", "title": "x"}]))
        broken(lambda r: r["kinds"]["cpi"].update(markets=["HK"]))
        broken(lambda r: r["kinds"].pop("earnings"))
        broken(lambda r: r.update(market_days=0))


class ExpiryRuleTests(unittest.TestCase):
    def test_third_friday_moves_to_thursday_when_market_closed(self):
        days = monthly_expiries(date(2027, 1, 1), date(2027, 6, 30))
        self.assertEqual([d.isoformat() for d in days],
                         ["2027-01-15", "2027-02-19", "2027-03-19", "2027-04-16", "2027-05-21", "2027-06-17"])  # 6-18 补休
        self.assertEqual(monthly_expiries(date(2025, 4, 1), date(2025, 4, 30)), [date(2025, 4, 17)])  # 耶稣受难日

    def test_window_edges_are_inclusive(self):
        self.assertEqual(monthly_expiries(date(2027, 1, 15), date(2027, 2, 19)), [date(2027, 1, 15), date(2027, 2, 19)])
        self.assertEqual(monthly_expiries(date(2027, 1, 16), date(2027, 2, 18)), [])


class FactTests(unittest.TestCase):
    def test_keeps_today_onwards_sorted_with_undated_last(self):
        items = calendar_fact(BOOK, "TEST", "US", TODAY, REPORTS).items
        dated = [e.date for e in items if e.date]
        self.assertEqual(dated, sorted(dated))
        self.assertNotIn("2026-12-01", dated)  # 已经过去的解禁
        self.assertNotIn("2026-12-10", dated)  # 已经公布的数据
        self.assertEqual(items[-1].title, "业绩后一批")
        earnings = [e for e in items if e.kind == "earnings"]
        self.assertEqual([(e.date, e.company, e.when) for e in earnings], [("2027-02-20", True, REPORTS[0]["basis"])])
        self.assertIn("2027-01-15", [e.date for e in items if e.kind == "options_expiry"])

    def test_market_scope_and_unregistered_company(self):
        jp = calendar_fact(BOOK, "7203", "JP", TODAY)
        self.assertEqual({e.kind for e in jp.items}, {"cpi"})  # 卖空余额与月度到期只适用美股
        other = calendar_fact(BOOK, "OTHER", "US", TODAY)
        self.assertFalse(any(e.company for e in other.items))
        self.assertEqual(other.note, "")

    def test_event_carries_card_and_source(self):
        e = next(e for e in calendar_fact(BOOK, "TEST", "US", TODAY).items if e.date == "2027-01-05")
        self.assertEqual((e.knowledge_id, e.when, e.source_url), ("mm-ipo-lockup-expiry", "早上 6 点起", SRC["url"]))
        expiry = next(e for e in calendar_fact(BOOK, "TEST", "US", TODAY).items if e.kind == "options_expiry")
        self.assertEqual((expiry.source_url, expiry.when), ("", "第三个星期五"))


class PageTests(unittest.TestCase):
    def test_company_all_market_within_window_grouped_by_kind(self):
        c = event_calendar(pack_with())
        self.assertEqual([e["date"] for e in c["company"]], ["2027-01-05", "2027-02-20", "2027-03-01"])
        self.assertEqual([e["title"] for e in c["undated"]], ["业绩后一批"])
        rows = {m["kind"]: m for m in c["market"]}
        self.assertEqual([d["date"] for d in rows["short_interest"]["dates"]], ["2026-12-24", "2027-01-12"])
        self.assertNotIn("cpi", rows)  # 1-13 在今后 30 天之外
        self.assertEqual([d["date"] for d in rows["options_expiry"]["dates"]], ["2026-12-18"])
        self.assertIsNone(rows["options_expiry"]["source"])
        self.assertEqual(rows["short_interest"]["dates"][0]["weekday"], "周四")
        self.assertEqual(rows["short_interest"]["dates"][0]["days_text"], "11 天后")
        self.assertEqual((c["disclosure"], c["market_days"], c["empty_note"], c["note"]), ("测试说明", 30, "", ""))

    def test_unregistered_company_gets_empty_note(self):
        c = event_calendar(pack_with("OTHER", reports=()))
        self.assertEqual((c["company"], c["undated"]), ([], []))
        self.assertTrue(c["empty_note"])

    def test_pack_without_calendar(self):
        c = event_calendar(trunk.make_pack())
        self.assertEqual((c["company"], c["market"], c["checked_on"]), ([], [], None))


class OptionEventsTests(unittest.TestCase):
    def check(self, expiry, pack=None):
        return check_option(pack or pack_with(), OptionContract("put", 95.0, expiry, 3.0), RULES)

    def test_lists_events_up_to_expiry_without_earnings_or_monthly_expiry(self):
        r = self.check("2027-01-15")
        ev = r["events"]
        self.assertEqual([e["date"] for e in ev["company"]], ["2027-01-05"])
        self.assertEqual({m["kind"]: [d["date"] for d in m["dates"]] for m in ev["market"]},
                         {"short_interest": ["2026-12-24", "2027-01-12"], "cpi": ["2027-01-13"]})
        self.assertEqual(len(ev["undated"]), 1)
        self.assertEqual(ev["note"], "")
        self.assertIn("到期前还有限售股解禁 2027-01-05、卖空余额公布 2 次、通胀数据 1 次", r["summary"])

    def test_expiry_beyond_coverage_says_so(self):
        r = self.check("2027-06-18")
        self.assertIn("2027-03-31", r["events"]["note"])
        self.assertNotIn("earnings", {e["kind"] for e in r["events"]["company"]})

    def test_no_events_no_summary_part(self):
        r = check_option(trunk.make_pack(), OptionContract("put", 95.0, "2027-01-15", 3.0), RULES)
        self.assertEqual((r["events"]["company"], r["events"]["market"], r["events"]["undated"]), ([], [], []))
        self.assertNotIn("到期前还有", r["summary"])


class FileTests(unittest.TestCase):
    def test_calendar_file_is_utf8_lf(self):
        raw = CALENDAR_PATH.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        json.loads(raw.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
