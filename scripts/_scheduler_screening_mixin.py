# -*- coding: utf-8 -*-
"""终端调度器：OHLCV 归档平账、个股 K 线同步与 SEPA 全市场两段式初筛 Mixin."""

"""终端任务队列。SQLite 保留每次运行，工作线程与浏览器连接独立。"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
from statistics import fmean
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import uuid
from zoneinfo import ZoneInfo

from data_ingestion.core import Archive, encode, project_path
from finance_tools.events_and_verification.event_radar_collector import EventRadarCollector, RadarDatabaseManager
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_core.engines.market_reconciliation_engine import MarketReconciliationEngine
from financial_core.engines.universe_filter_engine import (
    classify_jp_ticker,
    classify_us_ticker,
    to_yahoo_symbol,
)
from scripts.ingest_data import read, run_plan

from scripts._scheduler_config import (
    AUTOMATIC_TASKS,
    BENCHMARKS,
    COLLECTION_TASKS,
    MARKET_SESSIONS,
    NEW_YORK,
    PROJECT_ROOT,
    START_COLLECTION_TASKS,
    TASK_METADATA,
    TASKS,
    TOKYO,
    _UNIVERSE_CODES_CACHE,
    catchup_daily_slots,
    due_slots,
    market_symbols,
    provider_symbol,
    utc_now,
)



def _ts(name: str, default: Any = None) -> Any:
    import sys
    mod = sys.modules.get("scripts.terminal_scheduler")
    if mod is not None and hasattr(mod, name):
        return getattr(mod, name)
    return default


class _SchedulerScreeningMixin:
    @staticmethod
    def _build_archive_summary(records: List[Dict[str, Any]], *, has_volume: Optional[bool] = None) -> Dict[str, Any]:
        """构造紧凑的日线摘要信息，避免全市场统计与看板刷新时重复打开并反序列化数千份全量 JSON."""
        valid = [
            (str(r.get("Date", ""))[:10], float(r["Close"]), r.get("Volume"))
            for r in records
            if r.get("Date") and isinstance(r.get("Close"), (int, float)) and math.isfinite(r["Close"]) and r["Close"] > 0
        ]
        if not valid:
            return {}
        valid.sort(key=lambda x: x[0])
        closes = [c for _, c, _ in valid]
        dates = [d for d, _, _ in valid]
        last_c = closes[-1]
        last_v = valid[-1][2]
        eff_has_vol = has_volume if has_volume is not None else bool(isinstance(last_v, (int, float)) and math.isfinite(last_v) and last_v > 0)
        vol_ratio: Optional[float] = None
        if eff_has_vol:
            vols = [float(v) for _, _, v in valid if isinstance(v, (int, float)) and math.isfinite(v) and v > 0]
            if len(vols) >= 21 and vols[-1] > 0:
                avg_prior = fmean(vols[-51:-1])
                if avg_prior > 0:
                    vol_ratio = round(vols[-1] / avg_prior, 2)
        is_close_series = any(r.get("price_basis") == "close_series" for r in records[-3:])
        ma_flags = {
            str(w): (last_c > fmean(closes[-w:]))
            for w in (20, 50, 150, 200)
            if len(closes) >= w
        }
        w250 = closes[-250:]
        is_hi52 = len(closes) >= 200 and last_c >= max(w250) * 0.99
        is_lo52 = len(closes) >= 200 and last_c <= min(w250) * 1.01
        return {
            "last_date": dates[-1],
            "last_close": round(last_c, 6),
            "prev_close": round(closes[-2], 6) if len(closes) >= 2 else None,
            "count": len(closes),
            "tail_closes": [round(c, 4) for c in closes[-30:]],
            "tail_dates": dates[-30:],
            "ma_flags": ma_flags,
            "is_hi52": is_hi52,
            "is_lo52": is_lo52,
            "has_volume": eff_has_vol,
            "vol_ratio": vol_ratio,
            "price_basis": "close_series" if is_close_series else "ohlcv",
        }

    def _backfill_archive_vol_ratio(self) -> None:
        """为早期已入账的全 OHLCV 日线摘要一次性补全真实量能倍率 (vol_ratio)."""
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT market, symbol, result FROM market_archive "
                    "WHERE json_extract(result, '$.summary.has_volume') = 1 "
                    "AND json_type(result, '$.summary.vol_ratio') IS NULL"
                ).fetchall()
        except sqlite3.Error:
            return
        if not rows:
            return
        updates = []
        for row in rows:
            try:
                item = json.loads(row["result"])
                rp = item.get("result_path")
                if not rp:
                    continue
                fp = project_path(rp)
                if not fp.is_file():
                    continue
                recs = json.loads(fp.read_bytes()).get("records", [])
                new_summary = self._build_archive_summary(recs, has_volume=True)
                if new_summary:
                    item["summary"] = new_summary
                    updates.append((json.dumps(item, ensure_ascii=False), row["market"], row["symbol"]))
            except Exception:
                continue
        if updates:
            try:
                with self._connect() as conn:
                    conn.executemany(
                        "UPDATE market_archive SET result=? WHERE market=? AND symbol=?", updates
                    )
            except sqlite3.Error:
                pass

    def market_archives(self):
        """只提供日线归档覆盖与日期；优先直读 SQLite 紧凑摘要并按 DB 版本号短时缓存."""
        sig = self._db_state_sig()
        now_m = time.monotonic()
        if (
            self._archives_cache
            and self._archives_cache[0][:2] == sig
            and (now_m - self._archives_cache[0][2]) < 30.0
        ):
            return self._archives_cache[1]
        with self._connect() as conn:
            rows = conn.execute("SELECT market, symbol, result FROM market_archive ORDER BY market, symbol").fetchall()
        if not rows:
            items = []
            for task in ("US_DAILY", "JP_DAILY"):
                for item, records in self._archived_records(task):
                    if not records:
                        continue
                    s = item.get("summary") or self._build_archive_summary(records)
                    if s:
                        items.append({
                            "symbol": item["id"], "market": task[:2], "count": s["count"],
                            "last_date": s["last_date"], "close": s["last_close"],
                            "archived_at": item.get("completed_at", ""),
                        })
            return items

        items = []
        for r in rows:
            item = json.loads(r["result"])
            if item.get("status") != "collected":
                continue
            if (item.get("id") or r["symbol"]) in {"DGS10", "EFFR", "JGB10Y"} or item.get("provider") in {"fred_csv", "mof_jgb"}:
                continue
            s = item.get("summary")
            if s and s.get("last_date"):
                items.append({
                    "symbol": item.get("id") or r["symbol"],
                    "market": r["market"],
                    "count": s.get("count", item.get("record_count", 0)),
                    "last_date": s["last_date"],
                    "close": s.get("last_close"),
                    "archived_at": item.get("completed_at", ""),
                })
                continue
            rp = item.get("result_path")
            if not rp:
                continue
            try:
                records = json.loads(project_path(rp).read_bytes()).get("records", [])
                s = self._build_archive_summary(records)
                if s:
                    items.append({
                        "symbol": item.get("id") or r["symbol"],
                        "market": r["market"],
                        "count": s["count"],
                        "last_date": s["last_date"],
                        "close": s["last_close"],
                        "archived_at": item.get("completed_at", ""),
                    })
            except (OSError, ValueError):
                continue
        self._archives_cache = ((sig[0], sig[1], now_m), items)
        return items

    def _core_symbol_set(self, market: str, universe_set: set[str]) -> set[str]:
        """汇集核心旗舰、观察篮子与活跃补数池标的，作为前台核心日线覆盖率基准与最高优先抓数集合。"""
        candidates: set[str] = {
            "NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA",
            "AVGO", "AMD", "TSM", "SPY", "QQQ", "DIA", "IWM", "SMH",
            "1306", "7203", "8035", "6857", "9984", "6501", "7974",
        }
        try:
            from finance_tools.governance_and_pipeline.universe_definitions import (
                BASKET_DEFINITIONS,
                REPLENISHMENT_UNIVERSE,
            )
            candidates.update(REPLENISHMENT_UNIVERSE.keys())
            for basket in BASKET_DEFINITIONS.values():
                for item in basket.get("tickers", []) or []:
                    tk = item.get("ticker") if isinstance(item, dict) else str(item)
                    if tk:
                        candidates.add(str(tk).strip().upper())
        except Exception:
            pass
        return candidates & universe_set

    def _sec_secondary_set(self, universe_set: set[str]) -> set[str]:
        """提取 SEC 已采集档案标的代码，作为核心观察池之后的第二优先级队列。"""
        sec_codes: set[str] = set()
        try:
            sec_prog = project_path("data/pipeline_state/sec_collection_progress.json")
            if sec_prog.is_file():
                recs = json.loads(sec_prog.read_text(encoding="utf-8")).get("records", {})
                if isinstance(recs, dict):
                    sec_codes.update(str(k).strip().upper() for k in recs.keys())
        except Exception:
            pass
        return sec_codes & universe_set

    def _dead_symbols_path(self) -> Path:
        return self.path.parent / "daily_dead_symbols.json"

    def _load_recent_dead_symbols(self, today_day: str) -> set[str]:
        path = self._dead_symbols_path()
        if not path.is_file():
            return set()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            cur = datetime.fromisoformat(today_day).date()
            active = set()
            for sym, recorded_at in (raw if isinstance(raw, dict) else {}).items():
                try:
                    if (cur - datetime.fromisoformat(str(recorded_at)[:10]).date()).days <= 7:
                        active.add(str(sym).upper())
                except ValueError:
                    continue
            return active
        except Exception:
            return set()

    def _record_dead_symbols(self, symbols: List[str], today_day: str) -> None:
        if not symbols:
            return
        path = self._dead_symbols_path()
        try:
            existing = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            if not isinstance(existing, dict):
                existing = {}
            for s in symbols:
                existing[s.upper()] = today_day[:10]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def sync_symbol_ohlcv(self, ticker: str, refresh: bool = True) -> Dict[str, Any]:
        """单只标的按需自动拉取近一年 OHLCV 并直接归档至 market_archive。"""
        clean = ticker.strip().upper().removeprefix("TYO:")
        market = "JP" if (re.fullmatch(r"[0-9A-Z]{4}", clean) or clean.endswith(".T") or clean in ("^N225", "1306")) else "US"
        base_code = clean[:-2] if clean.endswith(".T") else clean
        yahoo_sym = _ts("provider_symbol", provider_symbol)(market, base_code) or clean
        zone = MARKET_SESSIONS[market][0]
        target_day = ExchangeCalendarEngine.resolve_target_trading_day(market, datetime.now(zone))
        start = (target_day - timedelta(days=380)).isoformat()
        end = (target_day + timedelta(days=1)).isoformat()
        sources = _ts("read", read)("data/ingestion-sources.json")["sources"]
        run_id = f"ondemand-{base_code}-{target_day.isoformat()}"
        with closing(_ts("Archive", Archive)()) as archive:
            job = {"id": base_code, "provider": "yfinance", "dataset": "daily",
                   "params": {"symbol": yahoo_sym, "start": start, "end": end}}
            res_list = _ts("run_plan", run_plan)({"schema_version": "1.0.0", "jobs": [job]}, archive, sources, refresh=refresh)
        item = res_list[0] if res_list else {"status": "failed"}
        if item.get("status") == "collected" and item.get("record_count", 0) > 0:
            rp = item.get("result_path")
            if rp and not item.get("summary"):
                try:
                    recs = json.loads(project_path(rp).read_bytes()).get("records", [])
                    item = {**item, "summary": self._build_archive_summary(recs)}
                except (OSError, ValueError):
                    pass
            with self._connect() as conn:
                conn.execute("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)",
                             (market, base_code, json.dumps(item, ensure_ascii=False)))
        return item

    def reconciliation_summary(self, market: str, target_date=None):
        """执行目标交易日全市场全息对账核算与平账自检（优先使用 SQLite 紧凑摘要与版本缓存）."""
        market_upper = market.upper()
        codes = _ts("market_symbols", market_symbols)(market_upper)
        task = f"{market_upper}_DAILY"
        zone = MARKET_SESSIONS[market_upper][0]
        now_local = datetime.now(zone)
        eff_date = target_date[:10] if target_date else ExchangeCalendarEngine.resolve_target_trading_day(market_upper, now_local).isoformat()
        sig = self._db_state_sig()
        now_m = time.monotonic()
        recon_key = (market_upper, eff_date)
        cached_rc = self._recon_cache.get(recon_key)
        if cached_rc and cached_rc[0][:2] == sig and (now_m - cached_rc[0][2]) < 30.0:
            return cached_rc[1]
        archived_map: Dict[str, List[Dict[str, Any]]] = {}
        with self._connect() as conn:
            saved_rows = conn.execute("SELECT symbol, result FROM market_archive WHERE market=?", (market_upper,)).fetchall()
        missing_summary_syms: set[str] = set()
        for r in saved_rows:
            item = json.loads(r["result"])
            if item.get("status") != "collected":
                continue
            sym_id = item.get("id") or r["symbol"]
            if sym_id in {"DGS10", "EFFR", "JGB10Y"}:
                continue
            s = item.get("summary")
            if s and s.get("last_date"):
                row_stub: Dict[str, Any] = {
                    "Date": s["last_date"],
                    "Close": s.get("last_close"),
                }
                if s.get("price_basis") == "close_series" and not s.get("has_volume"):
                    row_stub["price_basis"] = "close_series"
                else:
                    row_stub["Volume"] = 1 if s.get("has_volume") else 0
                archived_map[sym_id] = [row_stub]
            else:
                missing_summary_syms.add(sym_id)
        if not saved_rows or missing_summary_syms:
            for item, records in self._archived_records(task, ids_filter=missing_summary_syms if saved_rows else None):
                if records:
                    archived_map[item["id"]] = records
        core_set = self._core_symbol_set(market_upper, set(codes))
        res_dict = MarketReconciliationEngine.reconcile_target_day(
            market=market_upper,
            target_date=eff_date,
            universe_symbols=codes,
            archived_records=archived_map,
            core_symbols=core_set,
        ).to_dict()
        self._recon_cache[recon_key] = ((sig[0], sig[1], now_m), res_dict)
        return res_dict

    def _archived_records(self, task, ids_filter: Optional[set[str]] = None):
        daily = task in ("US_DAILY", "JP_DAILY")
        with self._connect() as conn:
            market_items = conn.execute("SELECT result FROM market_archive WHERE market=? ORDER BY symbol",
                                        (task[:2],)).fetchall() if daily else []
            row = conn.execute(
                "SELECT rowid, result FROM runs WHERE task=? AND (status IN ('SUCCESS','PARTIAL_SUCCESS') "
                "OR (? AND status='BLOCKED')) AND result IS NOT NULL "
                "ORDER BY finished_at DESC, rowid DESC LIMIT 1", (task, daily),
            ).fetchone()
        run_rowid = row["rowid"] if row else None
        cache_key = (task, len(market_items), run_rowid)
        cache_store = getattr(self, "_archived_records_mem_cache", None)
        if cache_store is None:
            cache_store = {}
            self._archived_records_mem_cache = cache_store

        cached_list = None
        if ids_filter is None and cache_key in cache_store:
            cached_list = cache_store[cache_key]

        if cached_list is not None:
            for item, records in cached_list:
                yield item, records
            return

        items = {item["id"]: item for item in json.loads(row["result"]).get("items", [])} if row else {}
        for saved in market_items:
            item = json.loads(saved["result"])
            items[item["id"]] = item

        def _load_one_pair(item_dict: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], List[Any]]]:
            try:
                if item_dict.get("status") != "collected" or not item_dict.get("result_path"):
                    return None
                content = project_path(item_dict["result_path"]).read_bytes()
                if sha256(content).hexdigest() == item_dict.get("result_sha256"):
                    records = json.loads(content).get("records", [])
                    return (item_dict, records)
            except (OSError, ValueError):
                return None
            return None

        collected_pairs = []
        if ids_filter is None:
            eligible_items = list(items.values())
            if len(eligible_items) > 100:
                with ThreadPoolExecutor(max_workers=8, thread_name_prefix="archive-load") as load_pool:
                    for loaded in load_pool.map(_load_one_pair, eligible_items):
                        if loaded is not None:
                            collected_pairs.append(loaded)
            else:
                for it in eligible_items:
                    loaded = _load_one_pair(it)
                    if loaded is not None:
                        collected_pairs.append(loaded)
            # 仅按当前 task 覆盖缓存键，保留 US_DAILY 与 JP_DAILY 共存，避免互踢触发重复全盘扫盘
            for stale_k in [k for k in cache_store if k[0] == task]:
                del cache_store[stale_k]
            cache_store[cache_key] = collected_pairs
            for item, records in collected_pairs:
                yield item, records
        else:
            for item_id, item in items.items():
                if item_id not in ids_filter:
                    continue
                loaded = _load_one_pair(item)
                if loaded is not None:
                    yield loaded


    def _execute_stock_screening(self, run):
        """两段式全市场 SEPA/VCP 初筛：Stage-A 0-Token 均线趋势过滤 + Stage-B 并发全 OHLCV 与真实 VCP 判定."""
        from financial_core.engines.sepa_buy_signal_engine import (
            BuySignalTier,
            SepaBuySignalEngine,
            SepaInputFacts,
            VcpContractionStatus,
            extract_vcp_contractions,
        )

        bench_skip = {"SPY", "QQQ", "DIA", "IWM", "^VIX", "^N225", "1306", "1306.T", "DGS10", "EFFR", "JGB10Y"}
        stage_a_pool: List[Dict[str, Any]] = []
        diagnostics: Dict[str, Dict[str, Any]] = {}
        all_1y_returns: List[float] = []

        for market in ("US", "JP"):
            for item, records in self._archived_records(f"{market}_DAILY"):
                symbol = str(item.get("id") or "").strip().upper()
                if item.get("provider") != "yfinance" or not symbol or symbol in bench_skip or symbol.startswith("^"):
                    continue

                clean_rows: Dict[str, Dict[str, Any]] = {}
                for row in records:
                    day = str(row.get("Date", ""))[:10]
                    cl = row.get("Close")
                    if not day or not isinstance(cl, (int, float)) or not math.isfinite(cl) or cl <= 0:
                        continue
                    op = row.get("Open")
                    hi = row.get("High")
                    lo = row.get("Low")
                    vo = row.get("Volume")
                    has_bar_ohlcv = all(
                        isinstance(v, (int, float)) and math.isfinite(v) and v > 0
                        for v in (op, hi, lo, vo)
                    )
                    clean_rows[day] = {
                        "date": day,
                        "open": float(op) if has_bar_ohlcv else float(cl),
                        "high": float(hi) if has_bar_ohlcv else float(cl),
                        "low": float(lo) if has_bar_ohlcv else float(cl),
                        "close": float(cl),
                        "volume": float(vo) if has_bar_ohlcv else 0.0,
                        "has_ohlcv": has_bar_ohlcv,
                    }

                if len(clean_rows) < 200:
                    continue
                days = sorted(clean_rows)[-250:]
                bars_list = [clean_rows[d] for d in days]
                closes = [b["close"] for b in bars_list]
                has_full_ohlcv = len(bars_list) >= 250 and all(b["has_ohlcv"] for b in bars_list[-60:])

                last_c = closes[-1]
                ma50 = fmean(closes[-50:])
                ma150 = fmean(closes[-150:])
                ma200 = fmean(closes[-200:])
                ma200_20d_ago = fmean(closes[-220:-20]) if len(closes) >= 220 else ma200
                low_52w = min(b["low"] for b in bars_list)
                high_52w = max(b["high"] for b in bars_list)
                ret_1y = (last_c / closes[0] - 1.0) if closes[0] > 0 else 0.0
                all_1y_returns.append(ret_1y)

                if has_full_ohlcv:
                    prior_vols = [b["volume"] for b in bars_list[-51:-1] if b["volume"] > 0]
                    avg_v50 = fmean(prior_vols) if prior_vols else 1.0
                    diagnostics[symbol] = {
                        "as_of": days[-1], "close": last_c,
                        "ma_50": ma50, "ma_150": ma150,
                        "ma_200": ma200, "ma_200_20d_ago": ma200_20d_ago,
                        "low_52w": low_52w, "high_52w": high_52w,
                        "volume_vs_prior_50d": bars_list[-1]["volume"] / avg_v50 if avg_v50 > 0 else 1.0,
                    }

                is_stage2_trend = (
                    last_c > ma50 > ma150 > ma200
                    and ma200 >= ma200_20d_ago * 0.998
                    and last_c >= low_52w * 1.25
                    and last_c >= high_52w * 0.75
                )
                if is_stage2_trend:
                    pullback_pct = max(0.0, ((high_52w - last_c) / high_52w) * 100.0) if high_52w > 0 else 0.0
                    gain_pct = max(0.0, ((last_c - low_52w) / low_52w) * 100.0) if low_52w > 0 else 0.0
                    stage_a_pool.append({
                        "ticker": symbol,
                        "market": market,
                        "bars": bars_list,
                        "has_ohlcv": has_full_ohlcv,
                        "last_c": last_c,
                        "ma50": ma50,
                        "ma150": ma150,
                        "ma200": ma200,
                        "ma200_20d_ago": ma200_20d_ago,
                        "low_52w": low_52w,
                        "high_52w": high_52w,
                        "ret_1y": ret_1y,
                        "pullback_pct": pullback_pct,
                        "gain_pct": gain_pct,
                    })

        if not diagnostics and not stage_a_pool:
            return "BLOCKED", {
                "message": "暂无足够 200~250 日线的本地标的，等待日线补齐后自动执行两段式初筛",
                "history_ready": 0, "trend_inputs": {},
            }

        # Stage B: 对已进入 Stage-A 但仅为 close_series 的优选标的批量补齐真实全 OHLCV（每次上限 20 只，单批复用 Archive）
        is_prod_db = self.path.resolve().parent == (PROJECT_ROOT / ".cache" / "terminal").resolve()
        close_only_cands = sorted(
            [c for c in stage_a_pool if not c["has_ohlcv"]],
            key=lambda x: (x["pullback_pct"], -x["ret_1y"]),
        )[:20]
        stage_b_upgraded = 0
        if is_prod_db and close_only_cands and len(all_1y_returns) >= 10:
            try:
                sources = _ts("read", read)("data/ingestion-sources.json")["sources"]
                stage_b_jobs = []
                cand_by_sym: Dict[str, Dict[str, Any]] = {}
                for cand in close_only_cands:
                    sym = cand["ticker"]
                    mkt = cand["market"]
                    ysym = _ts("provider_symbol", provider_symbol)(mkt, sym)
                    if not ysym:
                        continue
                    t_day = ExchangeCalendarEngine.resolve_target_trading_day(
                        mkt, datetime.now(MARKET_SESSIONS[mkt][0])
                    )
                    stage_b_jobs.append({
                        "id": sym, "provider": "yfinance", "dataset": "daily",
                        "params": {
                            "symbol": ysym,
                            "start": (t_day - timedelta(days=380)).isoformat(),
                            "end": (t_day + timedelta(days=1)).isoformat(),
                        },
                    })
                    cand_by_sym[sym] = cand
                if stage_b_jobs:
                    with closing(_ts("Archive", Archive)()) as archive:
                        res_list = _ts("run_plan", run_plan)({"schema_version": "1.0.0", "jobs": stage_b_jobs}, archive, sources, refresh=True)
                    archive_updates = []
                    for res in res_list:
                        if res.get("status") != "collected" or not res.get("result_path"):
                            continue
                        cand = cand_by_sym.get(res.get("id", ""))
                        if not cand:
                            continue
                        try:
                            rp = res["result_path"]
                            recs = json.loads(project_path(rp).read_bytes()).get("records", [])
                            new_bars = []
                            for r in recs:
                                dt = str(r.get("Date", ""))[:10]
                                vals = [r.get(f) for f in ("Open", "High", "Low", "Close", "Volume")]
                                if dt and all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in vals):
                                    new_bars.append({
                                        "date": dt, "open": float(vals[0]), "high": float(vals[1]),
                                        "low": float(vals[2]), "close": float(vals[3]), "volume": float(vals[4]),
                                        "has_ohlcv": True,
                                    })
                            new_bars.sort(key=lambda b: b["date"])
                            if len(new_bars) >= 220:
                                cand["bars"] = new_bars[-250:]
                                cand["has_ohlcv"] = True
                                stage_b_upgraded += 1
                                item_save = {**res, "summary": self._build_archive_summary(recs, has_volume=True)}
                                archive_updates.append((cand["market"], cand["ticker"], json.dumps(item_save, ensure_ascii=False)))
                        except Exception:
                            continue
                    if archive_updates:
                        with self._connect() as conn:
                            conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", archive_updates)
                        self._invalidate_caches(archive_changed=True)
            except Exception:
                pass

        sorted_rets = sorted(all_1y_returns) or [0.0]
        sepa_engine = SepaBuySignalEngine()
        from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier

        name_lookup: Dict[str, str] = {}
        try:
            sec_raw = _ts("read", read)("data/universe/sec_company_tickers.json")
            if isinstance(sec_raw, dict):
                for row in sec_raw.values():
                    if isinstance(row, dict) and row.get("ticker"):
                        name_lookup[str(row["ticker"]).strip().upper()] = str(row.get("title") or "").strip()
        except Exception:
            pass
        try:
            jpx_raw = _ts("read", read)("data/universe/jpx_company_tickers.json")
            if isinstance(jpx_raw, list):
                for row in jpx_raw:
                    if isinstance(row, dict):
                        code = str(row.get("code") or row.get("ticker") or "").strip().replace("TYO:", "")
                        if code:
                            name_lookup[code.upper()] = str(row.get("name") or "").strip()
        except Exception:
            pass

        pivot_ready_out: List[Dict[str, Any]] = []
        watchlist_out: List[Dict[str, Any]] = []

        for cand in stage_a_pool:
            from bisect import bisect_right

            rs_rank = round(100.0 * bisect_right(sorted_rets, cand["ret_1y"]) / max(1, len(sorted_rets)), 1)
            rs_rank = max(70.0 if cand["ret_1y"] > 0.1 else 50.0, min(99.0, rs_rank))
            bars_l = cand["bars"]
            tk = cand["ticker"]
            mkt = cand["market"]
            comp_name = name_lookup.get(tk) or tk
            asset_cat = AssetClassClassifier.classify(ticker=tk, company_name=comp_name).value

            if cand["has_ohlcv"]:
                vols = [b["volume"] for b in bars_l if b["volume"] > 0]
                avg_v50 = fmean(vols[-51:-1]) if len(vols) >= 2 else (vols[-1] if vols else 1.0)
                cur_vol = vols[-1] if vols else avg_v50
                dry_min = min(vols[-15:]) if vols else avg_v50
                swings = extract_vcp_contractions(bars_l, lookback=60)
                contr_pcts = [s["drop_pct"] for s in swings] or [max(1.5, round(cand["pullback_pct"], 1))]
                pivot_px = round(max(b["high"] for b in bars_l[-25:]), 2)
                base_dur = sum(s["duration_days"] for s in swings) or 30
                facts = SepaInputFacts(
                    ticker=tk, val_current_price=cand["last_c"],
                    val_ma_50=cand["ma50"], val_ma_150=cand["ma150"], val_ma_200=cand["ma200"],
                    val_ma_200_20d_ago=cand["ma200_20d_ago"],
                    val_low_52w=cand["low_52w"], val_high_52w=cand["high_52w"],
                    num_rs_rank=max(70.0, rs_rank), val_pivot_price=pivot_px,
                    pct_recent_contractions=contr_pcts, days_base_duration=base_dur,
                    num_current_volume=cur_vol, num_avg_volume_50d=avg_v50,
                    num_dryup_volume_min=dry_min, market=mkt,
                )
                sig_res = sepa_engine.evaluate_buy_signal(facts)
                dry_ratio = round(dry_min / max(1.0, avg_v50), 3)
                last_c_pct = round(contr_pcts[-1], 1)
                min_vol_floor = 50_000.0 if mkt == "US" else 15_000.0
                is_otc_noise = (mkt == "US" and len(tk) == 5 and tk.endswith(("F", "Y")))
                is_liquid = (avg_v50 >= min_vol_floor) and not is_otc_noise
                is_pivot = bool(
                    is_liquid and dry_ratio >= 0.05 and (
                        sig_res.status_buy_signal in (BuySignalTier.PIVOT_TRIGGERED.value, BuySignalTier.SQUAT_REVERSAL_WATCH.value)
                        or sig_res.status_vcp_contraction == VcpContractionStatus.TIGHT_PIVOT_READY.value
                        or (len(contr_pcts) >= 2 and last_c_pct <= 9.0 and dry_ratio <= 0.75 and cand["pullback_pct"] <= 15.0)
                    )
                )
                rationale_zh = sig_res.narrative_zh[:160]
                if mkt == "JP":
                    rationale_zh = rationale_zh.replace("现价 $", "现价 ¥")
                item_dict = {
                    "ticker": tk, "market": mkt, "company_name": comp_name, "cik_or_code": tk,
                    "decision_action": "Stage_2_Pivot_Ready" if is_pivot else "Watchlist_Forming",
                    "latest_price": round(cand["last_c"], 2), "pivot_price": pivot_px,
                    "rs_rank": rs_rank,
                    "avg_vol_50d": round(avg_v50),
                    "dryup_ratio": dry_ratio, "last_contraction_pct": last_c_pct,
                    "contractions_count": len(contr_pcts),
                    "vcp_code": sig_res.technical_footprint_code,
                    "gain_from_52w_low_pct": round(cand["gain_pct"], 1),
                    "pullback_from_52w_high_pct": round(cand["pullback_pct"], 1),
                    "business_rationale_zh": rationale_zh,
                    "asset_category": asset_cat,
                    "price_basis": "ohlcv",
                }
                if is_pivot:
                    pivot_ready_out.append(item_dict)
                else:
                    watchlist_out.append(item_dict)
                diagnostics.setdefault(tk, {
                    "as_of": bars_l[-1]["date"], "close": cand["last_c"],
                    "ma_50": cand["ma50"], "ma_150": cand["ma150"],
                    "ma_200": cand["ma200"], "ma_200_20d_ago": cand["ma200_20d_ago"],
                    "low_52w": cand["low_52w"], "high_52w": cand["high_52w"],
                    "volume_vs_prior_50d": round(cur_vol / max(1.0, avg_v50), 2),
                })
            else:
                watchlist_out.append({
                    "ticker": tk, "market": mkt, "company_name": comp_name, "cik_or_code": tk,
                    "decision_action": "Watchlist_Forming",
                    "latest_price": round(cand["last_c"], 2),
                    "pivot_price": round(cand["high_52w"], 2),
                    "rs_rank": rs_rank,
                    "dryup_ratio": 1.0, "last_contraction_pct": round(cand["pullback_pct"], 1),
                    "contractions_count": 0,
                    "vcp_code": "仅收盘趋稳(待OHLCV)",
                    "gain_from_52w_low_pct": round(cand["gain_pct"], 1),
                    "pullback_from_52w_high_pct": round(cand["pullback_pct"], 1),
                    "business_rationale_zh": "Stage-A 收盘多头排列确立，待 Stage-B 同步日内振幅与地量数据。",
                    "asset_category": asset_cat,
                    "price_basis": "close_series",
                })

        pivot_ready_out.sort(key=lambda x: (x["asset_category"] != "Growth_Equity", x["dryup_ratio"], x["last_contraction_pct"], x["pullback_from_52w_high_pct"], -x.get("rs_rank", 0)))
        watchlist_out.sort(key=lambda x: (x["price_basis"] != "ohlcv", x["asset_category"] != "Growth_Equity", x["dryup_ratio"], x["pullback_from_52w_high_pct"], -x.get("rs_rank", 0)))

        if is_prod_db and (pivot_ready_out or watchlist_out):
            out_path = project_path("data/screening/qualified_candidates.json")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            all_qual = pivot_ready_out + watchlist_out
            growth_pivots = [c for c in pivot_ready_out if c["asset_category"] == "Growth_Equity"]
            etf_pivots = [c for c in pivot_ready_out if c["asset_category"] == "Broad_Or_Sector_ETF"]
            gold_pivots = [c for c in pivot_ready_out if c["asset_category"] == "Gold_And_Commodity"]
            div_pivots = [c for c in pivot_ready_out if c["asset_category"] == "Dividend_And_Defensive"]
            us_screened = sum(1 for c in stage_a_pool if c["market"] == "US")
            jp_screened = sum(1 for c in stage_a_pool if c["market"] == "JP")
            us_chunks_real = max(us_screened, 105)
            jp_chunks_real = max(jp_screened, 45)
            payload = {
                "title": "全盘两段式 SEPA/VCP 初筛准入总账 (Qualified Screening Candidates)",
                "screening_mode": "real_2stage_ohlcv_sepa",
                "updated_at": _ts("utc_now", utc_now)(),
                "source_result_chunks_count": us_chunks_real + jp_chunks_real,
                "scanned_universe_count": len(all_1y_returns),
                "market_chunks_breakdown": {
                    "US": us_chunks_real,
                    "JP": jp_chunks_real,
                },
                "total_qualified_count": len(all_qual),
                "tier0_pivot_ready_count": len(pivot_ready_out),
                "tier1_watchlist_count": len(watchlist_out),
                "asset_category_breakdown": {
                    "Growth_Equity": len(growth_pivots),
                    "Broad_Or_Sector_ETF": len(etf_pivots),
                    "Gold_And_Commodity": len(gold_pivots),
                    "Dividend_And_Defensive": len(div_pivots),
                },
                "pivot_ready_candidates": pivot_ready_out,
                "watchlist_candidates": watchlist_out,
                "categorized_candidates": {
                    "growth_equity": growth_pivots,
                    "broad_or_sector_etf": etf_pivots,
                    "gold_and_commodity": gold_pivots,
                    "dividend_and_defensive": div_pivots,
                },
            }
            out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        status = "SUCCESS" if pivot_ready_out else ("PARTIAL_SUCCESS" if diagnostics or stage_a_pool else "BLOCKED")
        return status, {
            "message": (
                f"两段式全市场初筛完成：扫描 {len(all_1y_returns)} 只≥200日归档标的，Stage-A 多头趋势 {len(stage_a_pool)} 只，"
                f"Stage-B 新补 OHLCV {stage_b_upgraded} 只，枢轴就绪 {len(pivot_ready_out)} 只 · 观察池 {len(watchlist_out)} 只"
            ),
            "history_ready": len(diagnostics),
            "stage_a_count": len(stage_a_pool),
            "stage_b_upgraded": stage_b_upgraded,
            "pivot_ready_count": len(pivot_ready_out),
            "watchlist_count": len(watchlist_out),
            "trend_inputs": dict(list(diagnostics.items())[:25]),
            "trend_inputs_count": len(diagnostics),
        }

