# -*- coding: utf-8 -*-
"""Step 3 multi-year XBRL extraction, quant suite accuracy, and ETF/filing tests."""

import json
import unittest
from pathlib import Path

from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector
from financial_reporting.comprehensive_finance_suite import (
    SUITE_ENGINE_VERSION,
    run_all_25_financial_models,
)
from financial_reporting.watersource_terminal_service import WatersourceTerminalService
from scripts.test_support.frozen_clock import pinned_to_quote_archive


@pinned_to_quote_archive
class TestStep3XbrlAndModels(unittest.TestCase):
    """Verify multi-year XBRL extraction, 25-model quant guards, and ETF/filing hydration."""

    def test_sec_edgar_multi_year_nvda_facts(self) -> None:
        raw_path = Path("data/official_filings/sec/CIK0001045810.json")
        self.assertTrue(raw_path.exists(), f"Missing {raw_path}")
        raw_json = json.loads(raw_path.read_text(encoding="utf-8"))
        collector = OfficialSecEdgarCollector()
        facts = collector.extract_aligned_financial_facts(raw_json, ticker="NVDA")
        self.assertTrue(facts.is_balanced)
        self.assertIsNotNone(facts.prior_fiscal_year_end)
        self.assertIsNotNone(facts.revenue_prior)
        self.assertGreater(facts.revenue_prior, 0.0)
        self.assertIsNotNone(facts.total_assets_prior)
        self.assertIsNotNone(facts.effective_tax_rate)
        self.assertTrue(0.0 <= facts.effective_tax_rate <= 0.5)
        self.assertIsNotNone(facts.revenue_cagr_3y)
        patch = collector.convert_to_dossier_patch(facts)
        raw_tbl = patch["raw_financials_table"]
        for req_key in (
            "revenue_prior",
            "total_assets_prior",
            "effective_tax_rate",
            "revenue_cagr_3y",
            "stock_based_compensation",
        ):
            self.assertIn(req_key, raw_tbl)

    def test_suite_25_models_xbrl_precision_and_reit_gate(self) -> None:
        res = run_all_25_financial_models("NVDA")
        self.assertEqual(res.get("engine_version"), SUITE_ENGINE_VERSION)
        self.assertEqual(SUITE_ENGINE_VERSION, "2026.12.13-interp1")
        models = {m["model_id"]: m for m in res.get("models", [])}

        # Non-REIT gate
        self.assertEqual(models["reit_bridge"]["status"], "NOT_APPLICABLE_NON_REIT")
        # Comparative 2Y Beneish M-Score with real SGI/DSRI parity
        m15_det = models["beneish_m_score"]["details"]
        self.assertEqual(m15_det["data_completeness"], "COMPARATIVE_2Y_VERIFIED")
        self.assertGreater(m15_det["variables"]["SGI_营业收入增长指数"], 1.2)
        self.assertLess(m15_det["variables"]["DSRI_应收账款指数"], 2.0)
        # Clean NAV exact XBRL equity decomposition
        self.assertEqual(models["nav"]["details"]["nav_basis"], "XBRL_BALANCE_SHEET_EXACT")
        # Empirical Black-Litterman covariance matrix uses Ledoit-Wolf shrinkage
        # 基准权重与观点置信度为设定值，因此按估算输入计算，不标已核验
        self.assertEqual(models["black_litterman"]["status"], "CALCULATED_ESTIMATED")
        self.assertEqual(models["black_litterman"]["details"]["covariance_basis"], "LEDOIT_WOLF_EMPIRICAL_OHLCV")
        self.assertIn("shrinkage_intensity", models["black_litterman"]["details"])
        self.assertIn("covariance_basis", models["black_litterman"]["details"])

    def test_terminal_company_analysis_and_valuation_universe(self) -> None:
        svc = WatersourceTerminalService()
        fc = svc.get_finance_companies()
        self.assertGreater(fc["data"]["total_count"], 500)

        nvda = svc.get_company_analysis("NVDA")["data"]
        f_probe = nvda["quantitative_probes"]["forensics_m_score_probe"]
        self.assertEqual(f_probe["status"], "COMPUTED_VERIFIED")
        self.assertEqual(f_probe["data_completeness"], "FULL_TWO_PERIOD")
        # Verify SSOT parity between suite Model 15 and company_analysis_mixin probe
        suite_m15 = {m["model_id"]: m for m in run_all_25_financial_models("NVDA")["models"]}["beneish_m_score"]["details"]
        self.assertAlmostEqual(f_probe["m_score"], suite_m15["m_score"], places=2)

        # 造假筛查要用连续两期的十二个科目：CAVA 上一期没有有息负债、伯克希尔不单列流动资产等，
        # 缺一项就不打分，并逐项写明缺什么（不再用默认值凑出分数）
        for tk, lacking in (("CAVA", "上一期有息负债"), ("BRKB", "流动资产")):
            ca = svc.get_company_analysis(tk)["data"]
            self.assertTrue(ca["quantitative_probes"]["financial_audit"]["has_audited_statement"], msg=tk)
            probe = ca["quantitative_probes"]["forensics_m_score_probe"]
            self.assertEqual((probe["status"], probe["data_completeness"]), ("NOT_APPLICABLE", "MISSING_ITEMS"), msg=tk)
            self.assertIn(lacking, probe["note"], msg=tk)
            self.assertNotIn("m_score", probe, msg=tk)

        # Verified ETFs (SSGA + SEC NPORT + Nomura 1306)
        for etf in ("DIA", "XLK", "XLE", "XBI", "IWM", "IEF", "HYG", "1306"):
            ca = svc.get_company_analysis(etf)["data"]
            ma = ca.get("multi_asset_profile") or {}
            self.assertIn("VERIFIED", str(ma.get("data_basis", "")), msg=f"{etf} basis={ma.get('data_basis')}")
            etf_p = ma.get("etf_profile") or {}
            self.assertGreaterEqual(len(etf_p.get("top_holdings", [])), 5, msg=f"{etf} holdings missing")

        status, val = svc.auto_calculate_company_valuation("NVDA")
        self.assertEqual(status, 200)
        wacc = val["data"]["capital_cost_wacc"]
        self.assertEqual(wacc["tax_basis"], "XBRL_EFFECTIVE")
        self.assertIn(wacc["growth_basis"], ("OFFICIAL_BASE_RATES", "XBRL_HISTORICAL_CAGR", "USER_CUSTOM", "CURATED_TIER_FALLBACK"))


if __name__ == "__main__":
    unittest.main()
