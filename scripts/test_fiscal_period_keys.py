# -*- coding: utf-8 -*-
"""多年年报走势按财年归行（2026-12-14）：
1. 52/53 周财年 1 月头两周结账的算前一年（强生 2022-01-02 是 2021 财年），不再一个日历年里两期、丢一个财年；
2. 改结账日的过渡期 / 重述期不算同比，相邻两期结账日相隔 300~400 天才算；
3. 三表截面的财年按结账日推算，不用报送年报的 fy 标签（Federal Realty 2025-12-31 曾标成 2024）。
全部使用内存里的合成财报，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import sec_history_extractor as hist  # noqa: E402
from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector, fiscal_year_from_period_end  # noqa: E402


def _rev(periods, tag="Revenues"):
    items = [{"start": s, "end": e, "val": v, "form": "10-K", "fp": "FY", "fy": fy, "filed": f"{e[:4]}-03-01", "accn": f"A{e}"}
             for s, e, v, fy in periods]
    return {"cik": 1, "entityName": "TEST CO", "facts": {"us-gaap": {tag: {"units": {"USD": items}}}, "dei": {}}}


# 强生型：53 周财年在 1 月初结账
JNJ_LIKE = [
    ("2019-12-30", "2021-01-03", 82.6e9, 2020),
    ("2021-01-04", "2022-01-02", 93.8e9, 2021),
    ("2022-01-03", "2023-01-01", 94.9e9, 2022),
    ("2023-01-02", "2023-12-31", 85.2e9, 2023),
    ("2024-01-01", "2024-12-29", 88.8e9, 2024),
]
# L3Harris 型：6 月结账改成 12 月结账，中间有一段重述的日历年（结账日与上一期只隔 189 天）
L3_LIKE = [
    ("2017-07-01", "2018-06-29", 6.2e9, 2018),
    ("2018-06-30", "2019-06-28", 6.8e9, 2019),
    ("2018-12-29", "2020-01-03", 12.9e9, 2021),
    ("2020-01-04", "2021-01-01", 18.2e9, 2021),
    ("2021-01-02", "2021-12-31", 17.8e9, 2021),
]


class FiscalYearLabel(unittest.TestCase):
    def test_early_january_end_belongs_to_prior_year(self):
        self.assertEqual(fiscal_year_from_period_end("2022-01-02"), 2021)
        self.assertEqual(fiscal_year_from_period_end("2025-01-14"), 2024)
        self.assertEqual(fiscal_year_from_period_end("2025-01-31"), 2025)  # 沃尔玛型 1 月底结账仍按当年
        self.assertEqual(fiscal_year_from_period_end("2025-12-31"), 2025)
        self.assertIsNone(fiscal_year_from_period_end("bad"))


class HistoryKeyedByFiscalPeriod(unittest.TestCase):
    def _rows(self, periods, max_years=10, flag=True):
        with mock.patch.object(hist, "data_hygiene_flag", lambda key, default=True: flag):
            return hist.extract_multi_year_history(OfficialSecEdgarCollector, _rev(periods), max_years=max_years)

    def test_53_week_years_keep_every_fiscal_year(self):
        rows = self._rows(JNJ_LIKE)
        self.assertEqual([r["fiscal_year"] for r in rows], [2020, 2021, 2022, 2023, 2024])
        self.assertEqual([r["period_end"] for r in rows], [p[1] for p in JNJ_LIKE])
        self.assertAlmostEqual(rows[2]["revenue_yoy_pct"], round((94.9 / 93.8 - 1) * 100, 2), places=2)

    def test_old_behaviour_switch_drops_a_year(self):
        rows = self._rows(JNJ_LIKE, flag=False)
        self.assertEqual(len(rows), 4)  # 旧做法：2022-01-02 与 2022-01-03 之后同在 2022/2023，丢一年

    def test_transition_period_gets_no_yoy(self):
        rows = self._rows(L3_LIKE)
        by_end = {r["period_end"]: r for r in rows}
        self.assertEqual([r["fiscal_year"] for r in rows], [2018, 2019, 2020, 2021])
        self.assertNotIn("2019-06-28", by_end)  # 同一财年取改制后的日历年
        self.assertIsNone(by_end["2020-01-03"]["revenue_yoy_pct"])  # 与 2018-06-29 相隔约 550 天
        self.assertIsNotNone(by_end["2021-01-01"]["revenue_yoy_pct"])
        self.assertIsNotNone(by_end["2021-12-31"]["revenue_yoy_pct"])

    def test_short_period_is_not_a_full_year(self):
        periods = [("2022-01-01", "2022-12-31", 10e9, 2022), ("2023-01-01", "2023-12-31", 11e9, 2023),
                   ("2024-01-01", "2024-06-30", 6e9, 2024)]
        rows = self._rows(periods)
        self.assertEqual([r["period_end"] for r in rows], ["2022-12-31", "2023-12-31"])

    def test_gap_year_has_no_yoy(self):
        periods = [("2020-01-01", "2020-12-31", 10e9, 2020), ("2022-01-01", "2022-12-31", 12e9, 2022)]
        rows = self._rows(periods)
        self.assertIsNone(rows[1]["revenue_yoy_pct"])


class BalanceSheetFiscalYear(unittest.TestCase):
    def test_fiscal_year_from_balance_sheet_end_not_filing_tag(self):
        def inst(val):
            return {"units": {"USD": [{"end": "2025-12-31", "val": val, "form": "10-K", "fy": 2024, "fp": "FY",
                                       "filed": "2026-02-10", "accn": "K"}]}}

        def flow(val):
            return {"units": {"USD": [{"start": "2025-01-01", "end": "2025-12-31", "val": val, "form": "10-K",
                                       "fy": 2024, "fp": "FY", "filed": "2026-02-10", "accn": "K"}]}}
        cf = {"cik": 1, "entityName": "TEST REIT", "facts": {"us-gaap": {
            "Assets": inst(1000.0), "Liabilities": inst(600.0), "StockholdersEquity": inst(400.0),
            "Revenues": flow(100.0), "NetIncomeLoss": flow(20.0), "OperatingIncomeLoss": flow(30.0),
            "NetCashProvidedByUsedInOperatingActivities": flow(40.0)}}}
        facts = OfficialSecEdgarCollector.extract_aligned_financial_facts(cf, ticker="TEST")
        self.assertEqual(facts.fiscal_year, 2025)


if __name__ == "__main__":
    unittest.main()
