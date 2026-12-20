# -*- coding: utf-8 -*-
"""高杠杆：折现率不再被硬下限替掉，杠杆风险改由随偿债能力抬高的债务成本承担。"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.cost_of_debt import coverage_spread, resolve_cost_of_debt
from financial_core.engines.valuation_corridor_builder import build_growth_and_discount_scenarios
from financial_core.engines.valuation_params import load_valuation_params

RF = 0.043


def _kd(**kw):
    base = dict(risk_free_rate=RF, market="US", industry_id="telecom",
                interest_expense=7.3e9, debt=165e9, operating_income=28.5e9)
    base.update(kw)
    return resolve_cost_of_debt(**base)


class TestCostOfDebtRisesWithLeverage(unittest.TestCase):
    def test_tables_are_sorted_high_to_low(self) -> None:
        tables = load_valuation_params()["cost_of_capital"]["cost_of_debt"]["coverage_spreads"]
        for table in [tables["default"], *tables["by_industry"].values()]:
            covers = [row[0] for row in table]
            spreads = [row[1] for row in table]
            self.assertEqual(covers, sorted(covers, reverse=True))
            self.assertEqual(spreads, sorted(spreads))

    def test_lower_coverage_costs_more(self) -> None:
        self.assertLess(coverage_spread(10.0, "software"), coverage_spread(3.9, "software"))
        self.assertLess(coverage_spread(3.9, "software"), coverage_spread(1.0, "software"))
        self.assertEqual(coverage_spread(-2.0, "software"), 0.14)

    def test_regulated_utilities_use_gentler_table(self) -> None:
        self.assertLess(coverage_spread(2.5, "regulated_utilities"), coverage_spread(2.5, "telecom"))

    def test_synthetic_spread_beats_old_coupons(self) -> None:
        res = _kd()  # 覆盖 3.9 倍，报表利息率 4.4%
        self.assertEqual(res.basis, "COVERAGE_SYNTHETIC")
        self.assertAlmostEqual(res.rate, RF + 0.0121, places=5)
        self.assertAlmostEqual(res.interest_coverage, 3.9, places=1)

    def test_higher_reported_rate_is_kept(self) -> None:
        res = _kd(interest_expense=10e9, debt=100e9, operating_income=200e9)  # 10%，覆盖 20 倍
        self.assertEqual(res.basis, "XBRL_INTEREST_IMPLIED")
        self.assertAlmostEqual(res.rate, 0.10, places=5)

    def test_bounds_and_fallbacks(self) -> None:
        params = load_valuation_params()["cost_of_capital"]["cost_of_debt"]
        self.assertAlmostEqual(_kd(operating_income=-1e9).rate, RF + params["max_spread_over_risk_free"], places=5)
        self.assertEqual(_kd(interest_expense=None).basis, "HEURISTIC_SPREAD")
        self.assertEqual(_kd(user_rate=0.061).rate, 0.061)
        # 没有营业利润数据时只看报表利息率
        self.assertEqual(_kd(operating_income=None).basis, "XBRL_INTEREST_IMPLIED")


class TestNoHardLeverageFloor(unittest.TestCase):
    def _scenarios(self):
        diag = []
        sc = build_growth_and_discount_scenarios(
            clean_ticker="LEVCO", market="US", industry_id="telecom",
            rev=130e9, op_inc=28e9, net_debt=160e9, market_equity=160e9,
            risk_free_rate=RF, base_wacc=0.068, long_run_wacc=0.07,
            base_terminal_wacc=0.072, long_run_terminal_wacc=0.074,
            raw_growth=None, raw_rev_cagr=0.01, raw_fcf_cagr=0.01,
            adj_discount_rate=None, adj_terminal_growth=None, diagnostics=diag,
        )
        return sc, diag

    def test_discount_rate_follows_cost_of_capital(self) -> None:
        self.assertFalse(load_valuation_params()["leverage"]["discount_floor_enabled"])
        sc, diag = self._scenarios()
        self.assertAlmostEqual(sc["base_discount_rate"], 0.068, places=4)
        self.assertAlmostEqual(sc["base_terminal_discount_rate"], 0.072, places=4)
        self.assertLessEqual(sc["base_terminal_growth"], load_valuation_params()["leverage"]["terminal_growth_cap"])
        self.assertTrue(any("杠杆风险已按偿债能力计入债务成本" in d for d in diag))
        self.assertTrue(any("净负债是营业利润的 5.7 倍" in d for d in diag))

    def test_message_names_operating_income_trigger(self) -> None:
        # 净负债只占市值 15%，但是营业利润的 4.75 倍：按营业利润一项触发，说明里不能写“市值比偏高”
        diag = []
        build_growth_and_discount_scenarios(
            clean_ticker="LEVCO", market="US", industry_id="medical_devices",
            rev=46e9, op_inc=8.1e9, net_debt=38.5e9, market_equity=249e9,
            risk_free_rate=RF, base_wacc=0.075, long_run_wacc=0.08,
            base_terminal_wacc=0.076, long_run_terminal_wacc=0.08,
            raw_growth=None, raw_rev_cagr=0.0, raw_fcf_cagr=0.0,
            adj_discount_rate=None, adj_terminal_growth=None, diagnostics=diag,
        )
        lev = [d for d in diag if "高杠杆保守校准" in d]
        self.assertEqual(len(lev), 1)
        self.assertIn("净负债是营业利润的 4.8 倍（上限 4.5 倍）", lev[0])
        self.assertNotIn("市值比", lev[0])


if __name__ == "__main__":
    unittest.main()
