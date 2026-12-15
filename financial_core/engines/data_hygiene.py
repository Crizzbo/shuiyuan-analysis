"""数据清理开关：config/valuation_params.json 的 data_hygiene 节（含本机修改）。

配置里没写的开关按 default（新做法）；参数文件读不出时也按 default，不让清理开关拖垮读取路径。
"""

from __future__ import annotations


def data_hygiene_flag(key: str, default: bool = True) -> bool:
    try:
        from .valuation_params import load_valuation_params

        return bool((load_valuation_params().get("data_hygiene") or {}).get(key, default))
    except Exception:
        return default
