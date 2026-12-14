"""估值分流、折旧科目检查、少数股东与优先股扣除、周期低谷平滑、消息方向的回归测试（2026-12-14 用户定的 7 项修正）。

运行：python -m unittest scripts/test_valuation_model_routing.py
"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import valuation_profile as vp  # noqa: E402
from financial_core.engines.sec_xbrl_tags import (  # noqa: E402
    DEPRECIATION_TAGS,
    order_depreciation_tags_for_company,
)
from financial_core.engines.valuation_corridor_builder import execute_corridor_valuation  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402


class ModelRoutingProfiles(unittest.TestCase):
    """细分业务决定估值处理（valuation_params.model_routing）。"""

    def _p(self, ticker, industry):
        return vp.resolve_valuation_profile(ticker, industry)

    def test_refiners_are_cyclical_pipelines_are_not(self):
        self.assertEqual(self._p("VLO", "midstream")["profile_id"], "refining")
        self.assertTrue(self._p("VLO", "midstream")["cyclical"])
        self.assertTrue(self._p("PBF", "midstream")["cyclical"])  # 无 GICS 行，按代码名单
        self.assertFalse(self._p("KMI", "midstream")["cyclical"])

    def test_insurance_brokers_use_cash_flow(self):
        p = self._p("AON", "insurance")
        self.assertEqual(p["profile_id"], "insurance_broker")
        self.assertFalse(p["residual_income"])
        self.assertFalse(p["financial_balance_sheet"])
        self.assertTrue(self._p("CB", "insurance")["residual_income"])  # 承保公司不变

    def test_custody_banks_and_brokers_use_residual_income(self):
        for t in ("STT", "NTRS", "SCHW", "IBKR", "BK", "BNY"):
            p = self._p(t, "asset_management")
            self.assertTrue(p["residual_income"], t)
            self.assertTrue(p["financial_balance_sheet"], t)
        self.assertFalse(self._p("BLK", "asset_management")["residual_income"])  # 资管公司仍按现金流

    def test_specialty_chemicals_not_cyclical_commodity_still_cyclical(self):
        for t in ("LIN", "APD", "SHW", "ECL", "PPG"):
            self.assertFalse(self._p(t, "chemicals")["cyclical"], t)
        for t in ("LYB", "ALB", "DOW", "CF", "MOS"):
            self.assertTrue(self._p(t, "chemicals")["cyclical"], t)

    def test_regulated_utilities_use_residual_income_with_own_roe_rule(self):
        p = self._p("SO", "regulated_utilities")
        self.assertTrue(p["residual_income"])
        self.assertFalse(p["financial_balance_sheet"])
        self.assertEqual(p["residual_income_params"]["terminal_roe_bounds"], [0.06, 0.12])
        self.assertEqual(p["residual_income_params"]["retention"], 0.65)  # 未覆盖的沿用通用参数

    def test_switch_off_restores_industry_defaults(self):
        params = copy.deepcopy(load_valuation_params())
        params["model_routing"]["enabled"] = False
        with patch.object(vp, "load_valuation_params", return_value=params):
            self.assertFalse(vp.resolve_valuation_profile("VLO", "midstream")["cyclical"])
            self.assertTrue(vp.resolve_valuation_profile("AON", "insurance")["residual_income"])
            self.assertFalse(vp.resolve_valuation_profile("STT", "asset_management")["residual_income"])
            self.assertTrue(vp.resolve_valuation_profile("LIN", "chemicals")["cyclical"])
            self.assertFalse(vp.resolve_valuation_profile("SO", "regulated_utilities")["residual_income"])


def _annual(val, end="2025-12-31", start="2025-01-01", filed="2026-02-20"):
    return {"form": "10-K", "start": start, "end": end, "filed": filed, "val": val}


class DepreciationTagSanity(unittest.TestCase):
    def test_tiny_first_tag_is_replaced_by_full_total(self):
        ns = {
            "DepreciationAndAmortization": {"units": {"USD": [_annual(63e6)]}},
            "Depreciation": {"units": {"USD": [_annual(2.3e9)]}},
            "DepreciationAmortizationAndAccretionNet": {"units": {"USD": [_annual(3.158e9)]}},
        }
        order = order_depreciation_tags_for_company(DEPRECIATION_TAGS, [ns], 0.5)
        self.assertEqual(order[0], "DepreciationAmortizationAndAccretionNet")
        self.assertEqual(sorted(order), sorted(DEPRECIATION_TAGS))

    def test_close_values_keep_order(self):
        first = next(t for t in DEPRECIATION_TAGS)
        other = next(t for t in DEPRECIATION_TAGS if t != first)
        ns = {first: {"units": {"USD": [_annual(1.0e9)]}}, other: {"units": {"USD": [_annual(1.3e9)]}}}
        self.assertEqual(order_depreciation_tags_for_company(DEPRECIATION_TAGS, [ns], 0.5), tuple(DEPRECIATION_TAGS))

    def test_older_year_tag_does_not_compete(self):
        first = DEPRECIATION_TAGS[0]
        other = DEPRECIATION_TAGS[1]
        ns = {first: {"units": {"USD": [_annual(1.0e8)]}},
              other: {"units": {"USD": [_annual(9e9, end="2023-12-31", start="2023-01-01", filed="2024-02-20")]}}}
        self.assertEqual(order_depreciation_tags_for_company(DEPRECIATION_TAGS, [ns], 0.5), tuple(DEPRECIATION_TAGS))


def _scenarios(cons_cash_flow=None, weight=0.5):
    return {
        "base_discount_rate": 0.08, "cons_discount_rate": 0.08, "opt_discount_rate": 0.08,
        "base_terminal_growth": 0.02, "cons_terminal_growth": 0.02, "opt_terminal_growth": 0.02,
        "base_growth_rates": [0.05] * 5, "cons_growth_rates": [0.02] * 5, "opt_growth_rates": [0.08] * 5,
        "growth_basis": "OFFICIAL_BASE_RATES", "normalized_discount_rate": None, "normalized_terminal_discount_rate": None,
        "base_terminal_discount_rate": 0.08, "cons_terminal_discount_rate": 0.08, "opt_terminal_discount_rate": 0.08,
        "cons_cash_flow": cons_cash_flow, "cyclical_current_weight_in_base": weight if cons_cash_flow else 1.0,
    }


class CorridorClaimsAndTrough(unittest.TestCase):
    def _run(self, fcf=100.0, cons_cash_flow=None, other_claims=0.0):
        seen = []

        def calc(method, params):
            seen.append((params["cash_flow"], params.get("net_debt")))
            return {"result": {"value_per_share": params["cash_flow"] / params["shares"], "enterprise_value": params["cash_flow"]}}

        execute_corridor_valuation(calc, use_residual_income=False, cur_price=0.0, currency_symbol="$", shares=10.0,
                                   equity=1000.0, net_inc=100.0, fcf=fcf, net_debt=300.0, ke_val_dec=0.09,
                                   long_run_ke_dec=0.09, adj_discount_rate=None, scenarios=_scenarios(cons_cash_flow),
                                   after_tax_interest=0.0, other_claims=other_claims)
        return seen

    def test_minority_and_preferred_added_to_net_debt(self):
        for _cf, nd in self._run(other_claims=120.0):
            self.assertEqual(nd, 420.0)
        for _cf, nd in self._run():
            self.assertEqual(nd, 300.0)

    def test_peak_year_unchanged(self):
        base, cons, opt = [cf for cf, _ in self._run(fcf=100.0, cons_cash_flow=60.0)]
        self.assertEqual((cons, base, opt), (60.0, 80.0, 100.0))

    def test_trough_year_lifts_optimistic_not_conservative(self):
        base, cons, opt = [cf for cf, _ in self._run(fcf=60.0, cons_cash_flow=100.0)]
        self.assertEqual((cons, base, opt), (60.0, 80.0, 100.0))


class ResidualIncomeParamsFromConfig(unittest.TestCase):
    def _ri(self, params=None, equity=1000.0):
        def calc(method, p):
            return {"result": {"value_per_share": 1.0, "enterprise_value": 1.0}}
        out = execute_corridor_valuation(calc, use_residual_income=True, cur_price=50.0, currency_symbol="$", shares=10.0,
                                         equity=equity, net_inc=120.0, fcf=0.0, net_debt=0.0, ke_val_dec=0.09,
                                         long_run_ke_dec=0.09, adj_discount_rate=None, scenarios=_scenarios(),
                                         residual_income_params=params)
        return out["corridor_block"]

    def test_default_params_reproduce_old_constants(self):
        a = self._ri()
        b = self._ri(dict(load_valuation_params()["residual_income"]))
        self.assertEqual(a, b)

    def test_utility_params_change_terminal_roe(self):
        util = dict(load_valuation_params()["residual_income"])
        util.update({"terminal_roe_trailing_weight": 1.0, "terminal_roe_ke_weight": 0.0, "terminal_roe_bounds": [0.06, 0.12]})
        self.assertNotEqual(self._ri(), self._ri(util))


class MidCycleTwoSided(unittest.TestCase):
    def _mid(self, current, flows, owner_adjustment=0.0, two_sided=True, same_basis=True):
        from financial_reporting.terminal_mixins import valuation_mixin as vm

        params = copy.deepcopy(load_valuation_params())
        params["cyclical"]["two_sided"] = two_sided
        params["cyclical"]["same_basis_mid_cycle"] = same_basis
        history = [{"free_cash_flow": f} for f in flows]
        diags = []
        with patch.object(vm, "load_valuation_params", return_value=params), \
                patch.object(vm, "load_sec_history_and_quarter", return_value=(history, None)):
            out = vm.TerminalValuationMixin._mid_cycle_cash_flow(
                type("S", (), {"data_dir": ROOT / "data"})(), "FCX", "US", "mining", current, "$", diags,
                is_cyclical=True, owner_adjustment=owner_adjustment)
        return out, diags

    def test_trough_returns_mid_when_two_sided(self):
        mid, diags = self._mid(1.0e9, [2e9, 3e9, 2.5e9, 2e9, 3e9])
        self.assertAlmostEqual(mid, 2.5e9)
        self.assertIn("周期低谷", diags[0])

    def test_trough_ignored_when_switch_off(self):
        mid, _ = self._mid(1.0e9, [2e9, 3e9, 2.5e9, 2e9, 3e9], two_sided=False)
        self.assertIsNone(mid)

    def test_same_basis_applies_owner_adjustment(self):
        mid, _ = self._mid(5.0e9, [2e9, 3e9, 2.5e9, 2e9, 3e9], owner_adjustment=-0.5e9)
        self.assertAlmostEqual(mid, 2.0e9)
        mid_old, _ = self._mid(5.0e9, [2e9, 3e9, 2.5e9, 2e9, 3e9], owner_adjustment=-0.5e9, same_basis=False)
        self.assertAlmostEqual(mid_old, 2.5e9)


class NetIncomeExcludesMinority(unittest.TestCase):
    """年报只申报合并净利润时，净利润减去少数股东损益（financial_basis.net_income_excludes_minority_interest）。"""

    FCX = ROOT / "data" / "official_filings" / "sec" / "CIK0000831259.json"

    def _facts(self, enabled=True):
        import json
        from financial_core.engines import sec_edgar_collector as sec

        if not self.FCX.exists():
            self.skipTest("本地没有自由港的 SEC 底账")
        params = copy.deepcopy(load_valuation_params())
        params["financial_basis"]["net_income_excludes_minority_interest"] = enabled
        with patch.object(sec, "load_valuation_params", return_value=params):
            return sec.OfficialSecEdgarCollector.extract_aligned_financial_facts(
                json.loads(self.FCX.read_text(encoding="utf-8")), ticker="FCX", prefer_year=2025)

    def test_fcx_net_income_is_parent_share(self):
        facts = self._facts()
        self.assertAlmostEqual(facts.net_income / 1e9, 2.204, places=2)
        self.assertEqual(facts.net_income_basis, "CONSOLIDATED_MINUS_MINORITY")

    def test_switch_off_keeps_consolidated(self):
        facts = self._facts(enabled=False)
        self.assertAlmostEqual(facts.net_income / 1e9, 4.152, places=2)


class NetIncomeCommonStockholdersFallback(unittest.TestCase):
    """通常的净利润科目年报里没有数时，改用“归属普通股股东净利润”（BKNG 2011 年起只报这一科目）。"""

    BKNG = ROOT / "data" / "official_filings" / "sec" / "CIK0001075531.json"

    def test_bkng_net_income_from_common_stockholders_tag(self):
        import json
        from financial_core.engines import sec_edgar_collector as sec
        from financial_core.engines.sec_history_extractor import extract_multi_year_history

        if not self.BKNG.exists():
            self.skipTest("本地没有缤客的 SEC 底账")
        raw = json.loads(self.BKNG.read_text(encoding="utf-8"))
        facts = sec.OfficialSecEdgarCollector.extract_aligned_financial_facts(raw, ticker="BKNG", prefer_year=2025)
        self.assertAlmostEqual(facts.net_income / 1e9, 5.404, places=2)
        self.assertAlmostEqual(facts.net_income_prior / 1e9, 5.882, places=2)
        self.assertEqual(facts.net_income_basis, "AVAILABLE_TO_COMMON_STOCKHOLDERS")
        rows = {r["fiscal_year"]: r for r in extract_multi_year_history(sec.OfficialSecEdgarCollector, raw, max_years=6)}
        self.assertAlmostEqual(rows[2024]["net_income"] / 1e9, 5.882, places=2)

    def test_reported_tag_still_preferred(self):
        import json
        from financial_core.engines import sec_edgar_collector as sec

        abt = ROOT / "data" / "official_filings" / "sec" / "CIK0000001800.json"
        if not abt.exists():
            self.skipTest("本地没有雅培的 SEC 底账")
        facts = sec.OfficialSecEdgarCollector.extract_aligned_financial_facts(
            json.loads(abt.read_text(encoding="utf-8")), ticker="ABT", prefer_year=2025)
        self.assertEqual(facts.net_income_basis, "REPORTED")


class NegativeScenarioFlagged(unittest.TestCase):
    def test_negative_value_reported(self):
        def calc(method, params):
            return {"result": {"value_per_share": (params["cash_flow"] * 10 - params["net_debt"]) / params["shares"],
                               "enterprise_value": params["cash_flow"] * 10}}

        out = execute_corridor_valuation(calc, use_residual_income=False, cur_price=0.0, currency_symbol="$", shares=10.0,
                                         equity=1000.0, net_inc=100.0, fcf=60.0, net_debt=500.0, ke_val_dec=0.09,
                                         long_run_ke_dec=0.09, adj_discount_rate=None, scenarios=_scenarios(100.0),
                                         after_tax_interest=0.0, other_claims=200.0)
        self.assertEqual(out["scenarios_below_zero"], ["conservative"])
        self.assertEqual(out["corridor_block"]["conservative_floor"]["value_per_share"], 0.0)


class RefiningTerminalGrowthAndMiningAddBack(unittest.TestCase):
    """炼油永续增速 1%、中性按五年平均；矿业加回扩张期资本开支（valuation_params 2026-12-14.19）。"""

    def test_refining_profile_overrides(self):
        prof = vp.resolve_valuation_profile("VLO", "midstream")
        self.assertEqual(prof["profile_id"], "refining")
        self.assertAlmostEqual(prof["terminal_growth"], 0.01)
        self.assertAlmostEqual(prof["current_weight_in_base"], 0.0)
        other = vp.resolve_valuation_profile("KMI", "midstream")
        self.assertIsNone(other["terminal_growth"])
        self.assertIsNone(other["current_weight_in_base"])

    def _scen(self, **kw):
        from financial_core.engines.valuation_corridor_builder import build_growth_and_discount_scenarios

        diags = []
        args = dict(clean_ticker="VLO", market="US", industry_id="midstream", rev=1000.0, op_inc=100.0, net_debt=0.0,
                    market_equity=1000.0, risk_free_rate=0.043, base_wacc=0.07, long_run_wacc=0.08,
                    base_terminal_wacc=0.07, long_run_terminal_wacc=0.08, raw_growth="3,3,3", raw_rev_cagr=None,
                    raw_fcf_cagr=None, adj_discount_rate=None, adj_terminal_growth=None, diagnostics=diags,
                    mid_cycle_cash_flow=50.0, is_cyclical=True)
        args.update(kw)
        return build_growth_and_discount_scenarios(**args), diags

    def test_terminal_growth_cap_and_weight(self):
        out, diags = self._scen(terminal_growth_cap=0.01, current_weight_in_base=0.0)
        self.assertAlmostEqual(out["base_terminal_growth"], 0.01)
        self.assertEqual(out["cyclical_current_weight_in_base"], 0.0)
        self.assertTrue(any("细分业务永续增速" in d for d in diags))
        default, _ = self._scen()
        self.assertAlmostEqual(default["base_terminal_growth"], load_valuation_params()["discount"]["terminal_growth"]["US"])
        self.assertEqual(default["cyclical_current_weight_in_base"], load_valuation_params()["cyclical"]["current_weight_in_base"])

    def test_user_terminal_growth_not_overridden(self):
        out, _ = self._scen(terminal_growth_cap=0.01, adj_terminal_growth=0.02)
        self.assertAlmostEqual(out["base_terminal_growth"], 0.02)

    def _add_back(self, industry, params=None):
        from financial_core.engines import valuation_corridor_builder as vcb

        diags = []
        with patch.object(vcb, "load_valuation_params", return_value=params or load_valuation_params()):
            return vcb.add_back_growth_capex(fcf=100.0, capex=-450.0, depreciation=150.0, operating_income=400.0,
                                             net_income=250.0, industry_id=industry, currency_symbol="$",
                                             diagnostics=diags, is_cyclical=True), diags

    def test_mining_adds_back_growth_capex(self):
        (fcf, growth), diags = self._add_back("mining")
        self.assertEqual((fcf, growth), (400.0, 300.0))
        self.assertTrue(any("矿业的新矿与扩产" in d for d in diags))

    def test_other_cyclical_still_excluded(self):
        (fcf, growth), _ = self._add_back("chemicals")
        self.assertEqual((fcf, growth), (100.0, None))

    def test_switch_off_restores_old(self):
        params = copy.deepcopy(load_valuation_params())
        params["maintenance_capex"]["cyclical_add_back_industries"] = []
        (fcf, growth), _ = self._add_back("mining", params)
        self.assertEqual((fcf, growth), (100.0, None))


class MemoryStorageCyclical(unittest.TestCase):
    def test_memory_tickers_cyclical(self):
        for ticker, industry in (("MU", "semiconductors"), ("SNDK", "hardware"), ("WDC", "hardware"), ("STX", "hardware")):
            prof = vp.resolve_valuation_profile(ticker, industry)
            self.assertEqual(prof["profile_id"], "memory_storage", ticker)
            self.assertTrue(prof["cyclical"], ticker)
        self.assertFalse(vp.resolve_valuation_profile("NVDA", "semiconductors")["cyclical"])


class ConversionStartSameBasis(unittest.TestCase):
    """现金转化率起点按校准后的股东自由现金流（growth.conversion_start_after_owner_adjustments）。"""

    def _start_conversion(self, enabled):
        import re
        import financial_reporting.terminal_mixins.valuation_mixin as vm
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        if not (ROOT / "data" / "official_filings" / "sec" / "CIK0000310158.json").exists():
            self.skipTest("本地没有默克的 SEC 底账")
        params = copy.deepcopy(load_valuation_params())
        params["growth"]["conversion_start_after_owner_adjustments"] = enabled
        # 本组用默克最近四季被一次性费用压低的利润作例子；盈利锚改用年报的开关另见 test_ttm_earnings_anchor
        params["financial_basis"]["ttm_earnings_anchor_fallback"]["enabled"] = False
        as_of = "2026-12-11T21:00:00Z"
        quote = {"price": 139.17, "raw_price": 139.17, "is_valid": True, "market": "US", "currency": "USD",
                 "timestamp_iso": as_of, "staleness_status": "fresh", "data_status": "VERIFIED"}
        qm = {"^TNX": {"ticker": "^TNX", "price": 4.88, "is_valid": True, "market": "US", "timestamp_iso": as_of},
              "MRK": {"ticker": "MRK", **quote}}
        with patch("financial_reporting.market_calibration.load_latest_calibration", return_value=None), \
                patch.object(vm, "load_valuation_params", return_value=params):
            code, env = WatersourceTerminalService().auto_calculate_company_valuation(
                "MRK", quotes_map=qm, as_of_iso=as_of, skip_ledger_verify=True)
        if code != 200:
            self.skipTest(f"默克估值不可用：{code}")
        text = next((d for d in env["data"]["valuation_diagnostics"] if "现金转化率由当年" in d), None)
        if text is None:
            self.skipTest("默克没有走现金转化率路径")
        return float(re.search(r"现金转化率由当年 ([0-9.]+)", text).group(1))

    def test_start_uses_owner_cash_flow(self):
        new, old = self._start_conversion(True), self._start_conversion(False)
        self.assertLess(new, 1.5)
        self.assertGreater(old, 2.0)


class TerminalReinvestmentBasis(unittest.TestCase):
    """永续期再投资上限：加回无形资产摊销、新增投资回报率不计商誉（terminal_reinvestment 两个开关，2026-12-14.25 起）。"""

    def _run(self, add_back, ex_goodwill):
        import financial_reporting.terminal_mixins.valuation_mixin as vm
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        if not (ROOT / "data" / "official_filings" / "sec" / "CIK0000001800.json").exists():
            self.skipTest("本地没有雅培的 SEC 底账")
        params = copy.deepcopy(load_valuation_params())
        params["terminal_reinvestment"]["add_back_acquired_amortization"] = add_back
        params["terminal_reinvestment"]["return_on_new_capital_excludes_goodwill"] = ex_goodwill
        as_of = "2026-12-11T21:00:00Z"
        quote = {"price": 104.1, "raw_price": 104.1, "is_valid": True, "market": "US", "currency": "USD",
                 "timestamp_iso": as_of, "staleness_status": "fresh", "data_status": "VERIFIED"}
        qm = {"^TNX": {"ticker": "^TNX", "price": 4.88, "is_valid": True, "market": "US", "timestamp_iso": as_of},
              "ABT": {"ticker": "ABT", **quote}}
        with patch("financial_reporting.market_calibration.load_latest_calibration", return_value=None), \
                patch.object(vm, "load_valuation_params", return_value=params):
            code, env = WatersourceTerminalService().auto_calculate_company_valuation(
                "ABT", quotes_map=qm, as_of_iso=as_of, skip_ledger_verify=True)
        if code != 200:
            self.skipTest(f"雅培估值不可用：{code}")
        data = env["data"]
        base = data["valuation_corridor"]["base_fair_value"]
        return base["value_per_share"], base.get("terminal_reinvestment") or {}, data["valuation_diagnostics"]

    def test_each_switch_raises_terminal_cash_flow(self):
        old_v, old_r, old_d = self._run(False, False)
        a_v, a_r, a_d = self._run(True, False)
        ab_v, ab_r, ab_d = self._run(True, True)
        self.assertFalse(any("永续期再投资上限口径" in d for d in old_d))
        self.assertTrue(any("加回无形资产摊销" in d for d in a_d))
        self.assertTrue(any("扣除商誉" in d for d in ab_d))
        self.assertGreater(a_r["final_year_nopat"], old_r["final_year_nopat"])
        self.assertGreater(ab_r["return_on_new_capital_pct"], a_r["return_on_new_capital_pct"])
        self.assertLess(old_v, a_v)
        self.assertLess(a_v, ab_v)


class ManagedCareKeepsGoodwill(unittest.TestCase):
    """管理式医疗新增投资回报率含商誉（terminal_reinvestment.goodwill_kept_*，2026-12-14.27 起）。"""

    def _run(self, kept_tickers):
        import financial_reporting.terminal_mixins.valuation_mixin as vm
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        if not (ROOT / "data" / "official_filings" / "sec" / "CIK0000064803.json").exists():
            self.skipTest("本地没有 CVS 的 SEC 底账")
        params = copy.deepcopy(load_valuation_params())
        params["terminal_reinvestment"]["return_on_new_capital_excludes_goodwill"] = True
        params["terminal_reinvestment"]["goodwill_kept_industries"] = []
        params["terminal_reinvestment"]["goodwill_kept_tickers"] = kept_tickers
        as_of = "2026-12-11T21:00:00Z"
        quote = {"price": 80.16, "raw_price": 80.16, "is_valid": True, "market": "US", "currency": "USD",
                 "timestamp_iso": as_of, "staleness_status": "fresh", "data_status": "VERIFIED"}
        qm = {"^TNX": {"ticker": "^TNX", "price": 4.88, "is_valid": True, "market": "US", "timestamp_iso": as_of},
              "CVS": {"ticker": "CVS", **quote}}
        with patch("financial_reporting.market_calibration.load_latest_calibration", return_value=None), \
                patch.object(vm, "load_valuation_params", return_value=params):
            code, env = WatersourceTerminalService().auto_calculate_company_valuation(
                "CVS", quotes_map=qm, as_of_iso=as_of, skip_ledger_verify=True)
        if code != 200:
            self.skipTest(f"CVS 估值不可用：{code}")
        data = env["data"]
        base = data["valuation_corridor"]["base_fair_value"]
        return base["value_per_share"], base.get("terminal_reinvestment") or {}, data["valuation_diagnostics"]

    def test_listed_ticker_keeps_goodwill(self):
        ex_v, ex_r, ex_d = self._run([])
        kept_v, kept_r, kept_d = self._run(["CVS"])
        self.assertTrue(any("扣除商誉" in d for d in ex_d))
        self.assertFalse(any("扣除商誉" in d for d in kept_d))
        self.assertTrue(any("含商誉的投入资本" in d for d in kept_d))
        self.assertLess(kept_r["return_on_new_capital_pct"], ex_r["return_on_new_capital_pct"])
        self.assertLess(kept_v, ex_v)


class EventDirectionAndP1(unittest.TestCase):
    def setUp(self):
        from finance_tools.events_and_verification import event_distillation_engine as ede

        self.ede = ede
        self.engine = ede.EventDistillationEngine()
        ede._direction_rules.cache_clear()

    def tearDown(self):
        self.ede._direction_rules.cache_clear()

    def _view(self, title, source, content=""):
        return self.engine.distill_single_event(title, content, source)

    def test_earnings_8k_and_fomc_minutes_are_routine(self):
        v = self._view("8-K - VALERO ENERGY CORP (0001035002) (Filer)", "https://www.sec.gov/x",
                       "Item 2.02 Results of Operations")
        self.assertEqual(v["market_direction"], "routine")
        v = self._view("Minutes of the Federal Open Market Committee, October 28-29", "https://www.federalreserve.gov/x")
        self.assertEqual((v["severity_level"], v["market_direction"]), ("P1", "routine"))

    def test_default_8k_is_negative(self):
        v = self._view("8-K - ACME CORP (0000000001) (Filer)", "https://www.sec.gov/x",
                       "Item 2.04 Triggering Events That Accelerate a Direct Financial Obligation")
        self.assertEqual(v["market_direction"], "negative")

    def test_other_minutes_and_bis_paperwork_drop_to_p2(self):
        v = self._view("Minutes of the Board's discount rate meetings", "https://www.federalreserve.gov/x")
        self.assertEqual(v["severity_level"], "P2")
        bis = "https://www.federalregister.gov/documents/2026/12/01/x/industry-and-security"
        v = self._view("Agency Information Collection Activities; Submission for OMB Review; Comment Request", bis)
        self.assertEqual((v["severity_level"], v["market_direction"]), ("P2", "routine"))
        v = self._view("Additions to the Entity List", bis)
        self.assertEqual((v["severity_level"], v["market_direction"]), ("P1", "negative"))

    def test_boj_speech_mentioning_policy_is_p2(self):
        v = self._view("Speech by Board Member TAKATA: Economic Activity, Prices, and Monetary Policy",
                       "https://www.boj.or.jp/x")
        self.assertEqual(v["severity_level"], "P2")
        v = self._view("Statement on Monetary Policy", "https://www.boj.or.jp/x")
        self.assertEqual((v["severity_level"], v["market_direction"]), ("P1", "routine"))

    def test_tighten_switch_off_restores_p1(self):
        rules = dict(self.ede._direction_rules())
        rules["tighten_p1"] = False
        bis = "https://www.federalregister.gov/documents/2026/12/01/x/industry-and-security"
        with patch.object(self.ede, "_direction_rules", return_value=rules):
            v = self._view("Agency Information Collection Activities; Comment Request", bis)
            self.assertEqual(v["severity_level"], "P1")
            v = self._view("Minutes of the Board's discount rate meetings", "https://www.federalreserve.gov/x")
            self.assertEqual(v["severity_level"], "P1")

    def test_title_direction(self):
        self.assertEqual(self.ede.title_direction("Chipmaker warns of tariff hit"), "negative")
        self.assertEqual(self.ede.title_direction("Nvidia beats estimates"), "positive")
        self.assertEqual(self.ede.title_direction("Oil prices steady"), "uncertain")


if __name__ == "__main__":
    unittest.main()
