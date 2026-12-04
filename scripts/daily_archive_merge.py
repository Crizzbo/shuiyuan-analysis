# -*- coding: utf-8 -*-
"""收盘后并入日线归档：让全名录日线每天跟到最新收盘日。

由收盘后流水线（scripts/market_close_pipeline.py）在全名录收盘价采集之后调用，分三步：
1. 只有收盘价的股票：把收盘汇总里最近 5 天的收盘走势接到归档末尾，不额外请求；
   两种情况不接、改为重拉一年：中间缺交易日；重叠日收盘价对不上（多半是拆股或复权，新旧价格不能拼接）。
2. 需要重拉的：按 20 只一个请求批量拉取近一年收盘走势，整段替换。
3. 带成交量的股票（初筛量能判断用）：逐只拉取近一年完整开高低收与成交量，整段替换；
   绝不用只有收盘价的数据覆盖它们。按旧到新排序，被限流就停，下次收盘后从最旧的接着刷新。

所有结果写成新文件（内容寻址），归档索引只换指针，不改写历史文件。
"""

from __future__ import annotations

from contextlib import closing
from datetime import date, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_ingestion.core import Archive, encode, project_path  # noqa: E402
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine  # noqa: E402
from financial_core.engines.universe_filter_engine import to_yahoo_symbol  # noqa: E402
from scripts._scheduler_config import provider_symbol  # noqa: E402
from scripts._scheduler_screening_mixin import _SchedulerScreeningMixin  # noqa: E402
from scripts.ingest_data import read, run_plan  # noqa: E402

ARCHIVE_DB = PROJECT_ROOT / ".cache" / "terminal" / "queue.sqlite3"
RESULTS_DIR = PROJECT_ROOT / "data" / "ingestion" / "results"
OVERLAP_TOLERANCE = 0.005  # 重叠日收盘价相差超过 0.5% 视为拆股或复权，不拼接
WINDOW_DAYS = 380  # 归档保留约一年零两周，与日线任务的请求窗口一致
BATCH = 20  # Yahoo 批量接口单次上限
PLAN_JOBS = 50  # 每次提交给数据接入管道的请求数
STOP_STATUSES = {"quota_exhausted", "rate_limited", "browser_required"}
build_summary = _SchedulerScreeningMixin._build_archive_summary


def _day(record: Dict[str, Any]) -> str:
    return str(record.get("Date") or "")[:10]


def _valid_bars(bars: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {"Date": str(b["Date"])[:10], "Close": b["Close"], "price_basis": "close_series"}
        for b in bars
        if b.get("Date") and isinstance(b.get("Close"), (int, float)) and math.isfinite(b["Close"]) and b["Close"] > 0
    ]


def is_full_ohlcv(summary: Dict[str, Any]) -> bool:
    return bool(summary.get("has_volume")) and summary.get("price_basis") != "close_series"


def extend_close_series(
    records: List[Dict[str, Any]], bars: Iterable[Dict[str, Any]], hole_free_since: str
) -> Tuple[Optional[List[Dict[str, Any]]], str]:
    """把近几天收盘走势接到已有收盘序列末尾。返回 (新序列或 None, 结论)。

    结论：APPENDED 已接上；NOTHING_NEW 没有更新的日子；
    PRICE_MISMATCH 重叠日价格对不上；GAP 归档末日早于 hole_free_since（中间可能缺交易日）。
    hole_free_since = 新数据覆盖窗口首日的前一个交易日：归档末日不早于它，说明中间没漏；
    窗口内某天没有数据，就是那天没成交（冷门股、权证），不算缺口。
    """
    clean = _valid_bars(bars)
    old = {_day(r): r["Close"] for r in records}
    last = max(old) if old else ""
    new = [b for b in clean if b["Date"] > last]
    if not new:
        return None, "NOTHING_NEW"
    if any(b["Date"] in old and abs(b["Close"] / old[b["Date"]] - 1.0) > OVERLAP_TOLERANCE for b in clean):
        return None, "PRICE_MISMATCH"
    if last < hole_free_since:
        return None, "GAP"
    cutoff = (date.fromisoformat(new[-1]["Date"]) - timedelta(days=WINDOW_DAYS)).isoformat()
    return [r for r in records if _day(r) >= cutoff] + new, "APPENDED"


def close_series_row(
    market: str, code: str, bars: List[Dict[str, Any]], results_dir: Path, *, artifacts: List[Any], completed_at: str
) -> Tuple[str, str, str]:
    """收盘序列写成内容寻址文件，返回归档索引行 (市场, 代码, 条目)。"""
    file_bytes = encode({"symbol": code, "price_basis": "close_series", "records": bars})
    digest = sha256(file_bytes).hexdigest()
    path = results_dir / f"spark_{re.sub(r'[^A-Za-z0-9._-]', '_', code)}_{digest[:16]}.json"
    if not path.exists():
        results_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(file_bytes)
    item = {
        "id": code, "provider": "yfinance", "dataset": "spark_batch", "status": "collected",
        "record_count": len(bars), "result_path": path.relative_to(PROJECT_ROOT).as_posix(), "result_sha256": digest,
        "artifacts": artifacts, "completed_at": completed_at, "summary": build_summary(bars, has_volume=False),
    }
    return market, code, json.dumps(item, ensure_ascii=False)


def close_file_bars(payload: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """收盘汇总引用的原始批量结果里，每只（行情接口代码）最近几天的收盘走势。"""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for result_path in payload.get("source_results") or []:
        for row in json.loads(project_path(result_path).read_bytes()).get("records", []):
            if row.get("symbol") and row.get("bars"):
                out[str(row["symbol"])] = row["bars"]
    return out


def _plan_waves(jobs, plan_runner, archive, sources, progress, label):
    """分批提交请求，逐条产出结果；遇到限流或额度耗尽产出 (None, 原因) 后停止。"""
    for start in range(0, len(jobs), PLAN_JOBS):
        for res in plan_runner({"schema_version": "1.0.0", "jobs": jobs[start:start + PLAN_JOBS]}, archive, sources, refresh=True):
            if res.get("status") in STOP_STATUSES:
                yield None, res["status"]
                return
            yield res, None
        progress(f"{label} 已处理 {min(start + PLAN_JOBS, len(jobs))}/{len(jobs)} 个请求")


def _records(res: Dict[str, Any]) -> List[Dict[str, Any]]:
    if res.get("status") != "collected" or not res.get("result_path"):
        return []
    return json.loads(project_path(res["result_path"]).read_bytes()).get("records", [])


def merge_close_into_archive(
    market: str,
    payload: Dict[str, Any],
    *,
    db_path: Path = ARCHIVE_DB,
    results_dir: Path = RESULTS_DIR,
    plan_runner: Callable[..., List[Dict[str, Any]]] = run_plan,
    sources: Optional[Dict[str, Any]] = None,
    archive_factory: Callable[[], Any] = Archive,
    progress: Callable[[str], None] = lambda _msg: None,
) -> Dict[str, Any]:
    """把一份完整收盘汇总并入该市场日线归档；返回各步数量与是否被限流中止。"""
    target = payload["trading_date"]
    completed_at = payload["generated_at"]
    bars_by_symbol = close_file_bars(payload)
    first_day = min((_day(b) for bars in bars_by_symbol.values() for b in bars), default=target)
    hole_free_since = ExchangeCalendarEngine.get_previous_trading_day(market, first_day).isoformat()

    with closing(sqlite3.connect(db_path, timeout=30.0)) as conn:
        rows = conn.execute("SELECT symbol, result FROM market_archive WHERE market=?", (market,)).fetchall()

    counts = {"already_fresh": 0, "appended": 0, "no_newer_close": 0, "not_in_close": 0, "refetched": 0, "refetch_failed": 0,
              "ohlcv_refreshed": 0, "ohlcv_unchanged": 0}
    updates: List[Tuple[str, str, str]] = []
    refetch: List[str] = []
    ohlcv: List[Tuple[str, str]] = []  # (归档末日, 代码)
    for code, raw in rows:
        item = json.loads(raw)
        summary = item.get("summary") or {}
        last = str(summary.get("last_date") or "")[:10]
        if last >= target:
            counts["already_fresh"] += 1
        elif is_full_ohlcv(summary):
            ohlcv.append((last, code))
        elif (bars := bars_by_symbol.get(to_yahoo_symbol(market, code) or "")) is None:
            counts["not_in_close"] += 1
        else:
            try:
                records = json.loads(project_path(item["result_path"]).read_bytes()).get("records", [])
            except (OSError, ValueError, KeyError):
                records = []
            merged, verdict = extend_close_series(records, bars, hole_free_since) if records else (None, "GAP")
            if verdict == "APPENDED":
                updates.append(close_series_row(market, code, merged, results_dir, artifacts=[], completed_at=completed_at))
                counts["appended"] += 1
            elif verdict == "NOTHING_NEW":
                counts["no_newer_close"] += 1
            else:
                refetch.append(code)
    _write(db_path, updates)
    progress(f"{market} 日线归档：接上 {counts['appended']} 只，需重拉一年 {len(refetch)} 只，量价待刷新 {len(ohlcv)} 只")

    sources = sources if sources is not None else read("data/ingestion-sources.json")["sources"]
    stop_reason: Optional[str] = None
    with closing(archive_factory()) as archive:
        # 第 2 步：缺交易日或拆股的，批量重拉一年收盘走势
        sym_to_code = {to_yahoo_symbol(market, c): c for c in refetch}
        sym_to_code.pop(None, None)
        symbols = list(sym_to_code)
        jobs = [{"id": f"archive-{market}-{target}-{i:04d}", "provider": "yfinance", "dataset": "spark_batch",
                 "params": {"symbols": symbols[s:s + BATCH], "range": "1y"}}
                for i, s in enumerate(range(0, len(symbols), BATCH))]
        updates = []
        for res, stop in _plan_waves(jobs, plan_runner, archive, sources, progress, f"{market} 一年重拉"):
            if stop:
                stop_reason = stop
                break
            for entry in _records(res):
                code = sym_to_code.get(str(entry.get("symbol") or ""))
                bars = _valid_bars(entry.get("bars") or [])
                if code and bars:
                    updates.append(close_series_row(market, code, bars, results_dir, artifacts=res.get("artifacts", []),
                                                    completed_at=res.get("completed_at") or completed_at))
        _write(db_path, updates)
        counts["refetched"] = len(updates)
        counts["refetch_failed"] = len(refetch) - len(updates)

        # 第 3 步：带成交量的股票逐只刷新完整量价，归档最旧的先做
        ohlcv.sort()
        start, end = (date.fromisoformat(target) - timedelta(days=WINDOW_DAYS)).isoformat(), (date.fromisoformat(target) + timedelta(days=1)).isoformat()
        jobs = [{"id": code, "provider": "yfinance", "dataset": "daily", "params": {"symbol": sym, "start": start, "end": end}}
                for last, code in ohlcv if (sym := provider_symbol(market, code))]
        last_by_code = {code: last for last, code in ohlcv}
        done = 0
        if stop_reason is None:
            for res, stop in _plan_waves(jobs, plan_runner, archive, sources, progress, f"{market} 量价刷新"):
                if stop:
                    stop_reason = stop
                    break
                done += 1
                records = _records(res)
                summary = build_summary(records) if records else {}
                if is_full_ohlcv(summary) and summary["last_date"] > last_by_code[res["id"]]:
                    _write(db_path, [(market, res["id"], json.dumps({**res, "summary": summary}, ensure_ascii=False))])
                    counts["ohlcv_refreshed"] += 1
                else:
                    counts["ohlcv_unchanged"] += 1
        counts["ohlcv_pending"] = len(jobs) - done

    return {"market": market, "trading_date": target, **counts, "stop_reason": stop_reason}


def _write(db_path: Path, rows: List[Tuple[str, str, str]]) -> None:
    if not rows:
        return
    with closing(sqlite3.connect(db_path, timeout=30.0)) as conn, conn:
        conn.execute("PRAGMA busy_timeout=30000")
        conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", rows)


def archive_message(summary: Dict[str, Any]) -> str:
    text = (f"日线归档接上 {summary['appended']} 只、重拉一年 {summary['refetched']} 只、"
            f"量价刷新 {summary['ohlcv_refreshed']} 只")
    if summary["stop_reason"]:
        text += f"（{summary['stop_reason']} 中止，余 {summary['ohlcv_pending']} 只量价下次收盘后续刷）"
    return text
