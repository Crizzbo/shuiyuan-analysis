# -*- coding: utf-8 -*-
"""知识库内容的业务说法与技术信息分离（呈现层，系统边界）。

知识库源文件（knowledge/）里混着两种东西：给研究员读的业务内容，和给程序用的编号、
状态码、版本号、存放位置、取数模板。本模块是把两者分开的唯一一处：

  代号 → 业务说法   按 config/knowledge_display_rules.json 查表；没登记的代号直接报错
  编号 → 名称       按知识库自己的名录（行业分类、商业模式、指标目录、宏观指标目录）查表
  文档 → 业务正文 + 技术信息
                    标题里的编号、开头的版本状态行、写给系统看的说明、取数模板小节，
                    都从正文里分出去

页面拿到的业务字段里不再有编号、状态码和文件路径；这些只出现在“技术信息”里。
"""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
RULES_PATH = ROOT / "config" / "knowledge_display_rules.json"

LABEL_KINDS = (
    "unit", "cadence", "metric_status", "document_status", "calibration",
    "impact_direction", "impact_target_kind", "valuation_input", "research_step", "research_status",
)

_FENCE = "```"
_BACKTICKED_CODE = re.compile(r"`([A-Za-z][A-Za-z0-9_]*)`")
# 带下划线的小写词才当作编号；前后紧挨路径或网址符号的不动
_BARE_CODE = re.compile(r"(?<![A-Za-z0-9_./-])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![A-Za-z0-9_/-])")
_REPEATED_NAME = re.compile(r"([^\s：:，。；、|`*]{2,})([：:])\s*\1\2")
_LINK = re.compile(r"\[([^\]\n]+)\]\(([^)\s]+)\)")
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_LINE_BREAK_TAG = re.compile(r"<br\s*/?>", re.IGNORECASE)
_NOT_PROSE = re.compile(r"^(?:#|>|\||[-*+]\s|\d+\.\s|-{3,}$|\*{3,}$)")
_LIST_MARK = re.compile(r"^(?:[-*+]|\d+\.)\s+")


class UnlabelledCode(ValueError):
    """知识库数据里出现了没有登记业务说法的代号。"""


def validate_display_rules(rules: Mapping[str, Any]) -> None:
    """规则写错时在读入阶段报错，不带着缺口去拼页面文字。"""
    if not rules.get("version"):
        raise ValueError("知识库业务说法规则缺少版本")
    if not rules.get("all_label"):
        raise ValueError("知识库业务说法规则缺少“全部”分类的名称")
    keys = [c["key"] for c in rules["categories"]]
    if len(set(keys)) != len(keys) or not all(c.get("label") for c in rules["categories"]):
        raise ValueError("知识库分类有重复，或缺少名称")
    doc_ids = [d["id"] for d in rules["documents"]]
    if len(set(doc_ids)) != len(doc_ids):
        raise ValueError("知识库资料清单里有重复的资料")
    for doc in rules["documents"]:
        if doc["category"] not in keys or not doc.get("fallback_title"):
            raise ValueError(f"资料 {doc['id']} 的分类未登记，或缺少备用标题")
        if not str(doc["path"]).startswith("knowledge/"):
            raise ValueError(f"资料 {doc['id']} 不在知识库目录内")
    if not rules.get("company_default_metrics"):
        raise ValueError("缺少个股页补充展示的通用指标")
    for kind in LABEL_KINDS:
        table = rules["labels"].get(kind)
        if not table or not all(isinstance(v, str) and v for v in table.values()):
            raise ValueError(f"业务说法表 {kind} 为空，或有代号没写说法")
    doc_rules = rules["document_rules"]
    re.compile(doc_rules["title_code_suffix"])
    re.compile(doc_rules["code_annotation"])
    for pattern in doc_rules["header_patterns"]:
        if "date" not in re.compile(pattern).groupindex:
            raise ValueError("文档开头的版本状态行规则必须能取出日期")
    if not doc_rules["system_note_prefixes"] or not doc_rules["technical_section_headings"]:
        raise ValueError("缺少系统说明或技术小节的识别字样")


@lru_cache(maxsize=1)
def load_display_rules() -> Dict[str, Any]:
    """读入并校验规则；整个进程只读一次。"""
    rules = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    validate_display_rules(rules)
    return rules


def label(kind: str, code: Any) -> str:
    """代号的业务说法。没登记就报错：宁可接口失败，也不把代号原样给人看。"""
    table = load_display_rules()["labels"][kind]
    if code not in table:
        raise UnlabelledCode(
            f"知识库里的代号 {kind}={code!r} 还没有业务说法，请补到 config/knowledge_display_rules.json"
        )
    return table[code]


def category_label(key: str) -> str:
    for category in load_display_rules()["categories"]:
        if category["key"] == key:
            return category["label"]
    raise UnlabelledCode(f"知识库分类 {key!r} 未登记")


def clean_title(title: str) -> str:
    """去掉标题里括号中的编号，例如“油气勘探与生产（oil_gas）”。"""
    return re.sub(load_display_rules()["document_rules"]["title_code_suffix"], "", title).strip()


def _outside_fences(text: str, transform: Callable[[str], str]) -> str:
    """逐行处理正文；代码围栏里的内容（示意图等）原样保留。"""
    out: List[str] = []
    fenced = False
    for line in text.split("\n"):
        if line.strip().startswith(_FENCE):
            fenced = not fenced
            out.append(line)
        else:
            out.append(line if fenced else transform(line))
    return "\n".join(out)


def name_codes(text: str, names: Mapping[str, str]) -> str:
    """把文字里的编号换成名称。查不到名称的编号保持原样，由回归测试拦下。

    源文件常写成“编号：名称：说明”，编号换成名称后会出现“名称：名称：”，这里并成一个。
    """
    text = _BACKTICKED_CODE.sub(lambda m: names.get(m.group(1), m.group(0)), text)
    text = _BARE_CODE.sub(lambda m: names.get(m.group(0), m.group(0)), text)
    return _REPEATED_NAME.sub(r"\1\2", text)


def relink(text: str, doc_path: str, item_by_path: Mapping[str, str]) -> str:
    """文内链接：指向知识库条目的改成条目跳转，指向其他项目文件的只留文字，外部网址不动。"""
    base = posixpath.dirname(doc_path)

    def swap(match: "re.Match[str]") -> str:
        text_, target = match.group(1), match.group(2)
        if re.match(r"^[a-z][a-z0-9+.-]*://", target):
            return match.group(0)
        resolved = posixpath.normpath(posixpath.join(base, target.split("#", 1)[0]))
        item_id = item_by_path.get(resolved)
        return f"[{text_}](#{item_id})" if item_id else text_

    return _LINK.sub(swap, text)


def business_text(text: str, names: Mapping[str, str], doc_path: str = "",
                  item_by_path: Optional[Mapping[str, str]] = None) -> str:
    """正文的业务版本：链接改成条目跳转，编号换成名称，括号里剩下的代号标注去掉。"""
    links = item_by_path or {}
    annotation = re.compile(load_display_rules()["document_rules"]["code_annotation"])
    return _outside_fences(
        text, lambda line: annotation.sub("", name_codes(relink(line, doc_path, links), names))
    )


def plain_text(markdown_inline: str) -> str:
    """去掉行内标记（加粗、反引号、链接），得到可直接显示的句子。"""
    text = _LINK.sub(lambda m: m.group(1), markdown_inline)
    return text.replace("**", "").replace("`", "").strip()


def _clip(text: str, limit: int) -> str:
    """摘要过长时尽量在句号或分号处收住。"""
    if len(text) <= limit:
        return text
    stop = max(text.rfind("。", 0, limit), text.rfind("；", 0, limit))
    return text[: stop + 1] if stop >= 30 else text[:limit] + "…"


def first_paragraph(body: str, limit: int = 110) -> str:
    """业务正文里第一段成句的文字，用作条目摘要。

    引用块里的话也算（文档常用它写定位）。第一句若是引出列表的开场白（以冒号结尾），把紧接着的
    第一条并进来；并完仍以冒号结尾的，退回到上一个句号。
    """
    lead = ""
    fenced = False
    for raw in body.split("\n"):
        line = raw.strip()
        if line.startswith(_FENCE):
            fenced = not fenced
            continue
        if fenced or not line:
            continue
        if lead:
            if not line.startswith(("#", "|")):
                lead += plain_text(_LIST_MARK.sub("", line.lstrip(">").strip()))
            break
        line = line.lstrip(">").strip()
        if not line or _NOT_PROSE.match(line):
            continue
        lead = plain_text(line)
        if not lead.endswith(("：", ":")):
            break
    if lead.endswith(("：", ":")):
        lead = lead[: lead.rfind("。") + 1] or lead
    return _clip(lead, limit)


def section_headings(body: str, limit: int = 16) -> List[str]:
    """业务正文的二级标题，供页面快速跳转。"""
    headings: List[str] = []
    fenced = False
    for raw in body.split("\n"):
        if raw.strip().startswith(_FENCE):
            fenced = not fenced
            continue
        match = None if fenced else _HEADING.match(raw.strip())
        if match and len(match.group(1)) == 2:
            headings.append(plain_text(match.group(2)))
    return headings[:limit]


@dataclass(frozen=True)
class DocumentView:
    """一份知识文档拆开后的两部分：业务正文，以及从正文里分出去的技术信息。"""
    title: str                                   # 标题（已去编号）；文档没有标题时为空
    body: str                                    # 业务正文
    version: str = ""                            # 内部版本号
    status_code: str = ""                        # 状态码
    effective_date: str = ""                     # 生效或更新日期
    system_notes: Tuple[str, ...] = ()           # 写给系统看的说明
    technical_sections: Tuple[Tuple[str, str], ...] = ()   # （标题, 内容）：取数模板等技术小节


def split_document(text: str) -> DocumentView:
    """把一份 Markdown 知识文档拆成业务正文与技术信息。"""
    doc_rules = load_display_rules()["document_rules"]
    header_patterns = [re.compile(p) for p in doc_rules["header_patterns"]]
    note_prefixes = tuple(doc_rules["system_note_prefixes"])
    technical_marks = tuple(doc_rules["technical_section_headings"])

    title = ""
    header: Dict[str, str] = {}
    notes: List[str] = []
    body: List[str] = []
    technical: List[Tuple[str, List[str]]] = []
    technical_level = 0          # 正在收集的技术小节的标题层级；0 表示不在技术小节里
    fenced = False

    for raw in _LINE_BREAK_TAG.sub("", text).replace("\r\n", "\n").split("\n"):
        stripped = raw.strip()
        if stripped.startswith(_FENCE):
            fenced = not fenced
        heading = None if fenced or stripped.startswith(_FENCE) else _HEADING.match(stripped)

        if heading:
            level = len(heading.group(1))
            if level == 1 and not title:
                title = clean_title(heading.group(2))
                continue
            if technical_level and level <= technical_level:
                technical_level = 0
            if not technical_level and any(mark in heading.group(2) for mark in technical_marks):
                technical_level = level
                technical.append((plain_text(heading.group(2)), []))
                continue
        if technical_level:
            technical[-1][1].append(raw)
            continue

        if not fenced and stripped:
            sentence = stripped.lstrip(">").strip()
            matched = next((m for m in (p.match(sentence) for p in header_patterns) if m), None)
            if matched:
                header.update({k: v.strip() for k, v in matched.groupdict().items() if v})
                continue
            if sentence.startswith(note_prefixes):
                notes.append(plain_text(sentence))
                continue
        body.append(raw)

    return DocumentView(
        title=title,
        body=_trim_body(body),
        version=header.get("version", ""),
        status_code=header.get("status", ""),
        effective_date=header.get("date", ""),
        system_notes=tuple(notes),
        technical_sections=tuple((name, "\n".join(lines).strip()) for name, lines in technical),
    )


def _trim_body(lines: List[str]) -> str:
    """去掉正文开头的空行与分隔线，并把连续空行压成一行。"""
    start = 0
    while start < len(lines) and lines[start].strip() in ("", "---", "***"):
        start += 1
    out: List[str] = []
    for line in lines[start:]:
        if not line.strip() and out and not out[-1].strip():
            continue
        out.append(line)
    return "\n".join(out).strip()
