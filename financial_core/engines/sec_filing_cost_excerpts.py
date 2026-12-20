# -*- coding: utf-8 -*-
"""年报利润表页面摘录里的营业成本（SEC 汇总数据只有分段成本、没有合计数的公司）.

摘录由 AI 浏览器打开 SEC 官方年报的 XBRL 报表页逐行抄录，存放在 data/browser-search/（文件清单见
config/valuation_params.json financial_basis.cost_of_revenue_filing_excerpt_files）。只把 role 为
cost_of_revenue_part 的数相加；同期 revenue_check 的总营收须与 SEC 汇总数据取到的营业收入一致才用，
对不上（口径或期间不同）就当没有摘录。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]

_Key = Tuple[str, str]  # (10 位 CIK, 期末日 YYYY-MM-DD)
_CACHE: Dict[Tuple[str, ...], Dict[_Key, Dict[str, float]]] = {}


def _load(files: Iterable[str]) -> Dict[_Key, Dict[str, float]]:
    key = tuple(files)
    if key in _CACHE:
        return _CACHE[key]
    table: Dict[_Key, Dict[str, float]] = {}
    for rel in key:
        path = ROOT / rel
        if not path.exists():
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        for src in doc.get("sources") or []:
            cik = str(src.get("cik") or "").zfill(10)
            for ob in src.get("observations") or []:
                if ob.get("unit") != "USD" or ob.get("period_type") != "annual":
                    continue
                slot = table.setdefault((cik, str(ob.get("period_end"))), {"revenue": 0.0, "cost": 0.0, "parts": 0.0})
                val = float(ob["value"])
                if ob.get("role") == "revenue_check":
                    slot["revenue"] = val
                elif ob.get("role") == "cost_of_revenue_part":
                    slot["cost"] += val
                    slot["parts"] += 1
    _CACHE[key] = table
    return table


def cost_of_revenue(cik: str, period_end: str, revenue: Optional[float], files: Iterable[str],
                    tolerance: float) -> Optional[float]:
    """摘录里该公司该期末的营业成本合计；没有摘录、总营收对不上或成本不在 0 与营收之间时返回 None."""
    if not revenue or revenue <= 0:
        return None
    slot = _load(files).get((str(cik).zfill(10), str(period_end)[:10]))
    if not slot or slot["parts"] <= 0 or slot["revenue"] <= 0:
        return None
    if abs(slot["revenue"] - revenue) > revenue * tolerance:
        return None
    return slot["cost"] if 0.0 < slot["cost"] < revenue else None
