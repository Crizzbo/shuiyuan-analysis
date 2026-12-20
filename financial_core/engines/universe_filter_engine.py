"""全市场动态股票代码分类与有效普通股/ETF过滤引擎 (Universe Filter Engine).

层级归属: Layer 1 (financial_core/engines) — 纯无副作用分类与代码规范化，零外部依赖。
作用:
1. 动态解析 SEC / JPX 全量注册底账，剔除 `NONE.`、无效空格/斜杠、权证 (-WT/*W)、供股 (-RI/*R)、
   SPAC 组合单元 (-UN/*U) 与优先股 (-P*) 等衍生尾部证券，提炼活跃普通股与 ETF 清单；
2. 消除静态写死白名单依赖，使全盘补数调度优先直击有效普通股与 ETF，并将衍生/不可映射尾部降至低优隔离区。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Dict, Iterable, List, Optional


_INDEX_YAHOO_ALIASES: Dict[str, str] = {
    "DXY": "DX-Y.NYB",
    "USDJPY": "USDJPY=X",
    "EURUSD": "EURUSD=X",
    "GBPUSD": "GBPUSD=X",
    "USDCAD": "USDCAD=X",
    "USDCHF": "USDCHF=X",
    "US10Y": "^TNX",
    "VIX": "^VIX",
    "N225": "^N225",
}


def classify_us_ticker(ticker: str, title: str = "") -> str:
    """将美股 SEC 代码与发行人标题动态分类为普通股/ETF、衍生权证或不可映射噪音."""
    t = str(ticker or "").strip().upper()
    if not t or t.startswith("NONE") or "/" in t or " " in t:
        return "unmapped"
    if not re.fullmatch(r"[A-Z0-9.\-^=]{1,12}", t):
        return "unmapped"
    if t.endswith("-WT") or t.endswith("-W") or ".WS" in t:
        return "warrant"
    if t.endswith("-UN") or t.endswith("-U"):
        return "unit"
    if t.endswith("-RI") or t.endswith("-R"):
        return "right"
    if "-P" in t or ".PR" in t:
        return "preferred"

    title_u = str(title or "").upper()
    if "WARRANT" in title_u:
        return "warrant"
    # NASDAQ 五字母第五位约定: W=Warrant, R=Right, U=Unit
    if len(t) == 5 and t.isalpha() and "-" not in t and "." not in t:
        if t.endswith("W"):
            return "warrant"
        if t.endswith("U"):
            return "unit"
        if t.endswith("R"):
            return "right"
    return "common_or_etf"


def classify_jp_ticker(code: str) -> str:
    """将日股东证代码分类为标准 4 位代码、5 位优先/追踪股或不可映射代码."""
    c = str(code or "").strip().upper().removeprefix("TYO:").removesuffix(".T")
    if not c:
        return "unmapped"
    if re.fullmatch(r"[0-9A-Z]{4}", c):
        return "common_or_etf"
    if re.fullmatch(r"[0-9A-Z]{5}", c):
        return "preferred_special"
    return "unmapped"


def to_yahoo_symbol(market: str, code: str) -> Optional[str]:
    """将标准市场代码转换为 Yahoo 公开行情 API 符号；保留宏观指数与汇率映射."""
    c = str(code or "").strip().upper().removeprefix("TYO:")
    if not c:
        return None
    if c in _INDEX_YAHOO_ALIASES:
        return _INDEX_YAHOO_ALIASES[c]
    if c.startswith("^") or c.endswith("=X") or c.endswith(".NYB"):
        return c
    mkt = market.strip().upper()
    if mkt == "JP":
        clean = c.removesuffix(".T")
        if re.fullmatch(r"[0-9A-Z]{4,5}", clean):
            return f"{clean}.T"
        return None
    clean = c.removesuffix(".US")
    if clean.startswith("NONE") or "/" in clean or " " in clean:
        return None
    if re.fullmatch(r"[A-Z0-9]+(?:[.-][A-Z0-9]+)*", clean):
        return clean.replace(".", "-")
    return None


@dataclass(frozen=True)
class UniverseFilterReport:
    """单市场全量注册表动态分类汇总."""

    market: str
    total_raw: int
    active_common_codes: List[str] = field(default_factory=list)
    derivative_tail_codes: List[str] = field(default_factory=list)
    unmapped_codes: List[str] = field(default_factory=list)

    @property
    def active_count(self) -> int:
        return len(self.active_common_codes)

    @property
    def derivative_count(self) -> int:
        return len(self.derivative_tail_codes)

    @property
    def unmapped_count(self) -> int:
        return len(self.unmapped_codes)


def filter_active_equities(records: Iterable[Dict[str, Any]], market: str) -> UniverseFilterReport:
    """从动态加载的 SEC/JPX 注册记录中分流活跃普通股/ETF 与衍生/不可映射尾部."""
    mkt = market.strip().upper()
    seen: set[str] = set()
    active: List[str] = []
    tail: List[str] = []
    unmapped: List[str] = []

    for row in records:
        if not isinstance(row, dict):
            continue
        raw_code = str(row.get("code") or row.get("ticker") or "").strip().upper().removeprefix("TYO:").removesuffix(".T")
        if not raw_code or raw_code in seen:
            continue
        seen.add(raw_code)
        if mkt == "JP":
            cat = classify_jp_ticker(raw_code)
            if cat == "common_or_etf":
                active.append(raw_code)
            elif cat == "preferred_special":
                tail.append(raw_code)
            else:
                unmapped.append(raw_code)
        else:
            cat = classify_us_ticker(raw_code, str(row.get("title") or row.get("name") or ""))
            if cat == "common_or_etf":
                active.append(raw_code)
            elif cat == "unmapped":
                unmapped.append(raw_code)
            else:
                tail.append(raw_code)

    return UniverseFilterReport(
        market=mkt,
        total_raw=len(seen),
        active_common_codes=active,
        derivative_tail_codes=tail,
        unmapped_codes=unmapped,
    )
