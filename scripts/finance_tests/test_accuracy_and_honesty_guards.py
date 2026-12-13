# -*- coding: utf-8 -*-
"""数据准确性、零占位数据及法证适用边界守护测试套件."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier  # noqa: E402
from financial_reporting.comprehensive_finance_suite import run_all_25_financial_models  # noqa: E402
from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts.test_support.frozen_clock import pinned_to_quote_archive


@pinned_to_quote_archive
class TestAccuracyAndHonestyGuards(unittest.TestCase):
    """验证法证拦截、多资产零虚构回退与事件计数对齐."""

    svc: WatersourceTerminalService

    @classmethod
    def setUpClass(cls) -> None:
        cls.svc = WatersourceTerminalService(PROJECT_ROOT)

    def test_classifier_distinguishes_etfs_trusts_and_operating_corporations(self) -> None:
        for sym, name in (
            ("SMH", "VanEck Semiconductor ETF"),
            ("GLD", "SPDR Gold Trust"),
            ("SCHD", "Schwab U.S. Dividend Equity ETF"),
            ("1306", "NEXT FUNDS TOPIX ETF"),
            ("^GSPC", "S&P 500 Index"),
        ):
            self.assertTrue(
                AssetClassClassifier.is_non_corporate_instrument(sym, name),
                f"Expected non-corporate fund/trust classification for {sym}",
            )

        for corp, name in (
            ("NVDA", "NVIDIA Corp."),
            ("ABAT", "American Battery Technology Co."),
            ("8035", "Tokyo Electron Ltd."),
            ("NEM", "Newmont Corp."),
            ("KO", "The Coca-Cola Co."),
        ):
            self.assertFalse(
                AssetClassClassifier.is_non_corporate_instrument(corp, name),
                f"Operating corporation {corp} should NOT be flagged non-corporate",
            )

    def test_forensics_probe_blocks_non_corporate_and_no_filing_entities(self) -> None:
        for non_corp_sym in ("SMH", "GLD", "SCHD", "1306"):
            env = self.svc.get_company_analysis(non_corp_sym)
            self.assertTrue(env.get("ok"), f"{non_corp_sym} envelope failed: {env}")
            res = env["data"]
            ms = res["quantitative_probes"]["forensics_m_score_probe"]
            self.assertEqual(ms["status"], "NOT_APPLICABLE_NON_CORPORATE", f"{non_corp_sym} got {ms}")
            self.assertEqual(ms["data_completeness"], "NOT_APPLICABLE")
            self.assertNotIn("m_score", ms)
            self.assertNotIn("is_manipulation_suspect", ms)
            self.assertTrue(ms.get("comparison_basis_zh"))

        abat_env = self.svc.get_company_analysis("ABAT")
        self.assertTrue(abat_env.get("ok"))
        abat = abat_env["data"]
        abat_audit = abat["quantitative_probes"]["financial_audit"]
        if not abat_audit["has_audited_statement"]:
            abat_ms = abat["quantitative_probes"]["forensics_m_score_probe"]
            self.assertEqual(abat_ms["status"], "NOT_APPLICABLE_NO_FILINGS", f"ABAT got {abat_ms}")
            self.assertEqual(abat_ms["data_completeness"], "MISSING_FILINGS")
            self.assertNotIn("m_score", abat_ms)
            self.assertTrue(abat_ms.get("comparison_basis_zh"))

    def test_forensics_probe_computes_only_from_two_real_periods(self) -> None:
        # 连续两期科目齐全（英伟达）：给出分数；只有一期人工整理稿（东京电子）：如实说明缺什么，不估算上一期
        probes = {}
        for corp_sym in ("NVDA", "8035"):
            env = self.svc.get_company_analysis(corp_sym)
            self.assertTrue(env.get("ok"))
            res = env["data"]
            self.assertTrue(res["quantitative_probes"]["financial_audit"]["has_audited_statement"], f"Expected filings for {corp_sym}")
            probes[corp_sym] = res["quantitative_probes"]["forensics_m_score_probe"]
            self.assertTrue(probes[corp_sym].get("comparison_basis_zh"))
        full, single = probes["NVDA"], probes["8035"]
        self.assertEqual((full["status"], full["data_completeness"]), ("COMPUTED_VERIFIED", "FULL_TWO_PERIOD"), full)
        self.assertIsInstance(full.get("m_score"), (int, float))
        self.assertEqual(single["status"], "NOT_APPLICABLE", single)
        self.assertNotIn("m_score", single)
        self.assertIn("上一期营业收入", single["note"])

    def test_suite_model15_honors_non_corporate_and_single_period_guards(self) -> None:
        from financial_reporting import comprehensive_finance_suite as _suite  # 当前生效的落盘目录（固定时钟下为临时目录）
        latest_path = _suite.suite_cache_dir(self.svc.data_dir) / "finance_calc_latest.json"
        prior_latest = latest_path.read_text(encoding="utf-8") if latest_path.exists() else None
        try:
            for non_corp_sym in ("SMH", "GLD", "SCHD"):
                suite = run_all_25_financial_models(non_corp_sym, svc=self.svc)
                models_by_id = {m["model_id"]: m for m in suite["models"]}
                m15 = models_by_id["beneish_m_score"]
                self.assertEqual(m15["status"], "NOT_APPLICABLE_NON_CORPORATE")
                self.assertNotIn("m_score", m15.get("details", {}))
                for corp_only_id in ("dupont_ratio", "merton_default", "altman_z_score", "buffett_owner_earnings"):
                    self.assertEqual(
                        models_by_id[corp_only_id]["status"],
                        "NOT_APPLICABLE_NON_CORPORATE",
                        f"{non_corp_sym} {corp_only_id} expected non-corporate guard",
                    )
                    self.assertEqual(
                        models_by_id[corp_only_id].get("parameter_interpretations"),
                        [],
                        f"{non_corp_sym} {corp_only_id} must not emit dummy parameter_interpretations",
                    )

            nvda_suite = run_all_25_financial_models("NVDA", svc=self.svc)
            nvda_m15 = next(m for m in nvda_suite["models"] if m["model_id"] == "beneish_m_score")
            self.assertEqual(nvda_m15["status"], "CALCULATED_VERIFIED")
            self.assertIsInstance(nvda_m15["details"].get("m_score"), (int, float))
            self.assertEqual(nvda_m15["details"].get("data_completeness"), "COMPARATIVE_2Y_VERIFIED")
            nvda_probe_m = self.svc.get_company_analysis("NVDA")["data"]["quantitative_probes"]["forensics_m_score_probe"]
            self.assertAlmostEqual(
                float(nvda_m15["details"]["m_score"]),
                float(nvda_probe_m["m_score"]),
                places=3,
                msg="Suite Model 15 M-Score and Card 4 forensics probe must match via SSOT gateway",
            )
        finally:
            if prior_latest is not None:
                latest_path.write_text(prior_latest, encoding="utf-8")

    def test_ai_adapter_honors_non_corporate_and_loss_making_real_facts(self) -> None:
        from financial_reporting.ai_research_agent import AIEngineAdapter

        smh_ai = AIEngineAdapter.get_analysis(
            ticker="SMH",
            market="US",
            company_name="半导体行业 ETF",
            industry_name="半导体",
            audited_facts={},
        )
        self.assertEqual(smh_ai["rating"], "资产配置基准")
        self.assertNotIn("SEC 10-K", smh_ai["business_model"])

        loss_ai = AIEngineAdapter.get_analysis(
            ticker="TESTLOSS",
            market="US",
            company_name="Test Loss Bio",
            industry_name="生物医药",
            audited_facts={
                "revenue": 100.0,
                "operating_income": -25.0,
                "net_income": -30.0,
                "free_cash_flow": -35.0,
                "cash": 10.0,
                "total_debt": 50.0,
            },
        )
        self.assertEqual(loss_ai["rating"], "谨慎防守")
        self.assertIn("-25.0%", loss_ai["financial_statement_deep_dive"]["profitability_quality"])
        self.assertIn("净负债", loss_ai["financial_statement_deep_dive"]["net_cash_status"])

        companies = self.svc.get_finance_companies()["data"]["companies"]
        nvda_entry = next(c for c in companies if c["ticker"] == "NVDA")
        self.assertTrue(nvda_entry["has_filing"])
        self.assertEqual(nvda_entry["beta_basis"], "EMPIRICAL_CAPM_VS_SPY")

    def test_missing_valuation_inputs_are_disclosed_not_defaulted(self) -> None:
        """估值缺数据时如实标注：恐慌指数、汇率缺失要有说明；公司列表里的财年、平账、贝塔不补默认值。"""
        import tempfile

        from financial_core.engines.valuation_params import load_valuation_params
        from financial_reporting.market_calibration import (
            fear_index_reading,
            resolve_cost_of_capital_choice,
            usd_market_cap_for_size_tier,
        )

        coc = load_valuation_params()["cost_of_capital"]
        erp = coc["equity_risk_premium"]
        self.assertNotIn("vix_when_missing", coc)  # 不再用一个“缺失时的恐慌指数”常数顶替

        # 1. 恐慌指数：没有读数就是“未知”，风险溢价按常态档并写明；有读数时按高波动门槛判断，不出该说明
        self.assertIsNone(fear_index_reading({}))
        self.assertIsNone(fear_index_reading({"^VIX": {"price": None, "raw_price": None}}))
        self.assertEqual(fear_index_reading({"^VIX": {"price": 31.2}}), 31.2)

        def choose(vix):
            return resolve_cost_of_capital_choice(
                self.svc, ticker="NVDA", market="US", industry_id="semiconductors", quote={}, raw_vix=vix,
            )

        missing = choose(None)
        self.assertAlmostEqual(missing.long_run_erp, erp["normal"])
        self.assertTrue(any("恐慌指数行情缺失" in note for note in missing.notices))
        stressed = choose(erp["high_vix_threshold"] + 5.0)
        self.assertAlmostEqual(stressed.long_run_erp, erp["high_vix"])
        self.assertFalse(any("恐慌指数" in note for note in stressed.notices))

        # 2. 美元兑日元：只有日股需要；行情缺失或读数明显不合理时用参数文件里的参考汇率，并给出说明
        self.assertEqual(usd_market_cap_for_size_tier(5e9, "US", {}), (5e9, None))
        usd, notice = usd_market_cap_for_size_tier(155e9, "JP", {"USDJPY": {"price": 150.0}})
        self.assertAlmostEqual(usd, 155e9 / 150.0)
        self.assertIsNone(notice)
        for quotes in ({}, {"USDJPY": {"price": 1.5}}, {"USDJPY": {"price": "n/a"}}):
            usd, notice = usd_market_cap_for_size_tier(155e9, "JP", quotes)
            self.assertAlmostEqual(usd, 155e9 / coc["usdjpy_when_missing"])
            self.assertIn("美元兑日元行情缺失", notice)

        # 3. 公司列表：底账没写财年、平账结论时为空；列表不逐只回归，非核心标的贝塔为空并标明未计算
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            state_dir = Path(tmp) / "data" / "pipeline_state"
            state_dir.mkdir(parents=True)
            (state_dir / "sec_collection_progress.json").write_text(
                json.dumps({"records": {"ZZNOFACTS": {}}}), encoding="utf-8",
            )
            companies = WatersourceTerminalService(Path(tmp)).get_finance_companies()["data"]["companies"]
        item = next(c for c in companies if c["ticker"] == "ZZNOFACTS")
        self.assertTrue(item["has_filing"])
        self.assertIsNone(item["fiscal_year"])
        self.assertIsNone(item["is_balanced"])
        self.assertIsNone(item["beta"])
        self.assertEqual(item["beta_basis"], "NOT_COMPUTED")

    def test_sepa_funnel_monotonic_and_watchlist_multi_asset_aware(self) -> None:
        stats = self.svc.get_market_statistics()
        funnel = stats["sepa_funnel"]
        self.assertGreater(funnel["total_screened"], 1000)
        self.assertGreaterEqual(funnel["total_screened"], funnel["stage_1_base_building"])
        self.assertGreaterEqual(funnel["stage_1_base_building"], funnel["stage_2_trend_aligned"])
        self.assertGreaterEqual(funnel["stage_2_trend_aligned"], funnel["stage_3_near_high"])
        self.assertGreaterEqual(funnel["stage_3_near_high"], funnel["stage_4_vcp_candidates"])
        self.assertGreater(funnel["stage_4_vcp_candidates"], 0)

        wl = self.svc.get_watchlist_monitor(["NVDA", "SMH", "GLD", "SCHD"])["data"]["items"]
        by_tk = {row["ticker"]: row for row in wl}
        self.assertFalse(by_tk["NVDA"]["is_non_corporate"])
        for etf_sym in ("SMH", "GLD", "SCHD"):
            self.assertTrue(by_tk[etf_sym]["is_non_corporate"])
            self.assertNotIn(by_tk[etf_sym]["alert_tag"], ("PIVOT_BUY_ZONE", "EXTENDED_GT_5PCT"))
            self.assertIn(
                by_tk[etf_sym]["alert_tag"],
                ("CHANNEL_UPTREND", "CHANNEL_CONSOLIDATING", "MULTI_ASSET_WATCH", "PRICE_ALERT_ABOVE", "PRICE_ALERT_BELOW"),
            )

    def test_empirical_vol_capm_beta_and_non_corporate_probe_guards(self) -> None:
        for non_corp_sym in ("SMH", "GLD", "SCHD", "1306"):
            res = self.svc.get_company_analysis(non_corp_sym)["data"]
            probes = res["quantitative_probes"]
            self.assertEqual(probes["credit_kmv_probe"]["status"], "NOT_APPLICABLE_NON_CORPORATE", non_corp_sym)
            self.assertEqual(probes["reverse_dcf_probe"]["status"], "NOT_APPLICABLE_NON_CORPORATE", non_corp_sym)
            self.assertEqual(probes["inventory_dio_probe"]["status"], "NOT_APPLICABLE_NON_CORPORATE", non_corp_sym)
            code, val_err = self.svc.auto_calculate_company_valuation(non_corp_sym)
            self.assertEqual(code, 422, non_corp_sym)
            self.assertEqual(val_err["error"]["code"], "VALUATION_NOT_APPLICABLE_NON_CORPORATE", non_corp_sym)

        nvda = self.svc.get_company_analysis("NVDA")["data"]
        ck = nvda["quantitative_probes"]["credit_kmv_probe"]
        self.assertEqual(ck["status"], "COMPUTED_FROM_SEC_AND_QUOTE")
        self.assertEqual(ck.get("volatility_basis"), "REALIZED_60D_OHLCV")
        self.assertIsInstance(ck.get("equity_volatility_pct"), float)
        wacc = nvda["automated_valuation"]["capital_cost_wacc"]
        # 估值用贝塔：实测回归后向行业/全市场平均收缩（2026-12-04.2 起）；公司列表仍展示原始实测口径
        self.assertTrue(wacc.get("beta_basis", "").startswith("SHRUNK_TO_"), wacc.get("beta_basis"))
        self.assertIn("SPY", wacc.get("beta_basis_zh", ""))
        self.assertIsInstance(wacc.get("realized_vol_60d_pct"), float)

        custom_code, custom_val = self.svc.auto_calculate_company_valuation("NVDA", adjustments={"beta": 1.75})
        self.assertEqual(custom_code, 200)
        self.assertEqual(custom_val["data"]["capital_cost_wacc"]["beta"], 1.75)
        self.assertEqual(custom_val["data"]["capital_cost_wacc"]["beta_basis"], "USER_CUSTOM_BETA")

    def test_pipeline_status_hydrates_live_macro_and_readiness_metrics(self) -> None:
        # 看板的演示条目自 2026-12-13 起只在显式要求时装入；这里要验证的是条目里的数字被实时结果替换
        svc = WatersourceTerminalService(PROJECT_ROOT, auto_seed_board=True)
        quotes_map, _ = svc._read_latest_raw_quotes()
        pipe = svc.get_pipeline_status()["data"]
        lanes = pipe["kanban_lanes"]
        sample_item = next(iter(lanes["completed"]["items"]))
        payload = sample_item["payload"]
        eq_sum = payload["equities_summary"]
        # 看板数字须与数据完备度追踪器实时结果一致，而非静态默认值（具体数量随采集进度变化，不写死）
        readiness = svc._read_readiness_snapshot()
        self.assertEqual(eq_sum["total_tracked_count"], readiness["total_completed_count"])
        self.assertEqual(eq_sum["latest_date_str"], readiness["latest_date_str"])
        self.assertLessEqual(set(eq_sum["status_distribution"]), set(readiness["equities_completed"]))
        macro_by_sym = {m["symbol"]: m for m in payload["macro_indicators_template"]}
        tnx_live = quotes_map.get("^TNX") or {}
        if isinstance(tnx_live.get("price"), (int, float)):
            self.assertEqual(macro_by_sym["^TNX"]["current_value"], f"{float(tnx_live['price']):.2f}%")

    def test_multi_asset_profiles_eliminate_fake_placeholders_and_expose_data_basis(self) -> None:
        for etf_sym in ("SPY", "QQQ", "SMH", "IWM", "1306", "VTI"):
            res = self.svc.get_company_analysis(etf_sym)["data"]
            profile = res["multi_asset_profile"]
            self.assertIsNotNone(profile, f"Expected multi_asset_profile for {etf_sym}")
            self.assertTrue(profile.get("data_basis"), f"Missing data_basis for {etf_sym}")
            self.assertTrue(profile.get("data_basis_zh"), f"Missing data_basis_zh for {etf_sym}")
            serialized = json.dumps(profile, ensure_ascii=False)
            self.assertNotIn("TOP1", serialized, f"Placeholder TOP1 leaked into {etf_sym}: {serialized}")
            self.assertNotIn("TOP2", serialized, f"Placeholder TOP2 leaked into {etf_sym}")
            if profile["data_basis"] == "UNVERIFIED_UNFETCHED":
                etf_p = profile["etf_profile"]
                self.assertEqual(etf_p["top_holdings"], [])
                self.assertIsNone(etf_p["expense_ratio_pct"])
                self.assertIsNone(etf_p["aum_billions"])

        gld = self.svc.get_company_analysis("GLD")["data"]
        gld_prof = gld["multi_asset_profile"]
        self.assertIn(gld_prof["data_basis"], ("LIVE_MACRO_LINKED", "MACRO_BASELINE_STATIC"))
        self.assertTrue(gld_prof.get("data_basis_zh"))

        schd = self.svc.get_company_analysis("SCHD")["data"]
        schd_prof = schd["multi_asset_profile"]
        self.assertTrue(schd_prof.get("data_basis"))
        self.assertTrue(schd_prof.get("data_basis_zh"))

    def test_events_analysis_matched_count_equals_total(self) -> None:
        for sym in ("NVDA", "ABAT", "8035"):
            ev_direct = self.svc.get_company_events(sym)
            self.assertIsInstance(ev_direct.get("matched_count"), int)
            self.assertEqual(ev_direct["matched_count"], ev_direct["total_events_count"])
            self.assertIsInstance(ev_direct.get("recent_events"), list)
            self.assertLessEqual(len(ev_direct["recent_events"]), ev_direct["matched_count"])
            ca_ev = self.svc.get_company_analysis(sym)["data"]["events_analysis"]
            self.assertIsInstance(ca_ev.get("matched_count"), int)
            self.assertEqual(ca_ev["matched_count"], ca_ev["total_events_count"])


if __name__ == "__main__":
    unittest.main()
