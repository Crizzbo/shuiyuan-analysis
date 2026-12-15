# -*- coding: utf-8 -*-
"""手填贝塔须在 0 到 5 之间（2026-12-14.37）：负贝塔会让股权成本低于无风险利率。"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.watersource_terminal_service import WatersourceTerminalService


class AdjustmentBetaBoundsTests(unittest.TestCase):
    def test_negative_or_huge_beta_rejected(self):
        svc = WatersourceTerminalService()
        for beta in (-1, 0, 6):
            code, env = svc.auto_calculate_company_valuation("AAPL", {"beta": beta}, quotes_map={}, skip_ledger_verify=True)
            self.assertEqual(code, 400, beta)
            self.assertEqual(env["error"]["code"], "INVALID_VALUATION_ADJUSTMENT")


if __name__ == "__main__":
    unittest.main()
