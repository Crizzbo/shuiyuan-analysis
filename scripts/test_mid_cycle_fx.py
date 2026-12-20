# -*- coding: utf-8 -*-
"""周期中位现金流：境外公司历史年报数先按同一汇率换成显示币种（data_hygiene.history_cash_flow_fx，2026-12-14.37）。"""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.terminal_mixins import valuation_mixin as vm
from financial_reporting.watersource_terminal_service import WatersourceTerminalService

HISTORY = [{"free_cash_flow": 4.6e9}] * 5  # 加元


class MidCycleFxTests(unittest.TestCase):
    def _mid(self, fx, flag=True):
        svc = WatersourceTerminalService()
        with patch.object(vm, "load_sec_history_and_quarter", return_value=(HISTORY, None)), \
                patch.object(vm, "data_hygiene_flag", return_value=flag):
            return svc._mid_cycle_cash_flow("IMO", "US", "integrated_oil", 3.5e9, "$", [], is_cyclical=True,
                                            fx_multiplier=fx)

    def test_history_converted_before_compare(self):
        mid = self._mid(1 / 1.38)
        self.assertIsNotNone(mid)
        self.assertAlmostEqual(mid, 4.6e9 / 1.38, delta=1e3)

    def test_switch_off_keeps_reporting_currency(self):
        self.assertNotAlmostEqual(self._mid(1 / 1.38, flag=False) or 0.0, 4.6e9 / 1.38, delta=1e6)

    def test_usd_filer_unchanged(self):
        self.assertEqual(self._mid(1.0), self._mid(1.0, flag=False))


if __name__ == "__main__":
    unittest.main()
