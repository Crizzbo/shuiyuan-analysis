# -*- coding: utf-8 -*-
"""每年都有、金额稳定的无形资产投入从现金流里扣（owner_fcf.deduct_recurring_intangible_capex，2026-12-14.37）。"""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import valuation_corridor_builder as vcb
import financial_reporting.terminal_mixins.valuation_mixin as vm
from financial_reporting.watersource_terminal_service import WatersourceTerminalService


def _owner(recurring):
    return vcb.calibrate_owner_fcf(fcf=100.0, net_inc=80.0, adj_cash_flow=None, depreciation=12.0, capex=-10.0,
                                   intangible_capex=20.0, sbc=0.0, currency_symbol="$", diagnostics=[],
                                   intangible_recurring=recurring)


def _recurring(values):
    with patch.object(vm, "load_sec_history_and_quarter",
                      return_value=([{"intangible_capex": v} for v in values], None)):
        return WatersourceTerminalService()._recurring_intangible_capex("XYZ", "US")


class RecurringIntangibleCapexTests(unittest.TestCase):
    def test_recurring_bypasses_depreciation_trigger(self):
        self.assertEqual(_owner(False)[0], 100.0)
        fcf, flag, _ = _owner(True)
        self.assertEqual(fcf, 80.0)
        self.assertTrue(flag)

    def test_history_rule(self):
        self.assertTrue(_recurring([3.3e9, 2.95e9, 2.66e9]))   # 软件开发，每年相近
        self.assertFalse(_recurring([5.8e9, 0.9e9, 0.45e9]))   # 频谱，忽大忽小
        self.assertFalse(_recurring([0.0, 4e7, 4e7]))           # 有一年没有
        self.assertFalse(_recurring([3e9, 3e9]))                # 年数不够


if __name__ == "__main__":
    unittest.main()
