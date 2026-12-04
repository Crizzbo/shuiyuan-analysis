# -*- coding: utf-8 -*-
"""终端调度器：美日全量扫盘、RSS 新闻舆情与多任务执行管线 Mixin."""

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


class _SchedulerExecutionMixin:
    def _run_spark_batch_sweep(
        self,
        market: str,
        ordered_candidates: List[str],
        target_date_str: str,
        archived_map: Dict[str, List[Dict[str, Any]]],
        sources: Dict[str, Any],
        *,
        core_set: set[str],
        dead_set: set[str],
        max_symbols: int = 800,
        run_id: str = "spark-sweep",
    ) -> Dict[str, Any]:
        """以 20 只/请求的高通量 Yahoo spark_batch 模式批量补齐活跃普通股/ETF 近一年收盘序列与现价基准."""
        tier_common: List[str] = []
        tier_special: List[str] = []
        tier_tail: List[str] = []

        sec_titles: Dict[str, str] = {}
        if market == "US":
            try:
                sec_raw = _ts("read", read)("data/universe/sec_company_tickers.json")
                for row in (sec_raw.values() if isinstance(sec_raw, dict) else sec_raw):
                    if isinstance(row, dict) and row.get("ticker"):
                        sec_titles[str(row["ticker"]).strip().upper()] = str(row.get("title") or "")
            except Exception:
                pass

        for code in ordered_candidates:
            if code in dead_set or code in core_set:
                continue
            existing_recs = archived_map.get(code, [])
            if any(str(r.get("Date", ""))[:10] == target_date_str for r in existing_recs):
                continue
            # 严禁仅收盘价的 spark_batch 降级覆盖已有完整 OHLCV (含成交量与高低价) 的归档记录
            if any(
                r.get("price_basis") != "close_series"
                and r.get("High") is not None
                and r.get("Volume") is not None
                for r in existing_recs[-5:]
            ):
                continue
            if market == "JP":
                cat = classify_jp_ticker(code)
                if cat == "common_or_etf":
                    tier_common.append(code)
                elif cat == "preferred_special":
                    tier_special.append(code)
            else:
                cat = classify_us_ticker(code, sec_titles.get(code, ""))
                if cat == "common_or_etf":
                    tier_common.append(code)
                elif cat != "unmapped":
                    tier_tail.append(code)

        prioritized = tier_common + tier_special + tier_tail
        sweep_pairs: List[tuple[str, str]] = []
        sym_to_code: Dict[str, str] = {}
        for code in prioritized:
            ysym = to_yahoo_symbol(market, code)
            if not ysym or ysym in sym_to_code:
                continue
            sym_to_code[ysym] = code
            sweep_pairs.append((code, ysym))
            if len(sweep_pairs) >= max_symbols:
                break

        if not sweep_pairs:
            return {"collected_items": [], "collected_codes": [], "failed_codes": [], "cursor": None, "stop": None}

        jobs = []
        chunk_codes_list: List[List[str]] = []
        for idx, start_i in enumerate(range(0, len(sweep_pairs), 20), start=1):
            chunk = sweep_pairs[start_i : start_i + 20]
            chunk_codes_list.append([c for c, _ in chunk])
            jobs.append({
                "id": f"spark-{market}-{idx:03d}",
                "provider": "yfinance",
                "dataset": "spark_batch",
                "params": {"symbols": [y for _, y in chunk], "range": "1y"},
            })

        collected_items: List[Dict[str, Any]] = []
        collected_codes: List[str] = []
        failed_codes: List[str] = []
        last_processed_code: Optional[str] = None
        stop_reason: Optional[str] = None
        new_archive_rows: List[tuple[str, str, str]] = []

        with closing(_ts("Archive", Archive)()) as archive:
            results_dir = archive.base / "results"
            results_dir.mkdir(parents=True, exist_ok=True)
            for wave_i in range(0, len(jobs), 10):
                wave_jobs = jobs[wave_i : wave_i + 10]
                wave_codes_slice = chunk_codes_list[wave_i : wave_i + 10]
                wave_res = _ts("run_plan", run_plan)({"schema_version": "1.0.0", "jobs": wave_jobs}, archive, sources, refresh=True)
                for res, req_codes in zip(wave_res, wave_codes_slice):
                    st = res.get("status")
                    if st in {"quota_exhausted", "rate_limited", "browser_required"}:
                        stop_reason = st
                        break
                    last_processed_code = req_codes[-1] if req_codes else last_processed_code
                    if st != "collected" or not res.get("result_path"):
                        failed_codes.extend(c for c in req_codes if c not in core_set)
                        continue
                    try:
                        batch_payload = json.loads(project_path(res["result_path"]).read_bytes())
                        entries = batch_payload.get("records", [])
                    except (OSError, ValueError):
                        failed_codes.extend(c for c in req_codes if c not in core_set)
                        continue

                    seen_in_batch: set[str] = set()
                    for entry in entries:
                        ysym = entry.get("symbol")
                        code = sym_to_code.get(str(ysym or ""))
                        if not code or code in core_set:
                            continue
                        prev_recs = archived_map.get(code, [])
                        if any(
                            r.get("price_basis") != "close_series"
                            and r.get("High") is not None
                            and r.get("Volume") is not None
                            for r in prev_recs[-5:]
                        ):
                            continue
                        seen_in_batch.add(code)
                        raw_bars = entry.get("bars") or []
                        bars = [
                            {"Date": b["Date"], "Close": b["Close"], "price_basis": "close_series"}
                            for b in raw_bars
                            if b.get("Date") and isinstance(b.get("Close"), (int, float)) and math.isfinite(b["Close"]) and b["Close"] > 0
                        ]
                        if not bars:
                            continue
                        file_bytes = encode({"symbol": code, "price_basis": "close_series", "records": bars})
                        digest = sha256(file_bytes).hexdigest()
                        safe_code = re.sub(r"[^A-Za-z0-9._-]", "_", code)
                        per_sym_path = results_dir / f"spark_{safe_code}_{digest[:16]}.json"
                        if not per_sym_path.exists():
                            per_sym_path.write_bytes(file_bytes)
                        rel_path = per_sym_path.relative_to(PROJECT_ROOT).as_posix()
                        item_desc = {
                            "id": code,
                            "provider": "yfinance",
                            "dataset": "spark_batch",
                            "status": "collected",
                            "record_count": len(bars),
                            "result_path": rel_path,
                            "result_sha256": digest,
                            "artifacts": res.get("artifacts", []),
                            "completed_at": res.get("completed_at") or _ts("utc_now", utc_now)(),
                            "summary": self._build_archive_summary(bars, has_volume=False),
                        }
                        collected_items.append(item_desc)
                        collected_codes.append(code)
                        archived_map[code] = bars
                        new_archive_rows.append((market, code, json.dumps(item_desc, ensure_ascii=False)))

                    for c in req_codes:
                        if c not in seen_in_batch and c not in core_set:
                            failed_codes.append(c)

                if stop_reason:
                    break

        if new_archive_rows:
            try:
                with self._connect() as conn:
                    conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", new_archive_rows)
                self._invalidate_caches(archive_changed=True)
            except Exception:
                pass
        if failed_codes:
            self._record_dead_symbols(failed_codes, target_date_str)

        return {
            "collected_items": collected_items,
            "collected_codes": collected_codes,
            "failed_codes": failed_codes,
            "cursor": last_processed_code,
            "stop": stop_reason,
        }

    def _execute_market_daily(self, run):
        from bisect import bisect_right

        task = run["task"]
        market = task[:2]
        zone = MARKET_SESSIONS[market][0]
        submitted = datetime.fromisoformat(run["created_at"]).astimezone(zone) if run.get("created_at") else datetime.now(zone)
        target_trading_day = ExchangeCalendarEngine.resolve_target_trading_day(market, submitted)
        target_date_str = target_trading_day.isoformat()

        slot_val = run.get("slot")
        if slot_val and isinstance(slot_val, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", slot_val):
            end_day = datetime.fromisoformat(slot_val).date()
        else:
            # 手动或补偿同步时，end_day 须向后延伸 1 天（因 Yahoo chart 端点对 end 不含边界），确保闭市当日被包含
            end_day = target_trading_day + timedelta(days=1)

        start, end = (end_day - timedelta(days=380)).isoformat(), end_day.isoformat()
        codes = _ts("market_symbols", market_symbols)(market)
        mapped = {code: symbol for code in codes if (symbol := _ts("provider_symbol", provider_symbol)(market, code))}
        if not mapped:
            return "BLOCKED", {"message": "标的库没有可映射的行情代码", "universe_count": len(codes)}

        archived_map: Dict[str, List[Dict[str, Any]]] = {}
        for item, records in self._archived_records(task):
            if records:
                archived_map[item["id"]] = records

        sources = _ts("read", read)("data/ingestion-sources.json")["sources"]
        limit = sources["yfinance"].get("daily_limit")
        is_compact_pool = len(codes) <= 200
        use_spark_sweep = len(codes) > 500
        if is_compact_pool:
            budget = min(45, limit * 45 // 100) if limit is not None else 45
            benchmarks = _ts("BENCHMARKS", BENCHMARKS)[market][:max(0, budget - 1)]
        else:
            budget = min(220, (limit * 45 // 100) if limit is not None else 220)
            benchmarks = [
                sym for sym in _ts("BENCHMARKS", BENCHMARKS)[market]
                if not any(str(r.get("Date", ""))[:10] == target_date_str for r in archived_map.get(sym, []))
            ][:max(0, budget - 1)]

        with self._connect() as conn:
            cursor = conn.execute("SELECT last_symbol FROM market_cursor WHERE market=?", (market,)).fetchone()
        ordered = list(mapped)
        offset = bisect_right(ordered, cursor["last_symbol"]) if cursor else 0
        rotated = ordered[offset:] + ordered[:offset]

        core_set = self._core_symbol_set(market, set(codes)) if not is_compact_pool else set()
        dead_set: set[str] = set()
        if is_compact_pool:
            priority_batch: List[str] = []
            cursor_batch = rotated[:max(0, budget - len(benchmarks))]
        else:
            dead_set = self._load_recent_dead_symbols(target_date_str)
            sec_set = self._sec_secondary_set(set(codes)) if market == "US" else set()
            core_candidates = [
                code for code in sorted(core_set)
                if code in mapped
                and code not in dead_set
                and not any(str(r.get("Date", ""))[:10] == target_date_str for r in archived_map.get(code, []))
            ]
            sec_candidates = [
                code for code in sorted(sec_set - core_set)
                if code in mapped
                and code not in dead_set
                and not any(str(r.get("Date", ""))[:10] == target_date_str for r in archived_map.get(code, []))
            ]
            priority_candidates = core_candidates + sec_candidates
            max_stock_budget = max(0, (min(80, budget) if use_spark_sweep else budget) - len(benchmarks))
            priority_batch = priority_candidates[:max_stock_budget]
            priority_used = set(priority_batch) | set(benchmarks)
            cursor_cap = 0 if use_spark_sweep else max(0, max_stock_budget - len(priority_batch))
            cursor_batch = []
            for code in rotated:
                if len(cursor_batch) >= cursor_cap:
                    break
                if code in priority_used or code in dead_set:
                    continue
                if any(str(r.get("Date", ""))[:10] == target_date_str for r in archived_map.get(code, [])):
                    continue
                cursor_batch.append(code)

        batch = priority_batch + cursor_batch
        stock_jobs = [
            {"id": code, "provider": "yfinance", "dataset": "daily",
             "params": {"symbol": mapped[code], "start": start, "end": end}}
            for code in batch
        ]
        benchmark_jobs = [
            {"id": symbol, "provider": "yfinance", "dataset": "daily",
             "params": {"symbol": symbol, "start": start, "end": end}}
            for symbol in benchmarks if symbol not in batch
        ]
        if market == "US":
            macro_jobs = [
                {"id": series, "provider": "fred_csv", "dataset": "series", "params": {"series_id": series}}
                for series in ("DGS10", "EFFR")
            ]
        elif market == "JP":
            macro_jobs = [
                {"id": "JGB10Y", "provider": "mof_jgb", "dataset": "yields", "params": {}},
            ]
        else:
            macro_jobs = []
        results = self._collect_jobs(
            run["run_id"],
            stock_jobs + benchmark_jobs + macro_jobs,
            sources,
            stop_on_limit=True,
        )
        stock_results = results[:len(stock_jobs)]
        macro_res = results[len(stock_jobs) + len(benchmark_jobs):]
        cursor_results = stock_results[len(priority_batch):]
        complete = [row for row in stock_results if row["status"] == "collected" and row.get("record_count", 0) > 0]
        consumed_cursor = [row for row in cursor_results
                           if row["status"] not in {"quota_exhausted", "rate_limited", "browser_required"}]
        if consumed_cursor:
            next_cursor = consumed_cursor[-1]["id"]
        else:
            next_cursor = None
        stop = next((row["status"] for row in results
                     if row["status"] in {"quota_exhausted", "rate_limited", "browser_required"}), None)

        if not is_compact_pool:
            failed_dead = [
                row["id"] for row in stock_results
                if row.get("status") in {"no_data", "upstream_error"} and row["id"] not in core_set
            ]
            self._record_dead_symbols(failed_dead, target_date_str)

        # 在对账之前先行持久化并将本次成功抓取的新记录合并进 archived_map，消除"先对账后入库"的统计错位
        new_archive_rows = []
        for item in results:
            if item.get("status") == "collected" and item.get("record_count", 0) > 0:
                recs: List[Dict[str, Any]] = []
                rp = item.get("result_path")
                if rp:
                    try:
                        recs = json.loads(project_path(rp).read_bytes()).get("records", [])
                        if recs:
                            archived_map[item["id"]] = recs
                    except (OSError, ValueError):
                        pass
                if item.get("id") not in {"DGS10", "EFFR", "JGB10Y"}:
                    saved_item = item
                    if recs and not saved_item.get("summary"):
                        saved_item = {**saved_item, "summary": self._build_archive_summary(recs)}
                    new_archive_rows.append((market, item["id"], json.dumps(saved_item, ensure_ascii=False)))
        if new_archive_rows:
            try:
                with self._connect() as conn:
                    conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", new_archive_rows)
                self._invalidate_caches(archive_changed=True)
            except Exception:
                pass

        # Stage 2 (真实全市场 >500 标的): 以 20 只/请求的 spark_batch 极速横扫 800 只活跃普通股/ETF
        sweep_summary: Dict[str, Any] = {}
        if use_spark_sweep and stop is None:
            sweep_summary = self._run_spark_batch_sweep(
                market=market,
                ordered_candidates=rotated,
                target_date_str=target_date_str,
                archived_map=archived_map,
                sources=sources,
                core_set=core_set,
                dead_set=dead_set,
                max_symbols=800,
                run_id=run["run_id"],
            )
            results.extend(sweep_summary["collected_items"])
            complete.extend(sweep_summary["collected_items"])
            if sweep_summary.get("cursor"):
                next_cursor = sweep_summary["cursor"]
            if sweep_summary.get("stop"):
                stop = sweep_summary["stop"]

        # 确保宏观基准序列 (DGS10 / EFFR / JGB10Y) 始终写入 market_archive，不因 results[:30] 截断而丢失
        macro_rows = [
            (market, m_item["id"], json.dumps(m_item, ensure_ascii=False))
            for m_item in macro_res
            if m_item.get("status") == "collected" and m_item.get("record_count", 0) > 0 and m_item.get("id")
        ]
        if macro_rows:
            try:
                with self._connect() as conn:
                    conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", macro_rows)
                self._invalidate_caches(archive_changed=True)
            except Exception:
                pass

        error_symbols = {row["id"] for row in stock_results if row.get("status") in {"failed", "rate_limited", "quota_exhausted", "upstream_error"}}
        error_symbols.update(sweep_summary.get("failed_codes", []))
        reconciliation = MarketReconciliationEngine.reconcile_target_day(
            market=market,
            target_date=target_date_str,
            universe_symbols=codes,
            archived_records=archived_map,
            error_symbols=error_symbols,
            core_symbols=core_set,
        )

        reason = {"quota_exhausted": "来源额度用尽", "rate_limited": "上游限流",
                  "browser_required": "行情来源不可自动调用"}.get(stop, "按核心全OHLCV + 20x批量轮询")
        requested_total = len(batch) + (800 if use_spark_sweep and sweep_summary else 0)
        status = ("SUCCESS" if len(complete) == len(codes) else
                  "PARTIAL_SUCCESS" if complete else "BLOCKED")
        unmapped_all = sorted(set(codes) - mapped.keys())
        return status, {
            "message": f"{end} 盘后/补偿日线（目标交易日 {target_date_str}）：核心命中 {reconciliation.core_matched_count}/{reconciliation.core_universe_count}，"
                       f"本轮新归档 {len(complete)} 个，全市场目标日匹配 {reconciliation.matched_count}/{reconciliation.universe_count} 个。{reason}",
            "items": results[:30],
            "items_total_count": len(results),
            "universe_count": len(codes), "requested_symbols": requested_total, "archived_symbols": len(complete),
            "target_trading_day": target_date_str,
            "reconciliation": reconciliation.to_dict(),
            "unmapped_count": len(unmapped_all),
            "unmapped_symbols": unmapped_all[:30], "next_market_cursor": next_cursor,
            "source_stop": stop, "session_date": end,
        }

    def _rss_cooldown_path(self) -> Path:
        return self.path.with_name("rss_cooldown.json")

    def _load_rss_cooldowns(self) -> Dict[str, Dict[str, Any]]:
        fp = self._rss_cooldown_path()
        if not fp.is_file():
            return {}
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            now_ts = time.time()
            return {
                u: meta for u, meta in (data.items() if isinstance(data, dict) else [])
                if isinstance(meta, dict) and float(meta.get("until", 0.0)) > now_ts
            }
        except Exception:
            return {}

    def _save_rss_cooldowns(self, cooldowns: Dict[str, Dict[str, Any]]) -> None:
        try:
            self._rss_cooldown_path().write_text(
                json.dumps(cooldowns, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass

    def _execute_official_news(self, run):
        sources = _ts("read", read)("data/ingestion-sources.json")["sources"]
        cooldowns = self._load_rss_cooldowns()
        all_feeds = [
            (index, feed)
            for index, feed in enumerate(sources.get("rss", {}).get("feeds", []))
            if feed.get("authority") in ("official", "issuer", "media") and feed.get("url")
        ]
        jobs = [
            {"id": f"rss-{index}", "provider": "rss", "dataset": "feed", "params": {"url": feed["url"]}}
            for index, feed in all_feeds
            if feed["url"] not in cooldowns
        ]
        cooled_count = len(all_feeds) - len(jobs)
        if not jobs and all_feeds:
            # 全部处于退避期时仍保留首条探针尝试恢复，避免永久静默
            idx0, feed0 = all_feeds[0]
            jobs = [{"id": f"rss-{idx0}", "provider": "rss", "dataset": "feed", "params": {"url": feed0["url"]}}]
        results = self._collect_jobs(run["run_id"], jobs, sources) if jobs else []
        collected = sum(row["status"] == "collected" and row.get("record_count", 0) > 0 for row in results)

        now_ts = time.time()
        cd_changed = False
        for res in results:
            origin = next(iter(res.get("artifacts", [])), {}).get("origin_url") or ""
            job_url = origin or next((j["params"]["url"] for j in jobs if j["id"] == res.get("id")), "")
            if not job_url:
                continue
            st = res.get("status")
            if st == "collected" and job_url in cooldowns:
                cooldowns.pop(job_url, None)
                cd_changed = True
            elif st not in ("collected", "quota_exhausted"):
                cooldowns[job_url] = {"until": now_ts + 6 * 3600.0, "reason": str(st)}
                cd_changed = True
        if cd_changed:
            self._save_rss_cooldowns(cooldowns)

        # 实时抽取抓取的资讯记录并无缝联动突发事件雷达
        raw_items = []
        for res in results:
            if res.get("status") == "collected":
                recs = res.get("records")
                if recs is None and res.get("result_path"):
                    try:
                        rp = project_path(res["result_path"])
                        if rp.is_file():
                            recs = json.loads(rp.read_bytes()).get("records") or []
                    except (OSError, ValueError, json.JSONDecodeError):
                        recs = []
                recs = recs or []
                origin = next(iter(res.get("artifacts", [])), {}).get("origin_url", "")
                for r in recs:
                    t = r.get("title")
                    if t:
                        clean_t = re.sub(r"\s+", " ", t).strip()
                        raw_items.append({
                            "id": r.get("id") or r.get("guid") or r.get("link") or clean_t,
                            "title": clean_t,
                            "content": r.get("description") or r.get("summary") or clean_t,
                            "source": origin or "Official_RSS",
                            "published_at": r.get("pubDate") or r.get("published") or r.get("updated") or "",
                            "url": r.get("link") or origin or "",
                        })

        distill_count = 0
        major_count = 0
        if raw_items:
            try:
                collector = EventRadarCollector()
                cycle_res = collector.run_collection_cycle(raw_feed_items=raw_items)
                distill_count = cycle_res.get("summarized_count", 0)
                major_count = cycle_res.get("p0_p1_triggered_count", 0)
            except Exception as exc:
                logging.getLogger(__name__).warning("事件雷达提炼失败: %s", exc)

        status = "SUCCESS" if collected and collected == len(jobs) and cooled_count == 0 else ("PARTIAL_SUCCESS" if collected else "BLOCKED")
        cool_note = f"（冷却降噪 {cooled_count} 源）" if cooled_count else ""
        message = (
            f"归档 {collected}/{len(jobs)} 个信源{cool_note} · 扫描 {len(raw_items)} 篇资讯 · "
            f"提炼入雷达 {distill_count} 条 · 重大事件 {major_count} 条"
            if raw_items
            else f"归档 {collected}/{len(jobs)} 个资讯来源{cool_note}，正文事实核验见事件雷达"
        )
        return status, {
            "message": message,
            "items": results,
            "cooled_feeds_count": cooled_count,
            "distilled_count": distill_count,
            "major_count": major_count,
        }


    def _execute_indicator_update(self, run):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        # 若处于生产调度库且网络可达，主动刷新官方美日长短端无风险利率 (MOF JGB10Y & FRED)
        is_prod_db = self.path.resolve().parent == (PROJECT_ROOT / ".cache" / "terminal").resolve()
        if is_prod_db:
            try:
                sources = _ts("read", read)("data/ingestion-sources.json")["sources"]
                macro_res = self._collect_jobs(
                    run["run_id"],
                    [{"id": "JGB10Y", "provider": "mof_jgb", "dataset": "yields", "params": {}}],
                    sources,
                )
                dgs_res = self._collect_jobs(
                    run["run_id"],
                    [{"id": "DGS10", "provider": "fred_csv", "dataset": "series", "params": {"series_id": "DGS10"}}],
                    sources,
                )
                macro_res.extend(dgs_res)
                if dgs_res and dgs_res[0].get("status") == "collected":
                    macro_res.extend(
                        self._collect_jobs(
                            run["run_id"],
                            [{"id": "EFFR", "provider": "fred_csv", "dataset": "series", "params": {"series_id": "EFFR"}}],
                            sources,
                        )
                    )
                rows_to_save = []
                for m_item in macro_res:
                    if m_item.get("status") == "collected" and m_item.get("record_count", 0) > 0:
                        mkt_tag = "JP" if m_item.get("id") == "JGB10Y" else "US"
                        rows_to_save.append((mkt_tag, m_item["id"], json.dumps(m_item, ensure_ascii=False)))
                if rows_to_save:
                    with self._connect() as conn:
                        conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", rows_to_save)
                    self._invalidate_caches(archive_changed=True)
            except Exception:
                pass

        snapshot = WatersourceTerminalService(project_root=PROJECT_ROOT, auto_seed_board=False).get_latest_indicators()["data"]
        indicators = [item for item in snapshot["indicators"]
                      if item["value"] is not None and item["id"] != "SEPA_BREADTH"]
        indicators.extend(self.macro_indicators())
        indicators.extend(self._market_width())
        for item in indicators:
            self._record_item(run, "SUCCESS", f"{item['name_zh']} · 数据时点 {item['as_of']} · {item['source']}")
        status = "PARTIAL_SUCCESS" if indicators else "BLOCKED"
        return status, {
            "message": f"核对或计算 {len(indicators)} 项有归档依据的指标，覆盖范围见各项底稿",
            "indicators": indicators, "updated_count": len(indicators),
        }

    def _market_width(self):
        """按同一交易日统计具备足够日线的普通股样本。"""
        indicators = []
        for market in ("US", "JP"):
            samples = {}
            for item, records in self._archived_records(f"{market}_DAILY"):
                if item["provider"] != "yfinance" or item["id"] in {"SPY", "QQQ", "IWM", "^VIX", "1306.T"}:
                    continue
                closes = {str(row["Date"])[:10]: row["Close"] for row in records
                          if row.get("Date") and isinstance(row.get("Close"), (int, float))
                          and math.isfinite(row["Close"]) and row["Close"] > 0}
                if closes:
                    samples[item["id"]] = closes
            if not samples:
                continue
            day = max(max(closes) for closes in samples.values())
            for window in (50, 200):
                eligible = [sorted(closes.items())[-window:] for closes in samples.values()
                            if day in closes and len(closes) >= window]
                if not eligible:
                    continue
                above = sum(series[-1][1] > fmean(close for _, close in series) for series in eligible)
                percent = round(100 * above / len(eligible), 2)
                indicators.append({
                    "id": f"{market}_BREADTH_{window}", "name_zh": f"{'美股' if market == 'US' else '日股'}样本 {window} 日均线宽度",
                    "value": percent, "display_value": f"{percent}%", "unit": "%", "as_of": day,
                    "data_status": "ARCHIVED_BASELINE", "signal_zh": f"{above}/{len(eligible)} 个合格样本位于均线上方",
                    "source": f"{market}_DAILY 日线归档", "signal": "SAMPLE_BREADTH",
                })
        return indicators

    def latest_sample_width(self):
        with self._connect() as conn:
            row = conn.execute("SELECT result FROM runs WHERE task='INDICATOR_UPDATE' "
                               "AND status='PARTIAL_SUCCESS' ORDER BY rowid DESC LIMIT 1").fetchone()
        return [item for item in json.loads(row["result"]).get("indicators", [])
                if item.get("signal") == "SAMPLE_BREADTH"] if row else []

    def macro_indicators(self):
        """把已校验摘要的官方美/日无风险利率与货币基准投影到宏观指标契约."""
        specs = (
            ("US_DAILY", {"DGS10": "美国 10 年期国债收益率", "EFFR": "美国有效联邦基金利率"}, "fred_csv", "FRED 时序归档"),
            ("JP_DAILY", {"JGB10Y": "日本 10 年期国债收益率 (JGB 10Y)"}, "mof_jgb", "日本财务省 (MOF) 官方归档"),
        )
        for task_name, labels, prov, src_label in specs:
            for item, records in self._archived_records(task_name, ids_filter=set(labels)):
                series = item["id"]
                if item.get("provider") != prov or series not in labels or not records:
                    continue
                for row in reversed(records):
                    dt_val = row.get("observation_date") or row.get("DATE")
                    try:
                        value = float(row.get(series))
                    except (TypeError, ValueError):
                        continue
                    if not dt_val or not math.isfinite(value):
                        continue
                    signal_zh_map = {
                        "JGB10Y": "日本 10 年期国债无风险利率基准",
                        "DGS10": "美国 10 年期国债无风险利率基准",
                        "EFFR": "美联储隔夜拆借基准利率",
                    }
                    yield {
                        "id": series, "name_zh": labels[series], "value": value,
                        "display_value": f"{value:.2f}%", "unit": "%",
                        "signal": "ARCHIVED_MACRO",
                        "signal_zh": signal_zh_map.get(series, "官方宏观收益率基准"),
                        "as_of": dt_val, "data_status": "ARCHIVED_BASELINE", "source": src_label,
                    }
                    break

    def latest_company_financial_metric(self, ticker):
        with self._connect() as conn:
            row = conn.execute("SELECT result FROM runs WHERE task='FINANCE_CALC' "
                               "AND status='PARTIAL_SUCCESS' ORDER BY rowid DESC LIMIT 1").fetchone()
        return json.loads(row["result"]).get("calculations", {}).get(ticker) if row else None

    def _record_item(self, run, status, message):
        with self._connect() as conn:
            self._log(conn, run["task"], status, message, run["run_id"])

    def _execute_market_close(self, run):
        """收盘后流水线：全名录收盘价 → 市场校准 → 核心个股估值快照 → 并入日线归档（见 scripts/market_close_pipeline.py）。"""
        from scripts.daily_archive_merge import merge_close_into_archive
        from scripts.market_close_pipeline import run_close_pipeline

        def merge_archive(market, payload, progress):
            try:
                return merge_close_into_archive(market, payload, db_path=self.path, progress=progress)
            finally:
                self._invalidate_caches(archive_changed=True)

        return run_close_pipeline(
            run["task"][:2], data_dir=PROJECT_ROOT / "data", merge_archive=merge_archive,
            progress=lambda message: self._record_item(run, "RUNNING", message),
        )

    def _execute_finance_calc(self, run):
        from finance_tools.governance_and_pipeline.service import calculate
        from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector
        from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

        audit_status, audit_result = self.audit()
        if audit_status != "SUCCESS":
            return audit_status, audit_result
        records = _ts("read", read)("data/pipeline_state/sec_collection_progress.json").get("records", {})
        results = {}
        gaps = 0
        for ticker, record in records.items():
            if not isinstance(record, dict) or not record.get("source_filing"):
                gaps += 1
                self._record_item(run, "BLOCKED", f"{ticker} · 进度表缺少官方原档引用")
                continue
            try:
                cik = str(record.get("cik", ""))
                if not cik.isdigit():
                    raise ValueError("缺少有效 CIK")
                path = f"data/official_filings/sec/CIK{cik.zfill(10)}.json"
                raw = _ts("read", read)(path)
                filing = OfficialSecEdgarCollector.extract_aligned_financial_facts(raw, ticker)
                facts = UnifiedDataCollectionGateway.ingest_company_financials(ticker, "US", asdict(filing))
                if facts["net_income"] is None:
                    raise ValueError("缺少同一财报期净利润")
                result = calculate("financial_ratio", {
                    "operation": "roa", "numerator": facts["net_income"], "denominator": facts["total_assets"],
                })
            except (ValueError, TypeError, KeyError, FileNotFoundError) as exc:
                gaps += 1
                self._record_item(run, "BLOCKED", f"{ticker} · {exc}")
                continue
            results[ticker] = {"roa": result["result"]["value"], "source_filing": facts["source_filing"],
                               "period": filing.fiscal_year_end, "source_path": path, "input_sha256": result["input_sha256"]}
            self._record_item(run, "SUCCESS", f"{ticker} · 三表平账及期末资产收益率计算完成")
        status = "PARTIAL_SUCCESS" if results else "BLOCKED"
        return status, {"message": f"已算出 {len(results)} 家期末资产收益率，{gaps} 家本地财报输入不足；情景估值等待经核对的专用输入",
                        "calculations": results, "missing_count": gaps}

    def _execute_incremental_collect(self, run):
        path = project_path("data/browser-search/replenishment_tasks.json")
        if not path.is_file():
            return "BLOCKED", {"message": "缺少官方原文补数清单"}
        manifest = json.loads(path.read_text(encoding="utf-8"))
        tasks = manifest if isinstance(manifest, list) else manifest.get("tasks", [])
        count = len(tasks)
        return ("PARTIAL_SUCCESS" if count else "SUCCESS"), {
            "message": f"本地补数清单已核对，{count} 项等待官方原文",
            "queue_pending_count": count,
        }

    def _execute_quote_collect(self, run):
        from scripts.concurrent_sheets_quote_collector import ConcurrentSheetsQuoteCollector
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        try:
            collector = ConcurrentSheetsQuoteCollector(data_root=PROJECT_ROOT / "data")
            shards = collector.create_shards()
            # 将指数、FX 基准及本地仍处于超期状态的活跃股票全部纳入本轮 20x 批量报价刷新，消除超期阻断陈账
            existing = {item["ticker"].upper() for s in shards for item in s.tickers}
            extra = [t.removesuffix(".T") for mk in _ts("BENCHMARKS", BENCHMARKS).values() for t in mk if t.removesuffix(".T").upper() not in existing]
            try:
                raw_quotes, _ = WatersourceTerminalService(project_root=PROJECT_ROOT, auto_seed_board=False)._read_latest_raw_quotes()
                stale_raw = [
                    tk for tk, q in raw_quotes.items()
                    if not q.get("is_valid") and tk.upper() not in existing and tk != "^N225VI"
                ]
                extra.extend(t for t in stale_raw if t not in extra)
            except Exception:
                pass
            if extra:
                shards.extend(collector.create_shards(tickers_filter=extra, chunk_size=40))
            res = collector.collect_all(shards=shards, max_workers=4, dry_run=False)
            msg = f"已通过公开批量接口同步 {res.successful_tickers}/{res.total_tickers} 只重点标的与宏观指数最新报价"
            status = "SUCCESS" if res.successful_tickers > 0 and res.failed_tickers == 0 else ("PARTIAL_SUCCESS" if res.successful_tickers > 0 else "BLOCKED")
            return status, {
                "message": msg,
                "total_tickers": res.total_tickers,
                "successful_tickers": res.successful_tickers,
                "failed_tickers": res.failed_tickers,
                "elapsed_seconds": round(res.elapsed_seconds, 2),
                "receipt_file": res.receipt_file,
            }
        except Exception as e:
            data = WatersourceTerminalService().get_market_quotes()["data"]
            valid = sum(bool(quote.get("is_valid")) for quote in data["all_quotes"])
            return ("PARTIAL_SUCCESS" if valid else "BLOCKED"), {
                "message": f"行情批量拉取异常，本地归档中 {valid} 项通过时效门禁: {e}",
                "verified_count": valid, "blocked_count": len(data["stale_blocked_tickers"]),
            }

    def _execute_full_universe_collect(self, run):
        """动态全盘活跃普通股分批轮询补数器 (US+JP 每轮各推进至多 1,000 只，支持断点续传)."""
        from bisect import bisect_right

        sources = _ts("read", read)("data/ingestion-sources.json")["sources"]
        total_collected = 0
        market_stats: Dict[str, Any] = {}

        for market in ("US", "JP"):
            zone = MARKET_SESSIONS[market][0]
            now_local = datetime.now(zone)
            target_date_str = ExchangeCalendarEngine.resolve_target_trading_day(market, now_local).isoformat()
            codes = _ts("market_symbols", market_symbols)(market)
            archived_map: Dict[str, List[Dict[str, Any]]] = {}
            for item, records in self._archived_records(f"{market}_DAILY"):
                if records:
                    archived_map[item["id"]] = records

            with self._connect() as conn:
                cursor_row = conn.execute("SELECT last_symbol FROM market_cursor WHERE market=?", (market,)).fetchone()
            offset = bisect_right(codes, cursor_row["last_symbol"]) if cursor_row else 0
            rotated = codes[offset:] + codes[:offset]

            sweep = self._run_spark_batch_sweep(
                market=market,
                ordered_candidates=rotated,
                target_date_str=target_date_str,
                archived_map=archived_map,
                sources=sources,
                core_set=self._core_symbol_set(market, set(codes)),
                dead_set=self._load_recent_dead_symbols(target_date_str),
                max_symbols=1000,
                run_id=run["run_id"],
            )
            if sweep.get("cursor"):
                with self._connect() as conn:
                    conn.execute("INSERT OR REPLACE INTO market_cursor VALUES (?,?)", (market, sweep["cursor"]))
            cnt = len(sweep["collected_codes"])
            total_collected += cnt
            recon = MarketReconciliationEngine.reconcile_target_day(
                market=market,
                target_date=target_date_str,
                universe_symbols=codes,
                archived_records=archived_map,
                error_symbols=set(sweep.get("failed_codes", [])),
                core_symbols=self._core_symbol_set(market, set(codes)),
            )
            market_stats[market] = {
                "newly_collected": cnt,
                "matched_count": recon.matched_count,
                "universe_count": recon.universe_count,
                "coverage_rate_pct": recon.coverage_rate_pct,
                "next_cursor": sweep.get("cursor"),
            }

        us_s = market_stats.get("US", {})
        jp_s = market_stats.get("JP", {})
        msg = (
            f"动态全盘轮询补数完成：本轮新归档 {total_collected} 只活跃标的日线"
            f"（美股目标日 {us_s.get('matched_count', 0)}/{us_s.get('universe_count', 0)}，"
            f"日股目标日 {jp_s.get('matched_count', 0)}/{jp_s.get('universe_count', 0)}）"
        )
        return ("SUCCESS" if total_collected > 0 or (us_s.get("matched_count", 0) > 0 and jp_s.get("matched_count", 0) > 0) else "PARTIAL_SUCCESS"), {
            "message": msg,
            "total_tickers": total_collected,
            "markets": market_stats,
        }

    def _execute_stock_dossier_collect(self, run):
        """精准执行单票全维度数据收集与自动估值（行情、OHLCV日线、三表平账、DCF走廊、事件穿透）."""
        slot = run.get("slot") or ""
        clean_ticker = (slot.split(":")[1] if slot.startswith("manual:") else slot).strip().upper()
        if not clean_ticker:
            return "BLOCKED", {"message": "任务缺少目标股票代码"}
        try:
            self.sync_symbol_ohlcv(clean_ticker, refresh=True)
        except Exception:
            pass
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService
        from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

        svc = WatersourceTerminalService()
        dossier = UnifiedDataCollectionGateway.load_verified_batch_dossier(clean_ticker)
        code, val_res = svc.auto_calculate_company_valuation(clean_ticker)

        if code == 200 and val_res.get("data"):
            v = val_res["data"]
            c = v.get("valuation_corridor") or {}
            cur_p = c.get("current_price")
            fair = c.get("base_fair_value", {}).get("value_per_share")
            msg = f"{clean_ticker} · 个股分析全维度数据拉取就绪 · 现价 ${cur_p} · 公允价值 ${fair} · 平账自检通过"
            self._record_item(run, "SUCCESS", msg)
            return "SUCCESS", {
                "message": msg,
                "ticker": clean_ticker,
                "price": cur_p,
                "fair_value": fair,
                "verdict": c.get("valuation_verdict"),
            }
        elif dossier:
            raw = dossier.get("raw_financials_table") or {}
            msg = f"{clean_ticker} · 官方三表与商业档案已核验归档 · 待实时交易时段或无风险利率对齐"
            self._record_item(run, "PARTIAL_SUCCESS", msg)
            return "PARTIAL_SUCCESS", {
                "message": msg,
                "ticker": clean_ticker,
                "filing": raw.get("source"),
            }
        else:
            msg = f"{clean_ticker} · 已加入官方原文增量补数队列，等待公开监管或交易所归档"
            self._record_item(run, "BLOCKED", msg)
            return "BLOCKED", {
                "message": msg,
                "ticker": clean_ticker,
            }
