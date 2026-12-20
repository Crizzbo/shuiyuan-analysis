# -*- coding: utf-8 -*-
"""大盘广度解读：均线站上率与 52 周新高新低，按读数落档生成状态与中文解读。

规则单一来源为 config/market_breadth_params.json；大盘页只显示这里生成的文字，不自带结论。
有足够历史的股票少于 min_eligible 只时不给读数，也不拿其他指标顶替。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
PARAMS_PATH = ROOT / "config" / "market_breadth_params.json"


def load_breadth_params(path: Path = PARAMS_PATH) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _band(bands: List[Dict[str, Any]], pct: float) -> Dict[str, Any]:
    """读数落在第一个 below 大于读数的档；最后一档 below 为 null，兜住其余读数。"""
    return next(b for b in bands if b["below"] is None or pct < b["below"])


def ma_tier_readings(above: Dict[int, int], eligible: Dict[int, int], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """各均线档：站上率、样本数、状态与解读。above/eligible 为 {均线天数: 股票数}。"""
    readings = []
    for tier in params["tiers"]:
        window = tier["window"]
        count = eligible.get(window, 0)
        base = {k: tier[k] for k in ("id", "window", "title", "role", "definition_zh")}
        if count < params["min_eligible"]:
            readings.append({**base, "pct": None, "eligible_count": count, "status": "NO_DATA", "tone": "neutral",
                             "status_zh": "历史不足",
                             "reflection_zh": f"有 {window} 日以上历史的股票只有 {count} 只，样本不足，暂不给读数"})
            continue
        pct = round(above.get(window, 0) / count * 100.0, 1)
        band = _band(tier["bands"], pct)
        readings.append({**base, "pct": pct, "eligible_count": count, "status": band["status"], "tone": band["tone"],
                         "status_zh": band["status_zh"],
                         "reflection_zh": f"{pct:.1f}% 的股票站上 {window} 日均线（{count} 只有足够历史）：{band['meaning_zh']}"})
    return readings


def high_low_reading(new_highs: int, new_lows: int, eligible: int, params: Dict[str, Any]) -> Dict[str, Any]:
    """52 周新高新低：净差落档（分界与大盘六维综合研判一致）。eligible 为有 200 日以上历史的股票数。"""
    rule = params["high_low"]
    net = new_highs - new_lows
    base = {"new_52w_highs": new_highs, "new_52w_lows": new_lows, "net_expansion": net, "eligible_count": eligible,
            "role": rule["role"], "definition_zh": rule["definition_zh"]}
    if eligible < params["min_eligible"]:
        return {**base, "status_code": "NO_DATA", "tone": "neutral", "regime": "历史不足",
                "reflection_zh": f"有 200 日以上历史的股票只有 {eligible} 只，样本不足，暂不判断"}
    code = ("NET_EXPANSION" if net >= rule["strong_net"]
            else "NET_CONTRACTION" if net <= rule["weak_net"] else "BALANCED")
    band = rule["bands"][code]
    return {**base, "status_code": code, "tone": band["tone"], "regime": band["status_zh"],
            "reflection_zh": f"接近新高 {new_highs} 只、接近新低 {new_lows} 只，净差 {net:+d}：{band['meaning_zh']}"}


# ---- 涨跌家数与均线统计的取样范围 ----
# 只统计股票与基金：指数、利率、汇率不是“家”，不算进涨跌家数；停更的股票不拿旧日线冒充今天。
_NON_EQUITY_CODES = frozenset({"DGS10", "EFFR", "DXY", "US10Y", "VIX", "N225"})


def _macro_codes() -> frozenset:
    try:
        from finance_tools.governance_and_pipeline.universe_definitions import REPLENISHMENT_UNIVERSE
    except Exception:  # pragma: no cover - 定义文件缺失时只按代码形态判断
        return frozenset()
    return frozenset(t.upper() for t, meta in REPLENISHMENT_UNIVERSE.items() if meta.get("category") == "macro_sentiment")


_MACRO_CODES = _macro_codes()


def is_breadth_equity(code: str) -> bool:
    """是否计入涨跌家数与均线统计：排除指数（^开头）、汇率（=X 结尾或六位币种对）、利率与宏观观察代码。"""
    t = str(code or "").strip().upper()
    if not t or t.startswith("^") or t.endswith("=X") or t.endswith(".NYB"):
        return False
    if t in _NON_EQUITY_CODES or t in _MACRO_CODES:
        return False
    if len(t) == 6 and t.isalpha() and t[:3] in {"USD", "EUR", "GBP", "JPY", "CAD", "CHF", "AUD", "CNY"} \
            and t[3:] in {"USD", "EUR", "GBP", "JPY", "CAD", "CHF", "AUD", "CNY"}:
        return False
    return True


def latest_session_dates(last_dates: Dict[str, str], market_of: Any) -> Dict[str, str]:
    """各市场的“今天”：日线归档里最多股票停在的那一天（众数，同票数取较晚一天）。

    last_dates 为 {代码: 最后一根日线日期}；market_of 为 代码 -> 市场 的函数。
    """
    counts: Dict[str, Dict[str, int]] = {}
    for code, day in last_dates.items():
        if not day:
            continue
        m = market_of(code)
        counts.setdefault(m, {})
        counts[m][day] = counts[m].get(day, 0) + 1
    return {m: max(days.items(), key=lambda kv: (kv[1], kv[0]))[0] for m, days in counts.items()}


def is_current_bar(code: str, last_date: Optional[str], reference: Dict[str, str], market_of: Any) -> bool:
    """最后一根日线是不是该市场的“今天”；更早的算停更，不进当天统计。"""
    ref = reference.get(market_of(code))
    return bool(ref and last_date and last_date >= ref)
