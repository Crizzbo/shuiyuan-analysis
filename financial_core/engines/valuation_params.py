"""个股估值假设参数读取（单一来源：config/valuation_params.json，加上本机的前端修改）。

参数文件是系统边界：在这里一次性读取并校验（版本号存在、所有数值有限），
核心估值函数内部直接信任读到的参数，不再各自写死数字或设缺省值。
参数文件缺失或损坏时直接报错，不静默回退到代码内的旧数字。

前端“估值参数”页的修改存在 config/valuation_params.local.json（不进版本库）：按“节.键.子键”路径覆盖
参数文件里已有的值，只能改已有的数值、开关与行业名单。有修改时版本号加上“+本机修改-摘要”，
估值结果、列表页索引与快照都按新版本号区分；全部撤销即回到参数文件原值。
"""

from datetime import datetime, timezone
from functools import lru_cache
import copy
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "valuation_params.json"
OVERRIDES_PATH = Path(__file__).resolve().parents[2] / "config" / "valuation_params.local.json"
OVERRIDE_HISTORY_LIMIT = 200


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
def load_base_valuation_params() -> Dict[str, Any]:
    """参数文件原值（不含本机修改）。"""
    params = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if not str(params.get("version") or "").strip():
        raise ValueError("估值参数文件缺少版本号 version")
    _check_numbers(params, "valuation_params")
    return params


def load_param_overrides() -> Dict[str, Any]:
    """本机修改：{"values": {路径: 值}, "history": [...]}；没有文件时为空。"""
    if not OVERRIDES_PATH.is_file():
        return {"values": {}, "history": []}
    data = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    return {"values": dict(data.get("values") or {}), "history": list(data.get("history") or [])}


def get_path(params: Dict[str, Any], path: str) -> Any:
    node: Any = params
    for key in path.split("."):
        if not isinstance(node, dict) or key not in node:
            raise KeyError(path)
        node = node[key]
    return node


def _check_override(base: Dict[str, Any], path: str, value: Any) -> None:
    """只能改参数文件里已有的节；值的类型须与原值一致（数值、开关、名单），新键只允许加在 by_industry 表里。"""
    keys = path.split(".")
    parent = get_path(base, ".".join(keys[:-1])) if len(keys) > 1 else base
    if not isinstance(parent, dict):
        raise ValueError(f"参数路径 {path} 不可修改")
    if keys[-1] in parent:
        old = parent[keys[-1]]
    elif keys[-2:-1] == ["by_industry"] and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in parent.values()):
        old = 0.0
    else:
        raise ValueError(f"参数文件里没有 {path}")
    if isinstance(old, bool):
        if not isinstance(value, bool):
            raise ValueError(f"{path} 须为开关（是或否）")
    elif isinstance(old, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{path} 须为有限数值")
    elif isinstance(old, list) and all(isinstance(x, str) for x in old):
        if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
            raise ValueError(f"{path} 须为名单（文字列表）")
    else:
        raise ValueError(f"{path} 不是可在页面上修改的数值、开关或名单")


def apply_overrides(base: Dict[str, Any], values: Dict[str, Any]) -> Dict[str, Any]:
    if not values:
        return base
    params = copy.deepcopy(base)
    for path, value in sorted(values.items()):
        _check_override(base, path, value)
        keys = path.split(".")
        get_path(params, ".".join(keys[:-1]))[keys[-1]] = value if not isinstance(value, list) else list(value)
    digest = hashlib.sha1(json.dumps(values, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:8]
    params["version"] = f"{base['version']}+本机修改-{digest}"
    params["local_overrides"] = sorted(values)
    _check_numbers(params, "valuation_params")
    return params


@lru_cache(maxsize=1)
def load_valuation_params() -> Dict[str, Any]:
    """读取并校验估值参数（参数文件 + 本机修改）；进程内只读一次，修改后由 reload_valuation_params 重读。"""
    return apply_overrides(load_base_valuation_params(), load_param_overrides()["values"])


def reload_valuation_params() -> None:
    load_base_valuation_params.cache_clear()
    load_valuation_params.cache_clear()


def save_param_override(path: str, value: Any, *, note: str = "", reset: bool = False) -> Dict[str, Any]:
    """记下一项本机修改（reset=True 撤销该项，回到参数文件原值），写盘后重读参数。返回新的版本号与该项生效值。"""
    base = load_base_valuation_params()
    data = load_param_overrides()
    values: Dict[str, Any] = data["values"]
    before = get_path(load_valuation_params(), path) if _path_exists(load_valuation_params(), path) else None
    if reset:
        values.pop(path, None)
    else:
        _check_override(base, path, value)
        if _path_exists(base, path) and _same_value(get_path(base, path), value):
            values.pop(path, None)  # 改回原值等于撤销
        else:
            values[path] = value
    apply_overrides(base, values)  # 整体再校验一次
    history: List[Dict[str, Any]] = data["history"]
    history.append({
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "path": path,
        "before": before,
        "after": None if reset else value,
        "action": "reset" if reset else "set",
        "note": str(note or "")[:200],
    })
    OVERRIDES_PATH.write_text(json.dumps({"values": values, "history": history[-OVERRIDE_HISTORY_LIMIT:]},
                                         ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    reload_valuation_params()
    params = load_valuation_params()
    return {"version": params["version"], "path": path,
            "value": get_path(params, path) if _path_exists(params, path) else None}


def _same_value(old: Any, new: Any) -> bool:
    """是否与原值相同；行业名单只看成员，不看先后（先移出再加回的行业排在末尾，仍算原值）。"""
    if isinstance(old, list) and isinstance(new, list) and all(isinstance(x, str) for x in old + new):
        return sorted(old) == sorted(new)
    return old == new


def _path_exists(params: Dict[str, Any], path: str) -> bool:
    try:
        get_path(params, path)
        return True
    except KeyError:
        return False


def base_value(path: str) -> Optional[Any]:
    base = load_base_valuation_params()
    return get_path(base, path) if _path_exists(base, path) else None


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
