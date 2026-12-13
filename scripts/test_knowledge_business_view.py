# -*- coding: utf-8 -*-
"""知识库“业务说法与技术信息分离”的回归测试。

守住三件事：
  1. 接口给页面的业务字段里没有编号、文件路径、状态码和未处理的标记符号；
  2. 这些技术信息没有丢，单独放在 technical_info / technical_sections 里；
  3. 知识库数据里出现的每一个代号，都在 config/knowledge_display_rules.json 登记了业务说法。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Dict, Iterator, List
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting import knowledge_presentation as kp
from financial_reporting.terminal_mixins.knowledge_mixin import TerminalKnowledgeMixin
from financial_reporting.watersource_terminal_service import WatersourceTerminalService

# 带下划线、每段至少两个字符的词是代号（oil_gas_driver_1、Unverified_Rumor、SEC_PV10）；
# 公式里的下标（K_e、R_f）不算。
CODE_TOKEN = re.compile(r"(?<![A-Za-z0-9_./-])[A-Za-z][A-Za-z0-9]+(?:_[A-Za-z0-9]{2,})+(?![A-Za-z0-9_/-])")
PROJECT_PATH = re.compile(r"(?:\.\./|\b(?:knowledge|data|config|scripts|schemas)/)[\w./-]*|\b[\w-]+\.(?:py|json|md|sqlite3)\b")
RAW_LINK = re.compile(r"\]\((?!#|https?://)[^)]*\)")
STATUS_CODE = re.compile(
    r"\b(?:adapted|draft|quarterly|ratio|source_dependent|context_defined|qualitative_adaptation_only|"
    r"evidence_partial|evidence_missing|negative|positive|curvilinear|context_dependent)\b"
)
TECHNICAL_PATTERNS = {"代号": CODE_TOKEN, "项目路径": PROJECT_PATH, "未处理的链接": RAW_LINK, "状态码": STATUS_CODE}
# 这几个键不是给人看的业务内容：id / category / kind 只用来接线，technical_* 是技术信息
NOT_BUSINESS_KEYS = ("id", "category", "kind", "technical", "technical_info", "technical_sections")


def business_strings(value: Any) -> Iterator[str]:
    """一个接口结果里所有会显示给研究员看的文字。"""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from business_strings(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in NOT_BUSINESS_KEYS:
                yield from business_strings(item)


def technical_leftovers(value: Any) -> List[str]:
    """业务文字里残留的技术字样（代码围栏里的示意图不算）。"""
    found: List[str] = []
    for text in business_strings(value):
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        for kind, pattern in TECHNICAL_PATTERNS.items():
            found.extend(f"{kind}:{hit}" for hit in pattern.findall(text))
    return found


class TestDisplayRules(unittest.TestCase):
    """规则文件写错时，在读入阶段就报错。"""

    def setUp(self) -> None:
        self.rules = copy.deepcopy(kp.load_display_rules())

    def test_shipped_rules_are_valid(self) -> None:
        kp.validate_display_rules(self.rules)

    def test_missing_label_table_is_rejected(self) -> None:
        del self.rules["labels"]["cadence"]
        with self.assertRaises(ValueError):
            kp.validate_display_rules(self.rules)

    def test_duplicate_category_is_rejected(self) -> None:
        self.rules["categories"].append(dict(self.rules["categories"][0]))
        with self.assertRaises(ValueError):
            kp.validate_display_rules(self.rules)

    def test_document_outside_the_knowledge_folder_is_rejected(self) -> None:
        self.rules["documents"][0]["path"] = "docs/somewhere.md"
        with self.assertRaises(ValueError):
            kp.validate_display_rules(self.rules)

    def test_header_pattern_must_capture_a_date(self) -> None:
        self.rules["document_rules"]["header_patterns"].append("^版本[:：](?P<version>.+)$")
        with self.assertRaises(ValueError):
            kp.validate_display_rules(self.rules)

    def test_unregistered_code_raises_instead_of_showing_the_code(self) -> None:
        with self.assertRaises(kp.UnlabelledCode):
            kp.label("unit", "furlongs_per_fortnight")
        with self.assertRaises(kp.UnlabelledCode):
            kp.category_label("no_such_shelf")


class TestEveryCodeInTheDataHasABusinessLabel(unittest.TestCase):
    """知识库数据里实际出现的代号，逐个都能查到业务说法。"""

    @staticmethod
    def _load(relative: str) -> Dict[str, Any]:
        return json.loads((PROJECT_ROOT / relative).read_text(encoding="utf-8"))

    def test_metric_codes(self) -> None:
        for metric in self._load("knowledge/metrics/catalog.json")["metrics"]:
            self.assertTrue(kp.label("unit", metric["unit"]))
            self.assertTrue(kp.label("cadence", metric["cadence"]))
            self.assertTrue(kp.label("metric_status", metric["validation_status"]))

    def test_industry_codes(self) -> None:
        for node in self._load("knowledge/taxonomy/industries.json")["nodes"]:
            if node.get("calibration_status"):
                self.assertTrue(kp.label("calibration", node["calibration_status"]))

    def test_macro_transmission_codes(self) -> None:
        for row in self._load("knowledge/macro/transmission_matrix.json")["transmissions"]:
            self.assertTrue(kp.label("impact_direction", row["sensitivity_direction"]))
            self.assertTrue(kp.label("impact_target_kind", row["target_type"]))
            self.assertTrue(kp.label("research_step", row["step_gate"]))
            if row["target_type"] == "valuation_parameter":
                self.assertTrue(kp.label("valuation_input", row["target_id"]))

    def test_schema_enumerations_are_all_registered(self) -> None:
        """传导关系的三组取值由契约文件限定；契约里列出的每个取值都要有业务说法。"""
        properties = self._load("schemas/macro-transmission.schema.json")["$defs"]["transmission"]["properties"]
        for field, kind in (("sensitivity_direction", "impact_direction"), ("target_type", "impact_target_kind"),
                            ("step_gate", "research_step")):
            for code in properties[field]["enum"]:
                self.assertTrue(kp.label(kind, code), f"{field}={code}")


class TestSplitDocument(unittest.TestCase):
    """一份文档拆成业务正文与技术信息。"""

    SAMPLE = "\n".join([
        "# 油气勘探与生产（oil_gas）深度档案",
        "",
        "版本：3.0.0；状态：adapted；生效日期：2026-11-06。",
        "> 本文档为买方知识图谱单一事实来源 (SSOT) 行业档案。供机器量化引擎提取参数。",
        "",
        "---",
        "",
        "## 一、 官方监管情报精准搜索关键字与溯源定位矩阵",
        "本矩阵供 AI 浏览器补数抓取时使用。",
        "### 1. 检索定位项",
        "- `Item 7. MD&A` -> 实现售价",
        "### 6. AI 浏览器自动化补数与抓取专用 Prompt / Query 模板",
        "- `site:sec.gov {CIK}`",
        "",
        "## 二、 边界与细分体系",
        "板块：能源。<br/>",
        "```",
        "# 这是示意图里的一行，不是标题",
        "本文档为示意图里的文字，不是系统说明",
        "```",
        "### 1. 商业模式",
        "靠卖油气赚钱。",
    ])

    def setUp(self) -> None:
        self.view = kp.split_document(self.SAMPLE)

    def test_title_loses_its_code(self) -> None:
        self.assertEqual(self.view.title, "油气勘探与生产深度档案")

    def test_header_line_becomes_technical_fields(self) -> None:
        self.assertEqual((self.view.version, self.view.status_code, self.view.effective_date),
                         ("3.0.0", "adapted", "2026-11-06"))
        self.assertNotIn("版本：", self.view.body)

    def test_system_notes_leave_the_body(self) -> None:
        self.assertEqual(len(self.view.system_notes), 1)
        self.assertIn("单一事实来源", self.view.system_notes[0])
        self.assertNotIn("SSOT", self.view.body)

    def test_data_sourcing_chapter_moves_out_with_its_subsections(self) -> None:
        self.assertEqual([title for title, _ in self.view.technical_sections],
                         ["一、 官方监管情报精准搜索关键字与溯源定位矩阵"])
        chapter = self.view.technical_sections[0][1]
        self.assertIn("### 1. 检索定位项", chapter)
        self.assertIn("### 6. AI 浏览器自动化补数与抓取专用 Prompt / Query 模板", chapter)
        self.assertIn("本矩阵供 AI 浏览器补数抓取时使用。", chapter)
        self.assertNotIn("检索定位项", self.view.body)

    def test_next_chapter_stays_in_the_business_body(self) -> None:
        self.assertTrue(self.view.body.startswith("## 二、 边界与细分体系"))
        self.assertIn("### 1. 商业模式", self.view.body)
        self.assertIn("靠卖油气赚钱。", self.view.body)

    def test_fenced_blocks_are_left_alone(self) -> None:
        self.assertIn("# 这是示意图里的一行，不是标题", self.view.body)
        self.assertIn("本文档为示意图里的文字，不是系统说明", self.view.body)

    def test_line_break_tags_are_dropped(self) -> None:
        self.assertNotIn("<br", self.view.body)

    def test_second_header_form(self) -> None:
        view = kp.split_document("# 术语词典\n\n> 本文件为知识库核心基础设施。\n> 版本：V3.0.0 买方机构级标准 | 更新时间：2026-11-07\n\n## 一\n正文")
        self.assertEqual((view.version, view.effective_date, view.status_code), ("3.0.0", "2026-11-07", ""))
        self.assertEqual(view.body, "## 一\n正文")

    def test_document_without_any_header(self) -> None:
        view = kp.split_document("# 周期框架\n\n理论基础：霍华德·马克斯。")
        self.assertEqual((view.title, view.body, view.version, view.system_notes), ("周期框架", "理论基础：霍华德·马克斯。", "", ()))


class TestBusinessText(unittest.TestCase):
    """正文里的编号、链接和代号标注。"""

    NAMES = {"roe": "净资产收益率", "oil_gas_driver_1": "实现售价", "Unverified_Rumor": "待核实传闻"}
    ITEMS = {"knowledge/business_models/product_sales.md": "bm:product_sales"}
    DOC = "knowledge/industries/energy/oil_gas.md"

    def convert(self, text: str) -> str:
        return kp.business_text(text, self.NAMES, self.DOC, self.ITEMS)

    def test_backticked_codes_become_names(self) -> None:
        self.assertEqual(self.convert("共享指标：`roe`；状态 `Unverified_Rumor`"), "共享指标：净资产收益率；状态 待核实传闻")

    def test_bare_codes_with_underscores_become_names(self) -> None:
        self.assertEqual(self.convert("跟踪 oil_gas_driver_1 的变化"), "跟踪 实现售价 的变化")

    def test_plain_english_words_are_not_touched(self) -> None:
        self.assertEqual(self.convert("the roe of software companies"), "the roe of software companies")

    def test_code_name_definition_lists_do_not_repeat_the_name(self) -> None:
        self.assertEqual(self.convert("- `oil_gas_driver_1`：实现售价：销售收入/可比销售量；"), "- 实现售价：销售收入/可比销售量；")

    def test_link_to_a_catalogue_item_becomes_a_jump(self) -> None:
        self.assertEqual(self.convert("适用模式：[产品销售](../../business_models/product_sales.md)。"),
                         "适用模式：[产品销售](#bm:product_sales)。")

    def test_link_to_another_project_file_keeps_only_its_text(self) -> None:
        self.assertEqual(self.convert("定义见 [指标字典](../../metrics/catalog.json)。"), "定义见 指标字典。")

    def test_external_links_are_kept(self) -> None:
        text = "见 [美国证监会](https://www.sec.gov/edgar)。"
        self.assertEqual(self.convert(text), text)

    def test_leftover_code_annotations_are_removed(self) -> None:
        self.assertEqual(self.convert("采用当时观察时点（`available_at`）可得的初值"), "采用当时观察时点可得的初值")
        self.assertEqual(self.convert("### 1. 地缘政情与海峡博弈 (`Geopolitical_CrossStrait`)"), "### 1. 地缘政情与海峡博弈")
        self.assertEqual(self.convert("行业档案 (`knowledge/industries/`) 提供统一结构"), "行业档案 提供统一结构")

    def test_business_parentheses_are_kept(self) -> None:
        text = "波动率（Beta 或标准差）与净息收益率 (NIM)"
        self.assertEqual(self.convert(text), text)

    def test_fenced_blocks_are_left_alone(self) -> None:
        text = "```\n`roe` oil_gas_driver_1\n```"
        self.assertEqual(self.convert(text), text)


class TestSummaryAndHeadings(unittest.TestCase):

    def test_summary_is_the_first_sentence_without_markup(self) -> None:
        body = "## 一\n\n| 表 | 头 |\n\n在买方视角下，**风险**不是 `波动率`。\n- 条目"
        self.assertEqual(kp.first_paragraph(body), "在买方视角下，风险不是 波动率。")

    def test_lead_in_takes_the_first_list_item(self) -> None:
        self.assertEqual(kp.first_paragraph("依据周期理论：\n1. **宏观指标是外生约束**；\n2. 第二条"),
                         "依据周期理论：宏观指标是外生约束；")

    def test_lead_in_that_cannot_be_completed_falls_back_to_the_last_full_sentence(self) -> None:
        self.assertEqual(kp.first_paragraph("阶段判错，全盘皆错。必须动态校准：\n```\n图\n```\n### 下一节"), "阶段判错，全盘皆错。")

    def test_quote_block_can_be_the_summary(self) -> None:
        self.assertEqual(kp.first_paragraph("> **定位**：面向突发资讯的研究心法。\n\n## 一"), "定位：面向突发资讯的研究心法。")

    def test_long_summary_stops_at_a_sentence_end(self) -> None:
        text = "甲" * 40 + "。" + "乙" * 100
        self.assertEqual(kp.first_paragraph(text, limit=60), "甲" * 40 + "。")

    def test_headings_are_second_level_only_and_skip_fences(self) -> None:
        body = "## 一、 边界\n### 细节\n```\n## 图里的字\n```\n## 二、 **模式**"
        self.assertEqual(kp.section_headings(body), ["一、 边界", "二、 模式"])


class TestKnowledgeApiSeparatesBusinessFromTechnical(unittest.TestCase):
    """用仓库里的真实知识库走一遍接口。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.svc = WatersourceTerminalService(PROJECT_ROOT)
        cls.catalog = cls.svc.get_knowledge_catalog(limit=300)["data"]
        cls.documents = {item["id"]: cls.svc.get_knowledge_document(item["id"])[1]["data"]
                         for item in cls.catalog["items"]}

    def test_every_business_field_is_free_of_technical_wording(self) -> None:
        self.assertGreater(len(self.catalog["items"]), 200)
        dirty = {}
        for item in self.catalog["items"]:
            leftovers = technical_leftovers([item, self.documents[item["id"]]])
            if leftovers:
                dirty[item["id"]] = leftovers[:5]
        self.assertEqual(dirty, {}, "这些条目的业务字段里还有技术字样")

    def test_category_names_are_business_wording(self) -> None:
        self.assertEqual(technical_leftovers([c["label"] for c in self.catalog["categories"]]), [])
        self.assertEqual(self.catalog["categories"][0], {"key": "ALL", "label": "全部", "count": len(self.catalog["items"])})

    def test_technical_information_is_kept_in_its_own_group(self) -> None:
        industry = self.documents["ind:oil_gas"]
        technical = {row["label"]: row["value"] for row in industry["technical_info"]}
        self.assertEqual(technical["行业编号"], "oil_gas")
        self.assertEqual(technical["存放位置"], "knowledge/industries/energy/oil_gas.md")
        self.assertEqual(technical["状态码"], "adapted")
        self.assertEqual(technical["校准状态码"], "qualitative_adaptation_only")
        self.assertTrue(technical["内部版本"])
        metric = {row["label"]: row["value"] for row in self.documents["metric:roe"]["technical_info"]}
        self.assertEqual((metric["指标编号"], metric["单位代号"], metric["频率代号"]), ("roe", "ratio", "quarterly"))

    def test_every_industry_keeps_its_data_sourcing_chapter_as_technical(self) -> None:
        for item in self.catalog["items"]:
            if item["category"] != "industry":
                continue
            sections = self.documents[item["id"]]["technical_sections"]
            self.assertEqual(len(sections), 1, item["id"])
            self.assertIn("官方监管情报", sections[0]["title"])
            self.assertIn("AI 浏览器", sections[0]["content"])
            self.assertNotIn("官方监管情报精准搜索关键字", self.documents[item["id"]]["content"])

    def test_industry_reads_in_business_terms(self) -> None:
        doc = self.documents["ind:oil_gas"]
        self.assertEqual((doc["title"], doc["subtitle"], doc["kind"]), ("油气勘探与生产", "能源", "document"))
        self.assertIn("未做统计校准", doc["status"])
        facts = {row["label"]: row["value"] for row in doc["facts"]}
        self.assertEqual(facts["所属板块"], "能源")
        self.assertTrue(facts["资料日期"])
        self.assertIn("历史统计验证未完成", self.documents["bm:product_sales"]["status"])
        groups = {g["group"]: [x["label"] for x in g["items"]] for g in doc["related"]}
        self.assertEqual(groups["对应的商业模式"], ["产品销售"])
        self.assertEqual(groups["行业专属指标"], ["实现售价", "单位现金成本", "储量寿命"])
        self.assertIn("[投资原则](#philosophy)", doc["content"])

    def test_metric_reads_in_business_terms(self) -> None:
        doc = self.documents["metric:oil_gas_driver_1"]
        self.assertEqual((doc["title"], doc["kind"], doc["content"]), ("实现售价", "metric", ""))
        self.assertEqual(doc["subtitle"], "适用于：油气勘探与生产（行业专属）")
        facts = {row["label"]: row["value"] for row in doc["facts"]}
        self.assertEqual(facts["怎么算"], "销售收入/可比销售量")
        self.assertTrue(doc["facts"][0].get("emphasis"))
        self.assertEqual(facts["更新频率"], "随资料发布节奏而定")
        self.assertIn("尚未接入数据", doc["status"])
        self.assertEqual(doc["related"][0], {"group": "所属行业", "items": [{"id": "ind:oil_gas", "label": "油气勘探与生产"}]})

    def test_macro_links_read_in_business_terms(self) -> None:
        links = self.documents["macro-cycles"]["macro_links"]
        self.assertEqual(len(links), self.catalog["summary"]["macro_transmissions_count"])
        first = links[0]
        self.assertEqual((first["indicator"], first["affects"], first["affects_kind"], first["direction"]),
                         ("10年期美国国债收益率", "折现用的无风险利率", "估值参数", "负相关"))
        self.assertTrue(first["used_in"].startswith("研究第四步"))
        self.assertIn({"id": "ind:software", "label": "软件与云服务"}, first["industries"])
        banks = self.documents["ind:banks"]["macro_links"]
        self.assertGreaterEqual(len(banks), 2)
        self.assertTrue(all(any(i["id"] == "ind:banks" for i in link["industries"]) for link in banks))
        self.assertEqual(self.documents["ind:oil_gas"]["macro_links"], [])

    def test_search_still_accepts_codes(self) -> None:
        by_code = self.svc.get_knowledge_catalog(q="oil_gas_driver_1", category="metric")["data"]["items"]
        self.assertEqual([x["title"] for x in by_code], ["实现售价"])
        by_name = self.svc.get_knowledge_catalog(q="净资产收益率", category="metric")["data"]["items"]
        self.assertIn("metric:roe", [x["id"] for x in by_name])

    def test_technical_shelf_is_kept_out_of_the_business_catalogue(self) -> None:
        self.assertFalse([x for x in self.catalog["items"] if x["category"] == "data_rules"])
        self.assertEqual(self.svc.get_knowledge_catalog(q="parent_id")["data"]["total_matched"], 0)
        shelf = self.svc.get_knowledge_catalog(category="data_rules")["data"]
        self.assertEqual(shelf["total_matched"], 2)
        flagged = [c for c in shelf["categories"] if c.get("technical")]
        self.assertEqual([c["key"] for c in flagged], ["data_rules"])
        self.assertEqual(technical_leftovers([x["title"] for x in shelf["items"]]), [])

    def test_only_catalogue_items_can_be_opened(self) -> None:
        for not_an_item in ("knowledge/01-philosophy.md", "../AGENTS.md", "C:/Windows/win.ini", "config/news_sources.json"):
            status, body = self.svc.get_knowledge_document(not_an_item)
            self.assertEqual(status, 404, not_an_item)
            self.assertFalse(body.get("ok"))
        self.assertEqual(self.svc.get_knowledge_document("")[0], 400)

    def test_company_context_is_business_only(self) -> None:
        context = self.svc.get_company_knowledge_context("NVDA", industry_id="semiconductors")
        self.assertEqual(technical_leftovers(context), [])
        self.assertEqual(context["industry_doc"]["id"], "ind:semiconductors")
        self.assertTrue(all(m["id"].startswith("metric:") and m["name"] and m["definition"] for m in context["key_metrics"]))
        self.assertEqual(len(context["key_metrics"]), 6)
        self.assertTrue(all(any(i["id"] == "ind:semiconductors" for i in link["industries"])
                            for link in context["macro_links"]))

    def test_company_without_a_matched_industry_gets_no_unrelated_macro_links(self) -> None:
        context = self.svc.get_company_knowledge_context("ZZZZ")
        self.assertIsNone(context["industry_doc"])
        self.assertEqual(context["macro_links"], [])
        self.assertEqual(len(context["key_metrics"]), 6)


class _KnowledgeOnly(TerminalKnowledgeMixin):
    """只带知识库能力的最小服务，用临时目录里的知识库做测试。"""

    def __init__(self, root: Path) -> None:
        self.root = root

    @staticmethod
    def _envelope(data: Any, **_: Any) -> Dict[str, Any]:
        return {"ok": True, "data": data}

    @staticmethod
    def error_envelope(code: str, message: str, status_code: int = 400):
        return status_code, {"ok": False, "error": {"code": code, "message": message}}


class TestCompanyDossierEntry(unittest.TestCase):
    """公司档案：仓库里暂时没有，用临时知识库验证它同样只给业务说法。"""

    def test_company_dossier_reads_in_business_terms(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "knowledge" / "companies").mkdir(parents=True)
            (root / "knowledge" / "companies" / "companies.json").write_text(json.dumps({"companies": [{
                "company_id": "us_acme", "ticker": "US:ACME", "market": "US",
                "profile_path": "knowledge/companies/us_acme.md", "evidence_path": "knowledge/companies/us_acme.json",
                "research_status": "evidence_partial",
            }]}), encoding="utf-8")
            (root / "knowledge" / "companies" / "us_acme.md").write_text(
                "# 极致公司（us_acme）证据档案\n\n> 本文档为公司证据档案。\n\n## 一、 业务\n主营工业阀门。\n", encoding="utf-8")
            svc = _KnowledgeOnly(root)
            items = svc.get_knowledge_catalog()["data"]["items"]
            self.assertEqual(len(items), 1)
            item = items[0]
            self.assertEqual((item["title"], item["subtitle"], item["summary"]),
                             ("ACME · 极致公司证据档案", "证据不完整", "主营工业阀门。"))
            status, body = svc.get_knowledge_document(item["id"])
            self.assertEqual(status, 200)
            self.assertEqual(technical_leftovers([item, body["data"]]), [])
            technical = {row["label"]: row["value"] for row in body["data"]["technical_info"]}
            self.assertEqual((technical["公司编号"], technical["证据状态码"]), ("us_acme", "evidence_partial"))
            context = svc.get_company_knowledge_context("acme")
            self.assertEqual(context["company_dossier"], {"id": "company:us_acme", "title": "ACME · 极致公司证据档案"})

    def test_unregistered_status_fails_loudly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "knowledge" / "companies").mkdir(parents=True)
            (root / "knowledge" / "companies" / "companies.json").write_text(json.dumps({"companies": [{
                "company_id": "us_acme", "ticker": "US:ACME", "market": "US", "research_status": "half_baked",
            }]}), encoding="utf-8")
            with self.assertRaises(kp.UnlabelledCode):
                _KnowledgeOnly(root).get_knowledge_catalog()


if __name__ == "__main__":
    unittest.main()
