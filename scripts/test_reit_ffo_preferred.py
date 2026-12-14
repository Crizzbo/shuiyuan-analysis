# -*- coding: utf-8 -*-
"""房地产信托 FFO 扣优先股股息（reit.ffo_deducts_preferred_dividends，2026-12-14.37）。"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.reit_and_relative_valuation import compute_reit_ffo_valuation

ARGS = dict(net_income=2.0e9, depreciation=1.2e9, operating_cash_flow=3.0e9, shares=175e6, cur_price=280.0,
            risk_free_rate=0.045, net_debt=9e9, assets=20e9, market_equity=49e9, raw_rev_cagr=0.04, currency_symbol="$")


class ReitFfoPreferredTests(unittest.TestCase):
    def test_preferred_dividends_reduce_ffo(self):
        old = compute_reit_ffo_valuation(**ARGS)
        new = compute_reit_ffo_valuation(**ARGS, preferred_dividends=0.2e9)
        self.assertAlmostEqual(old["ffo"] - new["ffo"], 0.2e9, delta=1.0)
        self.assertIn("扣优先股股息", new["diagnostic"])
        self.assertNotIn("扣优先股股息", old["diagnostic"])

    def test_none_or_zero_unchanged(self):
        self.assertEqual(compute_reit_ffo_valuation(**ARGS)["diagnostic"],
                         compute_reit_ffo_valuation(**ARGS, preferred_dividends=0.0)["diagnostic"])


if __name__ == "__main__":
    unittest.main()
