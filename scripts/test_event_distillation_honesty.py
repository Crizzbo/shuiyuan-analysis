# -*- coding: utf-8 -*-
"""事件摘要不得编造：分类按信源与整词关键词判定，摘要只含原文事实。

回归 2026-12 发现的问题：采集默认用了关键词模板摘要器，英文子串误配（"Gilad" 含 "ila" 被当成码头罢工，
"switch" 含 "itc" 被当成反垄断调查），并写入与新闻无关的预写摘要。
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
from financial_core.engines.event_radar_engine import EVENT_CATEGORY_ZH, EventCategory, RawNewsItem  # noqa: E402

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



if __name__ == "__main__":
    unittest.main()
