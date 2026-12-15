"""估值校准回归：贝塔向行业收缩、市场隐含回报反推、成熟期折现、双轨折现与每日校准读写。

纯计算部分用合成数据；读写部分在项目 .cache 临时目录内运行，不读写 data/。
"""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.market_calibration_math import (  # noqa: E402
    BetaEstimate,
    BetaPrior,
    CashFlowStream,
    aggregate_value,
    build_beta_priors,
    ols_beta,
    shrink_beta,
    solve_implied_return,
)
from financial_core.engines import valuation_corridor_builder as vcb  # noqa: E402
from finance_tools.governance_and_pipeline.service import calculate  # noqa: E402
from financial_reporting import market_calibration as mc  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402
from scripts.test_support.frozen_clock import pinned_to_quote_archive  # noqa: E402


class TestBetaShrinkage(unittest.TestCase):
    def test_ols_recovers_known_beta_and_rejects_short_samples(self):
        rng = random.Random(7)
        market = [rng.gauss(0, 0.01) for _ in range(250)]
        asset = [1.5 * m + rng.gauss(0, 0.005) for m in market]
        est = ols_beta(asset, market)
        self.assertAlmostEqual(est.raw, 1.5, delta=0.1)
        self.assertLess(est.standard_error, 0.1)
        self.assertIsNone(ols_beta(asset[:20], market[:20]))

    def test_noisy_estimates_lean_on_industry_precise_ones_keep_their_own(self):
        prior = BetaPrior(mean=1.0, variance=0.04, members=10, scope="INDUSTRY")
        noisy, w_noisy = shrink_beta(BetaEstimate(raw=2.0, standard_error=0.6, observations=250), prior)
        precise, w_precise = shrink_beta(BetaEstimate(raw=2.0, standard_error=0.05, observations=250), prior)
        self.assertLess(w_noisy, 0.2)
        self.assertGreater(w_precise, 0.9)
        self.assertLess(noisy, 1.2)
        self.assertGreater(precise, 1.9)
        self.assertEqual(shrink_beta(None, prior), (1.0, 0.0))
        reverted, _ = shrink_beta(BetaEstimate(raw=0.0, standard_error=0.01, observations=250),
                                  BetaPrior(0.0, 1.0, 10, "INDUSTRY"), mean_reversion=0.33)
        self.assertAlmostEqual(reverted, 0.33, places=2)  # 再向 1 回归三分之一

    def test_priors_use_industry_median_only_with_enough_members(self):
        est = lambda raw: BetaEstimate(raw=raw, standard_error=0.1, observations=250)  # noqa: E731
        priors, market = build_beta_priors(
            {"semis": [est(x) for x in (1.8, 2.0, 2.2, 2.4, 9.0)], "tiny": [est(0.5)]},
            min_members=5, market_mean=1.0, min_variance=0.01,
        )
        self.assertEqual((priors["semis"].mean, priors["semis"].scope), (2.2, "INDUSTRY"))
        self.assertNotIn("tiny", priors)
        self.assertEqual((market.mean, market.scope, market.members), (1.0, "MARKET", 6))


class TestImpliedReturn(unittest.TestCase):
    def _streams(self, rate):
        shapes = [((100.0, 110.0, 120.0), 0.02), ((50.0, 52.0, 54.0), 0.015), ((10.0, 15.0, 20.0), 0.025)]
        out = []
        for flows, g in shapes:
            s = CashFlowStream(cash_flows=flows, terminal_growth=g, enterprise_value=0.0)
            out.append(CashFlowStream(cash_flows=flows, terminal_growth=g, enterprise_value=aggregate_value([s], rate)))
        return out

    def test_solver_recovers_the_rate_prices_were_set_at(self):
        self.assertAlmostEqual(solve_implied_return(self._streams(0.07), lower=0.03, upper=0.3), 0.07, places=5)

    def test_solver_reports_no_solution_instead_of_guessing(self):
        streams = self._streams(0.07)
        self.assertIsNone(solve_implied_return(streams, lower=0.08, upper=0.3))  # 价格高于区间内任何现值
        self.assertIsNone(solve_implied_return(streams, lower=0.02, upper=0.3))  # 下限不高于永续增速


class TestTerminalPhaseDiscount(unittest.TestCase):
    ARGS = dict(cash_flow=100.0, growth_rates=[0.2, 0.15, 0.1], discount_rate=0.12, terminal_growth=0.025,
                shares=10.0, scope="FCFF", net_debt=0.0)

    def test_terminal_rate_defaults_to_explicit_rate_and_lower_mature_rate_raises_value(self):
        same = calculate("multistage_dcf", dict(self.ARGS))["result"]["value_per_share"]
        explicit = calculate("multistage_dcf", dict(self.ARGS, terminal_discount_rate=0.12))["result"]["value_per_share"]
        mature = calculate("multistage_dcf", dict(self.ARGS, terminal_discount_rate=0.08))["result"]["value_per_share"]
        self.assertAlmostEqual(same, explicit, places=9)
        self.assertGreater(mature, same)
        with self.assertRaises(ValueError):
            calculate("multistage_dcf", dict(self.ARGS, terminal_discount_rate=0.02))


class TestTenYearGrowthPath(unittest.TestCase):
    def test_declining_company_converges_to_terminal_growth_without_overshoot(self):
        # 日股仍用经验规则（美股改用历史规律路径，见 test_base_rate_paths.py）
        out = vcb.build_growth_and_discount_scenarios(
            clean_ticker="DECLINE", market="JP", industry_id="general", rev=1e9, op_inc=1e8, net_debt=0.0,
            market_equity=2e9, risk_free_rate=0.04, base_wacc=0.08, long_run_wacc=0.09, base_terminal_wacc=0.08,
            long_run_terminal_wacc=0.09, raw_growth=None, raw_rev_cagr=-0.10, raw_fcf_cagr=-0.10,
            adj_discount_rate=None, adj_terminal_growth=None, diagnostics=[],
        )
        rates, tg = out["base_growth_rates"], out["base_terminal_growth"]
        self.assertEqual(len(rates), 10)
        self.assertEqual(rates, sorted(rates))  # 一路向永续增速回升
        self.assertTrue(all(r <= tg + 1e-9 for r in rates))  # 不越过永续增速

    def test_short_fallback_path_extends_linearly_to_terminal(self):
        self.assertEqual(vcb._extend_to_horizon([0.10, 0.08], 4, 0.02), [0.10, 0.08, 0.05, 0.02])


def _calibration(market="US", day="2026-12-03", status="SOLVED", erp=0.015):
    return {
        "schema": mc.SCHEMA, "market": market, "trading_date": day,
        "generated_at": datetime(2026, 12, 4, tzinfo=timezone.utc).isoformat(), "valuation_params_version": "t",
        "status": status, "constituents": 40, "risk_free_rate": 0.05, "implied_return": 0.05 + erp, "implied_erp": erp,
        "long_run_erp": 0.05, "market_premium_over_long_run_pct": 80.0,
        "beta_priors": {"market": {"mean": 1.0, "variance": 0.3, "members": 40, "scope": "MARKET"},
                        "industries": {"semiconductors": {"mean": 2.2, "variance": 0.2, "members": 12, "scope": "INDUSTRY"}}},
    }


class TestCalibrationStore(unittest.TestCase):
    def setUp(self):
        self.data_dir = project_temp(self, "calibration-") / "data"

    def test_append_only_and_read_by_day_within_max_age(self):
        first = mc.write_calibration(self.data_dir, _calibration())
        self.assertEqual(first, mc.write_calibration(self.data_dir, _calibration()))  # 内容不变不重复写
        self.assertIsNone(mc.load_latest_calibration(self.data_dir, "US", "2026-12-02"))  # 不读“未来”的校准
        self.assertEqual(mc.load_latest_calibration(self.data_dir, "US", "2026-12-04")["implied_erp"], 0.015)
        self.assertIsNone(mc.load_latest_calibration(self.data_dir, "US", "2026-12-20"))  # 超过有效天数
        self.assertIsNone(mc.load_latest_calibration(self.data_dir, "JP", "2026-12-04"))

    def test_prior_and_premium_selection(self):
        cal = _calibration()
        self.assertEqual(mc.beta_prior_for(cal, "semiconductors").scope, "INDUSTRY")
        self.assertEqual(mc.beta_prior_for(cal, "unknown").scope, "MARKET")
        self.assertEqual(mc.beta_prior_for(None, "semiconductors").scope, "DEFAULT")
        self.assertEqual(mc.usable_implied_erp(cal), 0.015)
        self.assertIsNone(mc.usable_implied_erp(_calibration(status="OUT_OF_BOUNDS")))
        self.assertIsNone(mc.usable_implied_erp(None))

    def test_refuses_calibration_without_trading_day(self):
        with self.assertRaises(ValueError):
            mc.write_calibration(self.data_dir, _calibration(day=None))


def _valued(provenance, model="MULTISTAGE_FCFF_DCF", last_cash_flow=120.0):
    return {
        "valuation_model": model,
        "underlying_facts": {"filing_provenance": provenance, "net_debt": 50.0, "market_equity": 2000.0, "risk_free_rate": 0.04},
        "valuation_corridor": {"base_fair_value": {"terminal_growth_pct": 2.5,
                                                   "forecast": [{"cash_flow": 100.0}, {"cash_flow": last_cash_flow}]}},
    }


class TestOfficialFilingGate(unittest.TestCase):
    """市场反推只计三表来自官方底账的公司：人工整理档案的录入错误不能放大到整个市场。"""

    ADMITTED = frozenset({"SEC_EDGAR_COMPANYFACTS"})

    def test_official_filing_is_admitted(self):
        stream, reason = mc.constituent_stream(_valued("SEC_EDGAR_COMPANYFACTS"), self.ADMITTED)
        self.assertIsNone(reason)
        self.assertEqual((stream.cash_flows, stream.enterprise_value, stream.terminal_growth), ((100.0, 120.0), 2050.0, 0.025))

    def test_curated_or_unknown_filing_is_excluded_with_reason(self):
        for provenance in ("UNVERIFIED", None):
            self.assertEqual(mc.constituent_stream(_valued(provenance), self.ADMITTED), (None, "UNOFFICIAL_FILING"))
        # 本就不能用于反推的公司按原因归类，不计入“非官方财报”
        self.assertEqual(mc.constituent_stream(_valued("UNVERIFIED", model="PB_ROE"), self.ADMITTED)[1], "NOT_DCF")
        self.assertEqual(mc.constituent_stream(_valued("UNVERIFIED", last_cash_flow=-1.0), self.ADMITTED)[1],
                         "NEGATIVE_TERMINAL_CASH_FLOW")

    def test_trading_date_follows_majority_not_a_stray_24h_quote(self):
        quotes = [{"timestamp_iso": "2026-12-03T21:00:00Z"}] * 3 + [{"timestamp_iso": "2026-12-04T07:00:16Z"}]  # 末项为美元指数
        self.assertEqual(mc.calibration_trading_date(quotes, "US"), "2026-12-03")
        self.assertIsNone(mc.calibration_trading_date([], "US"))

    def test_config_admits_only_sec_official_ledger(self):
        from financial_core.engines.sec_edgar_collector import OFFICIAL_SEC_PROVENANCE
        from financial_core.engines.valuation_params import load_valuation_params

        self.assertEqual(load_valuation_params()["market_implied"]["admitted_filing_provenances"], [OFFICIAL_SEC_PROVENANCE])


@pinned_to_quote_archive
class TestValuationUsesCalibration(unittest.TestCase):
    """中性价用市场隐含风险溢价、市场回落参考价用长期常规值；没有校准时明示改用长期常规值。"""

    @classmethod
    def setUpClass(cls):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        cls.svc = WatersourceTerminalService()

    def _valuation(self, calibration):
        target = "financial_reporting.market_calibration.load_latest_calibration"
        with patch(target, return_value=calibration):
            code, env = self.svc.auto_calculate_company_valuation("NVDA", skip_ledger_verify=True)
        self.assertEqual(code, 200, env)
        return env["data"]

    def test_market_implied_track_for_fair_value_and_long_run_track_for_market_fallback(self):
        cal = dict(_calibration(), calibration_file="data/snapshots/market_calibration/x.json")
        data = self._valuation(cal)
        wacc, corridor = data["capital_cost_wacc"], data["valuation_corridor"]
        self.assertEqual(wacc["erp_basis"], "MARKET_IMPLIED")
        self.assertAlmostEqual(wacc["equity_risk_premium_pct"], 1.5, places=2)
        self.assertEqual(wacc["market_calibration_file"], cal["calibration_file"])
        self.assertTrue(wacc["beta_basis"].startswith("SHRUNK_TO_"))
        self.assertEqual(corridor["conservative_floor"]["discount_rate_pct"], corridor["base_fair_value"]["discount_rate_pct"])
        self.assertLessEqual(corridor["conservative_floor"]["value_per_share"], corridor["base_fair_value"]["value_per_share"])
        fallback = corridor["market_normalized_value"]
        self.assertGreater(fallback["discount_rate_pct"], corridor["base_fair_value"]["discount_rate_pct"])
        self.assertLess(fallback["value_per_share"], corridor["base_fair_value"]["value_per_share"])

    def test_valuation_reports_filing_provenance(self):
        self.assertEqual(self._valuation(None)["underlying_facts"]["filing_provenance"], "SEC_EDGAR_COMPANYFACTS")
        with patch("financial_reporting.market_calibration.load_latest_calibration", return_value=None):
            code, env = self.svc.auto_calculate_company_valuation("8035", skip_ledger_verify=True)
        self.assertEqual(code, 200, env)
        self.assertEqual(env["data"]["underlying_facts"]["filing_provenance"], "UNVERIFIED")  # 人工整理档案

    def test_insufficient_official_sample_falls_back_and_says_why(self):
        cal = dict(_calibration(status="INSUFFICIENT_CONSTITUENTS"), constituents=0, implied_return=None, implied_erp=None,
                   calibration_file="x.json")
        wacc = self._valuation(cal)["capital_cost_wacc"]
        self.assertEqual(wacc["erp_basis"], "LONG_RUN")
        self.assertIn("官方财报成分股 0 家", wacc["erp_basis_zh"])

    def test_without_calibration_uses_long_run_premium_and_says_so(self):
        data = self._valuation(None)
        wacc = data["capital_cost_wacc"]
        self.assertEqual(wacc["erp_basis"], "LONG_RUN")
        self.assertIn("长期常规", wacc["erp_basis_zh"])
        self.assertIsNone(wacc["market_calibration_file"])
        self.assertIsNone(data["valuation_corridor"]["market_normalized_value"])  # 中性价已按长期常规，没有可回落的市场溢价


class TestCalibrationReinvestmentCap(unittest.TestCase):
    """市场反推与个股估值同一终值口径：设了永续期再投资上限的公司，反推时按试算折现率重算上限。"""

    ARGS = {"cash_flow": 100.0, "growth_rates": [0.06] * 10, "terminal_growth": 0.025, "shares": 1.0,
            "net_debt": 0.0, "scope": "FCFF", "nopat": 110.0}

    def _stream_from_dcf(self, rate, roc):
        kw = dict(self.ARGS, discount_rate=rate, terminal_discount_rate=rate)
        if roc is not None:
            kw["return_on_capital"] = roc
        res = calculate("multistage_dcf", kw)["result"]
        info = vcb._reinvestment_fields(res["terminal_reinvestment"], roc)
        data = {
            "valuation_model": "MULTISTAGE_FCFF_DCF",
            "underlying_facts": {"filing_provenance": "SEC_EDGAR_COMPANYFACTS", "net_debt": 0.0,
                                 "market_equity": res["enterprise_value"], "risk_free_rate": 0.04},
            "valuation_corridor": {"base_fair_value": {"terminal_growth_pct": 2.5, "forecast": res["forecast"],
                                                       "terminal_reinvestment": info}},
        }
        return res, data

    def test_capped_stream_recovers_the_valuation_rate(self):
        for roc in (None, 0.05, 0.20):
            res, data = self._stream_from_dcf(0.08, roc)
            self.assertLess(res["terminal_reinvestment"]["terminal_cash_flow_ratio"], 1.0)  # 上限确实起作用
            stream, reason = mc.constituent_stream(data, frozenset({"SEC_EDGAR_COMPANYFACTS"}), apply_reinvestment_cap=True)
            self.assertIsNone(reason)
            # 反推出的折现率回到个股估值所用的 8%（四舍五入到分，误差很小）
            self.assertAlmostEqual(solve_implied_return([stream], lower=0.03, upper=0.30), 0.08, places=4)

    def test_switch_off_keeps_old_uncapped_stream(self):
        res, data = self._stream_from_dcf(0.08, 0.20)
        stream, _ = mc.constituent_stream(data, frozenset({"SEC_EDGAR_COMPANYFACTS"}))
        self.assertIsNone(stream.final_year_nopat)
        # 不设上限时终值偏高，反推出的回报高于个股估值所用的 8%
        self.assertGreater(solve_implied_return([stream], lower=0.03, upper=0.30), 0.0805)

    def test_ronic_uses_the_higher_of_rate_and_existing_return(self):
        from financial_core.engines.market_calibration_math import terminal_cash_flow
        s = CashFlowStream(cash_flows=(100.0,), terminal_growth=0.025, enterprise_value=0.0, final_year_nopat=100.0)
        self.assertAlmostEqual(terminal_cash_flow(s, 0.10), 75.0)
        s_roc = CashFlowStream(cash_flows=(100.0,), terminal_growth=0.025, enterprise_value=0.0,
                               final_year_nopat=100.0, return_on_capital=0.25)
        self.assertAlmostEqual(terminal_cash_flow(s_roc, 0.10), 90.0)
        uncapped = CashFlowStream(cash_flows=(100.0,), terminal_growth=0.025, enterprise_value=0.0)
        self.assertEqual(terminal_cash_flow(uncapped, 0.10), 100.0)


if __name__ == "__main__":
    unittest.main()
