# -*- coding: utf-8 -*-
"""公司显示名称的唯一入口。

页面、行情归档、档案文件名要显示公司名时，一律经 company_identity / display_name 查名：
1. config/company_names.json 里的中文简称（人工维护，只写简称，不写业务描述）；
2. 表外的公司用官方登记名：美股取 SEC 登记名，日股取东证登记名（全角字符转成半角）；
3. 都没有时显示代码。
行情归档里的 company_name 是采集当时写进去的名字，可能是旧名，不作为显示名来源。
"""
from __future__ import annotations

import json
import time
import unicodedata
from pathlib import Path
from typing import Dict, Optional, Tuple

from financial_core.engines.tiered_universe_manager import TieredUniverseManager

ROOT = Path(__file__).resolve().parents[2]
NAMES_PATH = ROOT / "config" / "company_names.json"

# 按文件路径缓存展平后的名称表：(文件修改时间与大小, 展平结果, 上次核对时间)。
# 全市场列表一次要查上万个名字，每次都读文件状态太慢，所以每秒最多核对一次文件是否改过。
_NAMES_CACHE: Dict[Path, Tuple[Tuple[int, int], Dict[str, str], float]] = {}
_RECHECK_SECONDS = 1.0


def normalize_ticker(ticker: str) -> str:
    """统一成名称表里的写法：去掉交易所前缀（TYO: / NASDAQ: 等）和东证 .T 后缀，转大写。"""
    code = (ticker or "").strip().upper().split(":")[-1]
    if code.endswith(".T") and code[:1].isdigit():
        code = code[:-2]
    return code


def load_company_names(path: Path = NAMES_PATH) -> Dict[str, str]:
    """读名称表，展平成 {代码: 中文简称}。同一代码在不同分组里出现两次直接报错。"""
    now = time.monotonic()
    cached = _NAMES_CACHE.get(path)
    if cached and now - cached[2] < _RECHECK_SECONDS:
        return cached[1]
    stat = path.stat()
    signature = (stat.st_mtime_ns, stat.st_size)
    if cached and cached[0] == signature:
        _NAMES_CACHE[path] = (signature, cached[1], now)
        return cached[1]
    flat: Dict[str, str] = {}
    for group in json.loads(path.read_text(encoding="utf-8"))["names"].values():
        for code, name_zh in group.items():
            if code in flat:
                raise ValueError(f"名称表代码重复：{code}")
            flat[code] = name_zh
    _NAMES_CACHE[path] = (signature, flat, now)
    return flat


def _official_name(code: str, market: Optional[str]) -> Optional[str]:
    """官方登记名。日股代码以数字开头，按 TYO: 键直接命中；其余按美股查。指数、汇率没有登记名。"""
    if not code or code.startswith("^"):
        return None
    is_jp = (market or "").upper() == "JP" or code[:1].isdigit()
    manager = TieredUniverseManager.get_instance()
    record = manager.lookup(f"TYO:{code}", "JP") if is_jp else manager.lookup(code, "US")
    name = (record.company_name or "").strip() if record else ""
    if not name or name.upper() == code:  # 登记表里只有代码、没有名称的条目不算登记名
        return None
    return unicodedata.normalize("NFKC", name).strip()


def company_identity(ticker: str, market: Optional[str] = None) -> Dict[str, Optional[str]]:
    """查一家公司的名称。

    返回 ticker（统一写法）、name_zh（名称表简称，表外为 None）、official_name（官方登记名，没有为 None）、
    display_name（页面显示用：简称 > 登记名 > 代码）、name_source（显示名取自哪里）。
    资产类别等按名称关键词判断的逻辑应优先用 official_name，它比中文简称信息完整。
    """
    code = normalize_ticker(ticker)
    name_zh = load_company_names().get(code)
    official = _official_name(code, market)
    source = "NAME_TABLE" if name_zh else ("OFFICIAL_REGISTRY" if official else "TICKER")
    return {
        "ticker": code,
        "name_zh": name_zh,
        "official_name": official,
        "display_name": name_zh or official or code,
        "name_source": source,
    }


def display_name(ticker: str, market: Optional[str] = None) -> str:
    """页面显示名：名称表简称 > 官方登记名 > 代码。"""
    return company_identity(ticker, market)["display_name"]  # type: ignore[return-value]
