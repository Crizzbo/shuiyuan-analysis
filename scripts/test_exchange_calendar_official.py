# -*- coding: utf-8 -*-
"""交易所日历与官网逐日对照。

官网摘录存于 references/exchange_calendar_evidence.json（东京证券交易所、纽约证券交易所，
2026-12-15 浏览器核实）。日历引擎按规则推算节假日，这里逐日核对它在官网已公布的年份里
与官网一致；官网没有公布的年份不在核对范围内。
"""

import json
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine, TOKYO_TZ

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = json.loads((ROOT / "references" / "exchange_calendar_evidence.json").read_text(encoding="utf-8"))
JPX = EVIDENCE["sources"]["jpx_business_calendar"]
NYSE = EVIDENCE["sources"]["nyse_holidays_and_hours"]


def _engine_holidays(getter, year: int) -> set:
    """引擎登记在该年份内的休市日（美股元旦逢周六会登记到上一年的 12/31，不计入本年）。"""
    return {d for d in getter(year) if d.year == year}


class TestCalendarMatchesOfficialLists(unittest.TestCase):
    """官网已公布的年份里，引擎的休市日与官网完全一致。"""

    def test_jp_holidays_match_official_list(self):
        for year, table in JPX["holidays"].items():
            official = {date.fromisoformat(d) for d in table}
            engine = _engine_holidays(ExchangeCalendarEngine.get_jp_holidays, int(year))
            self.assertEqual(engine, official, f"日股 {year} 年休市日与官网不一致")

    def test_us_holidays_match_official_list(self):
        for year, table in NYSE["holidays"].items():
            official = {date.fromisoformat(d) for d in table}
            engine = _engine_holidays(ExchangeCalendarEngine.get_us_holidays, int(year))
            self.assertEqual(engine, official, f"美股 {year} 年休市日与官网不一致")

    def test_us_early_closes_match_official_list(self):
        for year, days in NYSE["early_closes"].items():
            day, engine = date(int(year), 1, 1), []
            while day.year == int(year):
                if ExchangeCalendarEngine.is_trading_day("US", day) and ExchangeCalendarEngine.regular_close_clock("US", day) == 1300:
                    engine.append(day.isoformat())
                day += timedelta(days=1)
            self.assertEqual(engine, days, f"美股 {year} 年提前收盘日与官网不一致")

    def test_us_new_year_on_saturday_is_not_observed(self):
        # 官网脚注：2028-01-01 是周六，当年不设元旦休市日；前一个周五照常交易
        self.assertTrue(ExchangeCalendarEngine.is_trading_day("US", date(2027, 12, 31)))


class TestJpYearEndClosureDaysDoNotShift(unittest.TestCase):
    """年末年始休业日是交易所自己的安排，不是国民祝日，逢周日不顺延出振替休日。"""

    def test_first_trading_day_of_2027_is_january_4(self):
        # 2027-01-03 是周日。官网 2027 年年初只列 1/1、1/2、1/3，1/4（周一）照常开市
        self.assertTrue(ExchangeCalendarEngine.is_trading_day("JP", date(2027, 1, 4)))
        after_close = datetime(2027, 1, 4, 16, 0, tzinfo=TOKYO_TZ)
        self.assertEqual(ExchangeCalendarEngine.resolve_target_trading_day("JP", after_close), date(2027, 1, 4))
        before_open = datetime(2027, 1, 4, 8, 30, tzinfo=TOKYO_TZ)
        self.assertEqual(ExchangeCalendarEngine.resolve_target_trading_day("JP", before_open), date(2026, 12, 30))

    def test_january_4_trades_whenever_it_is_a_weekday(self):
        # 官网规则：休业日为周六、周日、国民祝日及休日、1/1 至 1/3、12/31。1/4 不在其中
        for year in range(2024, 2041):
            day = date(year, 1, 4)
            if day.weekday() < 5:
                self.assertTrue(ExchangeCalendarEngine.is_trading_day("JP", day), f"{day} 应为交易日")

    def test_new_year_day_on_sunday_still_shifts(self):
        # 元日是国民祝日，逢周日（2034 年）顺延到 1/2；1/2 本来就是休业日，1/4 仍照常开市
        self.assertEqual(date(2034, 1, 1).weekday(), 6)
        holidays = ExchangeCalendarEngine.get_jp_holidays(2034)
        self.assertIn("振替休日", holidays[date(2034, 1, 2)])
        self.assertTrue(ExchangeCalendarEngine.is_trading_day("JP", date(2034, 1, 4)))

    def test_closure_days_stay_closed(self):
        for year in range(2024, 2031):
            for day in (date(year, 1, 1), date(year, 1, 2), date(year, 1, 3), date(year, 12, 31)):
                self.assertFalse(ExchangeCalendarEngine.is_trading_day("JP", day), f"{day} 应为休市日")


if __name__ == "__main__":
    unittest.main()
