# -*- coding: utf-8 -*-
"""折旧摊销科目回退：现金流量表只报“折旧摊销及弃置义务增值”合计（DepreciationAmortizationAndAccretionNet，
沃尔玛 2020 财年起）时，用它作为折旧摊销，而不是当作没有折旧（否则扩张期资本开支加回、维持性开支判断全部失效）。
前三个常用科目齐全时仍优先用前三个。只用内存构造的 SEC 底账，不读写 data/。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines import sec_xbrl_tags as tags  # noqa: E402
from financial_core.engines.sec_trailing_twelve_months import _flow_ttm  # noqa: E402

ANNUAL_END, Q_END = date(2026, 1, 31), date(2026, 7, 31)


def _rows(annual, prior, current):
    return {"units": {"USD": [
        {"start": "2025-02-01", "end": "2026-01-31", "val": annual, "form": "10-K", "fp": "FY", "filed": "2026-03-15"},
        {"start": "2025-02-01", "end": "2025-07-31", "val": prior, "form": "10-Q", "fp": "Q2", "filed": "2025-09-01"},
        {"start": "2026-02-01", "end": "2026-07-31", "val": current, "form": "10-Q", "fp": "Q2", "filed": "2026-09-01"},
    ]}}


class TestDepreciationAccretionTag(unittest.TestCase):
    def test_tag_is_last_fallback(self):
        self.assertEqual(tags.DEPRECIATION_TAGS[-1], "DepreciationAmortizationAndAccretionNet")
        self.assertEqual(tags.DEPRECIATION_TAGS[0], "DepreciationDepletionAndAmortization")

    def test_accretion_only_filer_gets_depreciation(self):
        ns = [{"DepreciationAmortizationAndAccretionNet": _rows(14_000.0, 7_000.0, 7_700.0)}]
        ttm, annual = _flow_ttm(ns, tags.DEPRECIATION_TAGS, "USD", ANNUAL_END, Q_END, 10)
        self.assertEqual(annual, 14_000.0)
        self.assertAlmostEqual(ttm, 14_700.0)

    def test_standard_tag_still_preferred(self):
        ns = [{"DepreciationDepletionAndAmortization": _rows(10_000.0, 5_000.0, 5_500.0),
               "DepreciationAmortizationAndAccretionNet": _rows(14_000.0, 7_000.0, 7_700.0)}]
        ttm, annual = _flow_ttm(ns, tags.DEPRECIATION_TAGS, "USD", ANNUAL_END, Q_END, 10)
        self.assertEqual(annual, 10_000.0)
        self.assertAlmostEqual(ttm, 10_500.0)


if __name__ == "__main__":
    unittest.main()
