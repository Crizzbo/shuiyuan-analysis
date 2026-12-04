# -*- coding: utf-8 -*-
"""金融计算与行业因果分析统一网关测试套件 (test_financial_analysis_gateway.py).

严格遵循《AGENTS.md》与《CLAUDE.md》：
1. 验证 8 种模式 (industry, physics, forensics, credit, liquidity, options, regime, all) 纯净执行；
2. 验证行业解析与因果敏感性输出；
3. 验证无网络状态下全流程闭环及边界保护。
"""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.governance_and_pipeline.financial_analysis_gateway import (
    FinancialAnalysisGateway,
    IndustryAnalysisReport,
    ComprehensiveAnalysisReport,
)


class FinancialAnalysisGatewayTests(unittest.TestCase):
    """金融计算与行业分析网关全维度单元测试."""

    def setUp(self) -> None:
        self.gateway = FinancialAnalysisGateway.get_instance()
        self.sample_bars = [
            {
                "date": f"2024-01-{i:02d}",
                "open": 100.0 + i * 0.5,
                "high": 102.0 + i * 0.5,
                "low": 99.0 + i * 0.5,
                "close": 101.0 + i * 0.5,
                "volume": 50000.0,
                "turnover": 5000000.0,
            }
            for i in range(1, 31)
        ]

    def test_industry_analysis(self) -> None:
        """测试行业知识画像与敏感性分析."""
        # 1. 股票代码映射行业 (NVDA -> semiconductors)
        rep = self.gateway.analyze_industry("NVDA")
        self.assertIsInstance(rep, IndustryAnalysisReport)
        self.assertEqual(rep.industry_id, "semiconductors")
        self.assertTrue(len(rep.key_drivers) > 0)
        self.assertTrue(len(rep.accounting_focus) > 0)

        # 2. 行业ID直接查询
        rep_soft = self.gateway.analyze_industry("software")
        self.assertEqual(rep_soft.industry_id, "software")
        self.assertIn("软件", rep_soft.industry_name_zh)

    def test_physics_dynamics_analysis(self) -> None:
        """测试通用商业物理动力学分析."""
        res = self.gateway.analyze_physics("NVDA", self.sample_bars)
        self.assertEqual(res["symbol"], "NVDA")
        self.assertEqual(res["status"], "COMPLETED")
        self.assertTrue("trend_velocity_annual_pct" in res)
        self.assertTrue("zero_growth_floor_price" in res)
        self.assertTrue("kinetic_to_potential_ratio" in res)
        self.assertIn("breakout_power_verdict", res)

    def test_forensics_analysis(self) -> None:
        """测试法务会计 Beneish M-Score 防舞弊核算."""
        raw_fin = {
            "TotalRevenue": 1000.0,
            "CostOfRevenue": 500.0,
            "AccountsReceivableNetCurrent": 150.0,
            "TotalAssets": 2000.0,
            "NetIncomeCommonStockholders": 200.0,
            "OperatingCashFlow": 220.0,
        }
        res = self.gateway.analyze_forensics("NVDA", raw_fin)
        self.assertEqual(res["symbol"], "NVDA")
        self.assertFalse(res["is_manipulation_suspect"])
        self.assertEqual(res["risk_rating"], "CLEAN")

    def test_credit_risk_analysis(self) -> None:
        """测试 KMV-Merton 结构化信用违约测算."""
        raw_fin = {"ShortTermDebt": 100.0, "LongTermDebtNoncurrent": 400.0}
        res = self.gateway.analyze_credit(
            symbol="NVDA",
            raw_financials=raw_fin,
            equity_market_cap=2_000_000_000_000.0,
            equity_volatility=0.45,
        )
        self.assertEqual(res["symbol"], "NVDA")
        self.assertTrue(res["distance_to_default_DD"] > 3.0)
        self.assertFalse(res["is_black_swan_alert"])

    def test_liquidity_analysis(self) -> None:
        """测试 Amihud 微观流动性冲击与非线性滑点测算."""
        res = self.gateway.analyze_liquidity(
            symbol="NVDA",
            raw_bars=self.sample_bars,
            intended_order_value=50000.0,
            market="US",
        )
        self.assertEqual(res["symbol"], "NVDA")
        self.assertFalse(res["is_illiquid_trap"])
        self.assertTrue(res["total_effective_slippage_bps"] >= 10.0)

    def test_options_skew_analysis(self) -> None:
        """测试期权偏度与异动分析."""
        raw_deriv = {
            "call_volume": 10000.0,
            "put_volume": 8000.0,
            "call_open_interest": 80000.0,
            "put_open_interest": 70000.0,
            "iv_25d_put": 0.30,
            "iv_25d_call": 0.26,
            "iv_front_month_atm": 0.28,
            "iv_back_month_atm": 0.27,
        }
        res = self.gateway.analyze_options("NVDA", 120.0, raw_deriv)
        self.assertEqual(res["symbol"], "NVDA")
        self.assertFalse(res["is_overnight_crash_alert"])

    def test_macro_regime_analysis(self) -> None:
        """测试宏观 3 状态 HMM 识别."""
        res = self.gateway.analyze_macro_regime("SPY")
        self.assertIn("regime_state", res)
        self.assertIn(res["regime_state"], ["BULL_MOMENTUM", "RANGE_BOUND_VALUE", "CRISIS_DEFENSE"])
        self.assertTrue(0.0 <= res["recommended_gross_exposure"] <= 1.0)

    def test_comprehensive_analysis(self) -> None:
        """测试一键全景融合买方综合诊断."""
        comp = self.gateway.analyze_comprehensive("NVDA", self.sample_bars)
        self.assertIsInstance(comp, ComprehensiveAnalysisReport)
        self.assertEqual(comp.symbol, "NVDA")
        self.assertIn(comp.actionable_verdict, [
            "HARD_REJECT_DISQUALIFIED", "DEFENSIVE_HOLD", "STRONG_ACCUMULATE_ROCKET", "SELECTIVE_ACCUMULATE", "NEUTRAL"
        ])
        self.assertTrue(len(comp.executive_summary_zh) > 50)
        self.assertIsNotNone(comp.industry_report)
        self.assertIsNotNone(comp.physics_report)
        self.assertIsNotNone(comp.forensics_report)
        self.assertIsNotNone(comp.timing_report)

    def test_timing_and_execution_analysis(self) -> None:
        """测试 SEPA 买方时机与倒金字塔加仓执行分析."""
        # 1. 机构稳健模式
        res_inst = self.gateway.analyze_timing_and_execution("NVDA", self.sample_bars)
        self.assertEqual(res_inst["ticker"], "NVDA")
        self.assertIn("trend_stage_zh", res_inst)
        self.assertIn("buy_signal_zh", res_inst)
        self.assertEqual(res_inst["execution_profile"], "Standard_Institutional")

        # 2. 小资金高爆发模式
        res_small = self.gateway.analyze_timing_and_execution(
            "NVDA", self.sample_bars, profile="Aggressive_Small_Cap"
        )
        self.assertEqual(res_small["execution_profile"], "Aggressive_Small_Cap")
        self.assertIn("small_cap_plan", res_small)
        sc = res_small["small_cap_plan"]
        self.assertEqual(sc["hard_stop_loss_pct"], "3.50%")
        self.assertEqual(sc["target_profit_pct"], "21.00%")
        self.assertIn("breakeven_trigger_price", sc)
        self.assertIn("first_pyramid_price", sc)
        self.assertIn("second_pyramid_price", sc)

    def test_comprehensive_analysis_with_small_cap_profile(self) -> None:
        """测试全景综合诊断在小资金模式下的自适应输出."""
        comp = self.gateway.analyze_comprehensive(
            symbol="NVDA",
            raw_bars=self.sample_bars,
            profile="Aggressive_Small_Cap",
        )
        self.assertIsInstance(comp, ComprehensiveAnalysisReport)
        self.assertIsNotNone(comp.timing_report)
        self.assertIn("small_cap_plan", comp.timing_report)
        self.assertIn("小资金加仓计划", comp.executive_summary_zh)
        self.assertIn("3.50%", comp.executive_summary_zh)
        self.assertIn("倒金字塔梯队", comp.executive_summary_zh)

    def test_screening_candidates_aggregation(self) -> None:
        """测试全盘初筛准入优质候选池聚合与排序（样例候选池，不依赖当日真实行情形态）."""
        from finance_tools.screening.screening_candidate_ranker import ScreeningCandidateRanker

        def cand(ticker: str, market: str, category: str) -> dict:
            return {"ticker": ticker, "market": market, "asset_category": category}

        sample_pool = {
            "source_result_chunks_count": 65,
            "market_chunks_breakdown": {"US": 20, "JP": 45},
            "asset_category_breakdown": {"Growth_Equity": 4, "Broad_Or_Sector_ETF": 2},
            "pivot_ready_candidates": [
                cand("AAA", "US", "Growth_Equity"),
                cand("BBB", "US", "Growth_Equity"),
                cand("1306", "JP", "Broad_Or_Sector_ETF"),
            ],
            "watchlist_candidates": [
                cand("CCC", "US", "Broad_Or_Sector_ETF"),
                cand("7203", "JP", "Growth_Equity"),
                cand("8035", "JP", "Growth_Equity"),
            ],
            "categorized_candidates": {"growth_equity": []},
        }
        with patch.object(ScreeningCandidateRanker, "aggregate_and_rank_candidates", return_value=sample_pool):
            data = self.gateway.get_top_screening_candidates(top_n=5, market="ALL")
            data_us = self.gateway.get_top_screening_candidates(top_n=5, market="US")
            data_jp = self.gateway.get_top_screening_candidates(top_n=5, market="JP")
            data_top1 = self.gateway.get_top_screening_candidates(top_n=1, market="ALL")
            data_jp_growth = self.gateway.get_top_screening_candidates(top_n=5, market="JP", asset_category="growth_equity")

        # 0. 全盘：计数与结构
        self.assertEqual(data["market"], "ALL")
        self.assertEqual(data["market_chunks_count"], 65)
        self.assertEqual(data["global_chunks_count"], 65)
        self.assertEqual(data["source_result_chunks_count"], 65)
        self.assertEqual(data["tier0_pivot_ready_count"], 3)
        self.assertEqual(data["tier1_watchlist_count"], 3)
        self.assertEqual(data["total_qualified_count"], 6)
        self.assertEqual(data["categorized_candidates"], sample_pool["categorized_candidates"])

        # 1. 美股市场过滤与分块计数
        self.assertEqual(data_us["market"], "US")
        self.assertEqual(data_us["market_chunks_count"], 20)
        self.assertEqual(data_us["global_chunks_count"], 65)
        self.assertEqual([c["ticker"] for c in data_us["top_pivot_ready_candidates"]], ["AAA", "BBB"])
        self.assertEqual([c["ticker"] for c in data_us["top_watchlist_candidates"]], ["CCC"])

        # 2. 日股市场过滤与分块计数
        self.assertEqual(data_jp["market"], "JP")
        self.assertEqual(data_jp["market_chunks_count"], 45)
        self.assertEqual([c["ticker"] for c in data_jp["top_pivot_ready_candidates"]], ["1306"])
        self.assertEqual(data_jp["total_qualified_count"], 3)

        # 3. 前 N 名截断只影响展示列表，不影响计数
        self.assertEqual([c["ticker"] for c in data_top1["top_pivot_ready_candidates"]], ["AAA"])
        self.assertEqual(data_top1["tier0_pivot_ready_count"], 3)

        # 4. 资产类别过滤（不区分大小写）与市场过滤叠加
        self.assertEqual(data_jp_growth["tier0_pivot_ready_count"], 0)
        self.assertEqual([c["ticker"] for c in data_jp_growth["top_watchlist_candidates"]], ["7203", "8035"])

    def test_multi_asset_screening_gateway(self) -> None:
        """测试多资产自适应选股统一网关接口."""
        # 1. 验证多资产门面返回结构
        multi_data = self.gateway.get_top_multi_asset_candidates(top_n=10, market="ALL", asset_category="ALL")
        self.assertIn("asset_category", multi_data)
        self.assertIn("asset_category_breakdown", multi_data)
        self.assertIn("categorized_candidates", multi_data)

        # 2. 验证指定资产类别查询
        growth_data = self.gateway.get_top_multi_asset_candidates(top_n=5, market="ALL", asset_category="Growth_Equity")
        self.assertEqual(growth_data["asset_category"], "Growth_Equity")
        for c in growth_data["top_pivot_ready_candidates"]:
            self.assertEqual(c.get("asset_category", "Growth_Equity"), "Growth_Equity")


if __name__ == "__main__":
    unittest.main()
