# -*- coding: utf-8 -*-
"""事件摘要不得编造：分类按信源与整词关键词判定，摘要只含原文事实。

回归 2026-12 发现的问题：采集默认用了关键词模板摘要器，英文子串误配（"Gilad" 含 "ila" 被当成码头罢工，
"switch" 含 "itc" 被当成反垄断调查），并写入与新闻无关的预写摘要。

2026-12-12 追加（docs/44 调查报告）：
- 单家公司申报的重要性同时看公司是否在关注范围内：只有名录索引的公司最高到“行业动态”，
  使用者自选或持仓里的公司不封顶；
- 公司官方博客、新闻室的内容标“公司自家发布”，不与监管披露共用“官方权威核实”，也不标“主流媒体采信”。
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.events_and_verification.event_distillation_engine import EventDistillationEngine  # noqa: E402
from finance_tools.events_and_verification.event_radar_collector import (  # noqa: E402
    DistillationSummarizer,
    EventRadarCollector,
)
from finance_tools.events_and_verification.event_distillation_engine import severity_for_audience  # noqa: E402
from finance_tools.events_and_verification._radar_storage_managers import RadarDatabaseManager  # noqa: E402
from financial_core.engines.event_radar_engine import (  # noqa: E402
    EVENT_CATEGORY_ZH,
    EventCategory,
    RawNewsItem,
    StructuredEventSummary,
)
from financial_reporting.terminal_mixins.event_mixin import ISSUER_STATEMENT, presented_verification_status  # noqa: E402
from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

DJ = "https://feeds.a.dj.com/rss/RSSMarketsMain.xml"
NVDA_BLOG = "https://blogs.nvidia.com/feed/"
TEMPLATE_PHRASES = ("码头工人", "337 调查", "全线罢工", "光刻胶", "战略石油储备招标")


class TestDistillationHonesty(unittest.TestCase):
    def setUp(self):
        self.engine = EventDistillationEngine()

    def distill(self, title, source, content=""):
        return self.engine.distill_single_event(title, content, source)

    def assert_no_template(self, view, title):
        self.assertIn(title, view["micro_physical_impact"])
        for phrase in TEMPLATE_PHRASES:
            self.assertNotIn(phrase, view["micro_physical_impact"])

    def test_company_blog_classified_by_source_not_substring(self):
        title = "NVIDIA’s Gilad Shainer: The Network Connects Racks of Servers"
        view = self.distill(title, NVDA_BLOG)
        self.assertEqual(view["category"], EventCategory.CORPORATE_RELEASE.value)
        self.assertEqual(view["severity_level"], "P2")
        self.assertIn("英伟达 (NVDA)", view["involved_entities"])
        self.assert_no_template(view, title)

    def test_english_keywords_match_whole_words_only(self):
        for title in ("Light Switch to Dimmer: How AI Changes Design",          # switch ⊃ itc
                      "Natural-Gas Firm Strikes Deal for Permian Basin Assets",  # strikes a deal ≠ 罢工
                      "Gilad Capital Raises New Fund",                           # gilad ⊃ ila
                      "Federal Register Notice on Housing"):                     # federal ⊃ fed
            view = self.distill(title, DJ)
            self.assertEqual(view["category"], EventCategory.OTHER_MACRO.value, title)
            self.assert_no_template(view, title)

    def test_real_keyword_hits_still_classified(self):
        self.assertEqual(self.distill("Dock Workers Strike at East Coast Ports", DJ)["category"],
                         EventCategory.LABOR_STRIKES.value)
        self.assertEqual(self.distill("FTC Sues to Block Merger", DJ)["category"],
                         EventCategory.ANTITRUST_LITIGATION.value)

    def test_sec_filing_is_corporate_filing_not_policy(self):
        view = self.distill("8-K - ACME CORP (0000001234) (Filer)", "https://www.sec.gov/cgi-bin/browse-edgar",
                            content="Item 2.02: Results of Operations")
        self.assertEqual(view["category"], EventCategory.CORPORATE_FILING.value)
        self.assertIn("Item 2.02", view["micro_physical_impact"])

    def test_every_category_has_chinese_name(self):
        self.assertEqual(set(EVENT_CATEGORY_ZH), {c.value for c in EventCategory})

    def test_collector_default_summarizer_is_fact_based(self):
        self.assertIn("model_client or DistillationSummarizer()", inspect.getsource(EventRadarCollector.__init__))
        item = RawNewsItem(id="1", title="NVIDIA’s Gilad Shainer: Networking", content="", source=NVDA_BLOG,
                           published_at="2026-12-04T00:00:00Z", url="")
        summary = json.loads(DistillationSummarizer().generate_summary_json({}, item))
        self.assertEqual(summary["category"], EventCategory.CORPORATE_RELEASE.value)
        self.assertNotIn("clean_content", summary)


SEC = "https://www.sec.gov/cgi-bin/browse-edgar"
DELISTING = "Item 3.01: Notice of Delisting or Failure to Satisfy a Continued Listing Rule"


def _small_universe(root: Path) -> None:
    """两家公司的小资产池：BIGCO 是指数成分股（在关注范围内），TINY 只有名录索引。"""
    universe = root / "data" / "universe"
    universe.mkdir(parents=True)
    (universe / "sec_company_tickers.json").write_text(json.dumps({
        "0": {"cik_str": 1, "ticker": "BIGCO", "title": "BIG CO"},
        "1": {"cik_str": 2, "ticker": "TINY", "title": "TINY CO"},
    }), encoding="utf-8")
    (universe / "sp500_universe.json").write_text(json.dumps({
        "constituents": [{"symbol": "BIGCO", "cik": "0000000001"}],
    }), encoding="utf-8")


class TestFilingSeverityFollowsFocus(unittest.TestCase):
    def setUp(self):
        self.root = project_temp(self, "event-focus-")
        _small_universe(self.root)
        self.engine = EventDistillationEngine(self.root)

    def filing(self, title, content=DELISTING):
        return self.engine.distill_single_event(title, content, SEC)

    def test_out_of_focus_company_is_capped_at_industry_news(self):
        tiny = self.filing("8-K - TINY CO (0000000002) (Filer)")
        self.assertEqual((tiny["severity_level"], tiny["filing_severity"], tiny["subject_ticker"]), ("P2", "P0", "TINY"))
        self.assertIn("Item 3.01", tiny["micro_physical_impact"])  # 事实照常陈述，只是不占重要位置
        unknown = self.filing("8-K - NOBODY INC (0000000099) (Filer)")
        self.assertEqual((unknown["severity_level"], unknown["subject_ticker"]), ("P2", None))
        self.assertEqual(self.filing("10-K - TINY CO (0000000002) (Filer)", "")["severity_level"], "P2")

    def test_in_focus_company_keeps_item_severity(self):
        self.assertEqual(self.filing("8-K - BIG CO (0000000001) (Filer)")["severity_level"], "P0")
        self.assertEqual(self.filing("10-K - BIG CO (0000000001) (Filer)", "")["severity_level"], "P1")

    def test_followed_company_is_not_capped(self):
        tiny = self.filing("8-K - TINY CO (0000000002) (Filer)")
        self.assertEqual(severity_for_audience(tiny), "P2")
        self.assertEqual(severity_for_audience(tiny, {"TINY"}), "P0")
        macro = self.engine.distill_single_event("FTC Sues to Block Merger", "", DJ)
        self.assertEqual(severity_for_audience(macro, {"TINY"}), macro["severity_level"])


class TestCompanyOwnChannelLabel(unittest.TestCase):
    def test_label_rule(self):
        # 按来源登记表判定：公司博客无论入库时写的是什么状态，都显示为公司自家发布
        self.assertEqual(presented_verification_status("Confirmed_Fact", NVDA_BLOG), ISSUER_STATEMENT)
        self.assertEqual(presented_verification_status("Corroborated_Report", NVDA_BLOG), ISSUER_STATEMENT)
        self.assertEqual(presented_verification_status("Unverified_Rumor", NVDA_BLOG), "Unverified_Rumor")
        self.assertEqual(presented_verification_status("Confirmed_Fact", SEC), "Confirmed_Fact")
        # 未登记来源入库时即使写了“已核实”，没有对照原文的凭证也不算官方原文
        self.assertEqual(presented_verification_status("Confirmed_Fact", "Some_Wire_Name"), "Unregistered_Source")
        self.assertEqual(presented_verification_status("Confirmed_Fact", "Some_Wire_Name", has_evidence=True), "Confirmed_Fact")

    def test_frontend_knows_the_label(self):
        web = PROJECT_ROOT / "web" / "src"
        fmt = (web / "utils" / "format.ts").read_text(encoding="utf-8")
        self.assertIn("case 'Issuer_Statement':", fmt)
        self.assertIn('value="Issuer_Statement"', (web / "components/intelligence/EventRadarView.tsx").read_text(encoding="utf-8"))
        for page in ("components/common/MicroImpactBox.tsx", "components/intelligence/EventRadarView.tsx",
                     "components/intelligence/EventDetailDrawer.tsx"):
            text = (web / page).read_text(encoding="utf-8")
            for word in ("核心研判与业务影响", "买方微观研判与传导影响", "业务冲击与微观传导分析"):
                self.assertNotIn(word, text, page)


class TestTerminalEventList(unittest.TestCase):
    """终端事件列表：严重程度、核实标签、筛选与计数用同一口径。"""

    def setUp(self):
        self.root = project_temp(self, "event-terminal-")
        _small_universe(self.root)
        db = RadarDatabaseManager(str(self.root / "data" / "ledger" / "event_radar.sqlite3"))
        rows = (
            ("8-K - TINY CO (0000000002) (Filer)", DELISTING, SEC, "Tier1_Official_Regulatory", "Confirmed_Fact"),
            ("8-K - BIG CO (0000000001) (Filer)", DELISTING, SEC, "Tier1_Official_Regulatory", "Confirmed_Fact"),
            ("NVIDIA Holiday Deals on GeForce", "", NVDA_BLOG, "Tier2_Official_Disclosure", "Confirmed_Fact"),
            ("NVIDIA Studio Spotlight", "", NVDA_BLOG, "Tier3_Mainstream_Wire", "Corroborated_Report"),
        )
        for index, (title, content, source, tier, status) in enumerate(rows):
            item = RawNewsItem(id=str(index), title=title, content=content, source=source,
                               published_at=f"2026-12-0{index + 1}T00:00:00Z", url="")
            db.insert_event(StructuredEventSummary(
                event_id=f"EVT_{index}", timestamp=item.published_at, category="Other_Macro_Event",
                involved_entities=[], micro_physical_impact="", estimated_duration="", affected_business_segments=[],
                severity_level="P0", requires_deep_analysis=False, raw_title=title, source_name=source,
                credibility_tier=tier, verification_status=status), item, "2026-12-05T00:00:00Z")
        self.svc = WatersourceTerminalService(project_root=self.root, auto_seed_board=False)

    def events(self, **filters):
        return self.svc._read_radar_events_and_cycles(limit=50, **filters)

    def test_severity_and_labels(self):
        data = self.events()
        by_title = {e["title"]: e for e in data["events"]}
        tiny, big = by_title["8-K - TINY CO (0000000002) (Filer)"], by_title["8-K - BIG CO (0000000001) (Filer)"]
        self.assertEqual((tiny["severity"], tiny["severity_zh"]), ("P2", "行业动态"))
        self.assertEqual((big["severity"], big["severity_zh"]), ("P0", "极高影响"))
        self.assertEqual(big["verification_status_zh"], "官方原文")
        self.assertEqual((big["source_kind"], big["source_kind_zh"], big["counts_as_fact"]), ("regulatory_filing", "监管披露", True))
        self.assertEqual((big["subject_ticker"], big["filing_form"], big["filing_items"]), ("BIGCO", "8-K", ["3.01"]))
        for title in ("NVIDIA Holiday Deals on GeForce", "NVIDIA Studio Spotlight"):
            self.assertEqual((by_title[title]["verification_status"], by_title[title]["verification_status_zh"]),
                             (ISSUER_STATEMENT, "公司自家发布"))
            self.assertEqual((by_title[title]["source_kind"], by_title[title]["counts_as_fact"]), ("issuer_statement", False))
        self.assertEqual(data["severity_counts"], {"P0": 1, "P1": 0, "P2": 3, "P3": 0})
        self.assertEqual(data["verification_counts"], {"Confirmed_Fact": 2, ISSUER_STATEMENT: 2})

    def test_filters_use_the_presented_values(self):
        self.assertEqual({e["title"] for e in self.events(severity="P0")["events"]},
                         {"8-K - BIG CO (0000000001) (Filer)"})
        confirmed = self.events(verification_status="Confirmed_Fact")["events"]
        self.assertTrue(all(e["category"] == EventCategory.CORPORATE_FILING.value for e in confirmed))
        self.assertEqual(len(self.events(verification_status=ISSUER_STATEMENT)["events"]), 2)

    def test_watchlist_company_is_not_capped(self):
        self.svc.trader_workspace.mutate_watchlist(action="add", ticker="TINY")
        tiny = next(e for e in self.events()["events"] if "TINY" in e["title"])
        self.assertEqual(tiny["severity"], "P0")


if __name__ == "__main__":
    unittest.main()
