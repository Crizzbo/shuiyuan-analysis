"""数据拉取完成度与时效新鲜度底账追踪器 (Data Readiness & Freshness Tracker).

遵循买方机构级数据治理与《AGENTS.md》2026-11-08 刚性规范:
1. 自动扫描本地落盘行情底账 (data/google-finance/raw/ 与 manifests/);
2. 提取最新批次时间戳与日期，精确识别哪些核心标的已完成最新数据拉取;
3. 分类输出宏观大盘指数与核心个股标的的落盘完备度状态;
4. 生成结构化自然语言提醒横幅，供 Agent 每次交互与研报输出前置挂载声明;
5. 纯本地物理扫描，零网络依赖，零大模型 Token 开销。
"""

import json
import math
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
import re
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXCLUSIONS_PATH = PROJECT_ROOT / "config" / "terminal-evidence-exclusions.json"

_READINESS_CACHE: Dict[str, Any] = {}
# 行情文件写后不改：每个文件的判定结果（标的与成交时间；不合格为 None）按目录、文件名缓存，
# 完备度缓存过期重扫时只解析新增文件。读不出（正在写入或损坏）的文件不缓存，下次再读。
_QUOTE_OBSERVATIONS: Dict[str, Dict[str, Optional[Tuple[str, datetime]]]] = {}
_QUOTE_FILE_PATTERN = re.compile(r"^\d{8}T\d{6}_\d+Z_([A-Za-z0-9_.^=-]+)_market_quote\.json$")
_UNREADABLE = object()
# 可信的逐只报价来源（唯一名单）：完备度统计与日报入账核验共用，新增采集来源只改这里
VALID_QUOTE_SOURCES = frozenset({
    "google_finance_verified_quote",
    "verified_market_quote_ingestion",
    "google_sheets_concurrent_collector",
})

# 完备度分组（按此顺序展示）：美股、日股按各自收盘判定；外汇近乎全天交易，单独成组
MARKET_NAMES_ZH = {"US": "美股", "JP": "日股", "FX": "外汇"}
_FX_PAIR = re.compile(r"[A-Z]{6}")  # 六位字母货币对（美股代码最多五位字母）
_FX_INDICES = {"DXY"}  # 美元指数近乎全天交易，与货币对同组，不能拿它的盘中时间衡量美股收盘


def readiness_group(ticker: str) -> str:
    """标的所属完备度分组：货币对与美元指数归外汇，其余按交易时段归美股或日股。"""
    if _FX_PAIR.fullmatch(ticker) or ticker in _FX_INDICES:
        return "FX"
    return QuoteFreshnessGateway.market_of_ticker(ticker)


@lru_cache(maxsize=1)
def _quote_exclusions() -> Tuple[Dict[str, float], Tuple[Tuple[str, str], ...]]:
    """排除名单（单一来源 config/terminal-evidence-exclusions.json）：(逐个核价的文件, 整批排除的 (前缀, 来源))。"""
    cfg = json.loads(EXCLUSIONS_PATH.read_text(encoding="utf-8"))
    return cfg["quote_files"], tuple((prefix, g["source"]) for g in cfg["quote_batches"] for prefix in g["prefixes"])


def excluded_quote_stamps() -> FrozenSet[str]:
    """被排除行情的批次时间（文件名前 15 位 YYYYMMDDTHHMMSS）：扫描目录时先按文件名初筛，命中再读内容确认。"""
    files, batches = _quote_exclusions()
    return frozenset(name[:15] for name in files) | frozenset(prefix[:15] for prefix, _ in batches)


def is_excluded_quote(path: Path, payload: Dict[str, Any]) -> bool:
    """识别曾写入正式目录、不得作为证据的演示与演练行情。

    quote_batches：文件名前缀与来源都吻合即整批排除（2026-11-07 至 11-22 按写死价格写入的整批行情）；
    quote_files：逐个文件核对价格，只含一条报价且价格与名单一致才排除（2026-11-13 演示批次、11-22 混合批次）。
    """
    files, batches = _quote_exclusions()
    if any(path.name.startswith(prefix) and payload.get("source") == source for prefix, source in batches):
        return True
    price = files.get(path.name)
    quotes = payload.get("quotes")
    return (
        price is not None and isinstance(quotes, dict) and len(quotes) == 1
        and any(isinstance(row, dict) and row.get("current_price") == price for row in quotes.values())
    )


def _quote_observation(path: Path) -> Any:
    """判定一份行情文件：合格返回 (标的, 成交时间)，不合格返回 None，读不出返回 _UNREADABLE。

    只看文件本身（来源、排除名单、标的一致、有效正价、可解析的时间戳），与扫描时刻无关，结果可按文件缓存。
    """
    match = _QUOTE_FILE_PATTERN.fullmatch(path.name)
    if not match:
        return None
    ticker = match.group(1).upper()
    try:
        payload = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return _UNREADABLE
    try:
        if payload.get("source") not in VALID_QUOTE_SOURCES or is_excluded_quote(path, payload):
            return None
        quote = payload.get("quotes", {}).get(ticker)
        if not isinstance(quote, dict) or quote.get("ticker") != ticker or quote.get("is_valid") is not True:
            return None
        price = quote.get("current_price")
        if type(price) not in (int, float) or not math.isfinite(price) or price <= 0:
            return None
        observed, _ = QuoteFreshnessGateway.parse_iso_or_tz_timestamp(quote.get("timestamp_iso") or "")
    except (AttributeError, TypeError, ValueError):
        return None
    return ticker, observed


@dataclass(frozen=True)
class DataReadinessSnapshot:
    """最新日期核心数据拉取就绪快照契约."""

    latest_date_str: str
    latest_timestamp_utc: str
    macro_indices_completed: List[str]
    equities_completed: List[str]
    total_completed_count: int
    data_source_summary: str
    market_session_note: str
    banner_text: str
    # 分市场时效：{市场: {最新报价日期, 此刻应有的最新交易日, 是否已到最新, 已完成标的, 落后待补数标的}}
    markets: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """序列化为字典契约."""
        return {
            "latest_date": self.latest_date_str,
            "latest_timestamp_utc": self.latest_timestamp_utc,
            "macro_indices_count": len(self.macro_indices_completed),
            "macro_indices": self.macro_indices_completed,
            "equities_count": len(self.equities_completed),
            "equities": self.equities_completed,
            "total_completed": self.total_completed_count,
            "source_summary": self.data_source_summary,
            "session_note": self.market_session_note,
            "banner_text": self.banner_text,
            "markets": self.markets,
        }


class DataReadinessTracker:
    """本地行情与核心数据拉取完备度追踪器."""

    # 宏观与宽基指数/资产代码集合
    MACRO_INDEX_TICKERS: Set[str] = {
        "SPY", "QQQ", "DIA", "SMH", "1306", "^VIX", "^N225", "^N225VI",
        "DXY", "USDJPY", "^TNX", "TLT", "IEF", "GLD", "IAU", "XLE", "XLK", "XBI"
    }

    def __init__(self, raw_dir: Optional[Path] = None):
        if raw_dir is None:
            self.raw_dir = PROJECT_ROOT / "data/google-finance/raw"
        else:
            candidate = Path(raw_dir)
            nested = candidate / "data" / "google-finance" / "raw"
            self.raw_dir = nested if nested.is_dir() and candidate.name != "raw" else candidate

    def inspect_latest_readiness(self, now: Optional[datetime] = None) -> DataReadinessSnapshot:
        """扫描本地行情底账，按市场分别判定最新交易日与已拉取完成的标的。

        美股与日股收盘时间不同（东京收盘时纽约尚未开盘），因此每个市场各自取最新报价日期，
        再与交易时段计算出的“此刻应有的最新交易日”比对；同一市场内落后于该日期的标的列为待补数。
        now 仅供测试固定时钟；缺省为当前时间，且只有缺省时使用 30 秒内存缓存。
        """
        if not self.raw_dir.exists() or not self.raw_dir.is_dir():
            return DataReadinessSnapshot(
                latest_date_str="未知",
                latest_timestamp_utc="无落盘数据",
                macro_indices_completed=[],
                equities_completed=[],
                total_completed_count=0,
                data_source_summary="本地行情目录未就绪",
                market_session_note="等待首次行情拉取",
                banner_text="【数据时效底账提醒】本地暂无行情数据落盘记录。",
            )

        use_cache = now is None
        now = now or datetime.now(timezone.utc)
        raw_path_str = str(self.raw_dir)
        try:
            current_mtime = self.raw_dir.stat().st_mtime
        except OSError:
            current_mtime = 0.0

        now_ts = time.time()
        cached = _READINESS_CACHE.get(raw_path_str)
        if use_cache and cached and (cached.get("mtime") == current_mtime) and (now_ts - cached.get("cached_at", 0) < 30.0):
            return cached["snapshot"]

        newest_by_ticker = self._scan_newest_valid_quotes(now)
        self._merge_market_close(newest_by_ticker, now)

        if not newest_by_ticker:
            snap = DataReadinessSnapshot(
                latest_date_str="未知",
                latest_timestamp_utc="无可用批次",
                macro_indices_completed=[],
                equities_completed=[],
                total_completed_count=0,
                data_source_summary="暂无可识别的行情批次",
                market_session_note="待补数",
                banner_text="本地暂无行情数据，无可用的行情批次。",
            )
            if use_cache:
                _READINESS_CACHE[raw_path_str] = {"mtime": current_mtime, "cached_at": now_ts, "snapshot": snap}
            return snap

        markets = self._summarize_markets(newest_by_ticker, now)
        all_tickers = sorted(t for m in markets.values() for t in m["completed"])
        macro_indices = [t for t in all_tickers if t in self.MACRO_INDEX_TICKERS or t.startswith("^")]
        equities = [t for t in all_tickers if t not in macro_indices]

        # 顶层“最新基准日期”取各市场中最晚的一天（前端以此为基准日期回退值）
        latest_market = max(markets.values(), key=lambda m: m["_latest_observed"])
        latest_date = latest_market["latest_date"]
        timestamp_utc = latest_market["latest_timestamp_utc"]

        banner = self._compose_banner(latest_date, timestamp_utc, macro_indices, equities, markets)
        snapshot = DataReadinessSnapshot(
            latest_date_str=latest_date,
            latest_timestamp_utc=timestamp_utc,
            macro_indices_completed=macro_indices,
            equities_completed=equities,
            total_completed_count=len(all_tickers),
            data_source_summary="Google Finance 授权专用行情表与公开交易所归档",
            market_session_note="报价按各自时间戳与市场时段验核，日线、量与三表单独核对",
            banner_text=banner,
            markets={code: {k: v for k, v in m.items() if not k.startswith("_")} for code, m in markets.items()},
        )
        if use_cache:
            _READINESS_CACHE[raw_path_str] = {"mtime": current_mtime, "cached_at": now_ts, "snapshot": snapshot}
        return snapshot

    def _scan_newest_valid_quotes(self, now: datetime) -> Dict[str, datetime]:
        """每个标的最新一条有效报价的成交时间（排除演示批次、无效价与未来时间）。"""
        cache = _QUOTE_OBSERVATIONS.setdefault(str(self.raw_dir), {})
        names = set()
        newest: Dict[str, datetime] = {}
        for path in self.raw_dir.glob("*_market_quote.json"):
            names.add(path.name)
            if path.name not in cache:
                hit = _quote_observation(path)
                if hit is _UNREADABLE:
                    continue
                cache[path.name] = hit
            hit = cache[path.name]
            if hit is None or hit[1] > now:  # 未来时间按扫描时刻判定，不进缓存
                continue
            ticker, observed = hit
            if ticker not in newest or observed > newest[ticker]:
                newest[ticker] = observed
        for gone in cache.keys() - names:
            del cache[gone]
        return newest

    def _merge_market_close(self, newest: Dict[str, datetime], now: datetime) -> None:
        """并入全盘收盘汇总（每市场每日一个文件）：收录标的的观测时间为该交易日收盘时刻。"""
        from finance_tools.governance_and_pipeline.market_close_store import load_latest_market_close

        data_dir = self.raw_dir.parents[1]
        for market in ("US", "JP"):
            payload = load_latest_market_close(data_dir, market, now)
            if not payload:
                continue
            observed, _ = QuoteFreshnessGateway.parse_iso_or_tz_timestamp(payload["close_time_utc"])
            for ticker in payload["closes"]:
                if ticker not in newest or observed > newest[ticker]:
                    newest[ticker] = observed

    @staticmethod
    def _summarize_markets(newest_by_ticker: Dict[str, datetime], now: datetime) -> Dict[str, Dict[str, Any]]:
        """按市场汇总：最新报价日期、此刻应有的最新交易日、已到最新日期与落后待补数的标的。"""
        by_market: Dict[str, Dict[str, datetime]] = {}
        for ticker, observed in newest_by_ticker.items():
            by_market.setdefault(readiness_group(ticker), {})[ticker] = observed

        sessions = {code: QuoteFreshnessGateway.resolve_latest_market_session(code, now) for code in ("US", "JP")}
        markets: Dict[str, Dict[str, Any]] = {}
        for code in (c for c in MARKET_NAMES_ZH if c in by_market):
            tickers = by_market[code]
            latest_observed = max(tickers.values())
            latest_date = latest_observed.date().isoformat()
            if code == "FX":
                # 外汇在美股、日股交易时段都在交易：应有日期取两者中较晚者
                expected_date = max(s.trading_date for s in sessions.values())
                session_label = "外汇连续交易"
            else:
                expected_date, session_label = sessions[code].trading_date, sessions[code].session_label_zh
            markets[code] = {
                "market": code,
                "market_zh": MARKET_NAMES_ZH.get(code, code),
                "latest_date": latest_date,
                "latest_timestamp_utc": latest_observed.strftime("%Y-%m-%d %H:%M:%S UTC"),
                "expected_trading_date": expected_date,
                "session_label_zh": session_label,
                "is_current": latest_date >= expected_date,
                # 逐只与“此刻应有的最新交易日”比，而不是与组内最晚的一只比：
                # 组内若有近乎全天交易的品种带着盘中时间，不应把已到最新收盘的股票全判为落后
                "completed": sorted(t for t, o in tickers.items() if o.date().isoformat() >= expected_date),
                "lagging": sorted(t for t, o in tickers.items() if o.date().isoformat() < expected_date),
                "_latest_observed": latest_observed,
            }
        return markets

    @staticmethod
    def _compose_banner(
        latest_date: str,
        timestamp_utc: str,
        macro_indices: List[str],
        equities: List[str],
        markets: Dict[str, Dict[str, Any]],
    ) -> str:
        """构造自然语言提醒横幅：总数、分市场时效、待补数标的。"""
        macro_str = ", ".join(macro_indices) if macro_indices else "暂无"
        if len(equities) > 50:
            core_preview = [t for t in ["NVDA", "AAPL", "MSFT", "TSLA", "AMZN", "META", "GOOGL", "TSM", "AVGO", "8035", "6857", "9984", "7203", "PLTR", "ARM"] if t in equities]
            equities_str = f"{', '.join(core_preview)} 等共计 {len(equities)} 只美日全盘上市主体"
        else:
            equities_str = ", ".join(equities) if equities else "暂无"

        market_lines = []
        lagging_lines = []
        for m in markets.values():
            if m["is_current"]:
                verdict = f"已到最新交易日（{m['session_label_zh']}）"
            else:
                verdict = f"落后：此刻应有 `{m['expected_trading_date']}` 的数据，需补数"
            market_lines.append(
                f"  • **{m['market_zh']}**：最新报价 `{m['latest_date']}`（`{m['latest_timestamp_utc']}`），"
                f"{len(m['completed'])} 只；{verdict}\n"
            )
            if m["lagging"]:
                preview = ", ".join(m["lagging"][:15]) + (" 等" if len(m["lagging"]) > 15 else "")
                lagging_lines.append(f"  • **{m['market_zh']}（{len(m['lagging'])}只）**：{preview}\n")

        return (
            f"📊 **【最新数据拉取完成度与时效底账前置提醒】**\n"
            f"- **探测最新基准日期**：`{latest_date}`（行情采样时间：`{timestamp_utc}`）\n"
            f"- **已归档行情的标的**：共计 **{len(macro_indices) + len(equities)}** 只资产标的已落盘（逐只报价 `data/google-finance/raw/`，全盘收盘汇总 `data/market_close/`）\n"
            f"  • **宏观与指数（{len(macro_indices)}只）**：{macro_str}\n"
            f"  • **核心美日个股（{len(equities)}只）**：{equities_str}\n"
            f"- **分市场时效**（美股、日股收盘时间不同，分别判定）：\n"
            + "".join(market_lines)
            + (
                "- **待补数标的**（报价早于本市场此刻应有的最新交易日，仍停留在更早的收盘价）：\n" + "".join(lagging_lines)
                if lagging_lines else ""
            )
            + "- **覆盖范围**：上述数量仅统计行情快照归档。日线、成交量与三表需要分别核对。"
        )


def get_data_readiness_banner() -> str:
    """快捷获取当前系统最新数据拉取完备度提醒横幅文本."""
    tracker = DataReadinessTracker()
    return tracker.inspect_latest_readiness().banner_text
