# -*- coding: utf-8 -*-
"""股东自由现金流校准阈值来自参数文件 owner_fcf（2026-12-14.10 起），不在代码里另写一份。
只用合成输入，不读写 data/。
"""

from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines import valuation_corridor_builder as vcb  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402


def _run(**kw):
    args = dict(fcf=100.0, net_inc=80.0, adj_cash_flow=None, depreciation=10.0, capex=-10.0,
                intangible_capex=None, sbc=10.0, currency_symbol="$", diagnostics=[])
    args.update(kw)
    return vcb.calibrate_owner_fcf(**args)


class TestOwnerFcfParams(unittest.TestCase):
    def test_keys_present(self):
        rules = load_valuation_params()["owner_fcf"]
        for key in ("intangible_trigger_depreciation_to_capex", "sbc_deduct_above_fcf_share",
                    "converge_depreciation_below_fcf_share", "converge_net_income_multiple",
                    "converge_net_income_floor_multiple"):
            self.assertIn(key, rules)

    def test_sbc_always_deducted_by_default(self):
        self.assertEqual(load_valuation_params()["owner_fcf"]["sbc_deduct_above_fcf_share"], 0.0)
        fcf, _, flag = _run(sbc=1.0)  # 1% 也扣
        self.assertTrue(flag)
        self.assertEqual(fcf, 99.0)
        self.assertEqual(_run(sbc=0.0)[0], 100.0)
        self.assertEqual(_run(sbc=None)[0], 100.0)

    def test_sbc_threshold_read_from_config(self):
        params = copy.deepcopy(load_valuation_params())
        params["owner_fcf"]["sbc_deduct_above_fcf_share"] = 0.18
        with patch.object(vcb, "load_valuation_params", return_value=params):
            fcf, _, flag = _run()
        self.assertFalse(flag)
        self.assertEqual(fcf, 100.0)

    def test_converge_multiple_shared_with_capex_rule(self):
        params = copy.deepcopy(load_valuation_params())
        params["maintenance_capex"]["skip_when_fcf_over_net_income"] = 100.0
        with patch.object(vcb, "load_valuation_params", return_value=params):
            fcf, _, _ = _run(fcf=500.0, net_inc=100.0, depreciation=20.0, capex=-15.0, sbc=None)
        self.assertEqual(fcf, 500.0)  # 倍数调高后不再收敛
        self.assertLess(_run(fcf=500.0, net_inc=100.0, depreciation=20.0, capex=-15.0, sbc=None)[0], 500.0)


if __name__ == "__main__":
    unittest.main()
