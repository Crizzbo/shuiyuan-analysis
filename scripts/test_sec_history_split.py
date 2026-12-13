# -*- coding: utf-8 -*-
"""多年财报表的股本同比不得把拆股当成增发（回归：NVDA 2024 年 1 拆 10 后 FY2023 显示 +889% 稀释）。"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector  # noqa: E402

YEARS = {  # 财年: (起, 止)
    2022: ("2021-02-01", "2022-01-30"),
    2023: ("2022-01-31", "2023-01-29"),
    2024: ("2023-01-30", "2024-01-28"),
    2025: ("2024-01-29", "2025-01-26"),
}
# (财年, 股数, 报送日期, 年报编号)：与 NVDA 实际申报同型——FY2022 只出现在拆股前的年报里，
# FY2023 在拆股前年报中为 25.07 亿、在拆股后年报中重述为 250.7 亿
SHARES = [
    (2022, 2_535e6, "2023-02-24", "A23"), (2023, 2_507e6, "2023-02-24", "A23"),
    (2022, 2_535e6, "2024-02-21", "A24"), (2023, 2_507e6, "2024-02-21", "A24"), (2024, 2_494e6, "2024-02-21", "A24"),
    (2023, 25_070e6, "2025-02-26", "A25"), (2024, 24_940e6, "2025-02-26", "A25"), (2025, 24_804e6, "2025-02-26", "A25"),
]


def fact(fy, val, filed, accn):
    start, end = YEARS[fy]
    return {"start": start, "end": end, "val": val, "filed": filed, "accn": accn, "form": "10-K", "fp": "FY", "fy": fy}


def companyfacts():
    revenue = [fact(fy, 10e9 * (i + 1), f"{fy + 1}-02-25", f"R{fy}") for i, fy in enumerate(YEARS)]
    return {"facts": {"us-gaap": {
        "Revenues": {"units": {"USD": revenue}},
        "Assets": {"units": {"USD": [dict(r, val=50e9) for r in revenue]}},
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [fact(*s) for s in SHARES]}},
    }, "dei": {}}}


class TestShareChangeAcrossSplit(unittest.TestCase):
    def setUp(self):
        self.rows = {r["fiscal_year"]: r for r in OfficialSecEdgarCollector.extract_multi_year_history(companyfacts(), max_years=3)}

    def test_yoy_uses_same_filing_not_mixed_bases(self):
        self.assertAlmostEqual(self.rows[2023]["shares_yoy_pct"], -1.1, places=1)
        self.assertAlmostEqual(self.rows[2024]["shares_yoy_pct"], -0.52, places=1)
        self.assertAlmostEqual(self.rows[2025]["shares_yoy_pct"], -0.55, places=1)

    def test_all_years_on_latest_basis(self):
        for fy in (2023, 2024, 2025):
            self.assertGreater(self.rows[fy]["diluted_shares"], 20e9, fy)

    def test_split_sized_jump_without_common_filing_is_not_reported(self):
        cf = companyfacts()
        units = cf["facts"]["us-gaap"]["WeightedAverageNumberOfDilutedSharesOutstanding"]["units"]
        units["shares"] = [fact(2022, 2_535e6, "2023-02-24", "A23"), fact(2023, 25_070e6, "2025-02-26", "A25"),
                           fact(2024, 24_940e6, "2025-02-26", "A25"), fact(2025, 24_804e6, "2025-02-26", "A25")]
        rows = {r["fiscal_year"]: r for r in OfficialSecEdgarCollector.extract_multi_year_history(cf, max_years=3)}
        self.assertIsNone(rows[2023]["shares_yoy_pct"])


if __name__ == "__main__":
    unittest.main()
