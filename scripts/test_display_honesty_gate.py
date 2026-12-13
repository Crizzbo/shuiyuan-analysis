# -*- coding: utf-8 -*-
"""页面用语检查门禁回归（config/display_honesty_rules.json 2026-12-06.1）：
- 当前源码不超出底数，已整改文件（自选盯盘卡等）为零；
- 能识别四类问题，注释不计；
- 底数只降不升；
- 自选盯盘卡价格旁显示后端时效标签，数字走统一格式。
临时文件写在 .cache 下，不读写 data/。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import verify_display_honesty as gate  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

RULES = gate.load_json(gate.RULES_PATH)

SAMPLE = """// 注释里的霸主与 .toFixed( 不计
export function Card({ v, note }: { v: number; note?: string }) {
  return <div title="全球垄断霸主">{v.toFixed(2)} {note || '核心供应商深度绑定，交付周期处于健康可控区间'} 前收盘基准 反垄断审查</div>
}
"""


class TestCurrentTree(unittest.TestCase):
    def test_within_baseline(self):
        baseline = gate.load_json(gate.BASELINE_PATH)["counts"]
        violations, _ = gate.compare(gate.scan(ROOT, RULES), baseline, RULES["zero_required"], RULES["checks"])
        self.assertEqual(violations, [])

    def test_migrated_files_are_clean(self):
        current = gate.scan(ROOT, RULES)
        for rel in RULES["zero_required"]:
            with self.subTest(file=rel):
                self.assertTrue((ROOT / rel).exists())
                # 带自己名单的检查项（如字号）不受全局名单约束，单独在下面的用例里核对
                found = {name for name in current.get(rel, {}) if "zero_required" not in RULES["checks"][name]}
                self.assertEqual(found, set())

    def test_small_font_floor_holds_where_it_was_rolled_out(self):
        check = RULES["checks"]["small_font"]
        current = gate.scan(ROOT, RULES)
        covered = [rel for rel in current if gate.must_be_zero(rel, check, [])]
        self.assertEqual([rel for rel in covered if "small_font" in current[rel]], [])
        self.assertTrue(gate.must_be_zero("web/src/components/dashboard/MacroCompassCard.tsx", check, []))


class TestDetection(unittest.TestCase):
    def test_four_kinds_and_comments_ignored(self):
        tmp = project_temp(self, "honesty-")
        (tmp / "web" / "src").mkdir(parents=True)
        (tmp / "web" / "src" / "Card.tsx").write_text(SAMPLE, encoding="utf-8")
        counts = gate.scan(tmp, RULES)["web/src/Card.tsx"]
        self.assertEqual(counts, {"hype_terms": 2, "raw_number_format": 1,  # 霸主、垄断各 1；“反垄断”不计
                                  "literal_fallback_conclusion": 1, "freshness_label_literal": 1})

    def test_zero_required_overrides_baseline(self):
        current = {"a.tsx": {"hype_terms": 1}}
        violations, _ = gate.compare(current, {"a.tsx": {"hype_terms": 5}}, ["a.tsx"])
        self.assertEqual(len(violations), 1)

    def test_check_with_its_own_zero_list(self):
        checks = {"small_font": {"zero_required": ["web/src/components/dashboard/*.tsx"]}}
        current = {"web/src/components/dashboard/A.tsx": {"small_font": 1}, "web/src/components/other/B.tsx": {"small_font": 2}}
        baseline = {"web/src/components/dashboard/A.tsx": {"small_font": 9}, "web/src/components/other/B.tsx": {"small_font": 2}}
        # 全局名单里有 B 也不影响：这项检查只认自己的名单
        violations, _ = gate.compare(current, baseline, ["web/src/components/other/B.tsx"], checks)
        self.assertEqual(len(violations), 1)
        self.assertIn("dashboard/A.tsx", violations[0])

    def test_small_font_pattern(self):
        tmp = project_temp(self, "honesty-font-")
        (tmp / "web" / "src").mkdir(parents=True)
        (tmp / "web" / "src" / "Card.tsx").write_text(
            '<i className="text-[9px] text-[10px] text-[11px] text-[10.5px] text-[12px] text-[13px] text-xs text-[var(--x)]" />'
            # 走势图内的文字与内联样式同样计入：9、11 单位与 0.72rem、10 像素算小字，12 单位与 0.75rem、0.82rem 不算
            '<text fontSize="9" /><text fontSize={11} /><text fontSize="12" />'
            "<b style={{ fontSize: '0.72rem' }} /><b style={{ fontSize: '0.75rem' }} /><b style={{ fontSize: '0.82rem' }} />"
            '<b style={{ fontSize: 10 }} /><b style={{ fontSize: 12 }} />', encoding="utf-8")
        self.assertEqual(gate.scan(tmp, RULES)["web/src/Card.tsx"], {"small_font": 8})

    def test_small_font_floor_covers_the_whole_frontend(self):
        check = RULES["checks"]["small_font"]
        for rel in ("web/src/App.tsx", "web/src/components/analytics/TradingKlineChartCard.tsx",
                    "web/src/components/knowledge/KnowledgeHubModal.tsx"):
            self.assertTrue(gate.must_be_zero(rel, check, []), rel)
        baseline = gate.load_json(gate.BASELINE_PATH)["counts"]
        self.assertEqual([rel for rel, found in baseline.items() if "small_font" in found], [])

    def test_baseline_only_goes_down(self):
        baseline = {"a.tsx": {"raw_number_format": 3}, "b.tsx": {"hype_terms": 2}}
        current = {"a.tsx": {"raw_number_format": 5}, "b.tsx": {"hype_terms": 1}, "c.tsx": {"hype_terms": 4}}
        out = gate.tightened(current, baseline, initial=False)
        self.assertEqual(out, {"a.tsx": {"raw_number_format": 3}, "b.tsx": {"hype_terms": 1}})
        violations, _ = gate.compare(current, out, [])
        self.assertEqual(len(violations), 2)  # a 超出、c 为新增


class TestWatchlistSample(unittest.TestCase):
    def test_card_uses_backend_freshness_and_shared_format(self):
        src = (ROOT / "web" / "src" / "components" / "dashboard" / "WatchlistMonitorCard.tsx").read_text(encoding="utf-8")
        self.assertIn("<FreshnessBadge freshness={row.freshness}", src)
        self.assertNotIn("function fmtCur", src)
        self.assertIn("formatMoney(row.price, row.market)", src)

    def test_rules_config(self):
        self.assertGreaterEqual(RULES["version"], "2026-12-06.1")
        labels = json.loads((ROOT / "config" / "quote_freshness_labels.json").read_text(encoding="utf-8"))
        self.assertEqual(labels["unknown"]["label_zh"], "时效未知")


if __name__ == "__main__":
    unittest.main()
