# -*- coding: utf-8 -*-
"""业务说法铺开回归（总览、采集中心、新版个股页、事件情报、合规审计、系统日志）：
- 门禁 technical_wording 能认出显示文字里的技术字样，不误报说明文字和纯代码；
- 申报系统的机器标题、正文开头、“Item x.xx (中文)” 换成业务说法，原始标题保留；
- 补数清单的目标财报按市场给业务说法，原始登记文字进技术信息；
- 个股页的官方来源写成“美国证监会 10-K 年报（文件编号 …）”。
只读源码与内存样本，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import verify_display_honesty as gate  # noqa: E402
from financial_reporting.event_presentation import (  # noqa: E402
    display_impact, present_event, sec_display_content, sec_display_title,
)
from financial_reporting.collection_presentation import present_replenishment_item  # noqa: E402
from financial_reporting.stock_analysis.fact_pack_builder import _filing_source  # noqa: E402

CHECK = gate.load_json(gate.RULES_PATH)["checks"]["technical_wording"]


class TestTechnicalWordingGate(unittest.TestCase):
    def hits(self, text: str, suffix: str = ".tsx") -> int:
        return gate._matches(CHECK, gate.strip_comments(text, suffix))

    def test_catches_codes_inside_chinese_display_text(self):
        for text in ("label: 'SEPA 全市场初筛'", 'vol = "温和放量 (基于真实OHLCV)"', "label: '总览仪表盘 (Dashboard)'",
                     'status_label = "已暂停 (Paused)"', "msg: `正在后台队列执行 (Run ID: ${id})`"):
            self.assertEqual(self.hits(text), 1, text)

    def test_ignores_code_comments_and_docstrings(self):
        sample = '"""核心资产与 SEPA 漏斗统计."""\n# SEPA 漏斗\nstatus = "LIVE_SEPA_FUNNEL"\nlabel = "全市场趋势初筛"\n'
        self.assertEqual(self.hits(sample, ".py"), 0)

    def test_rolled_out_files_are_clean(self):
        current = gate.scan(ROOT, {"checks": {"technical_wording": CHECK}, "exclude": []})
        self.assertEqual(current, {})


class TestEventPresentation(unittest.TestCase):
    def test_sec_title_content_and_items(self):
        self.assertEqual(sec_display_title("8-K - MOBIX LABS, INC (0001855467) (Filer)"), "MOBIX LABS, INC 提交 8-K 临时报告")
        self.assertEqual(sec_display_title("Fed announces rate decision"), "Fed announces rate decision")
        self.assertEqual(sec_display_content("Filed: 2026-11-20 AccNo: 0001493152-26-053579 Size: 277 KB · Item 3.03: x"),
                         "申报日期 2026-11-20，文件编号 0001493152-26-053579")
        self.assertEqual(display_impact("A 提交 8-K 临时报告：披露 Item 2.02 (季度业绩披露 (财报发布))、Item 9.01 (财务报表)。"),
                         "A 提交 8-K 临时报告：披露第 2.02 项（季度业绩披露（财报发布））、第 9.01 项（财务报表）。")
        self.assertEqual(display_impact("A 提交 8-K 临时报告 (CIK: 123)；摘要未列出披露事项编号。"), "A 提交 8-K 临时报告；摘要未列出披露事项编号。")

    def test_present_event_keeps_original_title(self):
        ev = present_event({"title": "10-Q - Q/C TECHNOLOGIES, INC. (0001321834) (Filer)",
                            "clean_content": "Filed: 2026-11-20 AccNo: 0001-26-1 Size: 1 KB", "micro_physical_impact": ""})
        self.assertEqual(ev["display_title"], "Q/C TECHNOLOGIES, INC. 提交 10-Q 季报")
        self.assertEqual(ev["original_title"], "10-Q - Q/C TECHNOLOGIES, INC. (0001321834) (Filer)")
        self.assertEqual(ev["title"], ev["original_title"])
        news = present_event({"title": "Apple launches study", "clean_content": "body", "micro_physical_impact": ""})
        self.assertEqual((news["display_title"], news["clean_content"]), ("Apple launches study", "body"))


class TestCollectionAndStockSources(unittest.TestCase):
    def test_replenishment_target_is_business_wording(self):
        raw = "SEC EDGAR Form 10-K / Form 10-Q 官方原始披露原文 (PDF/XBRL)"
        item = present_replenishment_item({"ticker": "HON", "market": "US", "target_filing": raw})
        self.assertEqual(item["target_filing"], "美国证监会年报与季报原文")
        self.assertEqual(item["technical_info"], {"登记的目标财报": raw})
        jp = present_replenishment_item({"ticker": "8035", "market": "JP", "target_filing": ""})
        self.assertEqual(jp["target_filing"], "东京证券交易所决算短报与有价证券报告书原文")
        self.assertNotIn("technical_info", jp)

    def test_stock_fact_source(self):
        self.assertEqual(_filing_source("SEC EDGAR 10-K (accn: 0000320193-25-000079)"), "美国证监会 10-K 年报（文件编号 0000320193-25-000079）")
        self.assertFalse(re.search(r"SEC EDGAR|accn", _filing_source("SEC EDGAR 10-Q (accn: 1) 最近四个季度合计；年报 SEC EDGAR 10-K (accn: 2)")))


if __name__ == "__main__":
    unittest.main()
