# -*- coding: utf-8 -*-
"""最近四季营业利润被一次性费用压低时，盈利锚改用上一财年全年数（financial_basis.ttm_earnings_anchor_fallback，2026-12-14.37）。

默沙东 2026 年上半年记了 138 亿收购在研项目费用，最近四季营业利润 76.9 亿，只有 2025 财年 224.2 亿的 34%。"""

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
from financial_reporting.watersource_terminal_service import WatersourceTerminalService

AS_OF = "2026-12-11T21:00:00Z"
MARK = "一次性费用"


def _quotes(ticker, price):
    q = {"ticker": ticker, "price": price, "raw_price": price, "is_valid": True, "market": "US", "currency": "USD",
         "timestamp_iso": AS_OF, "staleness_status": "fresh", "data_status": "VERIFIED"}
    return {ticker: q, "^TNX": {"ticker": "^TNX", "price": 4.88, "is_valid": True, "market": "US", "timestamp_iso": AS_OF}}


def _value(ticker, price, enabled=True):
    real = load_valuation_params

    def fake():
        params = copy.deepcopy(real())
        params["financial_basis"]["ttm_earnings_anchor_fallback"]["enabled"] = enabled
        return params

    with patch("financial_reporting.terminal_mixins.valuation_mixin.load_valuation_params", side_effect=fake):
        code, env = WatersourceTerminalService().auto_calculate_company_valuation(
            ticker, quotes_map=_quotes(ticker, price), as_of_iso=AS_OF, skip_ledger_verify=True)
    return code, env


class TtmEarningsAnchorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dossier = UnifiedDataCollectionGateway.load_verified_batch_dossier("MRK") or {}
        ttm = dossier.get("trailing_twelve_months_table") or {}
        annual = dossier.get("raw_financials_table") or {}
        if not ttm or not annual.get("operating_income") or ttm.get("operating_income") is None \
                or ttm["operating_income"] >= 0.7 * annual["operating_income"]:
            raise unittest.SkipTest("本地底账里默沙东最近四季营业利润没有被一次性费用压低")

    def test_switch_on_uses_annual_and_explains(self):
        code, env = _value("MRK", 139.17)
        self.assertEqual(code, 200)
        diags = env["data"].get("valuation_diagnostics") or []
        self.assertTrue(any(MARK in d for d in diags), diags)

    def test_switch_off_restores_old_behaviour(self):
        code_on, on = _value("MRK", 139.17)
        code_off, off = _value("MRK", 139.17, enabled=False)
        self.assertEqual((code_on, code_off), (200, 200))
        self.assertFalse(any(MARK in d for d in off["data"].get("valuation_diagnostics") or []))
        base = lambda env: env["data"]["valuation_corridor"]["base_fair_value"]["value_per_share"]
        self.assertGreater(base(on), base(off) * 1.5)


if __name__ == "__main__":
    unittest.main()
