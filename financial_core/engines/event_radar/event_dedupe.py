# -*- coding: utf-8 -*-
"""事件雷达的重复新闻识别：同一来源、同一发布时间、规范化后标题相同的两条记为同一条新闻。

入库指纹 raw_hash 按“标题 + 正文前 200 字”计算，同一篇文章从 RSS 采到一次（链接是文章页）、
又从别的采集路径采到一次（链接是 feed 地址、正文摘要不同）时指纹不同，会入库两条。
这里补一层按“来源 + 发布时间 + 标题”的识别，采集时跳过、读取时去重、清理脚本删除共用。
开关：config/valuation_params.json data_hygiene.dedupe_events_by_title_time（没写时按新做法）。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

_FEED_PATH_SUFFIXES = ("/feed", "/feed/", "/rss", "/rss/", ".xml", ".rss", "/atom", "/atom/")


def normalize_title(title: Any) -> str:
    """标题规范化：全半角统一、连续空白并成一个、去首尾空白、不区分大小写。"""
    text = unicodedata.normalize("NFKC", str(title or ""))
    return re.sub(r"\s+", " ", text).strip().casefold()


def title_time_key(title: Any, published_at: Any, source: Any) -> Optional[Tuple[str, str, str]]:
    """(规范化标题, 发布时间, 来源)；标题或发布时间为空时返回 None（不参与识别）。"""
    norm = normalize_title(title)
    published = str(published_at or "").strip()
    if not norm or not published:
        return None
    return norm, published, str(source or "").strip()


def is_article_url(url: Any, source: Any = "") -> bool:
    """链接是否指向具体文章（不是空、不是来源本身、不是 feed / rss 地址）。"""
    text = str(url or "").strip()
    if not text or text == str(source or "").strip():
        return False
    path = urlparse(text).path.lower()
    return not path.endswith(_FEED_PATH_SUFFIXES)


def has_verification_evidence(row: Dict[str, Any]) -> bool:
    return bool(row.get("evidence_path") or row.get("evidence_sha256") or row.get("verified_at")
                or row.get("verification_status") == "Confirmed_Fact")


def _preference(row: Dict[str, Any]) -> Tuple[int, int, str, str]:
    """越小越优先保留：有核验凭据 > 有文章链接 > 先采到 > 事件 ID。"""
    return (
        0 if has_verification_evidence(row) else 1,
        0 if is_article_url(row.get("url"), row.get("source_name")) else 1,
        str(row.get("collected_at") or ""),
        str(row.get("event_id") or ""),
    )


def split_duplicate_rows(rows: Iterable[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(保留的行, 判为重复的行)；保留的行保持原顺序，每组重复只留一条（见 _preference）。"""
    rows = list(rows)
    best: Dict[Tuple[str, str, str], int] = {}
    for idx, row in enumerate(rows):
        key = title_time_key(row.get("title"), row.get("published_at"), row.get("source_name"))
        if key is None:
            continue
        if key not in best or _preference(row) < _preference(rows[best[key]]):
            best[key] = idx
    kept, dropped = [], []
    for idx, row in enumerate(rows):
        key = title_time_key(row.get("title"), row.get("published_at"), row.get("source_name"))
        (kept if key is None or best[key] == idx else dropped).append(row)
    return kept, dropped
