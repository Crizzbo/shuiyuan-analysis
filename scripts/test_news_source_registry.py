# -*- coding: utf-8 -*-
"""消息来源登记表回归：一条消息是谁说的、能不能当事实用，只由登记表判定。

覆盖：按地址整段匹配（不按名称里的字眼猜）、未登记来源不当事实、核实状态的显示规则、
登记表写错时直接报错、与采集源清单里的权威标注保持一致、披露事项表与消息摘要共用一份。
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.event_radar.source_registry import REGISTRY_PATH, load_registry, parse_registry  # noqa: E402
from finance_tools.events_and_verification.event_distillation_engine import SEC_8K_ITEM_MAP  # noqa: E402

EDGAR = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&output=atom"
SEC_PRESS = "https://www.sec.gov/news/pressreleases.rss"
NVDA_BLOG = "https://blogs.nvidia.com/feed/"
WSJ = "https://feeds.a.dj.com/rss/RSSMarketsMain.xml"


class TestNewsSourceRegistry(unittest.TestCase):
    def setUp(self):
        self.registry = load_registry()

    def test_sources_resolve_by_address(self):
        cases = {
            EDGAR: ("regulatory_filing", "美国证监会申报系统", True),
            SEC_PRESS: ("official_release", "美国证监会", True),
            "https://www.boj.or.jp/en/rss/whatsnew.xml": ("official_release", "日本央行", True),
            NVDA_BLOG: ("issuer_statement", "英伟达官方博客", False),
            "https://www.apple.com/newsroom/rss-feed.rss": ("issuer_statement", "苹果官方新闻室", False),
            WSJ: ("media_report", "华尔街日报", False),
        }
        for source, (kind, publisher, as_fact) in cases.items():
            ref = self.registry.resolve(source)
            self.assertEqual((ref.kind.id, ref.publisher, ref.kind.counts_as_fact, ref.registered), (kind, publisher, as_fact, True), source)
        self.assertEqual(self.registry.resolve(NVDA_BLOG).subject_ticker, "NVDA")

    def test_lookalike_and_unknown_sources_are_not_facts(self):
        # 名称或地址里带 sec、fed 这类字眼，不等于官方来源
        for source in ("https://notsec.gov.example.com/feed", "https://www.security-news.com/sec.gov/rss",
                       "https://www.apple.com/shop/feed", "SEC_Official_Sounding_Name", "Reuters_Global_Industrial", ""):
            ref = self.registry.resolve(source)
            self.assertEqual((ref.kind.id, ref.kind.counts_as_fact, ref.registered), ("unregistered", False, False), source)

    def test_presented_verification(self):
        verify = self.registry.verification
        self.assertEqual(verify(EDGAR, "Corroborated_Report"), "Confirmed_Fact")
        self.assertEqual(verify(NVDA_BLOG, "Confirmed_Fact"), "Issuer_Statement")
        self.assertEqual(verify(WSJ, "Confirmed_Fact"), "Corroborated_Report")
        self.assertEqual(verify(WSJ, "Unverified_Rumor"), "Unverified_Rumor")
        self.assertEqual(verify(EDGAR, "Debunked"), "Debunked")
        self.assertEqual(verify("Some_Wire", "Confirmed_Fact"), "Unregistered_Source")
        self.assertEqual(verify("Some_Wire", "Confirmed_Fact", has_evidence=True), "Confirmed_Fact")
        for status in ("Confirmed_Fact", "Issuer_Statement", "Corroborated_Report", "Unregistered_Source", "Unverified_Rumor", "Debunked"):
            self.assertTrue(self.registry.verification_label(status)["label"])

    def test_broken_registry_fails_loudly(self):
        raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))

        def broken(change):
            data = copy.deepcopy(raw)
            change(data)
            with self.assertRaises(ValueError):
                parse_registry(data)

        broken(lambda d: d.pop("version"))
        broken(lambda d: d["kinds"].pop())                                    # 缺“来源未登记”
        broken(lambda d: d["kinds"][-1].update(counts_as_fact=True))          # 未登记来源不得当事实
        broken(lambda d: d["sources"].append(dict(d["sources"][0])))          # 重复登记
        broken(lambda d: d["sources"][0].update(kind="made_up"))
        broken(lambda d: d["sources"][0].update(kind="unregistered"))
        broken(lambda d: d["verification_labels"].pop("Issuer_Statement"))
        broken(lambda d: d["sec_8k_items"]["4.02"].update(stance="severe"))
        broken(lambda d: d.pop("sec_8k_items"))

    def test_collection_feeds_agree_with_registry(self):
        """采集源清单给每个订阅标了权威类型；它必须与登记表判出的类别一致，登记表才是唯一口径。"""
        feeds = json.loads((ROOT / "data" / "ingestion-sources.json").read_text(encoding="utf-8"))["sources"]["rss"]["feeds"]
        allowed = {"official": {"regulatory_filing", "official_release"}, "issuer": {"issuer_statement"}, "media": {"media_report"}}
        for feed in feeds:
            ref = self.registry.resolve(feed["url"])
            self.assertTrue(ref.registered, f"采集的订阅未登记：{feed['name']}")
            self.assertIn(ref.kind.id, allowed[feed["authority"]], feed["name"])

    def test_filing_items_are_shared_with_the_summary_engine(self):
        items = self.registry.filing_items
        self.assertEqual(set(SEC_8K_ITEM_MAP), set(items))
        self.assertEqual(SEC_8K_ITEM_MAP["4.02"], (items["4.02"].name, items["4.02"].importance, items["4.02"].segment))
        self.assertEqual({n for n, item in items.items() if item.stance == "alert"}, {"1.03", "2.04", "3.01", "4.02"})


if __name__ == "__main__":
    unittest.main()
