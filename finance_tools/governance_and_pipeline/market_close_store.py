"""全盘收盘汇总：每个市场每个交易日一个文件，记录全名录股票的常规时段收盘价。

为什么需要：逐只一个报价文件在一万多只股票的规模下，每天会新增上万个小文件，页面读取要扫描整个目录；
全名录收盘价因此按“每市场每日一个汇总文件”存放。核心名单仍按逐只报价归档（含盘后价与时段核验）。

存放：data/market_close/<交易日>/<市场>__<生成时间>.json，只追加、不覆盖。
读取：取生成时间不晚于此刻、交易日最新的一份；与逐只报价合并时按时间较新者为准（由报价读取方处理）。
"""

from __future__ import annotations

from datetime import datetime
import logging
from pathlib import Path
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

from finance_tools.governance_and_pipeline.append_only_store import read_json_or_none, write_append_only

logger = logging.getLogger(__name__)

SCHEMA = "market_close.v1"
CURRENCY = {"US": "USD", "JP": "JPY"}
_FILE = re.compile(r"^(US|JP)__(\d{8}T\d{6})_\d+Z\.json$")


def close_root(data_dir: Path) -> Path:
    return Path(data_dir) / "market_close"


def build_close_payload(
    *,
    market: str,
    trading_date: str,
    close_time_utc: str,
    generated_at: str,
    requested: int,
    closes: Dict[str, Dict[str, Any]],
    not_on_trading_date: Dict[str, str],
    failed: List[str],
    stop_reason: Optional[str],
    source_results: List[str],
) -> Dict[str, Any]:
    """closes：{代码: {close, previous_close, extended_hours_price?, name?}}；只收录日线日期等于该交易日的标的。"""
    return {
        "schema": SCHEMA,
        "market": market,
        "trading_date": trading_date,
        "close_time_utc": close_time_utc,
        "generated_at": generated_at,
        "source": "yahoo_spark_batch",
        "requested": requested,
        "collected": len(closes),
        # 当日没有成交或停牌：最后一根日线早于该交易日，不当作当日收盘价
        "not_on_trading_date": dict(sorted(not_on_trading_date.items())),
        "failed": sorted(failed),
        "stop_reason": stop_reason,
        "source_results": source_results,
        "closes": dict(sorted(closes.items())),
    }


def write_market_close(data_dir: Path, payload: Dict[str, Any]) -> Path:
    return write_append_only(close_root(data_dir), payload["trading_date"], payload["market"], payload, indent=None)


def load_latest_market_close(data_dir: Path, market: str, now_utc: datetime) -> Optional[Dict[str, Any]]:
    """生成时间不晚于 now_utc 的最新一份（按交易日、生成时间排序）；没有返回 None。"""
    root = close_root(data_dir)
    if not root.is_dir():
        return None
    now_prefix = now_utc.strftime("%Y%m%dT%H%M%S")
    candidates: List[Tuple[str, str, Path]] = []
    for path in root.glob(f"*/{market}__*.json"):
        match = _FILE.match(path.name)
        if match and match.group(2) <= now_prefix:
            candidates.append((path.parent.name, match.group(2), path))
    # 从最新一份往前找：读不出或缺关键字段的文件（如旧版写了一半）记日志跳过，用前一份
    for _, stamp, path in sorted(candidates, reverse=True):
        payload = read_close_file(path)
        if payload is None:
            continue
        payload["close_file"] = path.relative_to(Path(data_dir).parent).as_posix()
        payload["file_stamp"] = stamp
        return payload
    return None


def read_close_file(path: Path) -> Optional[Dict[str, Any]]:
    """读取一份收盘汇总；读不出或缺少 closes / close_time_utc / generated_at 时记日志并返回 None。"""
    payload = read_json_or_none(path)
    if payload is None:
        return None
    if not isinstance(payload.get("closes"), dict) or not payload.get("close_time_utc") or not payload.get("generated_at"):
        logger.warning("跳过缺少关键字段的收盘汇总 %s", path)
        return None
    return payload


def close_quotes(payload: Dict[str, Any]) -> Iterator[Tuple[str, Dict[str, Any]]]:
    """把汇总文件转成与逐只报价相同字段的报价对象，供报价读取方合并。"""
    market = payload["market"]
    for code, row in payload["closes"].items():
        quote = {
            "ticker": code,
            "market": market,  # 以名录所属市场为准（东证新式代码如 130A 含字母，不能按代码形态判断）
            "current_price": row["close"],
            "previous_close": row.get("previous_close"),
            "currency": CURRENCY[market],
            "timestamp_iso": payload["close_time_utc"],
            "session_type": "previous_close_baseline",
        }
        if row.get("name"):
            quote["company_name"] = row["name"]
        if row.get("extended_hours_price"):
            quote["extended_hours_price"] = row["extended_hours_price"]
        yield code, quote
