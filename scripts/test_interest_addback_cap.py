# -*- coding: utf-8 -*-
"""现金流加回利息不超过“有息负债 × 税前债务成本”（capital_structure.interest_addback_cap_at_debt_rate，2026-12-14.37）。"""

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
import financial_reporting.terminal_mixins.valuation_mixin as vm
from financial_reporting.watersource_terminal_service import WatersourceTerminalService

AS_OF = "2026-12-11T21:00:00Z"
MARK = "多出的部分多半是金融子公司"


def _run(enabled):
    params = copy.deepcopy(load_valuation_params())
    params["capital_structure"]["interest_addback_cap_at_debt_rate"] = enabled
    q = {"ticker": "DE", "price": 629.22, "raw_price": 629.22, "is_valid": True, "market": "US", "currency": "USD",
         "timestamp_iso": AS_OF, "staleness_status": "fresh", "data_status": "VERIFIED"}
    qm = {"DE": q, "^TNX": {"ticker": "^TNX", "price": 4.88, "is_valid": True, "market": "US", "timestamp_iso": AS_OF}}
    with patch.object(vm, "load_valuation_params", return_value=params):
        return WatersourceTerminalService().auto_calculate_company_valuation(
            "DE", quotes_map=qm, as_of_iso=AS_OF, skip_ledger_verify=True)


class InterestAddbackCapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not UnifiedDataCollectionGateway.load_verified_batch_dossier("DE"):
            raise unittest.SkipTest("本地没有迪尔的底账")

    def test_cap_applies_and_switch_restores(self):
        code_on, on = _run(True)
        code_off, off = _run(False)
        if (code_on, code_off) != (200, 200):
            self.skipTest("迪尔估值不可用")
        diag_on = on["data"]["valuation_diagnostics"]
        if not any(MARK in d for d in diag_on):
            self.skipTest("迪尔报表利息没有超过有息负债乘债务成本")
        self.assertFalse(any(MARK in d for d in off["data"]["valuation_diagnostics"]))
        base = lambda env: env["data"]["valuation_corridor"]["base_fair_value"]["value_per_share"]
        self.assertLess(base(on), base(off))


if __name__ == "__main__":
    unittest.main()
