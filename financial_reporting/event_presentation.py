# -*- coding: utf-8 -*-
"""事件情报的业务说法（呈现层，系统边界）。

美国证监会申报系统推送的消息，标题和正文是写给机器看的格式，例如
  标题  “8-K - MOBIX LABS, INC (0001855467) (Filer)”
  正文  “Filed: 2026-11-20 AccNo: 0001493152-26-053579 Size: 277 KB · Item 3.03: …”
  摘要  “… 提交 8-K 临时报告：披露 Item 3.03 (证券持有人权利重大变更)”
页面上换成“公司 提交 8-K 临时报告”“申报日期、文件编号”“第 3.03 项（…）”这样的说法；
原始标题保留在 original_title，原文仍在 raw_content 里。入库的数据不改。
"""

from __future__ import annotations

import re
from typing import Any, Dict, Mapping

FORM_ZH: Dict[str, str] = {
    "8-K": "临时报告",
    "10-K": "年报",
    "10-Q": "季报",
    "20-F": "年报",
    "40-F": "年报",
    "6-K": "临时报告",
    "S-1": "上市登记文件",
    "DEF 14A": "股东大会委托书",
    "SC 13D": "大额持股报告",
    "SC 13G": "大额持股报告",
    "4": "内部人持股变动报告",
}

_SEC_TITLE = re.compile(r"^\s*(?P<form>[0-9A-Z][0-9A-Z /-]*?)\s+-\s+(?P<company>.+?)\s+\(\d{6,10}\)(?:\s+\([A-Za-z ]+\))*\s*$")
_SEC_HEADER = re.compile(r"Filed:\s*(?P<date>\d{4}-\d{2}-\d{2})\s+AccNo:\s*(?P<accn>[\d-]+)(?:\s+Size:\s*[\d.]+\s*[KMG]?B)?")
_ITEM_REF = re.compile(r"Item\s+(\d+\.\d+)\s*\(((?:[^()]|\([^()]*\))*)\)")
_CIK_NOTE = re.compile(r"\s*\(CIK:\s*\d+\)")


def form_label(form: str) -> str:
    """表格名加中文类别，如 “8-K 临时报告”；不认识的表格只写表格名。"""
    zh = FORM_ZH.get(form.strip().upper())
    return f"{form.strip()} {zh}" if zh else form.strip()


def sec_display_title(title: str) -> str:
    """申报系统的机器标题换成“公司 提交 表格 类别”；不是这种格式的原样返回。"""
    m = _SEC_TITLE.match(title or "")
    if not m:
        return title or ""
    return f"{m.group('company').strip()} 提交 {form_label(m.group('form'))}"


def sec_display_content(content: str) -> str:
    """正文开头的 “Filed/AccNo/Size” 换成申报日期与文件编号；后面的英文条目名交给摘要里的中文说法。"""
    m = _SEC_HEADER.search(content or "")
    if not m:
        return content or ""
    return f"申报日期 {m.group('date')}，文件编号 {m.group('accn')}"


def display_impact(text: str) -> str:
    """摘要里的 “Item 3.03 (中文)” 写成 “第 3.03 项（中文）”，去掉写给程序看的 CIK 注记。"""
    out = _ITEM_REF.sub(
        lambda m: f"第 {m.group(1)} 项（{m.group(2).strip().replace(' (', '（').replace('(', '（').replace(')', '）')}）",
        text or "",
    )
    return _CIK_NOTE.sub("", out).replace("披露 第", "披露第")


def present_event(event: Mapping[str, Any]) -> Dict[str, Any]:
    """返回事件的页面版本。只改展示用的标题、摘录与摘要，其余字段照旧。"""
    out = dict(event)
    title = str(out.get("title") or "")
    display_title = sec_display_title(title)
    out["original_title"] = title
    out["display_title"] = display_title
    if display_title != title:
        out["clean_content"] = sec_display_content(str(out.get("clean_content") or ""))
    out["micro_physical_impact"] = display_impact(str(out.get("micro_physical_impact") or ""))
    return out
