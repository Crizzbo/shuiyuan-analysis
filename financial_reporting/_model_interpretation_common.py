# -*- coding: utf-8 -*-
"""25 项模型参数解读的公共部件：判断分界的读取、取值与格式化、参数行的构造。

判断分界只写在 config/model_interpretation_thresholds.json，这里读一次、校验一次；
各解读函数按分界给出状态级别与结论文字，不在代码里另写数字。
取值一律来自模型输出（details）或核算事实（_facts）；取不到就显示“—”，状态为参考（info），
不补默认数字，也不对缺失的读数下结论。
"""

from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

ROOT = Path(__file__).resolve().parents[1]
THRESHOLDS_PATH = ROOT / "config" / "model_interpretation_thresholds.json"

# 状态级别与前端 QuantMetricsSuiteCard 的取值一致：safe 正常 / info 参考 / warning 关注 / critical 警惕
SAFE = "safe"
INFO = "info"
WARNING = "warning"
CRITICAL = "critical"

DASH = "—"
NO_VALUE_NOTE = "缺少该项数值，不作判断。"


def _check_numbers(node: Any, path: str) -> None:
    if isinstance(node, (bool, str)) or node is None:
        return
    if isinstance(node, (int, float)):
        if not math.isfinite(node):
            raise ValueError(f"模型解读分界 {path} 不是有限数值")
    elif isinstance(node, dict):
        for key, value in node.items():
            _check_numbers(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            _check_numbers(value, f"{path}[{i}]")


@lru_cache(maxsize=1)
def load_interpretation_thresholds() -> Dict[str, Any]:
    """读取并校验判断分界；进程内只读一次。文件缺失或写错直接报错，不回退到代码里的数字。"""
    data = json.loads(THRESHOLDS_PATH.read_text(encoding="utf-8"))
    if not str(data.get("version") or "").strip():
        raise ValueError("模型解读分界文件缺少版本号 version")
    _check_numbers(data, "model_interpretation_thresholds")
    return data


def thresholds(model_id: str) -> Dict[str, Any]:
    return load_interpretation_thresholds()[model_id]


def num(src: Optional[Mapping[str, Any]], *keys: str) -> Optional[float]:
    """按顺序取第一个有限数值；布尔值、字符串与缺失一律视为没有数值。"""
    if not src:
        return None
    for key in keys:
        value = src.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if math.isfinite(float(value)):
            return float(value)
    return None


def text(src: Optional[Mapping[str, Any]], key: str) -> Optional[str]:
    value = (src or {}).get(key)
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def fmt_num(value: Optional[float], digits: int = 2, suffix: str = "") -> str:
    return DASH if value is None else f"{value:,.{digits}f}{suffix}"


def fmt_pct(ratio: Optional[float], digits: int = 2) -> str:
    """小数比率显示为百分数（0.05 -> 5.00%）。"""
    return DASH if ratio is None else f"{ratio * 100:.{digits}f}%"


def fmt_signed_pct(ratio: Optional[float], digits: int = 2) -> str:
    return DASH if ratio is None else f"{ratio * 100:+.{digits}f}%"


def fmt_price(sym: str, value: Optional[float], digits: int = 2) -> str:
    return DASH if value is None else f"{sym}{value:,.{digits}f}"


def fmt_m(sym: str, val_m: Optional[float]) -> str:
    """百万口径金额：满 1000 百万显示为 B（十亿），否则显示为 M（百万）。"""
    if val_m is None or isinstance(val_m, bool) or not isinstance(val_m, (int, float)):
        return DASH
    if abs(val_m) >= 1e3:
        return f"{sym}{val_m / 1e3:,.2f}B"
    return f"{sym}{val_m:,.1f}M"


def facts_of(d: Mapping[str, Any]) -> Dict[str, Any]:
    return dict(d.get("_facts") or {})


def currency_symbol(d: Mapping[str, Any]) -> str:
    return str(facts_of(d).get("currency_symbol") or "$")


def row(
    name: str,
    key: str,
    value: str,
    benchmark: str,
    status: str,
    intuition: str,
    implication: str,
) -> Dict[str, str]:
    return {
        "param_name": name,
        "param_key": key,
        "param_value": value,
        "benchmark_range": benchmark,
        "status_level": status,
        "economic_intuition": intuition,
        "decision_implication": implication,
    }


def missing_row(name: str, key: str, benchmark: str, intuition: str) -> Dict[str, str]:
    """缺数值的参数行：显示“—”、状态为参考、不下结论。"""
    return row(name, key, DASH, benchmark, INFO, intuition, NO_VALUE_NOTE)


def estimated_inputs_of(d: Mapping[str, Any]) -> List[str]:
    raw = d.get("estimated_inputs") or []
    return [str(x) for x in raw if str(x).strip()] if isinstance(raw, (list, tuple)) else []


def estimated_inputs_row(estimated: Iterable[str]) -> Dict[str, str]:
    items = "；".join(estimated)
    return row(
        "估算输入",
        "estimated_inputs",
        items,
        "官方财报或行情实测值",
        WARNING,
        "以下输入不是实测数据，而是按代理变量或固定假设估算。",
        "结果随这些假设变化，只能作参考，不能当作已核实的结论。",
    )
