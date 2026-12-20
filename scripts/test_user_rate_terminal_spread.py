# -*- coding: utf-8 -*-
"""手填折现率只替换预测期，成熟期折现率按自动算出的差同幅移动（discount.user_rate_keeps_terminal_spread，2026-12-14.37）。"""

import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import financial_core.engines.valuation_corridor_builder as vcb
from financial_core.engines.valuation_params import load_valuation_params


def _run(adj, enabled=True):
    params = copy.deepcopy(load_valuation_params())
    params["discount"]["user_rate_keeps_terminal_spread"] = enabled
    args = dict(
        clean_ticker="RATECO", market="US", industry_id="software",
        rev=400e9, op_inc=130e9, net_debt=0.0, market_equity=5e12,
        risk_free_rate=0.045, base_wacc=0.077, long_run_wacc=0.09,
        base_terminal_wacc=0.085, long_run_terminal_wacc=0.095,
        raw_growth=None, raw_rev_cagr=0.06, raw_fcf_cagr=0.06,
        adj_discount_rate=adj, adj_terminal_growth=None, diagnostics=[],
    )
    with patch.object(vcb, "load_valuation_params", return_value=params):
        return vcb.build_growth_and_discount_scenarios(**args)


class UserRateTerminalSpreadTests(unittest.TestCase):
    def test_reentering_shown_rate_reproduces_auto(self):
        auto = _run(None)
        same = _run(auto["base_discount_rate"])
        self.assertAlmostEqual(same["base_terminal_discount_rate"], auto["base_terminal_discount_rate"], places=4)

    def test_higher_rate_shifts_both(self):
        auto = _run(None)
        high = _run(auto["base_discount_rate"] + 0.02)
        self.assertAlmostEqual(high["base_terminal_discount_rate"] - auto["base_terminal_discount_rate"], 0.02, places=4)

    def test_switch_off_uses_one_rate(self):
        self.assertAlmostEqual(_run(0.077, enabled=False)["base_terminal_discount_rate"], 0.077)


if __name__ == "__main__":
    unittest.main()
