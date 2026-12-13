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
            self.assertIn("EVENT_LEVELS", text)

    def test_event_page_makes_no_claims_of_its_own(self) -> None:
        banned = ("权威", "实时追踪", "熔断", "隔离池", "官方核实事件", "已完成核验与存证")
        for path in [WEB_SRC / "components" / "IntelligenceTab.tsx", *(WEB_SRC / "components" / "intelligence").glob("*.tsx")]:
            text = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                             if not line.strip().startswith(("*", "//", "/*", "{/*")))
            for phrase in banned:
                self.assertNotIn(phrase, text, f"{path.name} 里出现了 {phrase}")


if __name__ == "__main__":
    unittest.main()
