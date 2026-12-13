# -*- coding: utf-8 -*-
"""负债越重，股东要求的回报越高：贝塔的收缩目标与回归目标按本公司负债重新加杠杆。"""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.market_calibration_math import (
    BetaEstimate,
    BetaPrior,
    build_beta_priors,
    relever_beta,
    shrink_beta,
)
from financial_core.engines.valuation_params import load_valuation_params
from financial_reporting import market_calibration as mc


class TestReleverMath(unittest.TestCase):
    def test_same_leverage_is_unchanged(self) -> None:
        self.assertAlmostEqual(relever_beta(1.2, from_debt_to_equity=0.3, to_debt_to_equity=0.3, tax_rate=0.21), 1.2)

    def test_more_debt_raises_beta(self) -> None:
        light = relever_beta(1.0, from_debt_to_equity=0.2, to_debt_to_equity=0.05, tax_rate=0.21)
        heavy = relever_beta(1.0, from_debt_to_equity=0.2, to_debt_to_equity=1.0, tax_rate=0.21)
        self.assertLess(light, 1.0)
        self.assertGreater(heavy, 1.0)
        # βL = βU × (1 + (1 − t) D/E)
        self.assertAlmostEqual(heavy, (1.0 / (1 + 0.79 * 0.2)) * (1 + 0.79 * 1.0))

    def test_reversion_target_default_is_one(self) -> None:
        prior = BetaPrior(mean=0.8, variance=0.04, members=10, scope="INDUSTRY")
        self.assertEqual(shrink_beta(None, prior, mean_reversion=0.5), shrink_beta(None, prior, mean_reversion=0.5, reversion_target=1.0))
        moved, _ = shrink_beta(None, prior, mean_reversion=0.5, reversion_target=1.6)
        self.assertAlmostEqual(moved, 0.5 * 0.8 + 0.5 * 1.6)

    def test_industry_prior_records_median_leverage(self) -> None:
        est = [BetaEstimate(raw=0.5 + i * 0.1, standard_error=0.1, observations=250) for i in range(5)]
        priors, market = build_beta_priors(
            {"telecom": est}, min_members=5, market_mean=1.0, min_variance=0.01,
            debt_to_equity_by_group={"telecom": [0.4, 0.9, 1.0, 1.1, 2.0]},
        )
        self.assertAlmostEqual(priors["telecom"].debt_to_equity, 1.0)
        self.assertIsNone(market.debt_to_equity)


class _Svc:
    data_dir = ROOT / "data"


def _choose(industry: str, de, calibration=None, raw_beta=None):
    risk = {"raw_beta": raw_beta, "raw_beta_se": 0.1, "matched_days": 250, "benchmark_symbol": "SPY"} if raw_beta else {}
    with patch.object(mc, "load_latest_calibration", return_value=calibration), \
         patch("financial_reporting.terminal_mixins._common.resolve_empirical_risk_profile", return_value=risk):
        return mc.resolve_cost_of_capital_choice(
            _Svc(), ticker="TEST", market="US", industry_id=industry, quote={}, raw_vix=20.0,
            debt_to_equity=de, tax_rate=0.21,
        )


class TestChoiceRelevers(unittest.TestCase):
    # 行业去杠杆贝塔表里没有的行业代号：没有自身日线时仍走全市场平均（"general" 不在表里）
    def test_heavy_debt_gets_higher_beta_and_mature_beta(self) -> None:
        light, heavy = _choose("general", 0.05), _choose("general", 1.0)
        self.assertGreater(heavy.beta, light.beta)
        self.assertGreater(heavy.mature_beta, 1.0)
        self.assertLess(light.mature_beta, 1.0)
        self.assertIn("换算杠杆", heavy.beta_basis_zh)

    def test_no_inputs_keeps_old_behaviour(self) -> None:
        plain = _choose("telecom", None)
        self.assertIsNone(plain.mature_beta)
        self.assertAlmostEqual(plain.beta, 1.0)

    def test_banks_are_not_relevered(self) -> None:
        self.assertIn("banks", load_valuation_params()["cost_of_capital"]["beta_shrinkage"]["relever"]["exempt_industries"])
        bank = _choose("banks", 8.0)
        self.assertIsNone(bank.mature_beta)
        self.assertAlmostEqual(bank.beta, 1.0)

    def test_market_leverage_comes_from_calibration(self) -> None:
        cal = {"schema": mc.SCHEMA, "status": "SOLVED", "implied_erp": 0.055, "trading_date": "2026-12-01",
               "constituents": 40, "aggregate_debt_weight": 0.5, "beta_priors": {}}
        # 校准组合本身负债/市值为 1：负债/市值同为 1 的公司回归目标正好是 1
        same = _choose("general", 1.0, calibration=cal)
        self.assertAlmostEqual(same.mature_beta, 1.0)

    def test_measured_beta_part_is_not_relevered(self) -> None:
        # 实测贝塔精确时（标准误小）几乎全取实测值，只有回归部分随负债变化
        light = _choose("telecom", 0.05, raw_beta=0.6)
        heavy = _choose("telecom", 1.0, raw_beta=0.6)
        rev = load_valuation_params()["cost_of_capital"]["beta_shrinkage"]["mean_reversion_weight"]
        self.assertAlmostEqual(heavy.beta - light.beta, rev * (heavy.mature_beta - light.mature_beta), delta=0.03)


if __name__ == "__main__":
    unittest.main()
