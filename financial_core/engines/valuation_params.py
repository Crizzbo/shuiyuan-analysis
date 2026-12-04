"""个股估值假设参数读取（单一来源：config/valuation_params.json）。

参数文件是系统边界：在这里一次性读取并校验（版本号存在、所有数值有限），
核心估值函数内部直接信任读到的参数，不再各自写死数字或设缺省值。
参数文件缺失或损坏时直接报错，不静默回退到代码内的旧数字。
"""

from functools import lru_cache
import json
import math
from pathlib import Path
from typing import Any, Dict

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "valuation_params.json"


def _check_numbers(node: Any, path: str) -> None:
    if isinstance(node, bool) or isinstance(node, str) or node is None:
        return
    if isinstance(node, (int, float)):
        if not math.isfinite(node):
            raise ValueError(f"估值参数 {path} 不是有限数值")
    elif isinstance(node, dict):
        for key, value in node.items():
            _check_numbers(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            _check_numbers(value, f"{path}[{i}]")


@lru_cache(maxsize=1)
def load_valuation_params() -> Dict[str, Any]:
    """读取并校验估值参数；进程内只读一次。"""
    params = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if not str(params.get("version") or "").strip():
        raise ValueError("估值参数文件缺少版本号 version")
    _check_numbers(params, "valuation_params")
    return params


def valuation_params_version() -> str:
    return load_valuation_params()["version"]


def is_official_filing(provenance: Any) -> bool:
    """三表是否来自认可的官方来源（market_implied.admitted_filing_provenances）。

    日报推荐卡与预测账本、列表页估值索引、估值接口的 filing_verified 共用此口径。
    """
    return provenance in load_valuation_params()["market_implied"]["admitted_filing_provenances"]


def pick_by_membership(rules: list, *, ticker: str = "", industry: str = "") -> Dict[str, Any]:
    """按顺序匹配“代码名单 / 行业名单 / 缺省”规则，返回第一条命中的规则。"""
    for rule in rules:
        if "tickers" in rule and ticker in rule["tickers"]:
            return rule
        if "industries" in rule and industry in rule["industries"]:
            return rule
        if "tickers" not in rule and "industries" not in rule:
            return rule
    raise ValueError("估值参数规则缺少缺省项")
