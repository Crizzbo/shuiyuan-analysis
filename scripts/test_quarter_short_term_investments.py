# -*- coding: utf-8 -*-
"""年报缺短期投资时用季报标准科目的季末数（data_hygiene.quarter_short_term_investments_when_annual_missing，2026-12-14.37）。

英伟达 2026 财年年报有价证券用公司自定义科目，季报改用 DebtSecuritiesCurrent，季末 341 亿美元此前没算进净现金。"""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import financial_core.engines.sec_trailing_twelve_months as ttm
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway as G


def _sti(flag):
    G._SEC_ARCHIVED_CACHE = {}
    with patch.object(ttm, "_hygiene_flag", return_value=flag):
        d = G.load_verified_batch_dossier("NVDA") or {}
    G._SEC_ARCHIVED_CACHE = {}
    return d, (d.get("trailing_twelve_months_table") or {}).get("short_term_investments")


class QuarterShortTermInvestmentTests(unittest.TestCase):
    def test_nvda_quarter_sti(self):
        d, on = _sti(True)
        if not d.get("trailing_twelve_months_table") or (d.get("raw_financials_table") or {}).get("short_term_investments") is not None:
            self.skipTest("本地英伟达底账不是年报缺短期投资的情形")
        _, off = _sti(False)
        self.assertIsNone(off)
        self.assertIsNotNone(on)
        self.assertGreater(on, 1e10)


if __name__ == "__main__":
    unittest.main()
