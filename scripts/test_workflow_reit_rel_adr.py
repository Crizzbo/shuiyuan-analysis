# -*- coding: utf-8 -*-
"""全流程端到端扩展验证：看盘双共振、归档行情回补、10-Q同比索引、REIT P/FFO、负FCF相对估值与20-F ADR折算."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.adr_fx_normalizer import normalize_20f_adr_table
from financial_core.engines.reit_and_relative_valuation import (
    analyze_roic_and_multiples,
    compute_reit_ffo_valuation,
)
from financial_reporting.screener_valuation_indexer import current_rule_stamp
from financial_reporting.watersource_terminal_service import WatersourceTerminalService
from scripts.test_support.frozen_clock import OUT_OF_UNIVERSE_BATCH, pinned_to_quote_archive


@pinned_to_quote_archive(batch=OUT_OF_UNIVERSE_BATCH)
class TestWorkflowReitRelAdrAndDualTriggers(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.svc = WatersourceTerminalService()

    def test_01_reit_ffo_valuation_and_cold_recovery(self) -> None:
        """FT-REIT-01: 权益型 REIT (EXR/HST/COLD) 使用 P/FFO Cap Rate 定价并拯救负净利润 COLD."""
        for sym in ("EXR", "HST", "COLD"):
            code, resp = self.svc.auto_calculate_company_valuation(sym, skip_ledger_verify=True)
            self.assertEqual(code, 200, f"{sym} returned {resp}")
            data = resp["data"]
            self.assertEqual(data["valuation_mode"], "REIT_FFO", sym)
            self.assertEqual(data["valuation_model"], "REIT_FFO_CAP_RATE", sym)
            fair = float(data["valuation_corridor"]["base_fair_value"]["value_per_share"])
            self.assertGreater(fair, 0.0, sym)
            self.assertGreater(float(data["underlying_facts"]["ffo"]), 0.0, sym)
            self.assertGreater(float(data["valuation_multiples"]["p_to_ffo"]), 0.0, sym)

        pure_reit = compute_reit_ffo_valuation(
            net_income=500_000_000.0,
            depreciation=300_000_000.0,
            operating_cash_flow=700_000_000.0,
            shares=200_000_000.0,
            cur_price=60.0,
            risk_free_rate=0.042,
            net_debt=3_000_000_000.0,
            assets=10_000_000_000.0,
            market_equity=12_000_000_000.0,
            raw_rev_cagr=0.04,
            currency_symbol="$",
        )
        self.assertIsNotNone(pure_reit)
        self.assertAlmostEqual(pure_reit["ffo_per_share"], 4.0, places=2)
        self.assertAlmostEqual(pure_reit["p_to_ffo"], 15.0, places=2)

    def test_02_negative_fcf_relative_multiples_bypass(self) -> None:
        """FT-REL-02: 负自由现金流扩张期企业 (IREN/APD) 旁路强算 DCF，返回 200 RELATIVE_MULTIPLES."""
        for sym in ("IREN", "APD"):
            code, resp = self.svc.auto_calculate_company_valuation(sym, skip_ledger_verify=True)
            self.assertEqual(code, 200, f"{sym} returned {resp}")
            data = resp["data"]
            self.assertEqual(data["valuation_mode"], "RELATIVE_MULTIPLES", sym)
            self.assertEqual(data["valuation_model"], "EV_SALES_EBIT_RELATIVE_MULTIPLES", sym)
            self.assertIsNone(data["valuation_corridor"], sym)
            self.assertGreater(float(data["valuation_multiples"]["ev_to_sales"]), 0.0, sym)

    def test_03_buyback_distorted_roic_and_nopat_assets_anchor(self) -> None:
        """UT-ROIC-03: 大额回购净资产缩水企业 (CAH) 必须标记 roic_distorted_by_buyback 并提供 NOPAT/总资产."""
        code, resp = self.svc.auto_calculate_company_valuation("CAH", skip_ledger_verify=True)
        self.assertEqual(code, 200, resp)
        mults = resp["data"]["valuation_multiples"]
        self.assertTrue(mults["roic_distorted_by_buyback"])
        self.assertIsNotNone(mults["nopat_to_assets_pct"])
        self.assertLess(float(mults["nopat_to_assets_pct"]), float(mults["roic_pct"]))

        synthetic = analyze_roic_and_multiples(
            op_inc=500_000_000.0,
            tax_rate=0.20,
            equity=-100_000_000.0,
            net_debt=1_000_000_000.0,
            assets=4_000_000_000.0,
            rev=5_000_000_000.0,
            fcf=300_000_000.0,
            market_equity=10_000_000_000.0,
            wacc_value=0.09,
        )
        self.assertTrue(synthetic["roic_distorted_by_buyback"])
        self.assertAlmostEqual(synthetic["nopat_to_assets_pct"], 10.0, places=2)
        self.assertAlmostEqual(synthetic["ev_to_sales"], 2.2, places=2)

    def test_04_adr_fx_normalizer_respects_local_fx_availability(self) -> None:
        """UT-ADR-04: 20-F ADR 缺真实本地 FX 汇率时保持拦截，匹配本地实盘汇价与换股比时精确折算 USD."""
        sample_twd = {
            "revenue": 2_894_307_700_000.0,
            "cash": 2_127_627_000_000.0,
            "free_cash_flow": 800_000_000_000.0,
            "shares": 25_932_733_242.0,
        }
        blocked_tbl, blocked_diag = normalize_20f_adr_table(
            ticker="TSM",
            reporting_ccy="TWD",
            market_ccy="USD",
            raw_table=sample_twd,
            cur_price=350.0,
            quotes_map={},
            data_dir=self.svc.data_dir,
        )
        self.assertIsNone(blocked_tbl)
        self.assertIsNone(blocked_diag)

        ok_tbl, ok_diag = normalize_20f_adr_table(
            ticker="TSM",
            reporting_ccy="TWD",
            market_ccy="USD",
            raw_table=sample_twd,
            cur_price=350.0,
            quotes_map={"USDTWD": {"price": 32.0, "is_valid": True}},
            data_dir=self.svc.data_dir,
        )
        self.assertIsNotNone(ok_tbl)
        self.assertIsNotNone(ok_diag)
        # 5 ordinary shares = 1 ADR -> ~5.186B ADRs; revenue in USD ~ 90.4B USD
        self.assertAlmostEqual(ok_tbl["shares"] / 1e9, 25.9327 / 5.0, places=2)
        self.assertAlmostEqual(ok_tbl["revenue"] / 1e9, 2894.3077 / 32.0, places=1)

    def test_05_archive_quote_fallback_and_macro_multi_assets(self) -> None:
        """IT-WF-05: 东证归档蓝筹 (8316) 报价不缺失，总览返回跨资产矩阵 (macro_multi_assets)."""
        with self.svc._lock:
            self.svc._universe_cache = None
        res_8316 = self.svc.get_analytics_candidates(market="JP", q="8316", limit=5)
        items = res_8316["data"]["candidates"]
        hit = next((x for x in items if x["ticker"] == "8316"), None)
        if hit and hit.get("has_sec_filing"):
            self.assertTrue(hit["has_quote"])
            self.assertIsNotNone(hit["latest_price"])

        dash = self.svc.get_dashboard_summary()["data"]
        mma = dash.get("macro_multi_assets") or []
        tickers = {x["ticker"] for x in mma}
        self.assertTrue({"SPY", "QQQ", "SMH", "1306", "TLT", "GLD", "SCHD"}.issubset(tickers))

    def test_06_watchlist_dual_resonance_trigger_isolation(self) -> None:
        """UT-WL-06: 当监控标的同时处于 SEPA 枢轴买区且 MoS>=15% 时升级为 DUAL_RESONANCE_TRIGGER；
        估值所用财报未经官方核实时只保留枢轴买区，不升级。"""
        for filing_verified, tag in ((True, "DUAL_RESONANCE_TRIGGER"), (False, "PIVOT_BUY_ZONE")):
            with self.subTest(filing_verified=filing_verified):
                self._run_dual_resonance_case(filing_verified, tag)

    def _run_dual_resonance_case(self, filing_verified: bool, expected_tag: str) -> None:
        tmp_dir = Path(tempfile.mkdtemp(prefix="wl_dual_"))
        try:
            idx_dir = tmp_dir / "pipeline_state"
            idx_dir.mkdir(parents=True)
            scr_dir = tmp_dir / "screening"
            scr_dir.mkdir(parents=True)
            (idx_dir / "screener_valuation_index.json").write_text(
                json.dumps({
                    "records": {
                        "TESTX": {
                            "valuation_status": "OK",
                            "valuation_mode": "DCF",
                            "fair_value": 150.0,
                            "margin_of_safety_pct": 33.3,
                            "roic_pct": 24.5,
                            "fundamental_rating": "买入",
                            "filing_verified": filing_verified,
                            **current_rule_stamp(),
                        }
                    }
                }),
                encoding="utf-8",
            )
            (scr_dir / "qualified_candidates.json").write_text(
                json.dumps({
                    "pivot_ready_candidates": [
                        {
                            "ticker": "TESTX",
                            "market": "US",
                            "company_name": "Test Dual Co",
                            "latest_price": 100.0,
                            "pivot_price": 98.0,
                            "rs_rank": 92.0,
                            "vcp_code": "VCP 3T",
                        }
                    ]
                }),
                encoding="utf-8",
            )

            orig_dir = self.svc.data_dir
            orig_quotes = self.svc._read_latest_raw_quotes
            orig_ohlcv = self.svc._load_single_ticker_ohlcv
            try:
                self.svc.data_dir = tmp_dir
                self.svc._read_latest_raw_quotes = lambda: (
                    {"TESTX": {"ticker": "TESTX", "market": "US", "price": 100.0, "is_valid": True, "data_status": "FRESH"}},
                    "2026-11-29T00:00:00Z",
                )
                self.svc._load_single_ticker_ohlcv = lambda tk: None
                wl = self.svc.get_watchlist_monitor(tickers=["TESTX"])["data"]["items"]
                self.assertEqual(len(wl), 1)
                self.assertEqual(wl[0]["alert_tag"], expected_tag)
                self.assertEqual(wl[0]["alert_triggered"], filing_verified)  # 单独的枢轴买区不算触发
                self.assertEqual(wl[0]["valuation_buy_zone"], filing_verified)
                self.assertAlmostEqual(wl[0]["margin_of_safety_pct"], 33.3, places=1)
            finally:
                self.svc.data_dir = orig_dir
                self.svc._read_latest_raw_quotes = orig_quotes
                self.svc._load_single_ticker_ohlcv = orig_ohlcv
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_07_screener_quarterly_yoy_filter_and_sort(self) -> None:
        """IT-SCR-07: 验证 q_yoy_only 过滤及 q_yoy_desc 排序输出合法单季增速序列."""
        res = self.svc.get_analytics_candidates(
            market="US", q_yoy_only=True, sort_by="q_yoy_desc", limit=15
        )["data"]
        cands = res.get("candidates") or []
        yoy_vals = [float(x["latest_quarter_yoy_pct"]) for x in cands]
        for v in yoy_vals:
            self.assertGreaterEqual(v, 10.0)
        self.assertEqual(yoy_vals, sorted(yoy_vals, reverse=True))

    def test_08_jp_dossier_equity_relative_zero_debt_and_insurers(self) -> None:
        """FT-JP-08: 东证企业对称权益推导、明确零负债 DCF (7309)、未拆有息债股权相对锚 (4901/4307) 与险企剩余收益 (8630)."""
        c_7309, d_7309 = self.svc.auto_calculate_company_valuation("7309", skip_ledger_verify=True)
        self.assertEqual(c_7309, 200, d_7309)
        self.assertEqual(d_7309["data"]["valuation_mode"], "DCF")
        self.assertEqual(d_7309["data"]["underlying_facts"]["total_debt"], 0.0)

        for sym in ("4901", "4307"):
            code, resp = self.svc.auto_calculate_company_valuation(sym, skip_ledger_verify=True)
            self.assertEqual(code, 200, resp)
            vd = resp["data"]
            self.assertEqual(vd["valuation_mode"], "RELATIVE_MULTIPLES", sym)
            self.assertEqual(vd["valuation_model"], "EQUITY_RELATIVE_MULTIPLES", sym)
            self.assertIsNone(vd["underlying_facts"]["total_debt"], sym)
            self.assertIsNone(vd["valuation_multiples"]["enterprise_value"], sym)
            self.assertGreater(float(vd["valuation_multiples"]["p_to_e"]), 0.0, sym)

        for ins in ("8630", "8725"):
            code, resp = self.svc.auto_calculate_company_valuation(ins, skip_ledger_verify=True)
            self.assertEqual(code, 200, resp)
            self.assertEqual(resp["data"]["valuation_mode"], "RESIDUAL_INCOME", ins)
            self.assertEqual(resp["data"]["valuation_model"], "RESIDUAL_INCOME_PB_ROE", ins)

    def test_09_sec_multiclass_ifrs_shares_and_live_fx_adrs(self) -> None:
        """FT-ADR-09: 多类股/IFRS 股本提取 (FWONA/TRI) 及实盘汇率归一化 20-F ADR (TSM/ASML/SONY/RACE/DEO/BEKE)."""
        for sym in ("FWONA", "TRI", "TSM", "ASML", "SONY", "RACE", "DEO"):
            code, resp = self.svc.auto_calculate_company_valuation(sym, skip_ledger_verify=True)
            self.assertEqual(code, 200, f"{sym} returned {resp}")
            fair = float(resp["data"]["valuation_corridor"]["base_fair_value"]["value_per_share"])
            self.assertGreater(fair, 0.0, sym)

        c_beke, d_beke = self.svc.auto_calculate_company_valuation("BEKE", skip_ledger_verify=True)
        self.assertEqual(c_beke, 200, d_beke)
        self.assertIn(d_beke["data"]["valuation_mode"], ("DCF", "RELATIVE_MULTIPLES"))
        self.assertGreater(float(d_beke["data"]["valuation_multiples"]["ev_to_sales"]), 0.0)

        c_kof, d_kof = self.svc.auto_calculate_company_valuation("KOF", skip_ledger_verify=True)
        self.assertEqual(c_kof, 422)
        self.assertEqual(d_kof["error"]["code"], "VALUATION_CURRENCY_MISMATCH")


if __name__ == "__main__":
    unittest.main(verbosity=2)
