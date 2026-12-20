# -*- coding: utf-8 -*-
"""高杠杆永续增速上限的适用范围（2026-12-14.37）：用户手填不改回；按净资产估值的金融公司与受监管公用事业不适用；
中度杠杆按公司实际增速判断。"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.valuation_corridor_builder import build_growth_and_discount_scenarios
from financial_core.engines.valuation_params import load_valuation_params

RF = 0.043
CAP = load_valuation_params()["leverage"]["terminal_growth_cap"]


def _run(industry="telecom", **kw):
    args = dict(
        clean_ticker="LEVCO", market="US", industry_id=industry,
        rev=130e9, op_inc=28e9, net_debt=160e9, market_equity=160e9,
        risk_free_rate=RF, base_wacc=0.08, long_run_wacc=0.085,
        base_terminal_wacc=0.08, long_run_terminal_wacc=0.085,
        raw_growth=None, raw_rev_cagr=0.01, raw_fcf_cagr=0.01,
        adj_discount_rate=None, adj_terminal_growth=None, diagnostics=[],
    )
    args.update(kw)
    return build_growth_and_discount_scenarios(**args), args["diagnostics"]


class LeverageRuleScopeTests(unittest.TestCase):
    def test_default_still_caps_leveraged_telecom(self):
        sc, _ = _run()
        self.assertAlmostEqual(sc["base_terminal_growth"], CAP)

    def test_user_terminal_growth_is_kept(self):
        sc, diag = _run(adj_terminal_growth=0.03)
        self.assertAlmostEqual(sc["base_terminal_growth"], 0.03)
        self.assertTrue(any("按你填的 3.0%" in d for d in diag))

    def test_book_value_models_are_exempt(self):
        sc, diag = _run(industry="banks", book_value_model=True)
        self.assertGreater(sc["base_terminal_growth"], CAP)
        self.assertFalse(any("高杠杆" in d for d in diag))

    def test_book_value_switch_off_restores_cap(self):
        lev = load_valuation_params()["leverage"]
        saved = lev["exempt_book_value_models"]
        lev["exempt_book_value_models"] = False
        try:
            sc, _ = _run(industry="banks", book_value_model=True)
            self.assertAlmostEqual(sc["base_terminal_growth"], CAP)
        finally:
            lev["exempt_book_value_models"] = saved

    def test_regulated_utilities_are_exempt(self):
        self.assertIn("regulated_utilities", load_valuation_params()["leverage"]["exempt_industries"])
        sc, _ = _run(industry="regulated_utilities")
        self.assertGreater(sc["base_terminal_growth"], CAP)

    def test_moderate_leverage_uses_reported_growth_for_cyclicals(self):
        # 净负债为市值 70%（中度），公司实际增速 12%：不算增长偏弱，不压永续增速
        sc, _ = _run(industry="chemicals", net_debt=70e9, market_equity=100e9, op_inc=40e9,
                     raw_rev_cagr=0.12, raw_fcf_cagr=0.12, is_cyclical=True)
        self.assertGreater(sc["base_terminal_growth"], CAP)


if __name__ == "__main__":
    unittest.main()
