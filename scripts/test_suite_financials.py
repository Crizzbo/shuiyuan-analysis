# -*- coding: utf-8 -*-
"""综合分析页（25 项指标）的银行：按经营现金流列示，剩余收益一项取个股页同一份估值
（financial_basis.suite_financials_use_operating_cash_flow，2026-12-14.37）。"""

import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.valuation_params import load_valuation_params
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway
import financial_reporting.comprehensive_finance_suite as suite
from financial_reporting.valuation_anchor import residual_income_anchor
from financial_reporting.watersource_terminal_service import WatersourceTerminalService

AS_OF = "2026-12-11T21:00:00Z"


def _quotes():
    q = {"ticker": "JPM", "price": 300.0, "raw_price": 300.0, "is_valid": True, "market": "US", "currency": "USD",
         "timestamp_iso": AS_OF, "staleness_status": "fresh", "data_status": "VERIFIED"}
    return {"JPM": q, "^TNX": {"ticker": "^TNX", "price": 4.88, "is_valid": True, "market": "US", "timestamp_iso": AS_OF}}


def _facts(enabled):
    params = copy.deepcopy(load_valuation_params())
    params["financial_basis"]["suite_financials_use_operating_cash_flow"] = enabled
    with patch.object(WatersourceTerminalService, "_read_latest_raw_quotes", return_value=(_quotes(), None)), \
            patch.object(suite, "load_valuation_params", return_value=params):
        return suite._extract_company_real_inputs("JPM")


class SuiteFinancialsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not UnifiedDataCollectionGateway.load_verified_batch_dossier("JPM"):
            raise unittest.SkipTest("本地没有摩根大通的底账")

    def test_bank_no_longer_blank(self):
        on, off = _facts(True), _facts(False)
        if not on["has_real_price"]:
            self.skipTest("行情没有通过时效核验")
        self.assertTrue(on["has_real_filings"], on["missing_reasons"])
        self.assertFalse(off["has_real_filings"])

    def test_residual_income_anchor(self):
        self.assertIsNone(residual_income_anchor({"valuation_mode": "DCF"}))
        a = residual_income_anchor({"valuation_mode": "RESIDUAL_INCOME", "valuation_corridor": {
            "base_fair_value": {"value_per_share": 250.0, "discount_rate_pct": 9.5, "terminal_growth_pct": 2.5}}})
        self.assertEqual(a, {"value_per_share": 250.0, "cost_of_equity": 0.095, "terminal_growth": 0.025})


if __name__ == "__main__":
    unittest.main()
