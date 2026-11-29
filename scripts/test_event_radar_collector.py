"""单元测试：事件雷达收集器、自发断网检测、进度管理与事件触发门禁 (Phase 1)."""

import io
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import unittest

from financial_core.engines.event_radar_engine import (
    EventRadarEngine,
    EventSeverity,
    EventCategory,
    RawNewsItem,
    StructuredEventSummary,
    validate_event_schema,
)
from finance_tools.event_radar_collector import (
    NetworkHealthWatchdog,
    RadarProgressManager,
    RadarDatabaseManager,
    MockModelSummarizer,
    EventRadarCollector,
    parse_rss_atom_feed,
)
from scripts.run_event_radar_collector import EventRadarService
from scripts.confirm_event_verification import (
    confirm_event_verification,
    validate_evidence_path,
    compute_file_sha256,
)


class TestEventRadarEngine(unittest.TestCase):
    """测试事件雷达底层计算引擎与规则过滤."""

    def setUp(self):
        self.engine = EventRadarEngine()

    def test_event_radar_schema_contract(self):
        """测试依据 schemas/event_radar.schema.json 的刚性契约平账与校验."""
        valid_summary = StructuredEventSummary(
            event_id="EVT_SCHEMA_TEST_001",
            timestamp="2026-11-07T10:00:00Z",
            category="Defense_Procurement_Authorization",
            involved_entities=["五角大楼采办总署", "特种钛合金供应商"],
            micro_physical_impact="NDAA通过紧急增订军规钛合金采购配额并锁定三年产能",
            estimated_duration="3-5年刚性拨款周期",
            affected_business_segments=["军工钛合金", "特种航空锻件"],
            severity_level="P1",
            requires_deep_analysis=True,
            raw_title="NDAA通过紧急增订特种军规钛合金采购额度",
            source_name="DoD_Contracts_Gazette",
            credibility_tier="Tier1_Official_Regulatory",
            credibility_score=1.0,
            verification_status="Confirmed_Fact",
            verification_note="五角大楼官方合同公告核实",
            evidence_path="data_sources/official_filings/dod_contract.pdf",
            evidence_sha256="1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef",
            verified_at="2026-11-07T10:05:00Z",
        )
        d = valid_summary.to_dict()
        is_valid, err = validate_event_schema(d)
        self.assertTrue(is_valid, f"合法字典未能通过 Schema 校验: {err}")
        self.assertIsNone(err)

        # 测试缺少关键字段时被拒绝
        invalid_d = dict(d)
        del invalid_d["micro_physical_impact"]
        is_valid_inv, err_inv = validate_event_schema(invalid_d)
        self.assertFalse(is_valid_inv)
        self.assertIsNotNone(err_inv)

        # 测试枚举非法值被拒绝 (如未知的 category)
        invalid_cat = dict(d)
        invalid_cat["category"] = "Unknown_Invalid_Category"
        is_valid_cat, err_cat = validate_event_schema(invalid_cat)
        self.assertFalse(is_valid_cat)
        self.assertIsNotNone(err_cat)

        # 测试无效烈度被拒绝
        invalid_sev = dict(d)
        invalid_sev["severity_level"] = "P99"
        is_valid_sev, err_sev = validate_event_schema(invalid_sev)
        self.assertFalse(is_valid_sev)
        self.assertIsNotNone(err_sev)

    def test_pre_filter_blacklist_noise(self):
        """测试黑名单噪声直接剔除 (0 Token 消耗)."""
        item = RawNewsItem(
            id="noise_01",
            title="今日收评：机构看好某某股票大涨，点击查看",
            content="投资顾问免责声明：广告赞助内容，不构成投资建议。",
            source="WeChat_Media",
            published_at="2026-11-07T08:00:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertFalse(matched)
        self.assertIn("blacklisted_noise", tags)

    def test_pre_filter_irrelevant_news(self):
        """测试完全不相关的日常娱乐/体育新闻剔除."""
        item = RawNewsItem(
            id="irrelevant_01",
            title="某电影周末票房突破三亿美元",
            content="导演在发布会上感谢观众支持，演员分享拍摄趣事。",
            source="Entertainment_Daily",
            published_at="2026-11-07T08:05:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertFalse(matched)
        self.assertEqual(len(tags), 0)

    def test_pre_filter_state_policy_and_severity(self):
        """测试加州算力中心电网法案命中与 P1 烈度门禁判定."""
        item = RawNewsItem(
            id="policy_01",
            title="加州通过商业电网新规对50MW以上算力中心加征负荷基础设施费",
            content="加州公用事业委员会 (CPUC) 今日正式签署电网负荷法案，涉及商业超大规模数据中心新增税费。",
            source="California_Gazette",
            published_at="2026-11-07T07:10:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.STATE_POLICY)

        prompt_payload = self.engine.build_summary_prompt(item, cat)
        self.assertIn("加州", prompt_payload["user"])

        summarizer = MockModelSummarizer()
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)

        self.assertEqual(summary.severity_level, "P1")
        self.assertTrue(summary.requires_deep_analysis)
        self.assertIn("加州", "".join(summary.involved_entities))

    def test_pre_filter_physical_disruption_explosion(self):
        """测试关键原料工厂爆炸与 P1 烈度门禁判定."""
        item = RawNewsItem(
            id="plant_01",
            title="突发：某特种化工前驱体生产车间发生火灾爆炸并紧急停产",
            content="该工厂为全球先进制程光刻胶核心特种树脂关键供应商，目前全线停产抢修。",
            source="Reuters_Flash",
            published_at="2026-11-07T06:30:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.PHYSICAL_DISRUPTION)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)

        self.assertEqual(summary.severity_level, "P1")
        self.assertTrue(summary.requires_deep_analysis)
        self.assertIn("特种材料", "".join(summary.involved_entities))

    def test_pre_filter_geopolitical_sanctions_p0(self):
        """测试地缘制裁与蓝营/出口管制 P0 系统级烈度门禁判定."""
        item = RawNewsItem(
            id="geo_01",
            title="商务部宣布突发对高端芯片先进制程供应链实施定向出口管制与制裁",
            content="涉及关键实体清单调整与海峡供应链审查，立即生效。",
            source="Official_Gov_Release",
            published_at="2026-11-07T06:00:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.GEOPOLITICAL)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)

        self.assertEqual(summary.severity_level, "P0")
        self.assertTrue(summary.requires_deep_analysis)

    def test_pre_filter_supply_chain_chokepoint(self):
        """测试红海曼德海峡与苏伊士咽喉绕航初筛判定."""
        item = RawNewsItem(
            id="choke_01",
            title="红海曼德海峡商船避险改道好望角运价指数跳涨",
            content="集装箱航运枢纽苏伊士运河通行受阻，好望角绕航燃油附加费飙升。",
            source="Maritime_Flash",
            published_at="2026-11-07T05:30:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.SUPPLY_CHAIN_CHOKEPOINT)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.severity_level, "P1")
        self.assertTrue(summary.requires_deep_analysis)

    def test_pre_filter_labor_strikes(self):
        """测试美东码头工人工会大罢工与物流瘫痪初筛判定."""
        item = RawNewsItem(
            id="labor_01",
            title="国际码头工人协会(ILA)劳资谈判破裂美东港口全面罢工运力瘫痪",
            content="美东各大港口工会工人全线离岗，集装箱装卸业务停摆，运力周转受阻。",
            source="Journal_Commerce",
            published_at="2026-11-07T05:00:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.LABOR_STRIKES)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.severity_level, "P1")
        self.assertTrue(summary.requires_deep_analysis)
        self.assertIn("国际码头工人协会", "".join(summary.involved_entities))

    def test_pre_filter_antitrust_and_itc337(self):
        """测试美国司法部反垄断诉讼与 ITC 337 调查排除令初筛判定."""
        item = RawNewsItem(
            id="at_01",
            title="美国ITC正式针对先进制程专利侵权启动337调查并动议排除令",
            content="涉及反垄断诉讼与关键半导体架构专利侵权禁令审查。",
            source="USITC_Notice",
            published_at="2026-11-07T04:30:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.ANTITRUST_LITIGATION)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.severity_level, "P1")
        self.assertTrue(summary.requires_deep_analysis)

    def test_pre_filter_commodity_squeeze(self):
        """测试大宗现货倒挂升水逼仓与战略石油储备(SPR)释出初筛判定."""
        item = RawNewsItem(
            id="comm_01",
            title="战略石油储备SPR招标释出且LME现货升水倒挂逼仓风险骤增",
            content="仓单注销率飙升，现货期限结构深度倒挂，逼仓挤兑提货风险加剧。",
            source="Commodity_Wire",
            published_at="2026-11-07T04:00:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.COMMODITY_SQUEEZE)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.severity_level, "P1")
        self.assertTrue(summary.requires_deep_analysis)

    def test_pre_filter_central_bank_liquidity(self):
        """测试日元套息平仓流动性冲击与紧急贴现窗口调用初筛判定."""
        item = RawNewsItem(
            id="liq_01",
            title="日元汇率突涨引爆全球跨国套息平仓carry trade流动性挤压贴现窗口",
            content="日本央行与离岸美元流动性异动，对冲基金遭遇强制平仓潮。",
            source="FX_Macro_Wire",
            published_at="2026-11-07T03:30:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.CENTRAL_BANK_LIQUIDITY)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.severity_level, "P0")
        self.assertTrue(summary.requires_deep_analysis)

    def test_pre_filter_energy_grid_and_rationing(self):
        """测试极端寒潮气井冻结与电网跳闸工业限电初筛判定 (维度 9)."""
        item = RawNewsItem(
            id="energy_01",
            title="极端寒潮导致气井冻结与电网跳闸触发大规模工业限电",
            content="NERC与ERCOT发布3级电网紧急告警，工业大负荷电解铝与商业算力被迫有序用电。",
            source="EIA_Electric_Monitor",
            published_at="2026-11-07T04:00:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.ENERGY_GRID)
        self.assertIn("工业限电", tags)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.credibility_tier, "Tier1_Official_Regulatory")
        self.assertEqual(summary.credibility_score, 1.0)
        self.assertTrue(summary.requires_deep_analysis)

    def test_pre_filter_cyber_critical_infrastructure(self):
        """测试要害工控OT系统瘫痪与底层内核蓝屏故障初筛判定 (维度 10)."""
        item = RawNewsItem(
            id="cyber_01",
            title="要害工业控制系统遭遇工控瘫痪与底层内核驱动蓝屏故障",
            content="自动化集装箱码头吊机系统全面离线，CISA发布紧急指令协调交通网络清算恢复。",
            source="CISA_Advisory_Direct",
            published_at="2026-11-07T04:15:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.CYBER_INFRASTRUCTURE)
        self.assertIn("工控瘫痪", tags)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.credibility_tier, "Tier1_Official_Regulatory")
        self.assertEqual(summary.credibility_score, 1.0)

    def test_pre_filter_biosecurity_export_embargo(self):
        """测试生物安全法案推进与原料药口岸查扣初筛判定 (维度 11)."""
        item = RawNewsItem(
            id="bio_01",
            title="国会推进生物安全法案biosecure act导致关键CXO合同研发受限与原料药口岸查扣",
            content="FDA发布进口警报红名单，海外药企跨国临床研究技术包转移受到刚性延宕。",
            source="FDA_Import_Alert_Regulatory",
            published_at="2026-11-07T04:30:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.BIOSECURITY_EMBARGO)
        self.assertIn("生物安全法案", tags)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.credibility_tier, "Tier1_Official_Regulatory")

    def test_pre_filter_critical_minerals_permit(self):
        """测试战略关键矿产双用途出口许可证与海外开采配额初筛判定 (维度 12)."""
        item = RawNewsItem(
            id="min_01",
            title="主管机关强化锗镓出口管制与双用途出口许可证审批放行节奏",
            content="印尼镍矿RKAB审批进展延宕，全球高纯电子级化合物半导体原材料现货大幅升水。",
            source="Customs_Dual_Use_Regulatory",
            published_at="2026-11-07T04:45:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.CRITICAL_MINERALS)
        self.assertIn("双用途出口许可证", tags)

    def test_pre_filter_defense_procurement(self):
        """测试国防授权法案NDAA增订与对外军售DSCA放行初筛判定 (维度 13)."""
        item = RawNewsItem(
            id="def_01",
            title="国会正式通过NDAA国防授权法案紧急增订特种军规半导体采购额度与军售放行",
            content="五角大楼采办总署发出直接采购标书，涉及关键军工钛合金配额与制导弹药产能锁定。",
            source="DoD_Defense_Gov_Contracts",
            published_at="2026-11-07T05:00:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.DEFENSE_PROCUREMENT)
        self.assertIn("ndaa", tags)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.credibility_tier, "Tier1_Official_Regulatory")
        self.assertEqual(summary.credibility_score, 1.0)
        self.assertTrue(summary.requires_deep_analysis)

    def test_pre_filter_climate_catastrophe_insurance(self):
        """测试四级飓风逼近沿海石化基地与再保险承保挤兑初筛判定 (维度 14)."""
        item = RawNewsItem(
            id="clim_01",
            title="四级强飓风登陆墨西哥湾沿海炼化重镇装置跳车且巨灾保险免赔额拉升",
            content="NOAA国家飓风中心发布特大风暴潮预警，沿海重化工业基地紧急避险关停。",
            source="NHC_NOAA_Advisory",
            published_at="2026-11-07T05:15:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.CLIMATE_INSURANCE)
        self.assertIn("飓风登陆", tags)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.credibility_tier, "Tier1_Official_Regulatory")
        self.assertTrue(summary.requires_deep_analysis)

    def test_pre_filter_maritime_insurance_sanctions(self):
        """测试国际保赔协会P&I战险费率飙升与影子船队价格上限扣押初筛判定 (维度 15)."""
        item = RawNewsItem(
            id="mar_01",
            title="国际保赔协会P&I发布战险加费通函且针对影子船队价格上限违规展开扣押",
            content="主要保赔公会提高单航次战争险附加费率十倍，有效原油运力面临紧缩。",
            source="IG_P_AND_I_Circular",
            published_at="2026-11-07T05:30:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.MARITIME_SANCTIONS)
        self.assertIn("保赔协会", tags)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.credibility_tier, "Tier1_Official_Regulatory")
        self.assertTrue(summary.requires_deep_analysis)

    def test_pre_filter_sovereign_debt_liquidity(self):
        """测试美国国债债务上限博弈与国债拍卖严重尾部利差初筛判定 (维度 16)."""
        item = RawNewsItem(
            id="sov_01",
            title="美国债务上限debt ceiling博弈导致非常规措施告急且国债拍卖出现严重拍卖尾部",
            content="财政部TGA账户余额急剧缩水，跨资产质押回购流动性显著收紧。",
            source="US_Treasury_Refunding_Gazette",
            published_at="2026-11-07T05:45:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)
        self.assertEqual(cat, EventCategory.SOVEREIGN_DEBT)
        self.assertIn("债务上限", tags)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)
        self.assertEqual(summary.credibility_tier, "Tier1_Official_Regulatory")
        self.assertTrue(summary.requires_deep_analysis)

    def test_parse_rss_2_feed(self):
        """测试轻量解析标准 RSS 2.0 XML 公开公报源."""
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
          <channel>
            <title>SEC Press Releases</title>
            <link>https://www.sec.gov/news/pressreleases</link>
            <item>
              <title>SEC Charges Entity with Market Manipulation</title>
              <link>https://www.sec.gov/news/press-release/2026-101</link>
              <description>The Securities and Exchange Commission today announced charges.</description>
              <pubDate>Thu, 07 Nov 2026 12:00:00 GMT</pubDate>
              <guid>sec_press_2026_101</guid>
            </item>
          </channel>
        </rss>"""
        items = parse_rss_atom_feed(rss_xml, default_source="SEC_Press")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].id, "sec_press_2026_101")
        self.assertIn("SEC Charges Entity", items[0].title)
        self.assertEqual(items[0].source, "SEC Press Releases")

    def test_parse_atom_feed(self):
        """测试轻量解析标准 Atom 1.0 XML 格式公开数据源."""
        atom_xml = """<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <title>Federal Register BIS Documents</title>
          <entry>
            <id>urn:fedreg:2026-9999</id>
            <title>Implementation of Additional Export Controls on Advanced Technologies</title>
            <updated>2026-11-07T10:00:00Z</updated>
            <link href="https://www.federalregister.gov/d/2026-9999"/>
            <summary>The Bureau of Industry and Security issues final rule.</summary>
          </entry>
        </feed>"""
        items = parse_rss_atom_feed(atom_xml, default_source="Federal_Register")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].id, "urn:fedreg:2026-9999")
        self.assertIn("Export Controls", items[0].title)
        self.assertEqual(items[0].source, "Federal Register BIS Documents")

    def test_source_credibility_tiering(self):
        """测试买方信源权威度分级判定 (Tier 1 到 Tier 4)."""
        # Tier 1: 官方监管机构与政府公报
        tier, score = self.engine.evaluate_source_credibility("USITC_Official_Gazette")
        self.assertEqual(tier.value, "Tier1_Official_Regulatory")
        self.assertEqual(score, 1.0)

        tier, score = self.engine.evaluate_source_credibility("CPUC_Proceedings")
        self.assertEqual(tier.value, "Tier1_Official_Regulatory")
        self.assertEqual(score, 1.0)

        tier, score = self.engine.evaluate_source_credibility("CISA_ICS_Advisory")
        self.assertEqual(tier.value, "Tier1_Official_Regulatory")
        self.assertEqual(score, 1.0)

        tier, score = self.engine.evaluate_source_credibility("EIA_Electricity_Monitor")
        self.assertEqual(tier.value, "Tier1_Official_Regulatory")
        self.assertEqual(score, 1.0)

        tier, score = self.engine.evaluate_source_credibility("FDA_Import_Alert_Portal")
        self.assertEqual(tier.value, "Tier1_Official_Regulatory")
        self.assertEqual(score, 1.0)

        tier, score = self.engine.evaluate_source_credibility("DoD_Defense_Gov_Announcement")
        self.assertEqual(tier.value, "Tier1_Official_Regulatory")
        self.assertEqual(score, 1.0)

        tier, score = self.engine.evaluate_source_credibility("NHC_NOAA_Storm_Advisory")
        self.assertEqual(tier.value, "Tier1_Official_Regulatory")
        self.assertEqual(score, 1.0)

        tier, score = self.engine.evaluate_source_credibility("Treasury_QRA_Statement")
        self.assertEqual(tier.value, "Tier1_Official_Regulatory")
        self.assertEqual(score, 1.0)

        tier, score = self.engine.evaluate_source_credibility("IG_P_AND_I_Sanctions_Circular")
        self.assertEqual(tier.value, "Tier1_Official_Regulatory")
        self.assertEqual(score, 1.0)

        # Tier 2: 上市公司官方IR与工会公报
        tier, score = self.engine.evaluate_source_credibility("TSMC_Investor_Relations_PR")
        self.assertEqual(tier.value, "Tier2_Official_Disclosure")
        self.assertEqual(score, 0.9)

        tier, score = self.engine.evaluate_source_credibility("ILA_Union_Official")
        self.assertEqual(tier.value, "Tier2_Official_Disclosure")
        self.assertEqual(score, 0.9)

        # Tier 3: 主流财经通讯社
        tier, score = self.engine.evaluate_source_credibility("Reuters_Industrial_Wire")
        self.assertEqual(tier.value, "Tier3_Mainstream_Wire")
        self.assertEqual(score, 0.8)

        # Tier 4: 社交媒体网络快讯
        tier, score = self.engine.evaluate_source_credibility("X_Social_Flash_Anonymous")
        self.assertEqual(tier.value, "Tier4_Public_Flash_Social")
        self.assertEqual(score, 0.45)

    def test_rumor_circuit_breaker_blocks_deep_analysis(self):
        """测试传闻熔断门禁：来自 Tier 4 的小道传闻即使命中高危物理关键词也强制熔断深研."""
        item = RawNewsItem(
            id="rumor_test_01",
            title="据社交媒体传闻某先进制程晶圆厂突发爆炸停产",
            content="未经核实的小道消息称某晶圆厂停产检修，官方目前未发布任何公告。",
            source="X_Social_Rumor_Flash",
            published_at="2026-11-07T09:00:00Z",
        )
        matched, tags, cat = self.engine.pre_filter(item)
        self.assertTrue(matched)

        summarizer = MockModelSummarizer()
        prompt_payload = self.engine.build_summary_prompt(item, cat)
        raw_json = summarizer.generate_summary_json(prompt_payload, item)
        summary = self.engine.parse_and_validate_summary(raw_json, item, cat)

        # 核心断言：命中爆炸停产通常提升为 P1，但因信源为 Tier 4 且含传闻字样，必须被判定为 Unverified_Rumor 且深研门禁被强制熔断
        self.assertEqual(summary.verification_status, "Unverified_Rumor")
        self.assertFalse(summary.requires_deep_analysis)
        self.assertIn("熔断门禁", summary.verification_note)


