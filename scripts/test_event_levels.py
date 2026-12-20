# -*- coding: utf-8 -*-
"""消息重要级别的名称只有一份：页面的级别表与来源登记表里的登记一致，页面不再出现级别代号。"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

WEB_SRC = PROJECT_ROOT / "web" / "src"


class TestEventLevels(unittest.TestCase):
    def setUp(self) -> None:
        registry = json.loads((PROJECT_ROOT / "config" / "news_sources.json").read_text(encoding="utf-8"))
        self.registered = [(lv["id"], lv["label"], lv["hint"]) for lv in registry["importance_levels"]]
        self.format_ts = (WEB_SRC / "utils" / "format.ts").read_text(encoding="utf-8")

    def test_page_table_matches_the_registry(self) -> None:
        rows = re.findall(r"\{ id: '(P\d)', label: '([^']+)', hint: '([^']+)'", self.format_ts)
        self.assertEqual(rows, self.registered)

    def test_level_names_are_defined_once(self) -> None:
        labels = [label for _, label, _ in self.registered]
        for label in labels:
            self.assertEqual(self.format_ts.count(f"'{label}'"), 1, label)
        for name in ("components/IntelligenceTab.tsx", "components/intelligence/EventRadarView.tsx"):
            text = (WEB_SRC / name).read_text(encoding="utf-8")
            for label in labels:
                self.assertNotIn(label, text, f"{name} 里重复写了级别名称 {label}")
        # 级别筛选只留在事件情报页顶部的统计卡上，统计卡从 EVENT_LEVELS 取级别名称；
        # 消息列表里的级别标签由 getSeverityBadge 给出，不再单独列一排级别按钮。
        tab = (WEB_SRC / "components" / "IntelligenceTab.tsx").read_text(encoding="utf-8")
        self.assertIn("EVENT_LEVELS", tab)

    def test_event_page_makes_no_claims_of_its_own(self) -> None:
        banned = ("权威", "实时追踪", "熔断", "隔离池", "官方核实事件", "已完成核验与存证")
        for path in [WEB_SRC / "components" / "IntelligenceTab.tsx", *(WEB_SRC / "components" / "intelligence").glob("*.tsx")]:
            text = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                             if not line.strip().startswith(("*", "//", "/*", "{/*")))
            for phrase in banned:
                self.assertNotIn(phrase, text, f"{path.name} 里出现了 {phrase}")



class TestEventSourceNames(unittest.TestCase):
    """发布方名称只来自消息来源登记表：页面不再自带一份主机名到名称的对照表。"""

    def test_page_has_no_source_name_table_of_its_own(self) -> None:
        format_ts = (WEB_SRC / "utils" / "format.ts").read_text(encoding="utf-8")
        for name in ("SEC 官方披露", "英伟达官方", "东证官方", "美联储发布", "彭博社", "路透社"):
            self.assertNotIn(name, format_ts)

    def test_event_views_show_the_registry_publisher_once(self) -> None:
        for name in ("components/intelligence/EventRadarView.tsx", "components/intelligence/EventDetailDrawer.tsx",
                     "components/common/EventCard.tsx", "components/intelligence/OfficialNewsStream.tsx"):
            text = (WEB_SRC / name).read_text(encoding="utf-8")
            self.assertIn("source_publisher", text, name)
            self.assertNotIn("信源", text, name)
        radar = (WEB_SRC / "components/intelligence/EventRadarView.tsx").read_text(encoding="utf-8")
        self.assertEqual(radar.count("ev.source_publisher"), 2)  # 只出现在一个标签里（判断与显示各一次）

    def test_news_stream_items_carry_the_registry_publisher(self) -> None:
        scheduler = (PROJECT_ROOT / "scripts" / "terminal_scheduler.py").read_text(encoding="utf-8")
        self.assertIn('"source_publisher": origin.publisher', scheduler)
        self.assertIn("load_news_source_registry().resolve(source)", scheduler)

    def test_registry_names_every_registered_source(self) -> None:
        from financial_core.engines.event_radar.source_registry import load_registry

        registry = load_registry()
        ref = registry.resolve("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&output=atom")
        self.assertTrue(ref.registered)
        self.assertTrue(ref.publisher)
        unknown = registry.resolve("https://unknown.example.org/feed")
        self.assertFalse(unknown.registered)
        self.assertEqual(unknown.publisher, "unknown.example.org")


if __name__ == "__main__":
    unittest.main()
