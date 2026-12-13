# -*- coding: utf-8 -*-
"""Step 2 全盘入围 SEPA/VCP 候选与活跃标的完整 OHLCV 回补与重算脚本.

遵循《AGENTS.md》：
1. 从本地 qualified_candidates.json 筛选所有处于 close_series（仅收盘）的 Stage-2 / Watchlist 标的及活跃核心标的；
2. 直连公开 Yahoo Chart (/v8/finance/chart) 获取近 1 年真实完整日线 Open/High/Low/Close/Volume；
3. 按与 terminal_scheduler 100% 一致的 SHA-256 存证规范写入 data/ingestion/ 与 .cache/terminal/queue.sqlite3；
4. 重新触发本地 0-Token SEPA/VCP 全市场初筛重算，彻底释放完整形态收缩、枢轴价与成交量宽度统计。
"""

from __future__ import annotations

# deprecated（2026-12-07）：已归档停用，源码只留作查阅；运行或导入即报错并给出替代入口。
raise SystemExit('已停用（2026-12-07）：本脚本自行拼接 Yahoo 地址取数，绕过统一采集出口 data_ingestion（共享额度、限速、原始响应先归档）。收盘价与收盘后全流程用 scripts/market_close_pipeline.py（定时任务 US_CLOSE / JP_CLOSE），日线由终端调度任务 US_DAILY / JP_DAILY 采集。')

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_ingestion.core import encode
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_core.engines.universe_filter_engine import to_yahoo_symbol
from scripts.terminal_scheduler import MARKET_SESSIONS, TerminalScheduler

YAHOO_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}
_RATE_LOCK = threading.Lock()
_LAST_REQ_TS = 0.0


def _pace(min_interval: float = 0.08) -> None:
    global _LAST_REQ_TS
    with _RATE_LOCK:
        now = time.monotonic()
        wait = min_interval - (now - _LAST_REQ_TS)
        if wait > 0:
            time.sleep(wait)
        _LAST_REQ_TS = time.monotonic()


def fetch_full_ohlcv_chart(ticker: str, market: str, start: str, end: str) -> Tuple[str, Optional[List[Dict[str, Any]]], Optional[Dict[str, Any]], str]:
    ysym = to_yahoo_symbol(market, ticker) or ticker
    zone = ZoneInfo("Asia/Tokyo" if market == "JP" else "America/New_York")
    p1 = int(datetime.fromisoformat(start).replace(tzinfo=zone).timestamp())
    p2 = int(datetime.fromisoformat(end).replace(tzinfo=zone).timestamp())
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ysym)}"
        f"?interval=1d&period1={p1}&period2={p2}&events=div,splits&includeAdjustedClose=true"
    )
    for attempt in range(3):
        _pace(0.06)
        try:
            req = urllib.request.Request(url, headers=YAHOO_HEADERS)
            with urllib.request.urlopen(req, timeout=12.0) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            res_list = (payload.get("chart") or {}).get("result") or []
            if not res_list:
                return ticker, None, None, "EMPTY_RESULT"
            res = res_list[0]
            meta = res.get("meta") or {}
            timestamps = res.get("timestamp") or []
            quotes = ((res.get("indicators") or {}).get("quote") or [{}])[0]
            adjclose = ((res.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose", [])
            records: List[Dict[str, Any]] = []
            for i, ts in enumerate(timestamps):
                dt_str = datetime.fromtimestamp(ts, zone).isoformat()
                if not start <= dt_str[:10] < end:
                    continue
                c = quotes.get("close", [])[i] if i < len(quotes.get("close", [])) else None
                o = quotes.get("open", [])[i] if i < len(quotes.get("open", [])) else None
                h = quotes.get("high", [])[i] if i < len(quotes.get("high", [])) else None
                l_v = quotes.get("low", [])[i] if i < len(quotes.get("low", [])) else None
                v = quotes.get("volume", [])[i] if i < len(quotes.get("volume", [])) else None
                ac = adjclose[i] if i < len(adjclose) else c
                if not all(isinstance(x, (int, float)) and math.isfinite(x) and x > 0 for x in (c, o, h, l_v)):
                    continue
                vol_val = float(v) if isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 else 0.0
                records.append({
                    "Date": dt_str,
                    "Open": round(float(o), 6),
                    "High": round(float(h), 6),
                    "Low": round(float(l_v), 6),
                    "Close": round(float(c), 6),
                    "Adj Close": round(float(ac if isinstance(ac, (int, float)) and math.isfinite(ac) and ac > 0 else c), 6),
                    "Volume": vol_val,
                })
            if len(records) < 30:
                return ticker, None, None, f"SHORT_RECORDS_{len(records)}"
            return ticker, records, meta, "OK"
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            return ticker, None, None, f"HTTP_{exc.code}"
        except Exception as exc:
            if attempt < 2:
                time.sleep(0.5)
                continue
            return ticker, None, None, str(exc)[:80]
    return ticker, None, None, "RETRY_EXHAUSTED"


def save_ohlcv_to_archive_and_queue(
    ticker: str,
    market: str,
    start: str,
    end: str,
    records: List[Dict[str, Any]],
    meta: Dict[str, Any],
) -> Tuple[str, str, str]:
    """写入规范化 Archive 对象/结果文件并返回 (market, symbol, json_item)."""
    ysym = to_yahoo_symbol(market, ticker) or ticker
    identity = encode(["yfinance", ysym, start, end])
    request_id = hashlib.sha256(identity).hexdigest()
    raw_bytes = encode(records)
    raw_sha = hashlib.sha256(raw_bytes).hexdigest()

    obj_dir = ROOT / "data" / "ingestion" / "objects" / raw_sha[:2]
    obj_dir.mkdir(parents=True, exist_ok=True)
    obj_rel = f"data/ingestion/objects/{raw_sha[:2]}/{raw_sha}.raw"
    (ROOT / obj_rel).write_bytes(raw_bytes)

    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    artifact_meta = {
        "acquired_at": now_iso,
        "availability_basis": "first_observed_by_project",
        "available_at": now_iso,
        "currency": meta.get("currency"),
        "dataset_kind": "market",
        "exchange_timezone": meta.get("exchangeTimezoneName"),
        "origin_url": f"https://finance.yahoo.com/quote/{ysym}/history/",
        "price_adjustment": "auto_adjust_false_vendor_OHLC_and_Adj_Close",
        "provider": "yfinance",
        "published_at": None,
        "quality_status": "unreviewed",
        "raw_transport": "yahoo_v8_chart_ohlcv_backfill",
        "sha256": raw_sha,
        "source_kind": "secondary",
        "source_path": obj_rel,
        "symbol": ysym,
    }
    res_doc = {
        "artifacts": [artifact_meta],
        "quality_notes": [
            "Yahoo 公开 v8 chart 全量 OHLCV 回补；含 Open/High/Low/Close/Volume",
        ],
        "records": records,
        "status": "collected",
    }
    res_bytes = encode(res_doc)
    res_sha = hashlib.sha256(res_bytes).hexdigest()
    res_rel = f"data/ingestion/results/{res_sha}.json"
    res_path = ROOT / res_rel
    res_path.parent.mkdir(parents=True, exist_ok=True)
    res_path.write_bytes(res_bytes)

    has_vol = any((r.get("Volume") or 0) > 0 for r in records[-10:])
    summary = TerminalScheduler._build_archive_summary(records, has_volume=has_vol)
    queue_item = {
        "id": ticker,
        "provider": "yfinance",
        "dataset": "daily",
        "status": "collected",
        "record_count": len(records),
        "result_path": res_rel,
        "result_sha256": res_sha,
        "artifacts": [artifact_meta],
        "completed_at": now_iso,
        "summary": summary,
    }
    return market, ticker, json.dumps(queue_item, ensure_ascii=False)


def main() -> int:
    qc_path = ROOT / "data" / "screening" / "qualified_candidates.json"
    qc = json.loads(qc_path.read_text(encoding="utf-8"))
    all_cands = (qc.get("pivot_ready_candidates") or []) + (qc.get("watchlist_candidates") or [])

    targets: List[Tuple[str, str]] = []
    seen = set()
    for c in all_cands:
        tk = str(c.get("ticker") or "").strip().upper()
        mkt = str(c.get("market") or "US").strip().upper()
        if not tk or (mkt, tk) in seen:
            continue
        if c.get("price_basis") == "close_series" or (c.get("avg_vol_50d") or 0) <= 0:
            seen.add((mkt, tk))
            targets.append((mkt, tk))

    # 同时检查活跃核心池与不足 200 日标的是否缺全 OHLCV
    q_db = ROOT / ".cache" / "terminal" / "queue.sqlite3"
    conn = sqlite3.connect(str(q_db), timeout=30.0)
    existing_full_ohlcv = set()
    for mkt, sym, res_s in conn.execute("SELECT market, symbol, result FROM market_archive").fetchall():
        try:
            obj = json.loads(res_s)
            s = obj.get("summary") or {}
            if s.get("price_basis") != "close_series" and s.get("has_volume") and (s.get("count") or 0) >= 200:
                existing_full_ohlcv.add((str(mkt).upper(), str(sym).upper()))
        except Exception:
            continue
    conn.close()

    pending = [(m, t) for m, t in targets if (m, t) not in existing_full_ohlcv]
    print(f"SEPA close-only targets={len(targets)}, already full OHLCV={len(targets) - len(pending)}, pending fetch={len(pending)}")

    window_by_mkt: Dict[str, Tuple[str, str]] = {}
    for m in ("US", "JP"):
        t_day = ExchangeCalendarEngine.resolve_target_trading_day(m, datetime.now(MARKET_SESSIONS[m][0]))
        window_by_mkt[m] = ((t_day - timedelta(days=380)).isoformat(), (t_day + timedelta(days=1)).isoformat())

    upgraded = 0
    failed: List[Tuple[str, str, str]] = []
    batch_rows: List[Tuple[str, str, str]] = []

    def _flush(rows: List[Tuple[str, str, str]]) -> None:
        if not rows:
            return
        with sqlite3.connect(str(q_db), timeout=30.0) as c:
            c.execute("PRAGMA busy_timeout=30000")
            c.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", rows)

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=6, thread_name_prefix="ohlcv-backfill") as pool:
        futs = {
            pool.submit(fetch_full_ohlcv_chart, tk, mkt, window_by_mkt[mkt][0], window_by_mkt[mkt][1]): (mkt, tk)
            for mkt, tk in pending
        }
        for idx, fut in enumerate(as_completed(futs), 1):
            mkt, tk = futs[fut]
            _, records, meta, status = fut.result()
            if records and meta is not None:
                row = save_ohlcv_to_archive_and_queue(tk, mkt, window_by_mkt[mkt][0], window_by_mkt[mkt][1], records, meta)
                batch_rows.append(row)
                upgraded += 1
            else:
                failed.append((mkt, tk, status))
            if len(batch_rows) >= 40:
                _flush(batch_rows)
                batch_rows.clear()
                print(f"  [进度 {idx}/{len(pending)}] 已升级 {upgraded} 只全 OHLCV，失败/跳过 {len(failed)} 只 ({time.perf_counter()-t0:.1f}s)")

    if batch_rows:
        _flush(batch_rows)
        batch_rows.clear()

    print(f"OHLCV 回补完成: 成功 {upgraded} 只, 失败/短序列 {len(failed)} 只, 耗时 {time.perf_counter()-t0:.1f}s")
    if failed:
        print("FAILED SAMPLE:", failed[:15])

    # 重新执行全市场 0-Token SEPA/VCP 初筛以更新 qualified_candidates.json
    print("\n正在重算全市场两段式 SEPA/VCP 初筛总账...")
    sched = TerminalScheduler(q_db.parent, audit=lambda *a, **k: None, scheduled=False)
    st, res = sched._execute_stock_screening({"run_id": "step2-recompute", "task": "STOCK_SCREENING"})
    print("STOCK_SCREENING STATUS:", st, res.get("message"))
    qc_after = json.loads(qc_path.read_text(encoding="utf-8"))
    cand_after = (qc_after.get("pivot_ready_candidates") or []) + (qc_after.get("watchlist_candidates") or [])
    close_only_after = sum(1 for c in cand_after if c.get("price_basis") == "close_series")
    print(
        f"重算后统计: total_qualified={qc_after.get('total_qualified_count')}, "
        f"pivots={qc_after.get('tier0_pivot_ready_count')}, "
        f"watchlist={qc_after.get('tier1_watchlist_count')}, "
        f"close_only_in_qual={close_only_after}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
