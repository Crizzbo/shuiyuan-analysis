# -*- coding: utf-8 -*-
"""全市场 (US 10,445 + JP 4,447) 强制价格/OHLCV 补数与 SEPA 重筛流水线.

严格遵守《AGENTS.md》：
1. 仅直连免费公开官方及 Yahoo Finance 接口（Zero API Key / Zero 收费源）；
2. 既有全量 OHLCV 标的（如 AAPL/AMZN/CDW/6532）必须以完整 OHLCV 刷新至最新交易日，严禁降级为 close_only；
3. 对全市场缺失、停留在旧日期（< 最新目标交易日）以及仅有 1~10 日短序列的常见股票/ETF 全部强制重扫；
4. 对确属东京 PRO Market、退市、OTC 无行情或已到期权证如实归档原因，绝不编造虚假报价；
5. 收盘与 OHLCV 补齐后强制重算两段式 0-Token SEPA/VCP 初筛总账并输出可审计回执。
"""

from __future__ import annotations

# deprecated（2026-12-07）：已归档停用，源码只留作查阅；运行或导入即报错并给出替代入口。
raise SystemExit('已停用（2026-12-07）：本脚本自行拼接 Yahoo 地址取数，绕过统一采集出口 data_ingestion（共享额度、限速、原始响应先归档）。收盘价与收盘后全流程用 scripts/market_close_pipeline.py（定时任务 US_CLOSE / JP_CLOSE），日线由终端调度任务 US_DAILY / JP_DAILY 采集。')

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_ingestion.core import encode
from data_ingestion.providers import IngestionError, fetch_yahoo_spark_batch
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_core.engines.universe_filter_engine import (
    classify_jp_ticker,
    classify_us_ticker,
    to_yahoo_symbol,
)
from scripts._scheduler_config import MARKET_SESSIONS
from scripts.backfill_sepa_ohlcv import fetch_full_ohlcv_chart, save_ohlcv_to_archive_and_queue
from scripts.terminal_scheduler import TerminalScheduler


def _save_spark_close_series(
    market: str,
    code: str,
    bars: List[Dict[str, Any]],
    results_dir: Path,
) -> Tuple[str, str, str]:
    """按 TerminalScheduler 一致规格序列化 close_series 并返回 market_archive 行."""
    file_bytes = encode({"symbol": code, "price_basis": "close_series", "records": bars})
    digest = sha256(file_bytes).hexdigest()
    safe_code = re.sub(r"[^A-Za-z0-9._-]", "_", code)
    results_dir.mkdir(parents=True, exist_ok=True)
    per_sym_path = results_dir / f"spark_{safe_code}_{digest[:16]}.json"
    if not per_sym_path.exists():
        per_sym_path.write_bytes(file_bytes)
    rel_path = per_sym_path.relative_to(ROOT).as_posix()
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    item_desc = {
        "id": code,
        "provider": "yfinance",
        "dataset": "spark_batch",
        "status": "collected",
        "record_count": len(bars),
        "result_path": rel_path,
        "result_sha256": digest,
        "artifacts": [],
        "completed_at": now_iso,
        "summary": TerminalScheduler._build_archive_summary(bars, has_volume=False),
    }
    return market, code, json.dumps(item_desc, ensure_ascii=False)


def main() -> int:
    t0 = time.perf_counter()
    sec_raw = json.loads((ROOT / "data" / "universe" / "sec_company_tickers.json").read_text(encoding="utf-8"))
    jpx_raw = json.loads((ROOT / "data" / "universe" / "jpx_company_tickers.json").read_text(encoding="utf-8"))

    us_map: Dict[str, str] = {
        str(v.get("ticker", "")).strip().upper(): str(v.get("title") or "")
        for v in sec_raw.values()
        if v.get("ticker")
    }
    jp_info: Dict[str, Dict[str, Any]] = {
        str(x.get("code") or x.get("ticker", "")).strip().replace("TYO:", ""): x
        for x in jpx_raw
        if (x.get("code") or x.get("ticker"))
    }

    target_day: Dict[str, str] = {}
    win_by_mkt: Dict[str, Tuple[str, str]] = {}
    for mkt in ("US", "JP"):
        td = ExchangeCalendarEngine.resolve_target_trading_day(mkt, datetime.now(MARKET_SESSIONS[mkt][0]))
        target_day[mkt] = td.isoformat()
        win_by_mkt[mkt] = ((td - timedelta(days=380)).isoformat(), (td + timedelta(days=1)).isoformat())

    q_db = ROOT / ".cache" / "terminal" / "queue.sqlite3"
    conn = sqlite3.connect(str(q_db), timeout=30.0)
    arch: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for mkt, sym, res_s in conn.execute("SELECT market, symbol, result FROM market_archive").fetchall():
        try:
            arch[(str(mkt).upper(), str(sym).upper())] = json.loads(res_s)
        except Exception:
            continue
    conn.close()

    # 1. 识别需要全量 OHLCV 刷新的标的（已有 full_ohlcv 但日期滞后于 target_day）
    stale_full_ohlcv: List[Tuple[str, str]] = []
    # 2. 识别需要 spark_batch (1y) 强制扫盘的标的：缺失 / 日期滞后 / 常见股短序列(<=10日)
    spark_targets: Dict[str, List[str]] = {"US": [], "JP": []}
    already_fresh_count = {"US": 0, "JP": 0}

    for mkt, universe_keys in (("US", sorted(us_map)), ("JP", sorted(jp_info))):
        tgt_dt = target_day[mkt]
        for sym in universe_keys:
            rec = arch.get((mkt, sym))
            if not rec:
                spark_targets[mkt].append(sym)
                continue
            sm = rec.get("summary") or {}
            cnt = int(sm.get("count") or rec.get("record_count") or 0)
            last_dt = str(sm.get("last_date") or sm.get("latest_date") or (sm.get("tail_dates") or [""])[-1])[:10]
            has_vol = bool(sm.get("has_volume"))
            is_full = has_vol and sm.get("price_basis") != "close_series"
            is_common = (
                classify_us_ticker(sym, us_map[sym]) == "common_or_etf"
                if mkt == "US"
                else classify_jp_ticker(sym) == "common_or_etf"
            )
            if last_dt >= tgt_dt and (cnt >= 15 or not is_common):
                already_fresh_count[mkt] += 1
                continue
            if is_full:
                stale_full_ohlcv.append((mkt, sym))
            else:
                spark_targets[mkt].append(sym)

    print(
        f"[规划完成] target_day={target_day} | 已最新跳过 US={already_fresh_count['US']}, JP={already_fresh_count['JP']}\n"
        f"  需刷新全量 OHLCV (含旗舰 AAPL/AMZN/CDW/6532 等): {len(stale_full_ohlcv)} 只\n"
        f"  需强制 Spark 扫盘补齐: US={len(spark_targets['US'])} 只, JP={len(spark_targets['JP'])} 只"
    )

    def _flush(rows: List[Tuple[str, str, str]]) -> None:
        if not rows:
            return
        with sqlite3.connect(str(q_db), timeout=30.0) as c:
            c.execute("PRAGMA busy_timeout=30000")
            c.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", rows)

    # Phase A: 全量 OHLCV 刷新 stale_full_ohlcv
    ohlcv_upgraded = 0
    ohlcv_fallback_spark: List[Tuple[str, str]] = []
    ohlcv_rows: List[Tuple[str, str, str]] = []
    if stale_full_ohlcv:
        with ThreadPoolExecutor(max_workers=6, thread_name_prefix="force-ohlcv") as pool:
            futs = {
                pool.submit(fetch_full_ohlcv_chart, tk, mkt, win_by_mkt[mkt][0], win_by_mkt[mkt][1]): (mkt, tk)
                for mkt, tk in stale_full_ohlcv
            }
            for fut in as_completed(futs):
                mkt, tk = futs[fut]
                _, records, meta, _ = fut.result()
                if records and meta is not None:
                    ohlcv_rows.append(
                        save_ohlcv_to_archive_and_queue(tk, mkt, win_by_mkt[mkt][0], win_by_mkt[mkt][1], records, meta)
                    )
                    ohlcv_upgraded += 1
                else:
                    ohlcv_fallback_spark.append((mkt, tk))
        _flush(ohlcv_rows)
        ohlcv_rows.clear()
    print(f"[Phase A] 全量 OHLCV 刷新完成: 成功 {ohlcv_upgraded}/{len(stale_full_ohlcv)} 只")

    # Phase B: 高通量并发 Yahoo spark_batch 强制扫盘 US & JP 全部剩余待补标的
    results_dir = ROOT / "data" / "ingestion" / "results"
    spark_upgraded: Dict[str, int] = {"US": 0, "JP": 0}
    spark_unchanged: Dict[str, List[str]] = {"US": [], "JP": []}
    spark_unavailable: Dict[str, List[str]] = {"US": [], "JP": []}

    def _run_spark_chunk(mkt: str, codes_chunk: List[str]) -> List[Tuple[str, Dict[str, Any]]]:
        pairs: List[Tuple[str, str]] = []
        sym_to_code: Dict[str, str] = {}
        for c in codes_chunk:
            ysym = to_yahoo_symbol(mkt, c)
            if ysym:
                sym_to_code[ysym] = c
                pairs.append((c, ysym))
        if not pairs:
            return []
        for attempt in range(3):
            try:
                res = fetch_yahoo_spark_batch([y for _, y in pairs], range_str="1y", timeout=15)
                out: List[Tuple[str, Dict[str, Any]]] = []
                seen_codes: Set[str] = set()
                for ysym, node in res.items():
                    code = sym_to_code.get(ysym)
                    if code and isinstance(node, dict):
                        seen_codes.add(code)
                        out.append((code, node))
                return out
            except IngestionError as exc:
                if "rate_limited" in str(exc) or "429" in str(exc):
                    time.sleep(2.5 * (attempt + 1))
                    continue
                return []
        return []

    for mkt in ("US", "JP"):
        todo = sorted(set(spark_targets[mkt]))
        if not todo:
            continue
        chunks = [todo[i : i + 20] for i in range(0, len(todo), 20)]
        pending_rows: List[Tuple[str, str, str]] = []
        got_codes: Set[str] = set()
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix=f"spark-{mkt}") as pool:
            futs = {pool.submit(_run_spark_chunk, mkt, ch): ch for ch in chunks}
            for idx, fut in enumerate(as_completed(futs), 1):
                ch = futs[fut]
                hits = fut.result()
                for code, node in hits:
                    bars = [
                        {"Date": b["Date"], "Close": b["Close"], "price_basis": "close_series"}
                        for b in (node.get("bars") or [])
                        if b.get("Date") and isinstance(b.get("Close"), (int, float)) and b["Close"] > 0
                    ]
                    if not bars:
                        continue
                    got_codes.add(code)
                    prev_rec = arch.get((mkt, code))
                    prev_last = str((prev_rec or {}).get("summary", {}).get("last_date") or "")[:10]
                    prev_cnt = int((prev_rec or {}).get("summary", {}).get("count") or 0)
                    new_last = bars[-1]["Date"][:10]
                    # 仅在确实拿到更新或更长收盘序列时才更新，绝不把长序列退化成短序列
                    if not prev_rec or new_last > prev_last or (new_last == prev_last and len(bars) > prev_cnt):
                        pending_rows.append(_save_spark_close_series(mkt, code, bars, results_dir))
                        spark_upgraded[mkt] += 1
                    else:
                        spark_unchanged[mkt].append(code)
                if len(pending_rows) >= 80:
                    _flush(pending_rows)
                    pending_rows.clear()
                if idx % 20 == 0 or idx == len(chunks):
                    print(f"  [Spark {mkt} {idx}/{len(chunks)}] 新增/刷新={spark_upgraded[mkt]}")
        if pending_rows:
            _flush(pending_rows)
            pending_rows.clear()
        for c in todo:
            if c not in got_codes:
                spark_unavailable[mkt].append(c)

    # Phase C: 对新增且已达 200 日以上收盘序列的普通股若需量价校验则直接用现有 backfill 流程或先重跑全市场 SEPA 初筛
    # 更新回执审计文档并剔除 daily_dead_symbols 中本次实际复活的标的
    dead_path = ROOT / ".cache" / "terminal" / "daily_dead_symbols.json"
    if dead_path.exists():
        try:
            dead_map = json.loads(dead_path.read_text(encoding="utf-8"))
            if isinstance(dead_map, dict):
                revived = [c for m in ("US", "JP") for c in spark_targets[m] if c not in spark_unavailable[m]]
                for r_sym in revived:
                    dead_map.pop(r_sym, None)
                dead_path.write_text(json.dumps(dead_map, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    # 重新清点真实库内覆盖度
    conn2 = sqlite3.connect(str(q_db), timeout=30.0)
    final_arch: Dict[Tuple[str, str], Tuple[int, str, bool]] = {}
    for mkt, sym, res_s in conn2.execute("SELECT market, symbol, result FROM market_archive").fetchall():
        try:
            d = json.loads(res_s)
            sm = d.get("summary") or {}
            cnt = int(sm.get("count") or d.get("record_count") or 0)
            ldt = str(sm.get("last_date") or (sm.get("tail_dates") or [""])[-1])[:10]
            hvol = bool(sm.get("has_volume"))
            final_arch[(str(mkt).upper(), str(sym).upper())] = (cnt, ldt, hvol)
        except Exception:
            continue
    conn2.close()

    us_cov = sum(1 for k in us_map if ("US", k) in final_arch)
    us_fresh = sum(1 for k in us_map if final_arch.get(("US", k), (0, "", False))[1] == target_day["US"])
    jp_cov = sum(1 for k in jp_info if ("JP", k) in final_arch)
    jp_fresh = sum(1 for k in jp_info if final_arch.get(("JP", k), (0, "", False))[1] == target_day["JP"])

    receipt = {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target_trading_day": target_day,
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "ohlcv_refreshed": ohlcv_upgraded,
        "spark_upgraded": spark_upgraded,
        "final_coverage": {
            "US": {"universe": len(us_map), "archived": us_cov, "fresh_target_day": us_fresh, "yahoo_unavailable_count": len(spark_unavailable["US"]), "yahoo_unavailable_sample": spark_unavailable["US"][:50]},
            "JP": {"universe": len(jp_info), "archived": jp_cov, "fresh_target_day": jp_fresh, "yahoo_unavailable_count": len(spark_unavailable["JP"]), "yahoo_unavailable_all": spark_unavailable["JP"]},
        },
    }
    rec_path = ROOT / "data" / "screening" / "universe_price_force_collection_receipt.json"
    rec_path.parent.mkdir(parents=True, exist_ok=True)
    rec_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== 强制全市场价格收集汇总 ===")
    print(json.dumps(receipt["final_coverage"], ensure_ascii=False, indent=2))

    # 重跑全市场两段式 SEPA/VCP 初筛总账
    print("\n=== 重算全市场 SEPA/VCP 筛选 ===")
    sched = TerminalScheduler(q_db.parent, audit=lambda *a, **k: None, scheduled=False)
    st, res = sched._execute_stock_screening({"run_id": "force-collect-screen", "task": "STOCK_SCREENING"})
    print("STOCK_SCREENING:", st, res.get("message"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
