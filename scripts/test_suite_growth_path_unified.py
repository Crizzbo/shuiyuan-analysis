# -*- coding: utf-8 -*-
"""综合分析页与个股估值用同一套增长规则（2026-12-14.31）。

个股页有现金流折现估值时，综合分析页直接取它的增长路径；没有估值时，按与个股估值同一份历史规律表的
中性营收路径（含行业修正与自身增速规则），不再用“营收与现金流增速加权 + 三档折算”。开关关掉恢复旧做法。
"""

import copy
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines import valuation_corridor_builder as vcb  # noqa: E402
from financial_core.engines.valuation_params import load_base_valuation_params  # noqa: E402


def _scenarios(industry_id: str, rev_cagr: float):
    return vcb.build_growth_and_discount_scenarios(
        clean_ticker="TEST", market="US", industry_id=industry_id, rev=1e9, op_inc=2e8, net_debt=0.0,
        market_equity=3e9, risk_free_rate=0.04, base_wacc=0.08, long_run_wacc=0.09, base_terminal_wacc=0.08,
        long_run_terminal_wacc=0.09, raw_growth=None, raw_rev_cagr=rev_cagr, raw_fcf_cagr=None,
        adj_discount_rate=None, adj_terminal_growth=None, diagnostics=[], start_conversion=None)


class SameRules(unittest.TestCase):
    def test_helper_matches_stock_valuation_base_revenue_path(self):
        params = load_base_valuation_params()
        for industry, cagr in (("software", 0.18), ("regulated_utilities", 0.03), ("general", -0.05), ("telecom", 0.01)):
            sc = _scenarios(industry, cagr)
            expected = sc["growth_drivers"]["base"]["revenue_growth"]
            got = vcb.base_revenue_growth_path(industry, cagr, sc["base_terminal_growth"], 2e8, 1e9, params)
            self.assertEqual(len(got), params["forecast_years"])
            for a, b in zip(got, expected):
                self.assertAlmostEqual(a, b, places=4, msg=industry)

    def test_config_switch_present(self):
        self.assertTrue(load_base_valuation_params()["growth"]["suite_fallback_from_base_rates"])

    def test_suite_uses_helper_when_switch_on(self):
        src = (PROJECT_ROOT / "financial_reporting" / "comprehensive_finance_suite.py").read_text(encoding="utf-8")
        self.assertIn("base_revenue_growth_path", src)
        self.assertIn('vp["growth"].get("suite_fallback_from_base_rates")', src)


if __name__ == "__main__":
    unittest.main()
