#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""多资产自适应选股路由引擎单元测试 (Unit Tests for MultiAssetScreeningEngine).

测试重点：
1. 资产分类与白名单/关键词启发式识别 (AssetClassClassifier);
2. 根治逻辑缺陷 2：GLD, SPY, SCHD, NEM 等优质防守与宏观资产不再被纯高成长 SEPA 30% 底部反弹或 4T VCP 规则一票误杀;
3. 验证四条量化路由通道（Growth, ETF, Gold, Dividend）各自的判定准则与打分逻辑;
4. 验证初筛构建器与排序器对多资产分类和分级榜单的完整承接与向后兼容性。
"""

import json
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.multi_asset_screening_engine import (
    NAME_RULES_PATH,
    AssetCategory,
    AssetClassClassifier,
    MultiAssetScreeningDecision,
    MultiAssetScreeningEngine,
    MultiAssetScreeningInput,
    load_name_rules,
)
from scripts.test_support.fixtures import project_temp
from finance_tools.screening.screening_candidate_ranker import (
    QualifiedCandidate,
    ScreeningCandidateRanker,
)
from finance_tools.screening.screening_universe_builder import (
    ScreeningUniverseBuilder,
    StockScreeningRecord,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestMultiAssetScreeningEngine(unittest.TestCase):
    """测试多资产自适应选股路由引擎与各资产专属漏斗."""

    def setUp(self):
        self.engine = MultiAssetScreeningEngine()
        self.classifier = AssetClassClassifier()

    def test_asset_class_classifier_static_and_heuristic(self):
        """测试代码白名单匹配与公司名称/行业启发式分类推导."""
        # 白名单精准命中
        self.assertEqual(self.classifier.classify("GLD"), AssetCategory.GOLD_AND_COMMODITY)
        self.assertEqual(self.classifier.classify("IAU"), AssetCategory.GOLD_AND_COMMODITY)
        self.assertEqual(self.classifier.classify("NEM"), AssetCategory.GOLD_AND_COMMODITY)
        self.assertEqual(self.classifier.classify("1326.T"), AssetCategory.GOLD_AND_COMMODITY)

        self.assertEqual(self.classifier.classify("SPY"), AssetCategory.BROAD_OR_SECTOR_ETF)
        self.assertEqual(self.classifier.classify("QQQ"), AssetCategory.BROAD_OR_SECTOR_ETF)
        self.assertEqual(self.classifier.classify("TLT"), AssetCategory.BROAD_OR_SECTOR_ETF)
        self.assertEqual(self.classifier.classify("1306.T"), AssetCategory.BROAD_OR_SECTOR_ETF)

        self.assertEqual(self.classifier.classify("SCHD"), AssetCategory.DIVIDEND_AND_DEFENSIVE)
        self.assertEqual(self.classifier.classify("XLU"), AssetCategory.DIVIDEND_AND_DEFENSIVE)
        self.assertEqual(self.classifier.classify("JNJ"), AssetCategory.DIVIDEND_AND_DEFENSIVE)
        self.assertEqual(self.classifier.classify("9432.T"), AssetCategory.DIVIDEND_AND_DEFENSIVE)

        self.assertEqual(self.classifier.classify("NVDA"), AssetCategory.GROWTH_EQUITY)
        self.assertEqual(self.classifier.classify("AAPL"), AssetCategory.GROWTH_EQUITY)
        self.assertEqual(self.classifier.classify("8035"), AssetCategory.GROWTH_EQUITY)

        # 启发式名称推导
        self.assertEqual(
            self.classifier.classify("XYZ", company_name="Global Physical Gold Trust"),
            AssetCategory.GOLD_AND_COMMODITY,
        )
        self.assertEqual(
            self.classifier.classify("ABC", company_name="Vanguard Total Market Index ETF"),
            AssetCategory.BROAD_OR_SECTOR_ETF,
        )
        self.assertEqual(
            self.classifier.classify("UTIL", company_name="Pacific Gas and Electric Power Co"),
            AssetCategory.DIVIDEND_AND_DEFENSIVE,
        )

        # 显式覆盖
        self.assertEqual(
            self.classifier.classify("NVDA", explicit_category=AssetCategory.BROAD_OR_SECTOR_ETF),
            AssetCategory.BROAD_OR_SECTOR_ETF,
        )

    def test_growth_equity_sepa_and_vcp(self):
        """测试成长股 SEPA 8 大指标与 VCP 4T 极窄收敛流程."""
        # 1. 黄金通过样例 (NVDA)
        nvda_inp = MultiAssetScreeningInput(
            ticker="NVDA",
            company_name="NVIDIA Corporation",
            latest_price=145.0,
            ma50=132.0,
            ma150=120.0,
            ma200=110.0,
            ma200_20d_ago=106.0,
            high_52w=150.0,
            low_52w=48.0,
            volume_today=40000000,
            volume_50d_avg=45000000,
            volume_min_consolidation=18000000,
            base_duration_weeks=8,
            contraction_sequence=[25.0, 12.0, 5.0, 2.0],
            pivot_price=148.0,
        )
        res = self.engine.screen(nvda_inp)
        self.assertEqual(res.asset_category, AssetCategory.GROWTH_EQUITY.value)
        self.assertTrue(res.is_qualified)
        self.assertEqual(res.decision_action, "Stage_2_Pivot_Ready")
        self.assertGreaterEqual(res.composite_score, 75.0)

        # 2. 负面破位股 (INTC)
        intc_inp = MultiAssetScreeningInput(
            ticker="INTC",
            company_name="Intel Corporation",
            latest_price=22.0,
            ma50=24.0,
            ma150=28.0,
            ma200=34.0,
            ma200_20d_ago=35.0,
            high_52w=50.0,
            low_52w=18.0,
            volume_today=30000000,
            volume_50d_avg=32000000,
            volume_min_consolidation=25000000,
        )
        res_intc = self.engine.screen(intc_inp)
        self.assertFalse(res_intc.is_qualified)
        self.assertEqual(res_intc.decision_action, "Trend_Disqualified")

    def test_gold_and_commodity_rescued_from_false_kill(self):
        """核心验证：黄金 ETF (GLD) 在底部反弹不足 30% 时不再被机械误杀，成功准入 Gold_Macro_Ready."""
        # GLD 场景：最新价 242，52周低点 195 (涨幅 24.1% < 30%)，距高点 252 仅回撤 3.96%
        # 在老 SEPA 规则下因 24.1% < 30% 必然被一票误杀！
        gld_inp = MultiAssetScreeningInput(
            ticker="GLD",
            company_name="SPDR Gold Trust",
            latest_price=242.0,
            ma50=238.0,
            ma150=226.0,
            ma200=218.0,
            ma200_20d_ago=215.0,
            high_52w=252.0,
            low_52w=195.0,
            volume_today=8500000,
            volume_50d_avg=8200000,
            volume_min_consolidation=4100000,
            real_rate_10y_tips=1.85,
        )
        res = self.engine.screen(gld_inp)
        self.assertEqual(res.asset_category, AssetCategory.GOLD_AND_COMMODITY.value)
        self.assertTrue(res.is_qualified)
        self.assertEqual(res.decision_action, "Gold_Macro_Ready")
        self.assertTrue(res.trend_alignment_pass)
        self.assertTrue(res.channel_or_cycle_pass)
        self.assertIn("黄金/贵金属宏观中枢就绪", res.business_rationale_zh)

    def test_broad_or_sector_etf_rescued_from_false_kill(self):
        """核心验证：指数 ETF (SPY) 在底部反弹 26.5% (<30%) 时成功自适应准入 ETF_Trend_Ready."""
        spy_inp = MultiAssetScreeningInput(
            ticker="SPY",
            company_name="SPDR S&P 500 ETF Trust",
            latest_price=592.0,
            ma20=588.0,
            ma50=578.0,
            ma150=555.0,
            ma200=532.0,
            ma200_20d_ago=528.0,
            high_52w=602.0,
            low_52w=468.0,
            volume_today=45000000,
            volume_50d_avg=48000000,
            volume_min_consolidation=22000000,
        )
        res = self.engine.screen(spy_inp)
        self.assertEqual(res.asset_category, AssetCategory.BROAD_OR_SECTOR_ETF.value)
        self.assertTrue(res.is_qualified)
        self.assertEqual(res.decision_action, "ETF_Trend_Ready")
        self.assertTrue(res.risk_or_volatility_pass)
        self.assertIn("核心指数/行业 ETF 顺势通道就绪", res.business_rationale_zh)

    def test_dividend_and_defensive_moat_ready(self):
        """核心验证：高股息防御 ETF (SCHD) 稳健低 Beta 运行，成功准入 Dividend_Moat_Ready."""
        schd_inp = MultiAssetScreeningInput(
            ticker="SCHD",
            company_name="Schwab U.S. Dividend Equity ETF",
            latest_price=84.20,
            ma50=82.50,
            ma150=80.80,
            ma200=79.20,
            ma200_20d_ago=78.90,
            high_52w=85.50,
            low_52w=71.0,
            volume_today=3200000,
            volume_50d_avg=3500000,
            volume_min_consolidation=1800000,
            dividend_yield_pct=3.45,
        )
        res = self.engine.screen(schd_inp)
        self.assertEqual(res.asset_category, AssetCategory.DIVIDEND_AND_DEFENSIVE.value)
        self.assertTrue(res.is_qualified)
        self.assertEqual(res.decision_action, "Dividend_Moat_Ready")
        self.assertIn("高股息防御护城河就绪", res.business_rationale_zh)

    def test_screening_universe_builder_multi_asset_integration(self):
        """测试初筛资产池构建器全盘四维指标计算与多资产契约兼容性."""
        builder = ScreeningUniverseBuilder()

        # 1. 验证 GLD 计算与落盘结构
        rec_gld = builder.compute_screening_metrics(
            ticker="GLD",
            market="US",
            company_name="SPDR Gold Trust",
            cik_or_code="0001222333",
            as_of_date="2026-11-07",
            latest_price=242.0,
            ma50=238.0,
            ma150=226.0,
            ma200=218.0,
            ma200_20d_ago=215.0,
            high_52w=252.0,
            low_52w=195.0,
            volume_today=8500000,
            volume_50d_avg=8200000,
            volume_min_consolidation=4100000,
            real_rate_10y_tips=1.85,
        )
        self.assertIsInstance(rec_gld, StockScreeningRecord)
        self.assertEqual(rec_gld.asset_category, "Gold_And_Commodity")
        self.assertEqual(rec_gld.multi_asset_action, "Gold_Macro_Ready")
        self.assertTrue(rec_gld.sepa_qualification.overall_preliminary_pass)
        self.assertEqual(rec_gld.sepa_qualification.decision_action, "Stage_2_Pivot_Ready")
        d = rec_gld.to_dict()
        self.assertEqual(d["asset_category"], "Gold_And_Commodity")
        self.assertEqual(d["multi_asset_action"], "Gold_Macro_Ready")

        # 2. 验证 SPY 计算与落盘结构
        rec_spy = builder.compute_screening_metrics(
            ticker="SPY",
            market="US",
            company_name="SPDR S&P 500 ETF Trust",
            cik_or_code="0000884394",
            as_of_date="2026-11-07",
            latest_price=592.0,
            ma50=578.0,
            ma150=555.0,
            ma200=532.0,
            ma200_20d_ago=528.0,
            high_52w=602.0,
            low_52w=468.0,
            volume_today=45000000,
            volume_50d_avg=48000000,
            volume_min_consolidation=22000000,
        )
        self.assertEqual(rec_spy.asset_category, "Broad_Or_Sector_ETF")
        self.assertEqual(rec_spy.multi_asset_action, "ETF_Trend_Ready")
        self.assertTrue(rec_spy.sepa_qualification.overall_preliminary_pass)

        # 3. 验证 SCHD 计算与落盘结构
        rec_schd = builder.compute_screening_metrics(
            ticker="SCHD",
            market="US",
            company_name="Schwab U.S. Dividend Equity ETF",
            cik_or_code="0001509378",
            as_of_date="2026-11-07",
            latest_price=84.20,
            ma50=82.50,
            ma150=80.80,
            ma200=79.20,
            ma200_20d_ago=78.90,
            high_52w=85.50,
            low_52w=71.0,
            volume_today=3200000,
            volume_50d_avg=3500000,
            volume_min_consolidation=1800000,
            dividend_yield_pct=3.45,
        )
        self.assertEqual(rec_schd.asset_category, "Dividend_And_Defensive")
        self.assertEqual(rec_schd.multi_asset_action, "Dividend_Moat_Ready")
        self.assertTrue(rec_schd.sepa_qualification.overall_preliminary_pass)

        # 4. 验证黄金打样全集构建 (包含 9 大样本)
        samples = builder.generate_golden_samples()
        self.assertEqual(len(samples), 9)
        tickers = [s.ticker for s in samples]
        self.assertIn("NVDA", tickers)
        self.assertIn("GLD", tickers)
        self.assertIn("SPY", tickers)
        self.assertIn("SCHD", tickers)
        self.assertIn("NEM", tickers)
        self.assertIn("INTC", tickers)

        # 验证合格率：前 4 只成长 + 4 只多资产宏观合格，仅 INTC 否决
        passes = [s for s in samples if s.sepa_qualification.overall_preliminary_pass]
        self.assertEqual(len(passes), 8)

    def test_candidate_ranker_multi_asset_aggregation(self):
        """测试候选池聚合排序器正确按资产类别分类并输出."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            results_dir = tmp_root / "screening" / "results"
            results_dir.mkdir(parents=True, exist_ok=True)

            mock_results = {
                "chunk_name": "screened_mock.json",
                "market": "US",
                "records": [
                    {
                        "ticker": "NVDA",
                        "market": "US",
                        "company_name": "NVIDIA",
                        "asset_category": "Growth_Equity",
                        "multi_asset_action": "Stage_2_Pivot_Ready",
                        "price_and_moving_averages": {"latest_price": 145.0},
                        "cycle_and_high_low_positions": {"gain_from_52w_low_pct": 200.0, "pullback_from_52w_high_pct": 3.0},
                        "volume_and_supply_dryup": {"dryup_ratio": 0.40},
                        "vcp_pattern_footprints": {"pivot_price": 148.0, "contraction_sequence": [20.0, 10.0, 3.0]},
                        "sepa_qualification": {"decision_action": "Stage_2_Pivot_Ready", "business_rationale_zh": "成长主升"},
                    },
                    {
                        "ticker": "GLD",
                        "market": "US",
                        "company_name": "SPDR Gold Trust",
                        "asset_category": "Gold_And_Commodity",
                        "multi_asset_action": "Gold_Macro_Ready",
                        "price_and_moving_averages": {"latest_price": 242.0},
                        "cycle_and_high_low_positions": {"gain_from_52w_low_pct": 24.0, "pullback_from_52w_high_pct": 4.0},
                        "volume_and_supply_dryup": {"dryup_ratio": 0.50},
                        "vcp_pattern_footprints": {"pivot_price": 245.0, "contraction_sequence": [10.0, 5.0, 2.5]},
                        "sepa_qualification": {"decision_action": "Stage_2_Pivot_Ready", "business_rationale_zh": "黄金宏观"},
                    },
                    {
                        "ticker": "SPY",
                        "market": "US",
                        "company_name": "SPDR S&P 500",
                        "asset_category": "Broad_Or_Sector_ETF",
                        "multi_asset_action": "ETF_Trend_Ready",
                        "price_and_moving_averages": {"latest_price": 592.0},
                        "cycle_and_high_low_positions": {"gain_from_52w_low_pct": 26.0, "pullback_from_52w_high_pct": 2.0},
                        "volume_and_supply_dryup": {"dryup_ratio": 0.45},
                        "vcp_pattern_footprints": {"pivot_price": 596.0, "contraction_sequence": [8.0, 4.0, 1.8]},
                        "sepa_qualification": {"decision_action": "Stage_2_Pivot_Ready", "business_rationale_zh": "指数顺势"},
                    },
                    {
                        "ticker": "SCHD",
                        "market": "US",
                        "company_name": "Schwab Dividend",
                        "asset_category": "Dividend_And_Defensive",
                        "multi_asset_action": "Dividend_Moat_Ready",
                        "price_and_moving_averages": {"latest_price": 84.0},
                        "cycle_and_high_low_positions": {"gain_from_52w_low_pct": 18.0, "pullback_from_52w_high_pct": 1.5},
                        "volume_and_supply_dryup": {"dryup_ratio": 0.50},
                        "vcp_pattern_footprints": {"pivot_price": 85.0, "contraction_sequence": [6.0, 3.0, 1.2]},
                        "sepa_qualification": {"decision_action": "Stage_2_Pivot_Ready", "business_rationale_zh": "高股息防御"},
                    },
                ],
            }
            mock_results["input_mode"] = "REAL_OHLCV"
            res_file = results_dir / "screened_chunk_001.json"
            res_file.write_text(json.dumps(mock_results), encoding="utf-8")

            ranker = ScreeningCandidateRanker(data_root=tmp_root)
            aggregated = ranker.aggregate_and_rank_candidates()

            # 断言总账与分类指标
            self.assertEqual(aggregated["tier0_pivot_ready_count"], 4)
            cat_breakdown = aggregated["asset_category_breakdown"]
            self.assertEqual(cat_breakdown["Growth_Equity"], 1)
            self.assertEqual(cat_breakdown["Gold_And_Commodity"], 1)
            self.assertEqual(cat_breakdown["Broad_Or_Sector_ETF"], 1)
            self.assertEqual(cat_breakdown["Dividend_And_Defensive"], 1)

            categorized = aggregated["categorized_candidates"]
            self.assertEqual(len(categorized["growth_equity"]), 1)
            self.assertEqual(categorized["growth_equity"][0]["ticker"], "NVDA")
            self.assertEqual(len(categorized["gold_and_commodity"]), 1)
            self.assertEqual(categorized["gold_and_commodity"][0]["ticker"], "GLD")
            self.assertEqual(len(categorized["broad_or_sector_etf"]), 1)
            self.assertEqual(categorized["broad_or_sector_etf"][0]["ticker"], "SPY")
            self.assertEqual(len(categorized["dividend_and_defensive"]), 1)
            self.assertEqual(categorized["dividend_and_defensive"][0]["ticker"], "SCHD")


class TestAssetClassNameRules(unittest.TestCase):
    """名称关键词按整词匹配、例外由配置给出（config/asset_class_name_rules.json）."""

    def assertCategory(self, ticker, name, expected):
        self.assertEqual(AssetClassClassifier.classify(ticker, name), expected, f"{ticker} {name}")

    def test_names_merely_containing_gold_or_silver_are_not_precious_metals(self):
        """GOLDMAN、GOLDEN、SILVERBOX 等连写词不再命中 GOLD/SILVER."""
        for ticker, name in (
            ("GS", "GOLDMAN SACHS GROUP INC"),
            ("GS-PA", "GOLDMAN SACHS GROUP INC"),
            ("GSBD", "Goldman Sachs BDC, Inc."),
            ("GDHG", "GOLDEN HEAVEN GROUP HOLDINGS LTD."),
            ("GWLL", "GOLDENWELL BIOTECH, INC."),
            ("GSUN", "Golden Sun Technology Group Ltd."),
            ("SBXD", "SilverBox Corp IV"),
            ("SAMG", "Silvercrest Asset Management Group Inc."),
            ("MGLD", "Marygold Companies, Inc."),
        ):
            self.assertCategory(ticker, name, AssetCategory.GROWTH_EQUITY)

    def test_configured_exclusions_override_gold_keyword(self):
        """空壳收购公司、老铺黄金、Gold.com（代码 GOLD）按配置例外归普通股票，登记名与中文显示名都一样."""
        for ticker, name in (
            ("SPEG", "Silver Pegasus Acquisition Corp."),
            ("GDMT", "Gold Mountain Acquisition Corp."),
            ("LPGCY", "Laopu Gold Co. Ltd./ADR"),
            ("GOLD", "Gold.com, Inc."),
            ("GOLD", "Gold.com（贵金属交易与零售商，非金矿）"),
        ):
            self.assertCategory(ticker, name, AssetCategory.GROWTH_EQUITY)
        self.assertFalse(AssetClassClassifier.is_non_corporate_instrument("GOLD", "Gold.com, Inc."))

    def test_real_precious_metals_names_and_whitelist_unchanged(self):
        """代码白名单不受名称影响；整词与连写矿企名照常归贵金属类."""
        for ticker, name in (
            ("NEM", "NEWMONT Corp /DE/"),
            ("GLD", "SPDR GOLD TRUST"),
            ("IAU", "iShares Gold Trust"),
            ("B", "Barrick Mining Corp"),
            ("1540", "純金上場信託（現物国内保管型）"),
            ("KGC", "KINROSS GOLD CORP"),
            ("AU", "AngloGold Ashanti PLC"),
            ("IAG", "IAMGOLD CORP"),
            ("BTG", "B2GOLD CORP"),
            ("SVM", "SILVERCORP METALS INC"),
            ("TFPM", "Triple Flag Precious Metals Corp."),
            ("SGOL", "abrdn Gold ETF Trust"),
        ):
            self.assertCategory(ticker, name, AssetCategory.GOLD_AND_COMMODITY)

    def test_etf_keywords_do_not_hit_operating_companies(self):
        """NETFLIX 不含整词 ETF；名称带 INVESTMENT TRUST 的 REIT 是经营实体."""
        for ticker, name in (
            ("NFLX", "NETFLIX INC"),
            ("FRT", "FEDERAL REALTY INVESTMENT TRUST"),
            ("PMT", "PennyMac Mortgage Investment Trust"),
        ):
            self.assertCategory(ticker, name, AssetCategory.GROWTH_EQUITY)
            self.assertFalse(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)

    def test_japanese_full_width_etf_names_still_etf(self):
        """东证全角名称全角转半角后仍判为 ETF 且属非企业实体，含连写的 ｉＦｒｅｅＥＴＦ 与数字紧挨的 ２５０ＥＴＦ."""
        for code, name in (
            ("1489", "ＮＥＸＴ　ＦＵＮＤＳ　日経平均高配当株５０指数連動型上場投信"),
            ("1305", "ｉＦｒｅｅＥＴＦ　ＴＯＰＩＸ（年１回決算型）"),
            ("2516", "東証グロース２５０ＥＴＦ"),
            ("1557", "Ｓｔａｔｅ　Ｓｔｒｅｅｔ　ＳＰＤＲ　Ｓ＆Ｐ　５００　ＥＴＦ"),
            ("1478", "ｉシェアーズ　ＭＳＣＩ　ジャパン高配当利回り　ＥＴＦ"),
        ):
            self.assertCategory(code, name, AssetCategory.BROAD_OR_SECTOR_ETF)
            self.assertTrue(AssetClassClassifier.is_non_corporate_instrument(code, name), code)
        self.assertCategory("CPER", "United States Commodity Index Funds Trust", AssetCategory.BROAD_OR_SECTOR_ETF)

    def test_gold_fund_is_non_corporate_even_though_category_is_gold(self):
        """基金类关键词不受类别先后影响：黄金 ETF 归贵金属类，但仍是非企业实体."""
        for ticker, name in (
            ("SGOL", "abrdn Gold ETF Trust"),
            ("PHYS", "Sprott Physical Gold Trust"),
            ("PSLV", "Sprott Physical Silver Trust"),
        ):
            self.assertTrue(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)
        self.assertFalse(AssetClassClassifier.is_non_corporate_instrument("KGC", "KINROSS GOLD CORP"))

    def test_dividend_keywords_whole_word(self):
        """GAS SERVICE 不再命中天然气压缩服务商 GAS SERVICES；公用事业名照常命中."""
        self.assertCategory("KGS", "Kodiak Gas Services, Inc.", AssetCategory.GROWTH_EQUITY)
        self.assertCategory("NGS", "NATURAL GAS SERVICES GROUP INC", AssetCategory.GROWTH_EQUITY)
        self.assertCategory("CWT", "CALIFORNIA WATER SERVICE GROUP", AssetCategory.DIVIDEND_AND_DEFENSIVE)
        self.assertCategory("AEP", "AMERICAN ELECTRIC POWER CO INC", AssetCategory.DIVIDEND_AND_DEFENSIVE)

    def test_japanese_listed_funds_and_notes_without_etf_in_name(self):
        """东证名称不带 ETF 的上场投信、上场信托、ETN 也是基金；贵金属基金归贵金属类，金期货做空票据与同名公司不归."""
        for code, name, expected in (
            ("2524", "ＮＺＡＭ　上場投信　ＴＯＰＩＸ", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("2048", "ＮＥＸＴ　ＮＯＴＥＳ　野村日本株高配当７０（ドルヘッジ、ネットリターン）ＥＴＮ", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("2037", "ＮＥＸＴ　ＮＯＴＥＳ　金先物　ベア　ＥＴＮ", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("521A", "ｉＦｒｅｅＥＴＦ　ＦＡＮＧ＋ゴールド", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("1542", "純銀上場信託（現物国内保管型）", AssetCategory.GOLD_AND_COMMODITY),
            ("314A", "ｉシェアーズ　ゴールド　ＥＴＦ", AssetCategory.GOLD_AND_COMMODITY),
            ("1672", "ＷｉｓｄｏｍＴｒｅｅ　金上場投資信託", AssetCategory.GOLD_AND_COMMODITY),
        ):
            self.assertCategory(code, name, expected)
            self.assertTrue(AssetClassClassifier.is_non_corporate_instrument(code, name), code)
        for code, name in (("8111", "ゴールドウイン"), ("8871", "ゴールドクレスト")):
            self.assertCategory(code, name, AssetCategory.GROWTH_EQUITY)
            self.assertFalse(AssetClassClassifier.is_non_corporate_instrument(code, name), code)

    def test_platinum_and_palladium(self):
        """铂钯信托归贵金属类且是非企业实体；铂族矿企归贵金属类但仍是企业."""
        for ticker, name in (
            ("PLTM", "GraniteShares Platinum Trust"),
            ("SPPP", "SPROTT PHYSICAL PLATINUM & PALLADIUM TRUST"),
        ):
            self.assertCategory(ticker, name, AssetCategory.GOLD_AND_COMMODITY)
            self.assertTrue(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)
        self.assertCategory("PLG", "PLATINUM GROUP METALS LTD", AssetCategory.GOLD_AND_COMMODITY)
        self.assertFalse(AssetClassClassifier.is_non_corporate_instrument("PLG", "PLATINUM GROUP METALS LTD"))

    def test_tokyo_ticker_spellings_are_equivalent(self):
        """7203、TYO:7203、7203.T 视为同一代码，代码清单照常命中."""
        for spelling in ("1540", "TYO:1540", "1540.T", " tyo:1540 "):
            self.assertCategory(spelling, "", AssetCategory.GOLD_AND_COMMODITY)
            self.assertTrue(AssetClassClassifier.is_non_corporate_instrument(spelling), spelling)
        self.assertCategory("TYO:9432", "日本電信電話", AssetCategory.DIVIDEND_AND_DEFENSIVE)
        self.assertCategory("1306.T", "", AssetCategory.BROAD_OR_SECTOR_ETF)

    def test_matches_tokyo_exchange_official_etf_etn_segment(self):
        """以东证官方板块为准：ETF・ETN 板块全部判为非企业实体，其他板块一个也不判."""
        listings = json.loads((PROJECT_ROOT / "data" / "universe" / "jpx_company_tickers.json").read_text(encoding="utf-8"))
        funds = [e for e in listings if e["market_segment"] == "ETF・ETN"]
        self.assertGreater(len(funds), 400)
        missed = [e["code"] for e in funds if not AssetClassClassifier.is_non_corporate_instrument(e["code"], e["name"])]
        wrongly_flagged = [
            e["code"] for e in listings
            if e["market_segment"] != "ETF・ETN" and AssetClassClassifier.is_non_corporate_instrument(e["code"], e["name"])
        ]
        self.assertEqual(missed, [])
        self.assertEqual(wrongly_flagged, [])

    def test_us_names_with_fund_are_funds_except_lenders(self):
        """美股名称带 FUND 的封闭式基金、商品期货基金、比特币基金归基金类且非企业；BDC 等放贷与持有物业的按公司."""
        for ticker, name, expected in (
            ("PDI", "PIMCO Dynamic Income Fund", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("USO", "United States Oil Fund, LP", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("FBTC", "Fidelity Wise Origin Bitcoin Fund", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("IAE", "Voya Asia Pacific High Dividend Equity Income Fund", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("DBP", "Invesco DB Precious Metals Fund", AssetCategory.GOLD_AND_COMMODITY),
        ):
            self.assertCategory(ticker, name, expected)
            self.assertTrue(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)
        for ticker, name in (
            ("BXSL", "Blackstone Secured Lending Fund"),
            ("MSDL", "Morgan Stanley Direct Lending Fund"),
            ("TRLC", "TriLinc Global Impact Fund LLC"),
            ("XAEIU", "AEI INCOME & GROWTH FUND XXII LTD PARTNERSHIP"),
        ):
            self.assertCategory(ticker, name, AssetCategory.GROWTH_EQUITY)
            self.assertFalse(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)

    def test_fund_manager_trust_combined_rule(self):
        """名称以基金管理人开头且带 TRUST 的封闭式基金与货币信托是基金；管理人自身股票与名称带 TRUST 的银行不是."""
        for ticker, name, expected in (
            ("GAB", "GABELLI EQUITY TRUST INC", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("BTT", "BlackRock Municipal 2030 Target Term Trust", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("FXE", "Invesco CurrencyShares Euro Trust", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("GGN", "GAMCO Global Gold, Natural Resources & Income Trust", AssetCategory.GOLD_AND_COMMODITY),
        ):
            self.assertCategory(ticker, name, expected)
            self.assertTrue(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)
        for ticker, name in (
            ("BLK", "BlackRock, Inc."),
            ("IVZ", "Invesco Ltd."),
            ("TCPC", "BlackRock TCP Capital Corp."),
            ("NTRS", "NORTHERN TRUST CORP"),
        ):
            self.assertCategory(ticker, name, AssetCategory.GROWTH_EQUITY)
            self.assertFalse(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)

    def test_exchange_traded_product_sponsor_trusts(self):
        """加密货币、期货与实物商品信托及 Franklin 等封闭式基金按基金处理；发行人自身股票与房地产信托公司仍是公司."""
        for ticker, name, expected in (
            ("UVXY", "ProShares Trust II", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("CORN", "Teucrium Commodity Trust", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("BCHG", "Grayscale Bitcoin Cash Trust (BCH)", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("MSBT", "Morgan Stanley Bitcoin Trust", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("SCOP", "Sprott Physical Copper Trust", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("PMM", "FRANKLIN MANAGED MUNICIPAL INCOME TRUST", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("YSAU", "Texas Precious Metals Trust", AssetCategory.GOLD_AND_COMMODITY),
        ):
            self.assertCategory(ticker, name, expected)
            self.assertTrue(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)
        for ticker, name in (
            ("FBRT", "Franklin BSP Realty Trust, Inc."),
            ("BEN", "FRANKLIN TEMPLETON INC"),
            ("MS", "MORGAN STANLEY"),
            ("SII", "Sprott Inc."),
            ("AMPY", "Amplify Energy Corp."),
        ):
            self.assertCategory(ticker, name, AssetCategory.GROWTH_EQUITY)
            self.assertFalse(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)

    def test_officially_verified_symbols_override_issuer_names(self):
        """银行发行的 ETN 与名称写 Corp 的封闭式基金按代码清单判断；发行银行与商业发展公司本身仍是公司."""
        for ticker, name, expected in (
            ("FNGU", "BANK OF MONTREAL /CAN/", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("VXX", "BARCLAYS BANK PLC", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("GLDI", "CREDIT SUISSE AG", AssetCategory.GOLD_AND_COMMODITY),
            ("DGP", "DEUTSCHE BANK AKTIENGESELLSCHAFT", AssetCategory.GOLD_AND_COMMODITY),
            ("AMJB", "JPMORGAN CHASE & CO", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("TY", "TRI-CONTINENTAL Corp", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("ECC-PD", "Eagle Point Credit Co", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("ASA", "ASA Gold & Precious Metals Ltd", AssetCategory.GOLD_AND_COMMODITY),
            ("GJR", "STRATS(SM) Trust for Procter & Gamble Securities, Series 2006-1", AssetCategory.BROAD_OR_SECTOR_ETF),
            ("UGL", "ProShares Trust II", AssetCategory.GOLD_AND_COMMODITY),
            ("FGDL", "Franklin Templeton Holdings Trust", AssetCategory.GOLD_AND_COMMODITY),
        ):
            self.assertCategory(ticker, name, expected)
            self.assertTrue(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)
        for ticker, name in (
            ("BMO", "BANK OF MONTREAL /CAN/"),
            ("DB", "DEUTSCHE BANK AKTIENGESELLSCHAFT"),
            ("JPM", "JPMORGAN CHASE & CO"),
            ("EQS", "EQUUS TOTAL RETURN, INC."),
        ):
            self.assertCategory(ticker, name, AssetCategory.GROWTH_EQUITY)
            self.assertFalse(AssetClassClassifier.is_non_corporate_instrument(ticker, name), ticker)

    def test_symbol_list_is_backed_by_archived_official_excerpts(self):
        """代码清单每一组都指向项目内的官方页摘录，且每个代码都能在所指来源中找到."""
        rules = json.loads(NAME_RULES_PATH.read_text(encoding="utf-8"))
        project_root = NAME_RULES_PATH.parents[1].resolve()
        groups = rules["non_corporate"]["symbols"]
        self.assertTrue(groups)
        for i, group in enumerate(groups):
            rel_path, _, source_id = group["evidence"].partition("#")
            evidence_path = (project_root / rel_path).resolve()
            with self.subTest(group=i):
                self.assertFalse(Path(rel_path).is_absolute())
                self.assertTrue(evidence_path.is_relative_to(project_root))
                evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
                self.assertEqual(evidence["archive_kind"], "manual_browser_visible_excerpt")
                source = evidence["sources"][source_id]
                self.assertTrue(source["source_url"].startswith("https://"))
                missing = [t for t in group["tickers"] if not str(source["entries"].get(t) or "").strip()]
                self.assertEqual(missing, [], f"{source_id} 摘录中找不到这些代码")

    def test_rules_file_is_validated_at_load(self):
        """规则文件写错直接报错：未知类别、未统一写法的关键词、例外缺理由."""
        rules = json.loads(NAME_RULES_PATH.read_text(encoding="utf-8"))
        self.assertTrue(load_name_rules().version)
        tmp = project_temp(self, "asset_class_rules_")
        broken_cases = {
            "unknown_category": lambda r: r["category_rules"][0].update(category="Crypto"),
            "lowercase_keyword": lambda r: r["category_rules"][0]["keywords"].append("gold"),
            "full_width_keyword": lambda r: r["category_rules"][1]["keywords"].append("ＥＴＦ"),
            "exclusion_without_reason": lambda r: r["category_rules"][0]["exclusions"].append({"keyword": "X"}),
            "missing_version": lambda r: r.pop("version"),
            "combined_rule_without_reason": lambda r: r["category_rules"][1]["prefixed_keywords"][0].pop("reason"),
            "combined_rule_lowercase_prefix": lambda r: r["category_rules"][1]["prefixed_keywords"][0]["name_starts_with"].append("Nuveen"),
            "combined_rule_not_a_list": lambda r: r["category_rules"][1].update(prefixed_keywords={"keywords": ["TRUST"]}),
            "symbol_group_without_evidence": lambda r: r["non_corporate"]["symbols"][0].pop("evidence"),
            "symbol_group_growth_category": lambda r: r["non_corporate"]["symbols"][0].update(category="Growth_Equity"),
            "symbol_not_normalized": lambda r: r["non_corporate"]["symbols"][0]["tickers"].append("fngx"),
            "symbol_with_tokyo_suffix": lambda r: r["non_corporate"]["symbols"][0]["tickers"].append("1234.T"),
            "symbol_in_two_groups": lambda r: r["non_corporate"]["symbols"][1]["tickers"].append(
                r["non_corporate"]["symbols"][0]["tickers"][0]),
        }
        for label, breaker in broken_cases.items():
            broken = json.loads(json.dumps(rules))
            breaker(broken)
            path = tmp / f"{label}.json"
            path.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
            with self.subTest(label), self.assertRaises(ValueError):
                load_name_rules(path)


if __name__ == "__main__":
    unittest.main()
