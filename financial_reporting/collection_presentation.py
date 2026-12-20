# -*- coding: utf-8 -*-
"""采集中心的业务说法（呈现层，系统边界）。

补数清单（data/browser-search/replenishment_tasks.json）里登记的“目标财报”是写给采集
程序看的，例如 “SEC EDGAR Form 10-K / Form 10-Q 官方原始披露原文 (PDF/XBRL)”。
页面只需要知道要补哪一类官方财报，所以这里按市场换成业务说法，原始登记文字放进
technical_info，留给需要排查时查看。归档文件本身不改。
"""

from __future__ import annotations

from typing import Any, Dict, Mapping

TARGET_FILING_BY_MARKET: Dict[str, str] = {
    "US": "美国证监会年报与季报原文",
    "JP": "东京证券交易所决算短报与有价证券报告书原文",
}


def business_target_filing(market: Any) -> str:
    """按市场给出补数目标财报的业务说法。"""
    return TARGET_FILING_BY_MARKET.get(str(market or "US").strip().upper(), TARGET_FILING_BY_MARKET["US"])


def present_replenishment_item(item: Mapping[str, Any]) -> Dict[str, Any]:
    """返回补数条目的页面版本：目标财报换成业务说法，原始登记文字移入技术信息。"""
    out = dict(item)
    raw = out.get("target_filing")
    out["target_filing"] = business_target_filing(out.get("market"))
    technical = dict(out.get("technical_info") or {})
    if raw:
        technical["登记的目标财报"] = raw
    if technical:
        out["technical_info"] = technical
    return out
