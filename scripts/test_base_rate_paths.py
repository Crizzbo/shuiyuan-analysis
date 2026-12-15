"""历史规律路径回归：规律表结构、营收增速插值无断崖、现金转化率回归、三情景分位、营收下滑折扣、统计脚本。

全部离线：只读 config/valuation_base_rates.json；统计脚本用合成年报走势，不读 data/。
"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import base_rate_paths as brp  # noqa: E402
from financial_core.engines import valuation_corridor_builder as vcb  # noqa: E402
from scripts import calibrate_growth_base_rates as cal  # noqa: E402


def _scenarios(market="US", rev_cagr=0.10, start_conversion=None, raw_growth=None, diagnostics=None, industry_id="general"):
    return vcb.build_growth_and_discount_scenarios(
        clean_ticker="TEST", market=market, industry_id=industry_id, rev=1e9, op_inc=2e8, net_debt=0.0,
        market_equity=3e9, risk_free_rate=0.04, base_wacc=0.08, long_run_wacc=0.09, base_terminal_wacc=0.08,
        long_run_terminal_wacc=0.09, raw_growth=raw_growth, raw_rev_cagr=rev_cagr, raw_fcf_cagr=None,
        adj_discount_rate=None, adj_terminal_growth=None, diagnostics=diagnostics if diagnostics is not None else [],
        start_conversion=start_conversion,
    )


class TestBaseRateTable(unittest.TestCase):
    def test_table_is_versioned_and_quantiles_ordered(self):
        table = brp.load_base_rates()
        self.assertTrue(table["version"])
        rows = table["revenue_growth"]["next_5y_cagr"]
        self.assertEqual(len(rows), len(table["revenue_growth"]["trailing_cagr_edges"]) + 1)
        self.assertEqual([r["trailing"] for r in rows], sorted(r["trailing"] for r in rows))
        for row in rows + table["fcf_conversion"]["paths"]:
            p25, p50, p75 = (row[q] if isinstance(row[q], list) else [row[q]] for q in ("p25", "p50", "p75"))
            self.assertTrue(all(a <= b <= c for a, b, c in zip(p25, p50, p75)))
        self.assertIn("survivorship_note", table)
        self.assertIn("old_rule", table["holdout_check"])


class TestRevenueGrowthPath(unittest.TestCase):
    def test_no_cliff_at_group_boundaries(self):
        for edge in brp.load_base_rates()["revenue_growth"]["trailing_cagr_edges"]:
            below = brp.revenue_growth_path(edge - 0.001, "p50", 0.025, 10)[0]
            above = brp.revenue_growth_path(edge + 0.001, "p50", 0.025, 10)[0]
            self.assertLess(abs(above - below), 0.002, msg=f"边界 {edge} 处跳变")

    def test_five_explicit_years_then_linear_to_terminal(self):
        path = brp.revenue_growth_path(0.15, "p50", 0.025, 10)
        self.assertEqual(len(set(path[:5])), 1)
        self.assertAlmostEqual(path[-1], 0.025)
        self.assertEqual(path[4:], sorted(path[4:], reverse=True))

    def test_weighted_quantiles_average(self):
        mid = brp.revenue_growth_path(-0.05, {"p25": 0.5, "p50": 0.5}, 0.025, 10)[0]
        lo, hi = (brp.revenue_growth_path(-0.05, q, 0.025, 10)[0] for q in ("p25", "p50"))
        self.assertAlmostEqual(mid, (lo + hi) / 2)


class TestConversionPath(unittest.TestCase):
    def test_conversion_applies_only_with_reliable_base(self):
        self.assertAlmostEqual(brp.nopat_conversion(60.0, 100.0, 1000.0), 60.0 / 79.0)
        self.assertIsNone(brp.nopat_conversion(-5.0, 100.0, 1000.0))  # 自由现金流为负
        self.assertIsNone(brp.nopat_conversion(60.0, 40.0, 1000.0))  # 营业利润率 4%
        self.assertIsNone(brp.nopat_conversion(10.0, 100.0, 1000.0))  # 转化率 0.13 低于门槛

    def test_low_conversion_recovers_gradually_and_holds(self):
        path = brp.conversion_path(0.45, "p50", 10)
        self.assertGreater(path[0], 0.45)
        self.assertEqual(path[:8], sorted(path[:8]))
        self.assertEqual(path[-1], path[-2])  # 最后一个期间后保持

    def test_cash_flow_growth_combines_revenue_and_conversion(self):
        rates = brp.cash_flow_growth_rates([0.10, 0.10], [0.55, 0.60], 0.50)
        self.assertEqual(rates, [round(1.1 * 1.1 - 1, 4), round(1.1 * 0.60 / 0.55 - 1, 4)])
        self.assertEqual(brp.cash_flow_growth_rates([0.05], None, None), [0.05])


class TestScenarioBuilder(unittest.TestCase):
    def test_us_uses_base_rates_with_quantile_ordered_scenarios(self):
        out = _scenarios(start_conversion=0.5)
        self.assertEqual(out["growth_basis"], "OFFICIAL_BASE_RATES")
        self.assertTrue(out["base_rates_version"])
        drivers = out["growth_drivers"]
        cons, base, opt = (drivers[s]["revenue_growth"][0] for s in ("conservative", "base", "optimistic"))
        self.assertLess(cons, base)
        self.assertLess(base, opt)
        self.assertIsNotNone(drivers["base"]["fcf_conversion"])
        self.assertGreater(out["base_growth_rates"][0], drivers["base"]["revenue_growth"][0])  # 转化率回升抬高现金流增速

    def test_declining_company_gets_survivorship_discount(self):
        notes = []
        out = _scenarios(rev_cagr=-0.04, diagnostics=notes)
        undiscounted = brp.revenue_growth_path(-0.04, "p50", out["base_terminal_growth"], 10)[0]
        self.assertLess(out["growth_drivers"]["base"]["revenue_growth"][0], undiscounted)
        self.assertTrue(any("幸存者偏差折扣" in n for n in notes))
        growing = []
        _scenarios(rev_cagr=0.04, diagnostics=growing)
        self.assertFalse(any("幸存者偏差折扣" in n for n in growing))

    def test_japan_and_user_input_keep_their_neutral_path_rules(self):
        self.assertEqual(_scenarios(market="JP")["growth_basis"], "XBRL_HISTORICAL_CAGR")
        user = _scenarios(raw_growth=[0.05] * 10)
        self.assertEqual((user["growth_basis"], user["growth_drivers"]), ("USER_CUSTOM", {}))

    def test_paths_without_statistics_borrow_us_dispersion(self):
        notes = []
        jp = _scenarios(market="JP", rev_cagr=0.05, start_conversion=0.8, diagnostics=notes)
        base, cons, opt = jp["base_growth_rates"], jp["cons_growth_rates"], jp["opt_growth_rates"]
        self.assertTrue(all(c < b < o for c, b, o in zip(cons[:5], base[:5], opt[:5])))  # 中性路径不变，两侧对称展开
        self.assertTrue(any("借用美股同类公司历史规律" in n for n in notes))
        for key in ("discount_rate", "terminal_discount_rate", "terminal_growth"):  # 三情景折现统一
            self.assertEqual(jp[f"cons_{key}"], jp[f"base_{key}"])
            self.assertEqual(jp[f"opt_{key}"], jp[f"base_{key}"])

    def test_borrowed_spread_fades_out_and_matches_table(self):
        base = [0.05] * 10
        out = brp.borrowed_dispersion_paths(base, 0.0265, None)  # 恰好落在一组的中心，无需插值
        self.assertAlmostEqual(out["conservative"][0], 0.05 + (0.009 - 0.045), places=4)
        self.assertAlmostEqual(out["optimistic"][0], 0.05 + (0.0776 - 0.045), places=4)
        self.assertAlmostEqual(out["conservative"][-1], 0.05, places=4)  # 第 10 年收敛回中性路径
        self.assertAlmostEqual(out["optimistic"][-1], 0.05, places=4)

    def test_market_fallback_only_when_market_premium_exists(self):
        self.assertIsNotNone(_scenarios()["normalized_discount_rate"])  # 中性 8% < 长期常规 9%
        flat = vcb.build_growth_and_discount_scenarios(
            clean_ticker="TEST", market="JP", industry_id="general", rev=1e9, op_inc=2e8, net_debt=0.0,
            market_equity=3e9, risk_free_rate=0.01, base_wacc=0.06, long_run_wacc=0.06, base_terminal_wacc=0.06,
            long_run_terminal_wacc=0.06, raw_growth=None, raw_rev_cagr=0.05, raw_fcf_cagr=None,
            adj_discount_rate=None, adj_terminal_growth=None, diagnostics=[])
        self.assertIsNone(flat["normalized_discount_rate"])  # 中性已按长期常规（市场反推样本不足）

    def test_corridor_exposes_drivers(self):
        fields = vcb._driver_fields({"revenue_growth": [0.091, 0.05], "fcf_conversion": [0.7, 0.8]})
        self.assertEqual(fields, {"revenue_growth_pct": [9.1, 5.0], "fcf_conversion_path": [0.7, 0.8]})
        self.assertEqual(vcb._driver_fields(None), {})


class TestFadeEnd(unittest.TestCase):
    """第 6–10 年过渡终点（valuation_params.growth.fade_end_over_terminal，2026-12-14.23 起，默认 0 为旧做法）。"""

    def test_path_ends_at_fade_end(self):
        old = brp.revenue_growth_path(0.08, "p50", 0.025, 10)
        new = brp.revenue_growth_path(0.08, "p50", 0.025, 10, fade_end=0.035)
        self.assertEqual(old[:5], new[:5])
        self.assertAlmostEqual(old[-1], 0.025)
        self.assertAlmostEqual(new[-1], 0.035)

    def test_zero_keeps_old_path(self):
        from unittest.mock import patch
        import copy

        params = copy.deepcopy(vcb.load_valuation_params())
        params["growth"]["fade_end_over_terminal"] = 0.0
        with patch.object(vcb, "load_valuation_params", return_value=params):
            out = _scenarios(rev_cagr=0.08)
        self.assertAlmostEqual(out["growth_drivers"]["base"]["revenue_growth"][-1], out["base_terminal_growth"], places=4)

    def test_switch_moves_year_10_only(self):
        from unittest.mock import patch
        import copy

        params = copy.deepcopy(vcb.load_valuation_params())
        params["growth"]["fade_end_over_terminal"] = 0.01
        diags = []
        off = copy.deepcopy(params)
        off["growth"]["fade_end_over_terminal"] = 0.0
        with patch.object(vcb, "load_valuation_params", return_value=off):
            old = _scenarios(rev_cagr=0.08)
        with patch.object(vcb, "load_valuation_params", return_value=params):
            new = _scenarios(rev_cagr=0.08, diagnostics=diags)
        o, n = old["growth_drivers"]["base"]["revenue_growth"], new["growth_drivers"]["base"]["revenue_growth"]
        self.assertEqual(o[:5], n[:5])
        self.assertAlmostEqual(n[-1], new["base_terminal_growth"] + 0.01, places=4)
        self.assertEqual(new["base_terminal_growth"], old["base_terminal_growth"])
        self.assertTrue(any("第 11 年起按永续增速" in d for d in diags))
        # 市场隐含增速反推用同形路径：过渡终点跟着开关走
        self.assertEqual(new["fade_end_over_terminal"], 0.01)
        self.assertEqual(old["fade_end_over_terminal"], 0.0)
        self.assertAlmostEqual(vcb._implied_path(0.08, 0.025, 10, 0.035)[-1], 0.035)
        self.assertAlmostEqual(vcb._implied_path(0.08, 0.025, 10)[-1], 0.025)


class TestRevenueGrowthByMargin(unittest.TestCase):
    """营收增速按营业利润率分档（valuation_params.growth.revenue_growth_by_margin，2026-12-14.21 起）。"""

    def test_section_structure(self):
        section = brp.load_base_rates()["revenue_growth_by_margin"]
        tiers = section["tiers"]
        self.assertEqual(len(tiers), len(section["margin_edges"]) + 1)
        self.assertEqual([t["margin"] for t in tiers], sorted(t["margin"] for t in tiers))
        for tier in tiers:
            self.assertEqual(len(tier["next_5y_cagr"]), len(brp.load_base_rates()["revenue_growth"]["trailing_cagr_edges"]) + 1)
            for row in tier["next_5y_cagr"]:
                self.assertLessEqual(row["p25"], row["p50"])
                self.assertLessEqual(row["p50"], row["p75"])
        self.assertIn("by_margin", section["holdout_check"])

    def test_no_cliff_across_margin_edges(self):
        for edge in brp.load_base_rates()["revenue_growth_by_margin"]["margin_edges"]:
            below = brp.revenue_growth_path(0.08, "p50", 0.025, 10, edge - 0.001)[0]
            above = brp.revenue_growth_path(0.08, "p50", 0.025, 10, edge + 0.001)[0]
            self.assertLess(abs(above - below), 0.002, msg=f"利润率边界 {edge} 处跳变")

    def test_without_margin_uses_pooled_table(self):
        rows = brp.load_base_rates()["revenue_growth"]["next_5y_cagr"]
        self.assertAlmostEqual(brp.revenue_growth_path(rows[3]["trailing"], "p50", 0.025, 10)[0], rows[3]["p50"])

    def test_valuation_and_calibration_share_algorithm(self):
        section = brp.load_base_rates()["revenue_growth_by_margin"]
        for trailing, margin in ((0.03, 0.05), (0.12, 0.15), (0.35, 0.30)):
            self.assertAlmostEqual(brp.revenue_growth_path(trailing, "p50", 0.025, 10, margin)[0],
                                   cal.predict_by_margin(section, trailing, margin))

    def test_switch_controls_builder(self):
        from unittest.mock import patch
        import copy

        params = copy.deepcopy(vcb.load_valuation_params())
        params["growth"]["revenue_growth_by_margin"] = True
        diags_on = []
        with patch.object(vcb, "load_valuation_params", return_value=params):
            _scenarios(rev_cagr=0.12, diagnostics=diags_on)
        self.assertTrue(any("营业利润率 20.0%（高档）" in d for d in diags_on))
        params = copy.deepcopy(params)
        params["growth"]["revenue_growth_by_margin"] = False
        diags_off = []
        with patch.object(vcb, "load_valuation_params", return_value=params):
            off = _scenarios(rev_cagr=0.12, diagnostics=diags_off)
        self.assertFalse(any("档）" in d for d in diags_off))
        rows = brp.load_base_rates()["revenue_growth"]["next_5y_cagr"]
        pooled = brp._interp(0.12, [r["trailing"] for r in rows], [r["p50"] for r in rows])
        self.assertAlmostEqual(off["growth_drivers"]["base"]["revenue_growth"][0], round(pooled, 4))

    def test_calibration_tiers_and_fallback(self):
        growths = [-0.08, -0.02, 0.03, 0.07, 0.15, 0.30, 0.50]
        high = [_history(g, margin_pct=25.0) for g in growths]
        pairs = cal.margin_pairs(high + [_history(0.04, margin_pct=5.0), _history(0.04, margin_pct=15.0)])
        self.assertEqual({round(p[3], 2) for p in pairs}, {0.05, 0.15, 0.25})
        table = cal.margin_table(pairs + cal.margin_pairs(high) * 9)
        self.assertEqual(len(table["tiers"]), len(cal.MARGIN_EDGES) + 1)
        low_rows = table["tiers"][0]["next_5y_cagr"]
        high_rows = table["tiers"][-1]["next_5y_cagr"]
        # 低档、中档各只有一家公司：样本不足的格子退回合并表；高档每格样本够，不退回
        self.assertTrue(all(r.get("pooled_fallback") for r in low_rows))
        self.assertFalse(any(r.get("pooled_fallback") for r in high_rows))


def _history(growth, years=12, margin_pct=20.0, fcf_margin_pct=12.0):
    revenue, rows = 1000.0, []
    for i in range(years):
        rows.append({"fiscal_year": 2010 + i, "revenue": revenue, "operating_margin_pct": margin_pct,
                     "fcf_margin_pct": fcf_margin_pct, "free_cash_flow": revenue * fcf_margin_pct / 100})
        revenue *= 1 + growth
    return rows


class TestCalibrationScript(unittest.TestCase):
    def test_pairs_and_conversion_from_synthetic_history(self):
        pairs = cal.revenue_pairs([_history(0.10)])
        self.assertEqual(len(pairs), 12 - 8)
        for _, trailing, realized, fcf_trailing in pairs:
            self.assertAlmostEqual(trailing, 0.10)
            self.assertAlmostEqual(realized, 0.10)
            self.assertAlmostEqual(fcf_trailing, 0.10)
        paths = cal.conversion_paths([_history(0.05)])
        self.assertTrue(paths)
        start, later = paths[0]
        self.assertAlmostEqual(start, 12.0 / (20.0 * 0.79))
        self.assertTrue(all(abs(v - start) < 1e-9 for v in later))  # 利润率与现金率不变，转化率不变

    def test_low_margin_years_excluded_from_conversion(self):
        self.assertEqual(cal.conversion_paths([_history(0.05, margin_pct=4.0)]), [])


class TestOwnTrailingGrowth(unittest.TestCase):
    """成熟行业按自身近 3 年增速出发（valuation_params.growth.own_trailing_growth，2026-12-14.27 起）。"""

    def _run(self, industries, rev_cagr, industry_id="telecom"):
        from unittest.mock import patch
        import copy

        params = copy.deepcopy(vcb.load_valuation_params())
        params["growth"]["own_trailing_growth"] = {"industries": industries}
        params["growth"]["fade_end_not_above_explicit"] = False  # 本组只比第 1–5 年；后五年封顶另见 test_fade_not_above_explicit
        diags = []
        with patch.object(vcb, "load_valuation_params", return_value=params):
            out = _scenarios(rev_cagr=rev_cagr, diagnostics=diags, industry_id=industry_id)
        return out, diags

    def test_listed_industry_starts_from_own_growth_and_keeps_spread(self):
        old, _ = self._run([], 0.01)
        new, diags = self._run(["telecom"], 0.01)
        shift = old["growth_drivers"]["base"]["revenue_growth"][0] - new["growth_drivers"]["base"]["revenue_growth"][0]
        self.assertAlmostEqual(new["growth_drivers"]["base"]["revenue_growth"][0], max(0.01, new["base_terminal_growth"]), places=4)
        self.assertGreater(shift, 0.0)
        for s in ("conservative", "optimistic"):
            self.assertAlmostEqual(old["growth_drivers"][s]["revenue_growth"][0] - new["growth_drivers"][s]["revenue_growth"][0], shift, places=4)
        # 第 10 年仍过渡到同一终点
        self.assertAlmostEqual(old["growth_drivers"]["base"]["revenue_growth"][-1], new["growth_drivers"]["base"]["revenue_growth"][-1], places=4)
        self.assertTrue(any("成熟行业按自身增速" in d for d in diags))

    def test_never_raises_growth_and_other_industries_unchanged(self):
        old, _ = self._run([], 0.30)
        new, diags = self._run(["telecom"], 0.30)  # 自身增速高于同类中位：不上调
        self.assertEqual(old["growth_drivers"], new["growth_drivers"])
        self.assertFalse(any("成熟行业按自身增速" in d for d in diags))
        other_old, _ = self._run([], 0.01, industry_id="general")
        other_new, _ = self._run(["telecom"], 0.01, industry_id="general")
        self.assertEqual(other_old["growth_drivers"], other_new["growth_drivers"])

    def test_shift_only_moves_first_five_years_start(self):
        old = brp.revenue_growth_path(0.01, "p50", 0.015, 10, fade_end=0.025)
        new = brp.revenue_growth_path(0.01, "p50", 0.015, 10, fade_end=0.025, growth_shift=0.02)
        self.assertTrue(all(abs((a - b) - 0.02) < 1e-12 for a, b in zip(old[:5], new[:5])))
        self.assertAlmostEqual(old[-1], new[-1])


class TestIndustryBiasCorrection(unittest.TestCase):
    """按行业修正全市场规律（valuation_params.growth.industry_bias_correction，2026-12-14.28 起）。"""

    def _run(self, enabled, table, industry_id="software", own=()):
        from unittest.mock import patch
        import copy

        params = copy.deepcopy(vcb.load_valuation_params())
        params["growth"]["industry_bias_correction"] = {"enabled": enabled, "by_industry": table}
        params["growth"]["own_trailing_growth"] = {"industries": list(own)}
        diags = []
        with patch.object(vcb, "load_valuation_params", return_value=params):
            out = _scenarios(rev_cagr=0.10, diagnostics=diags, industry_id=industry_id)
        return out, diags

    def test_negative_correction_raises_all_scenarios_equally(self):
        old, _ = self._run(False, {"software": -0.02})
        new, diags = self._run(True, {"software": -0.02})
        for s in ("conservative", "base", "optimistic"):
            self.assertAlmostEqual(new["growth_drivers"][s]["revenue_growth"][0] - old["growth_drivers"][s]["revenue_growth"][0], 0.02, places=4)
        self.assertTrue(any("按行业修正历史规律" in d and "上调 2.0" in d for d in diags))
        main = next(d for d in diags if d.startswith("增长路径按官方年报历史规律"))
        old_main = next(d for d in self._run(False, {})[1] if d.startswith("增长路径按官方年报历史规律"))
        self.assertEqual(main.split("；")[0], old_main.split("；")[0])  # 主说明仍给全市场规律的原值

    def test_other_industries_and_own_trailing_unchanged(self):
        old, _ = self._run(False, {}, industry_id="general")
        new, _ = self._run(True, {"software": -0.02}, industry_id="general")
        self.assertEqual(old["growth_drivers"], new["growth_drivers"])
        a, _ = self._run(True, {}, industry_id="telecom", own=["telecom"])
        b, _ = self._run(True, {"telecom": -0.02}, industry_id="telecom", own=["telecom"])
        self.assertEqual(a["growth_drivers"], b["growth_drivers"])

    def test_evidence_file_matches_applied_table(self):
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        evidence = json.loads((root / "config" / "industry_param_evidence.json").read_text(encoding="utf-8"))
        applied = {k: v["growth"]["applied_correction"] for k, v in evidence["industries"].items()
                   if v["growth"].get("applied_correction")}
        from financial_core.engines.valuation_params import load_base_valuation_params

        table = load_base_valuation_params()["growth"]["industry_bias_correction"]["by_industry"]
        self.assertEqual(applied, table)
        self.assertTrue(all(abs(v) <= 0.02 for v in table.values()))


if __name__ == "__main__":
    unittest.main()
