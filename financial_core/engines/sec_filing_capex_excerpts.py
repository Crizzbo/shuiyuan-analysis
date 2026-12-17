# -*- coding: utf-8 -*-
"""年报现金流量表页面摘录里的资本开支（公司用自定义科目报资本开支、SEC 汇总数据里没有的公司）.

摘录由 AI 浏览器打开 SEC 官方年报的 XBRL 报表页逐行抄录，存放在 data/browser-search/（文件清单见
config/valuation_params.json financial_basis.capex_filing_excerpt_files）。只把 role 为 capex_part 的数相加，
role 为 depreciation 的是同一张表上的折旧折耗（公司没有用标准折旧科目时才抄）；
同期 cfo_check 的经营现金流须与 SEC 汇总数据取到的经营现金流一致才用，对不上（口径或期间不同）就当没有摘录。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
EXCERPT_BASIS = "FILING_EXCERPT"  # 估值表 capex_basis：资本开支取自年报现金流量表页面摘录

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
                slot = table.setdefault((cik, str(ob.get("period_end"))), {"cfo": 0.0, "capex": 0.0, "parts": 0.0, "depreciation": 0.0})
                val = float(ob["value"])
                if ob.get("role") == "cfo_check":
                    slot["cfo"] = val
                elif ob.get("role") == "capex_part":
                    slot["capex"] += abs(val)
                    slot["parts"] += 1
                elif ob.get("role") == "depreciation":
                    slot["depreciation"] = abs(val)
    _CACHE[key] = table
    return table


def _matched_slot(cik: str, period_end: str, operating_cash_flow: Optional[float], files: Iterable[str],
                  tolerance: float) -> Optional[Dict[str, float]]:
    """该公司该期末的摘录；没有摘录或经营现金流对不上时返回 None."""
    if not operating_cash_flow:
        return None
    slot = _load(files).get((str(cik).zfill(10), str(period_end)[:10]))
    if not slot or not slot["cfo"]:
        return None
    if abs(slot["cfo"] - operating_cash_flow) > abs(operating_cash_flow) * tolerance:
        return None
    return slot


def capital_expenditure(cik: str, period_end: str, operating_cash_flow: Optional[float], files: Iterable[str],
                        tolerance: float) -> Optional[float]:
    """摘录里该公司该期末的资本开支合计（正数）；没有摘录或经营现金流对不上时返回 None."""
    slot = _matched_slot(cik, period_end, operating_cash_flow, files, tolerance)
    return slot["capex"] if slot and slot["parts"] > 0 and slot["capex"] > 0 else None


def depreciation(cik: str, period_end: str, operating_cash_flow: Optional[float], files: Iterable[str],
                 tolerance: float) -> Optional[float]:
    """摘录里该公司该期末的折旧折耗；没有摘录或经营现金流对不上时返回 None."""
    slot = _matched_slot(cik, period_end, operating_cash_flow, files, tolerance)
    return slot["depreciation"] if slot and slot["depreciation"] > 0 else None
