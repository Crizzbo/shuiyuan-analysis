# -*- coding: utf-8 -*-
"""消息来源登记表：一条消息是谁说的、能不能当事实用，全系统只在这里判定。

登记表是 config/news_sources.json。来源按地址比对：主机名按整段域名匹配，
路径按开头匹配；查不到的来源一律归入“来源未登记”，不当事实用，不按名称里的字眼去猜。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Mapping, Tuple
from urllib.parse import urlparse

REGISTRY_PATH = Path(__file__).resolve().parents[3] / "config" / "news_sources.json"
UNREGISTERED = "unregistered"
STANCES = ("alert", "watch", "neutral")  # 披露事项在个股页的看法：立即核对、需关注、例行


@dataclass(frozen=True)
class SourceKind:
    """来源类别。counts_as_fact 为 True 的类别，内容可以当事实用。"""

    id: str
    label: str
    counts_as_fact: bool
    verification: str  # 这一类来源对应的核实状态标识
    hint: str


@dataclass(frozen=True)
class SourceRef:
    """一个来源的归属：类别、发布方、所属市场；公司自家渠道另带公司代码与名称。"""

    kind: SourceKind
    publisher: str
    region: str = ""
    subject_ticker: str = ""
    subject_name: str = ""
    registered: bool = True


@dataclass(frozen=True)
class FilingItem:
    """美股临时报告的一类披露事项。"""

    number: str
    name: str
    importance: str  # 事件页的重要性等级
    segment: str
    stance: str      # 个股页的看法，取值见 STANCES


@dataclass(frozen=True)
class SourceRegistry:
    version: str
    kinds: Mapping[str, SourceKind]
    entries: Tuple[Tuple[str, str, SourceRef], ...]  # (主机名, 路径开头, 归属)，按登记顺序匹配
    verification_labels: Mapping[str, Mapping[str, str]]
    filing_items: Mapping[str, FilingItem]

    def resolve(self, source: str) -> SourceRef:
        """按来源地址查归属；不是网址或查不到的，归入“来源未登记”。"""
        host, path = _split(source)
        if host:
            for want_host, want_path, ref in self.entries:
                if (host == want_host or host.endswith("." + want_host)) and path.startswith(want_path):
                    return ref
        return SourceRef(kind=self.kinds[UNREGISTERED], publisher=host or str(source or "").strip(), registered=False)

    def verification(self, source: str, stored_status: str, has_evidence: bool = False) -> str:
        """一条消息对外显示的核实状态。

        库里已判为传闻或已证伪的，原样保留；未登记来源的消息只有留了对照官方原文的核对凭证，才算官方原文。
        其余一律按来源类别定，不看入库时写下的状态。
        """
        if stored_status in ("Unverified_Rumor", "Debunked"):
            return stored_status
        ref = self.resolve(source)
        if not ref.registered and has_evidence and stored_status == "Confirmed_Fact":
            return "Confirmed_Fact"
        return ref.kind.verification

    def verification_label(self, status: str) -> Mapping[str, str]:
        return self.verification_labels[status]


def _split(source: str) -> Tuple[str, str]:
    """把来源地址拆成（主机名, 路径）；不是网址时主机名为空。"""
    text = str(source or "").strip().lower()
    if "://" not in text:
        return "", ""
    parsed = urlparse(text)
    return (parsed.hostname or ""), (parsed.path or "/")


def parse_registry(raw: Mapping[str, Any]) -> SourceRegistry:
    """把登记表内容转成对象；内容不完整或前后对不上时抛出 ValueError。"""
    version = str(raw.get("version") or "").strip()
    if not version:
        raise ValueError("消息来源登记表缺少 version")
    kinds = {
        str(k["id"]): SourceKind(id=str(k["id"]), label=str(k["label"]), counts_as_fact=bool(k["counts_as_fact"]),
                                 verification=str(k["verification"]), hint=str(k.get("hint") or ""))
        for k in raw.get("kinds") or []
    }
    if UNREGISTERED not in kinds:
        raise ValueError("消息来源登记表缺少“来源未登记”类别")
    if kinds[UNREGISTERED].counts_as_fact:
        raise ValueError("“来源未登记”类别不能当事实用")
    labels = {str(k): {"label": str(v["label"]), "tone": str(v["tone"])} for k, v in (raw.get("verification_labels") or {}).items()}
    for kind in kinds.values():
        if kind.verification not in labels:
            raise ValueError(f"来源类别 {kind.id} 的核实状态 {kind.verification} 没有显示文字")
    for status in ("Unverified_Rumor", "Debunked"):
        if status not in labels:
            raise ValueError(f"核实状态 {status} 没有显示文字")

    entries, seen = [], set()
    for row in raw.get("sources") or []:
        match = str(row.get("match") or "").strip().lower()
        kind_id = str(row.get("kind") or "")
        if not match or match in seen:
            raise ValueError(f"消息来源登记有空的或重复的地址：{match!r}")
        if kind_id not in kinds or kind_id == UNREGISTERED:
            raise ValueError(f"消息来源 {match} 的类别 {kind_id!r} 不在类别表内")
        seen.add(match)
        host, _, path = match.partition("/")
        entries.append((host, "/" + path, SourceRef(
            kind=kinds[kind_id], publisher=str(row.get("publisher") or host), region=str(row.get("region") or ""),
            subject_ticker=str(row.get("subject_ticker") or "").upper(), subject_name=str(row.get("subject_name") or ""),
        )))

    items = {}
    for number, row in (raw.get("sec_8k_items") or {}).items():
        stance = str(row.get("stance") or "")
        if stance not in STANCES:
            raise ValueError(f"披露事项 {number} 的看法 {stance!r} 不在 {STANCES} 之内")
        items[str(number)] = FilingItem(number=str(number), name=str(row["name"]), importance=str(row["importance"]),
                                        segment=str(row["segment"]), stance=stance)
    if not items:
        raise ValueError("消息来源登记表缺少披露事项表")
    return SourceRegistry(version=version, kinds=kinds, entries=tuple(entries), verification_labels=labels, filing_items=items)


@lru_cache(maxsize=1)
def load_registry() -> SourceRegistry:
    """读取并校验登记表；进程内只读一次。"""
    return parse_registry(json.loads(REGISTRY_PATH.read_text(encoding="utf-8")))
