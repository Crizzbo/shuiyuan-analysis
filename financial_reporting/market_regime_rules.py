# -*- coding: utf-8 -*-
"""大盘综合研判规则的读入与校验（系统边界）。

规则文件 config/market_regime_rules.json 只在这里读一次、校验一次；研判引擎
(financial_core.engines.holistic_market_synthesis_engine) 与首页的波动率、国债收益率
卡片都用这里返回的同一份规则，页面上同一个读数不会出现两种说法。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from financial_core.engines.forensics_and_trailing_exit_engine import ForensicsAndTrailingExitEngine
from financial_core.engines.holistic_market_synthesis_engine import band_for

ROOT = Path(__file__).resolve().parents[1]
RULES_PATH = ROOT / "config" / "market_regime_rules.json"
_ROUTES = ("crisis", "defensive", "offensive", "selective")


def _check_bands(owner: str, bands: List[Mapping[str, Any]], *, need_signal: bool) -> None:
    """每一档要有名称；最后一档兜底（不带下限），其余各档都带下限。"""
    if not bands:
        raise ValueError(f"{owner} 没有分档")
    for i, band in enumerate(bands):
        if not band.get("label"):
            raise ValueError(f"{owner} 第 {i + 1} 档缺少名称")
        if need_signal and "signal" not in band:
            raise ValueError(f"{owner} 第 {i + 1} 档缺少分值")
        bounded = "min" in band or "gt" in band
        if bounded == (i == len(bands) - 1):
            raise ValueError(f"{owner} 只有最后一档可以不带下限，且最后一档必须兜底")


def validate_regime_rules(rules: Mapping[str, Any]) -> None:
    """规则写错时在读入阶段报错，不带着错误的分界去算结论。"""
    if not rules.get("version"):
        raise ValueError("研判规则缺少版本")
    _check_bands("方面状态", rules["pillar_status"], need_signal=False)
    pillars = rules["pillars"]
    ids = [p["id"] for p in pillars]
    if len(set(ids)) != len(ids):
        raise ValueError("研判规则里有重复的方面")
    if abs(sum(float(p["weight"]) for p in pillars) - 1.0) > 1e-9:
        raise ValueError("各方面的权重合计必须等于 1")
    for pillar in pillars:
        for key in ("name", "question", "missing"):
            if not pillar.get(key):
                raise ValueError(f"方面 {pillar['id']} 缺少 {key}")
        input_ids = {inp["id"] for inp in pillar["inputs"]}
        for inp in pillar["inputs"]:
            _check_bands(f"读数 {inp['id']}", inp["bands"], need_signal=True)
            fallback_for = inp.get("only_if_missing")
            if fallback_for and fallback_for not in input_ids:
                raise ValueError(f"读数 {inp['id']} 的替补对象 {fallback_for} 不在同一方面")
    if not 0 < float(rules["min_evidence_weight"]) <= 1:
        raise ValueError("依据下限必须在 0 到 1 之间")
    if int(rules["daily_history_max_age_days"]) <= 0:
        raise ValueError("日线历史的有效天数必须大于 0")
    for route in _ROUTES:
        if route not in rules["routing"] or route not in rules["stances"]:
            raise ValueError(f"研判规则缺少结论档 {route}")
    if "insufficient" not in rules["stances"]:
        raise ValueError("研判规则缺少依据不足时的结论")


@lru_cache(maxsize=4)
def load_regime_rules(path: Path = RULES_PATH) -> Dict[str, Any]:
    rules = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_regime_rules(rules)
    # 风险纪律里的天数与倍数取自仓位测算实际使用的跟踪止损参数，文字与计算不会各说各的
    stop = ForensicsAndTrailingExitEngine()
    rules["risk_discipline"] = rules["risk_discipline"].format(
        period=stop.chandelier_period, multiple=f"{stop.chandelier_atr_mult:g}")
    return rules


def reading_band(rules: Mapping[str, Any], input_id: str, value: float) -> Mapping[str, Any]:
    """某个读数当前落在哪一档（供首页的单项卡片使用，与研判用同一组分界）。"""
    for pillar in rules["pillars"]:
        for inp in pillar["inputs"]:
            if inp["id"] == input_id:
                return band_for(inp["bands"], value)
    raise KeyError(input_id)


def daily_history_is_current(rules: Mapping[str, Any], last_bar_date: Optional[str], today: Optional[date] = None) -> bool:
    """日线历史的最后一根距今不超过规则给定的天数，才拿来和当前价格比较、计算走势读数。

    过旧的日线只能说明当时的走势；拿它算出的均线、涨幅去和今天的价格比较，得到的是错的读数。
    """
    try:
        last = date.fromisoformat(str(last_bar_date)[:10])
    except ValueError:
        return False
    reference = today or datetime.now(timezone.utc).date()
    return (reference - last).days <= int(rules["daily_history_max_age_days"])
