# -*- coding: utf-8 -*-
"""本公司日线不足时按行业贝塔：不再用全市场平均按本公司负债放大。

高负债、低经营风险的行业（公用事业、电信）原来会被放大到 1.6 以上；现在用当日市场校准里该行业的实测平均，
没有时用参数文件的行业去杠杆贝塔（cost_of_capital.beta_shrinkage.industry_asset_beta，Damodaran 美国行业数据），
都按本公司有息负债/市值换算杠杆，再与实测贝塔一样向 1 回归 mean_reversion_weight。

运行：python3 -m unittest scripts.test_beta_industry_asset_prior
"""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.industry_catalog_data import INDUSTRY_RECORDS
from financial_core.engines.market_calibration_math import relever_beta
from financial_core.engines.valuation_params import load_valuation_params
from financial_reporting import market_calibration as mc

SHRINK = load_valuation_params()["cost_of_capital"]["beta_shrinkage"]
TABLE = SHRINK["industry_asset_beta"]["by_industry"]
LO, HI = SHRINK["final_bounds"]
W = SHRINK["mean_reversion_weight"]


def _pulled(b):
    return round(max(LO, min(HI, (1 - W) * b + W * SHRINK["market_mean"])), 4)


class _Svc:
    data_dir = ROOT / "data"


def _choose(industry, de, calibration=None, raw_beta=None, adj_beta=None):
    risk = {"raw_beta": raw_beta, "raw_beta_se": 0.1, "matched_days": 250, "benchmark_symbol": "SPY"} if raw_beta else {}
    with patch.object(mc, "load_latest_calibration", return_value=calibration), \
         patch("financial_reporting.terminal_mixins._common.resolve_empirical_risk_profile", return_value=risk):
        return mc.resolve_cost_of_capital_choice(
            _Svc(), ticker="TEST", market="US", industry_id=industry, quote={}, raw_vix=20.0,
            debt_to_equity=de, tax_rate=0.21, adj_beta=adj_beta,
        )


class TestIndustryAssetBetaTable(unittest.TestCase):
    def test_table_covers_every_relevered_industry(self) -> None:
        exempt = set(SHRINK["relever"]["exempt_industries"])
        self.assertEqual(set(TABLE), set(INDUSTRY_RECORDS) - exempt)
        self.assertEqual(set(TABLE), set(SHRINK["industry_asset_beta"]["sources"]))
        self.assertTrue(all(0.1 <= v <= 2.0 for v in TABLE.values()))
        self.assertLess(TABLE["regulated_utilities"], TABLE["software"])


class TestNoDailyBars(unittest.TestCase):
    def test_utility_with_heavy_debt_is_no_longer_inflated(self) -> None:
        old_style = _choose("general", 1.07)  # 表里没有的行业：仍走全市场平均按负债放大（再向 1 回归）
        utility = _choose("regulated_utilities", 1.07)
        self.assertGreater(old_style.beta, 1.3)
        expected = relever_beta(TABLE["regulated_utilities"], from_debt_to_equity=0.0, to_debt_to_equity=1.07, tax_rate=0.21)
        self.assertAlmostEqual(utility.beta, _pulled(expected))
        self.assertGreater(utility.beta, expected)  # 低贝塔向 1 拉
        self.assertEqual(utility.beta_basis, "INDUSTRY_ASSET_PRIOR")
        self.assertEqual(utility.mature_beta, utility.beta)
        self.assertIn("去杠杆贝塔", utility.beta_basis_zh)
        self.assertIn("再向 1 回归", utility.beta_basis_zh)

    def test_telecom_is_relevered_from_table(self) -> None:
        tel = _choose("telecom", 1.0)
        expected = relever_beta(TABLE["telecom"], from_debt_to_equity=0.0, to_debt_to_equity=1.0, tax_rate=0.21)
        self.assertAlmostEqual(tel.beta, _pulled(expected))
        self.assertGreater(_choose("telecom", 2.0).beta, tel.beta)

    def test_calibrated_industry_mean_comes_first(self) -> None:
        cal = {"schema": mc.SCHEMA, "status": "SOLVED", "implied_erp": 0.055, "trading_date": "2026-12-01",
               "constituents": 40, "aggregate_debt_weight": 0.2,
               "beta_priors": {"industries": {"telecom": {"mean": 0.7, "variance": 0.04, "members": 8,
                                                          "scope": "INDUSTRY", "debt_to_equity": 0.9}}}}
        tel = _choose("telecom", 0.9, calibration=cal)
        self.assertEqual(tel.beta_basis, "INDUSTRY_PRIOR")
        self.assertAlmostEqual(tel.beta, _pulled(0.7))

    def test_measured_beta_and_user_beta_unchanged(self) -> None:
        measured = _choose("regulated_utilities", 1.07, raw_beta=0.4)
        self.assertTrue(measured.beta_basis.startswith("SHRUNK_TO_"))
        user = _choose("regulated_utilities", 1.07, adj_beta=0.9)
        self.assertEqual((user.beta, user.beta_basis), (0.9, "USER_CUSTOM_BETA"))

    def test_banks_keep_old_path(self) -> None:
        self.assertNotIn("banks", TABLE)
        self.assertAlmostEqual(_choose("banks", 8.0).beta, 1.0)


def _shrunk(raw, prior_mean, prior_var, se=0.1):
    w = prior_var / (prior_var + se ** 2)
    return (1 - W) * (w * raw + (1 - w) * prior_mean) + W * SHRINK["market_mean"]


class TestMeasuredBetaUsesIndustryBeta(unittest.TestCase):
    """2026-12-14.12 起：有实测贝塔时也向行业贝塔收缩、向 1 回归，永续期贝塔与没有日线时同一个行业贝塔。"""

    def test_utility_measured_shrinks_to_industry_and_reverts_to_one(self) -> None:
        anchor = relever_beta(TABLE["regulated_utilities"], from_debt_to_equity=0.0, to_debt_to_equity=1.07, tax_rate=0.21)
        measured = _choose("regulated_utilities", 1.07, raw_beta=0.45)
        self.assertEqual(measured.beta_basis, "SHRUNK_TO_INDUSTRY_ASSET")
        var = SHRINK["default_prior_variance"]
        self.assertAlmostEqual(measured.beta, round(max(LO, min(HI, _shrunk(0.45, anchor, var))), 4))
        self.assertLess(measured.beta, 0.8)  # 旧口径向按负债放大后的 1.6 以上回归，会被拉到 0.9 左右
        self.assertIn("再向 1.00 回归", measured.beta_basis_zh)

    def test_terminal_beta_matches_no_data_path(self) -> None:
        for industry, de in (("regulated_utilities", 1.07), ("telecom", 1.0), ("software", 0.05)):
            measured = _choose(industry, de, raw_beta=0.9)
            no_data = _choose(industry, de)
            self.assertAlmostEqual(measured.mature_beta, no_data.beta, msg=industry)
            self.assertAlmostEqual(no_data.mature_beta, no_data.beta, msg=industry)

    def test_calibrated_industry_prior_used_for_measured(self) -> None:
        cal = {"schema": mc.SCHEMA, "status": "SOLVED", "implied_erp": 0.055, "trading_date": "2026-12-01",
               "constituents": 40, "aggregate_debt_weight": 0.2,
               "beta_priors": {"industries": {"telecom": {"mean": 0.7, "variance": 0.04, "members": 8,
                                                          "scope": "INDUSTRY", "debt_to_equity": 0.9}}}}
        tel = _choose("telecom", 0.9, calibration=cal, raw_beta=0.5)
        self.assertEqual(tel.beta_basis, "SHRUNK_TO_INDUSTRY")
        self.assertAlmostEqual(tel.beta, round(_shrunk(0.5, 0.7, 0.04), 4))
        self.assertAlmostEqual(tel.mature_beta, _pulled(0.7))

    def test_switches_restore_old_behaviour(self) -> None:
        params = load_valuation_params()
        coc = params["cost_of_capital"]
        shrink = dict(coc["beta_shrinkage"],
                      relever=dict(coc["beta_shrinkage"]["relever"], relever_reversion_target=True),
                      industry_asset_beta=dict(coc["beta_shrinkage"]["industry_asset_beta"], apply_to_measured=False))
        old = dict(params, cost_of_capital=dict(coc, beta_shrinkage=shrink))
        with patch.object(mc, "load_valuation_params", return_value=old):
            measured = _choose("regulated_utilities", 1.07, raw_beta=0.45)
        target = relever_beta(1.0, from_debt_to_equity=shrink["relever"]["market_debt_to_equity"]["US"],
                              to_debt_to_equity=1.07, tax_rate=0.21)
        self.assertEqual(measured.beta_basis, "SHRUNK_TO_DEFAULT")
        self.assertAlmostEqual(measured.mature_beta, target)
        self.assertGreater(measured.beta, 0.8)


if __name__ == "__main__":
    unittest.main()
