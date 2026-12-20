"""交易机制卡片的格式检查：齐全的卡片通过；缺整理日期、缺章节、来源缺原文地址或发布日期都被拒。"""
import unittest

from validate_knowledge_structure import MECHANISM_DIR, MECHANISM_SECTIONS, mechanism_card_problems

GOOD = "\n".join([
    "# 示例",
    "",
    "整理日期：2026-12-20。",
    *[f"## {name}\n\n正文。\n" for name in MECHANISM_SECTIONS if name != "原文来源"],
    "## 原文来源",
    "",
    "| 发布方 | 标题 | 发布日期 | 地址 | 支持哪部分 |",
    "|---|---|---|---|---|",
    "| 某交易所 | 某规则 | 2026-05-01 | `https://example.org/rule` | 时间线 |",
    "| 某期刊 | 某论文 | 1997 | `https://example.org/paper` | 研究数字 |",
])


class MechanismCardFormatTests(unittest.TestCase):
    def test_complete_card_passes(self):
        self.assertEqual(mechanism_card_problems(GOOD), [])

    def test_project_cards_pass(self):
        cards = sorted(MECHANISM_DIR.glob("*.md"))
        self.assertTrue(cards, "至少要有一张交易机制卡片")
        for card in cards:
            self.assertEqual(mechanism_card_problems(card.read_text(encoding="utf-8")), [], card.name)

    def test_missing_date_rejected(self):
        self.assertIn("缺整理日期", mechanism_card_problems(GOOD.replace("整理日期：2026-12-20。", "")))

    def test_missing_section_rejected(self):
        bad = GOOD.replace("## 怎么核实\n", "## 其他\n")
        self.assertIn("缺章节：怎么核实", mechanism_card_problems(bad))

    def test_source_without_url_or_date_rejected(self):
        no_url = GOOD.replace("`https://example.org/rule`", "某交易所官网")
        no_date = GOOD.replace("| 1997 |", "| 不详 |")
        self.assertTrue(any("原文地址" in p for p in mechanism_card_problems(no_url)))
        self.assertTrue(any("原文地址" in p for p in mechanism_card_problems(no_date)))

    def test_empty_source_table_rejected(self):
        bare = GOOD.split("| 发布方")[0]
        self.assertIn("来源表为空", mechanism_card_problems(bare))


if __name__ == "__main__":
    unittest.main()
