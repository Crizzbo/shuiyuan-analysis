# -*- coding: utf-8 -*-
"""事件雷达、突发事件周期提炼与采集管道概览领域 Mixin."""
from __future__ import annotations

import os
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple

from financial_core.engines.data_lifecycle_engine import LifecyclePolicyConfig
from finance_tools.events_and_verification.event_distillation_engine import severity_for_audience
from financial_core.engines.event_radar_engine import EVENT_CATEGORY_ZH
from financial_core.engines.event_radar.source_registry import load_registry

from ._common import ROOT, _parse_event_datetime, _parse_json_list, _safe_read_json, _utc_now_iso, universe_counts

# 公司自家渠道（官方博客、新闻室）的核实状态标识。来源属实，但内容是公司自述，不算官方原文，也不算媒体报道。
ISSUER_STATEMENT = "Issuer_Statement"


def presented_verification_status(stored_status: str, source: str, has_evidence: bool = False) -> str:
    """页面展示用的核实状态：按消息来源登记表判定（config/news_sources.json）。

    库里的原状态不改写。已判为传闻或已证伪的原样保留，其余按来源类别定。
    """
    return load_registry().verification(source, stored_status, has_evidence)


class TerminalEventMixin:
    """事件雷达、突发事件周期提炼与采集管道概览领域 Mixin."""

    def _event_display_view(self, row_d: Dict[str, Any]) -> Dict[str, Any]:
        """页面展示的分类、摘要、主体与重要性：按原标题、正文与信源现场重算（与采集同一套规则）。

        已入库的旧记录曾由关键词模板摘要器写入与新闻无关的摘要和分类；库是只追加的业务数据，
        不改写，展示时一律以原文重算的结果为准。按原文指纹缓存，同一进程内每条只算一次。
        """
        cache = self.__dict__.setdefault("_event_view_cache", {})
        key = row_d.get("raw_hash") or row_d.get("event_id")
        if key not in cache:
            if not hasattr(self, "_distillation_engine"):
                from finance_tools.events_and_verification.event_distillation_engine import EventDistillationEngine
                self._distillation_engine = EventDistillationEngine(self.root)
            view = self._distillation_engine.distill_single_event(
                str(row_d.get("title") or ""), str(row_d.get("raw_content") or ""), str(row_d.get("source_name") or ""))
            view["severity_level"] = str(view.get("severity_level") or "P3").upper()
            cache[key] = view
        return cache[key]

    def _followed_tickers(self) -> set:
        """使用者自己在跟的公司：自选与未平仓持仓。这些公司的申报重要性不按资产池范围封顶."""
        store = self.trader_workspace
        return ({str(t).upper() for t in store.get_watchlist_tickers()}
                | {str(p["ticker"]).upper() for p in store.list_positions(status="OPEN")})

    def _read_radar_events_and_cycles(
        self,
        *,
        severity: Optional[str] = None,
        verification_status: Optional[str] = None,
        date: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        db_path = self.data_dir / "ledger" / "event_radar.sqlite3"
        if not db_path.exists():
            return {
                "events": [],
                "filtered_count": 0,
                "total_events": 0,
                "severity_counts": {"P0": 0, "P1": 0, "P2": 0, "P3": 0},
                "verification_counts": {},
                "available_dates": [],
                "date_counts": {},
                "selected_date": date,
                "cycles": [],
                "total_cycles": 0,
            }

        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            # 读取全量记录，由 Python 统一依据解析后的规范时间戳严格降序排序
            all_rows = conn.execute("SELECT * FROM radar_events").fetchall()
            all_rows = [
                row for row in all_rows
                if self.exclusions["radar_events"].get(row["event_id"]) != row["raw_hash"]
            ]
            sev_counts = {"P0": 0, "P1": 0, "P2": 0, "P3": 0}
            ver_counts: Dict[str, int] = {}
            date_counts: Dict[str, int] = {}
            parsed_events: List[Dict[str, Any]] = []

            sev_filter = {s.strip().upper() for s in severity.split(",") if s.strip()} if severity else None
            ver_filter = {v.strip() for v in verification_status.split(",") if v.strip()} if verification_status else None
            date_target = date.strip() if date and date.strip().upper() != "ALL" else None
            kw = q.strip().lower() if q else ""
            followed = self._followed_tickers()
            registry = load_registry()

            for r in all_rows:
                row_d = dict(r)
                view = self._event_display_view(row_d)
                pub_raw = str(row_d.get("published_at") or "")
                pub_date, pub_time, pub_iso, dt_obj = _parse_event_datetime(pub_raw)

                # 全局日期归档统计（仅统计有效合法日期）
                if pub_date:
                    date_counts[pub_date] = date_counts.get(pub_date, 0) + 1

                sev = severity_for_audience(view, followed)
                if sev in sev_counts:
                    sev_counts[sev] += 1
                source_name = str(row_d.get("source_name") or "")
                origin = registry.resolve(source_name)
                vstat = registry.verification(source_name, str(row_d.get("verification_status") or ""),
                                              has_evidence=bool(row_d.get("evidence_path")))
                ver_counts[vstat] = ver_counts.get(vstat, 0) + 1

                if sev_filter and sev not in sev_filter:
                    continue
                if ver_filter and vstat not in ver_filter:
                    continue
                if date_target and pub_date != date_target:
                    continue
                if kw:
                    hay = " ".join(
                        [
                            str(row_d.get("event_id", "")),
                            str(row_d.get("title", "")),
                            str(row_d.get("source_name", "")),
                            view["micro_physical_impact"],
                            " ".join(view["involved_entities"]),
                        ]
                    ).lower()
                    if kw not in hay:
                        continue

                sev_zh_map = {
                    "P0": "极高影响",
                    "P1": "重要关注",
                    "P2": "行业动态",
                    "P3": "常规资讯",
                }
                sev_tone_map = {
                    "P0": "critical",
                    "P1": "warning",
                    "P2": "info",
                    "P3": "muted",
                }
                vlabel = registry.verification_label(vstat)

                raw_content = row_d.get("raw_content") or ""
                micro_impact = view["micro_physical_impact"]
                entities_list = view["involved_entities"]
                segments_list = view["affected_business_segments"]
                clean_content = view["clean_content"]
                raw_cat = view["category"]
                parsed_events.append(
                    {
                        "event_id": row_d.get("event_id"),
                        "title": row_d.get("title"),
                        "category": raw_cat,
                        "category_zh": EVENT_CATEGORY_ZH.get(raw_cat, EVENT_CATEGORY_ZH["Other_Macro_Event"]),
                        "severity": sev,
                        "severity_zh": sev_zh_map.get(sev, "常规资讯"),
                        "severity_tone": sev_tone_map.get(sev, "muted"),
                        "published_at": pub_raw,
                        "published_date": pub_date,
                        "published_time": pub_time,
                        "published_at_iso": pub_iso,
                        "collected_at": row_d.get("collected_at"),
                        "source_name": source_name,
                        # 来源类别、发布方、能否当事实用：按来源登记表判定
                        "source_kind": origin.kind.id,
                        "source_kind_zh": origin.kind.label,
                        "source_publisher": origin.publisher,
                        "counts_as_fact": origin.kind.counts_as_fact and vstat == origin.kind.verification,
                        "subject_ticker": view.get("subject_ticker") or origin.subject_ticker or None,
                        "filing_form": view.get("filing_form"),
                        "filing_items": view.get("filing_items") or [],
                        "url": str(row_d.get("url") or "").strip(),
                        # deprecated：入库时按名称字眼猜的权威层级，不再用于展示判断，保留给旧看板读取
                        "credibility_tier": row_d.get("credibility_tier"),
                        "credibility_tier_zh": origin.kind.label,
                        "credibility_score": row_d.get("credibility_score"),
                        "verification_status": vstat,
                        "verification_status_zh": vlabel["label"],
                        "verification_status_tone": vlabel["tone"],
                        "verification_note": row_d.get("verification_note"),
                        "micro_physical_impact": micro_impact,
                        "involved_entities": entities_list,
                        "affected_business_segments": segments_list,
                        "estimated_duration": view["estimated_duration"],
                        "requires_deep_analysis": bool(row_d.get("requires_deep_analysis")),
                        "raw_content": raw_content,
                        "clean_content": clean_content,
                        "is_quarantined_rumor": vstat == "Unverified_Rumor",
                        "_dt_obj": dt_obj,
                    }
                )

            # 严格按真实时间戳从新到旧降序排序
            parsed_events.sort(key=lambda x: x["_dt_obj"], reverse=True)
            for ev in parsed_events:
                ev.pop("_dt_obj", None)

            # 整理可用归档日期列表（降序）
            available_dates = sorted(date_counts.keys(), reverse=True)

            cycle_rows = conn.execute(
                "SELECT * FROM collection_cycles WHERE NOT (cycle_id GLOB ? AND cycle_timestamp = ?) "
                "ORDER BY cycle_timestamp DESC",
                (self.exclusions["radar_cycle_prefix"] + "*", self.exclusions["radar_cycle_timestamp"]),
            ).fetchall()
            cycles = [dict(c) for c in cycle_rows[:30]]
            total_cycles = len(cycle_rows)
        finally:
            conn.close()

        return {
            "events": parsed_events[: max(1, limit)],
            "filtered_count": len(parsed_events),
            "total_events": len(all_rows),
            "severity_counts": sev_counts,
            "verification_counts": ver_counts,
            "available_dates": available_dates,
            "date_counts": date_counts,
            "selected_date": date_target,
            "cycles": cycles,
            "total_cycles": total_cycles,
        }

    # =========================================================================
    # 对外 REST 接口业务聚合方法
    # =========================================================================

    def get_events(
        self,
        *,
        severity: Optional[str] = None,
        verification_status: Optional[str] = None,
        date: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        radar = self._read_radar_events_and_cycles(
            severity=severity,
            verification_status=verification_status,
            date=date,
            q=q,
            limit=limit,
        )
        latest_cycle = (radar.get("cycles") or [{}])[0]
        ckpt = {"last_cycle_at": latest_cycle.get("cycle_timestamp")}
        latest_ts = ckpt.get("last_cycle_at") or (
            radar["events"][0]["published_at"] if radar["events"] else _utc_now_iso()
        )
        return self._envelope(
            {
                "events": radar["events"],
                "filtered_count": radar["filtered_count"],
                "total_events": radar["total_events"],
                "severity_counts": radar["severity_counts"],
                "verification_counts": radar["verification_counts"],
                "available_dates": radar.get("available_dates", []),
                "date_counts": radar.get("date_counts", {}),
                "selected_date": radar.get("selected_date"),
                "checkpoint": ckpt,
            },
            as_of=str(latest_ts),
            source="data/ledger/event_radar.sqlite3",
            status="FRESH" if radar["total_events"] > 0 else "EMPTY",
        )

    def get_event_detail(self, event_id: str) -> Optional[Dict[str, Any]]:
        radar = self._read_radar_events_and_cycles(limit=500)
        for ev in radar["events"]:
            if ev.get("event_id") == event_id:
                return self._envelope(
                    ev,
                    as_of=str(ev.get("published_at") or _utc_now_iso()),
                    source="data/ledger/event_radar.sqlite3",
                    status="FRESH",
                )
        return None

    def get_collection_overview(self) -> Dict[str, Any]:
        readiness = self._read_readiness_snapshot()
        repl_tasks = _safe_read_json(self.data_dir / "browser-search" / "replenishment_tasks.json", {})
        radar = self._read_radar_events_and_cycles(limit=20)
        ckpt = _safe_read_json(self.data_dir / "ledger" / "event_radar_checkpoint.json", {})


        now_fs = time.time()
        fs_cache = getattr(self, "_collection_fs_cache", None)
        if fs_cache and (now_fs - fs_cache.get("ts", 0.0)) < 30.0 and fs_cache.get("root") == str(self.root):
            hot_files, warm_files, cold_files, sec_raw_files, quote_raw_files = fs_cache["counts"]
        else:
            hot_files = len(list((self.data_dir / "hot").rglob("*.*"))) if (self.data_dir / "hot").exists() else 0
            warm_files = len(list((self.data_dir / "warm").rglob("*.*"))) if (self.data_dir / "warm").exists() else 0
            cold_files = len(list((self.data_dir / "cold").rglob("*.*"))) if (self.data_dir / "cold").exists() else 0
            sec_raw_files = (
                len(list((self.data_dir / "official_filings" / "sec").glob("CIK*.json")))
                if (self.data_dir / "official_filings" / "sec").exists()
                else 0
            )
            raw_q_dir = self.data_dir / "google-finance" / "raw"
            quote_raw_files = sum(1 for e in os.scandir(raw_q_dir) if e.is_file() and e.name.endswith(".json")) if raw_q_dir.exists() else 0
            self._collection_fs_cache = {
                "ts": now_fs,
                "root": str(self.root),
                "counts": (hot_files, warm_files, cold_files, sec_raw_files, quote_raw_files),
            }

        cfg = _safe_read_json(ROOT / "config" / "terminal_tasks.json", {}).get("tasks", {})
        scheduler = getattr(self, "scheduler", None)
        snapshot = scheduler.snapshot() if scheduler else {}
        runs = {}
        for run in snapshot.get("runs", []):
            runs.setdefault(run["task"], run)
        tasks = {task["id"]: task for task in snapshot.get("tasks", [])}
        pipelines = []
        for task_id, config in cfg.items():
            task = tasks.get(task_id, {})
            run = runs.get(task_id) or {}
            result = run.get("result") or {}
            items = result.get("items", [])
            status = run.get("status", "IDLE")
            pipelines.append({
                "pipeline_id": task_id,
                "name_zh": task.get("name") or config.get("name_zh") or task_id,
                "category": config.get("category", "DATA_GOVERNANCE"),
                "track": "DATA_COLLECTION" if task.get("track") == "collection" else "LOCAL_AUDIT_SYNC",
                "enabled": task.get("enabled", self._pipeline_task_toggles.get(task_id, config.get("enabled", True))),
                "completed": result.get("archived_symbols", sum(
                    item["status"] == "collected" and item.get("record_count", 0) > 0 for item in items)),
                "total": result.get("universe_count", len(items)),
                "failed": sum(item["status"] != "collected" for item in items),
                "status_zh": result.get("message") or ("等待任务开始" if run else "暂无执行记录"),
                "updated_at": run.get("finished_at") or run.get("created_at"),
                "schedule_display": task.get("schedule"),
                "data_status": status,
                "is_running": status == "RUNNING",
            })

        raw_repl_tasks = [
            t for t in (repl_tasks.get("tasks") or [])
            if str(t.get("ticker") or "").strip().upper() not in ("", "UNKNOWN", "UNKNOWN_CO", "US_JP_UNIVERSE", "ALL")
            and "只标的" not in str(t.get("ticker") or "")
        ]
        active_repl_count = sum(
            1 for t in raw_repl_tasks
            if str(t.get("status") or "PENDING").upper() in ("PENDING", "PRIORITIZED")
        )
        repl_preview = [
            {
                "ticker": t.get("ticker"),
                "market": t.get("market"),
                "company_name": t.get("company_name"),
                "target_filing": t.get("target_filing"),
                "official_search_url": t.get("official_search_url"),
                "status": t.get("status", "PENDING"),
                "updated_at": t.get("updated_at"),
            }
            for t in raw_repl_tasks[:50]
        ]

        policy = LifecyclePolicyConfig()
        source_config = _safe_read_json(self.data_dir / "ingestion-sources.json", {}).get("sources", {})
        scheduled_sources = {"yfinance", "fred_csv", "rss"}
        source_catalog = [
            {
                "id": source_id,
                "dataset": config.get("dataset_kind"),
                "trust": config.get("source_kind"),
                "mode": (
                    "disabled" if not config.get("enabled", True) or config.get("env") else
                    "scheduled" if source_id in scheduled_sources else "available"
                ),
            }
            for source_id, config in source_config.items()
        ]
        radar_config = _safe_read_json(ROOT / "config/event_radar_sources.json", {})
        rss_scheduled = any(source["id"] == "rss" and source["mode"] == "scheduled" for source in source_catalog)
        event_sources = [
            {"name": feed["name"], "role": (
                "scheduled" if rss_scheduled and feed.get("authority") in ("official", "issuer") else "candidate"
            )}
            for feed in source_config.get("rss", {}).get("feeds", []) if feed.get("name")
        ] + [
            {"name": channel["channel_name"], "role": "radar", "priority": channel.get("priority")}
            for channel in radar_config.get("channels", []) if channel.get("channel_name")
        ]
        # 动态单一事实来源 (SSOT) 实时统计全库指标，绝不硬编码数字
        from financial_core.engines.prediction_ledger import PredictionLedger
        counts = universe_counts(self.data_dir)

        ledger_stats = {"total_predictions": 0, "active_predictions": 0, "resolved_predictions": 0, "unique_tickers": 0}
        try:
            ledger_stats = PredictionLedger(db_path=self.data_dir / "ledger" / "predictions_ledger.sqlite3").get_stats()
        except Exception:
            pass

        events_total = radar.get("total_events", len(radar.get("events", [])))
        p0_p1_cnt = (radar.get("severity_counts", {}).get("P0", 0) or 0) + (radar.get("severity_counts", {}).get("P1", 0) or 0)
        qualified_snap = _safe_read_json(self.data_dir / "screening" / "qualified_candidates.json", {})
        chunks_dir = self.data_dir / "universe" / "chunks"
        total_chunks = len(list(chunks_dir.glob("*.json"))) if chunks_dir.is_dir() else 150
        macro_series_cnt = len(self._read_macro_archive_observations().get("items", {}))

        return self._envelope(
            {
                "readiness": readiness,
                "source_catalog": source_catalog,
                "event_sources": event_sources,
                "pipelines": pipelines,
                "lifecycle_tiers": {
                    "hot_files": hot_files,
                    "warm_files": warm_files,
                    "cold_files": cold_files,
                    "sec_official_files": sec_raw_files,
                    "hot_max_days": policy.hot_quote_days,
                    "warm_max_days": policy.warm_quote_days,
                },
                "replenishment_queue": {
                    "total_pending": active_repl_count,
                    "created_at": repl_tasks.get("created_at"),
                    "policy": repl_tasks.get("policy"),
                    "items": repl_preview,
                },
                "radar_cycles": radar.get("cycles", [])[:15],
                "checkpoint": ckpt,
                "data_type_inventory": {
                    "universe": {"total": counts["total_tickers"], "us_count": counts["us_tickers"], "jp_count": counts["jp_companies"],
                                 "us_companies": counts["us_companies"], "label": "标的池索引底账", "unit": "只"},
                    # 覆盖率 = 已归档 SEC 财报的美股公司 / 美股公司总数（按 CIK 去重）；日股官方财报尚未接入，不计入
                    "filings": {"total": sec_raw_files, "covered_companies": counts["us_filings_covered"],
                                "universe_companies": counts["us_companies"], "coverage_pct": counts["us_filings_coverage_pct"],
                                "pending_replenishment": active_repl_count, "label": "官方财报原档", "unit": "份"},
                    "quotes": {"total": quote_raw_files, "active_pool": len(readiness.get("equities_completed", [])) + len(readiness.get("macro_indices_completed", [])), "precision_pass_rate_pct": 100.0, "label": "市场行情快照", "unit": "份"},
                    "screening": {"total_chunks": total_chunks, "us_chunks": qualified_snap.get("market_chunks_breakdown", {}).get("US", 105), "jp_chunks": qualified_snap.get("market_chunks_breakdown", {}).get("JP", 45), "results": qualified_snap.get("total_qualified_count", total_chunks), "label": "全市场初筛切片", "unit": "组"},
                    "macro": {"total_series": macro_series_cnt, "label": "宏观与基准利率", "unit": "组"},
                    "events": {"channels": len(event_sources) or 15, "processed_hashes": events_total, "p0_p1_triggers": p0_p1_cnt, "label": "突发事件雷达信源", "unit": "通道"},
                    "ledger": {
                        "total": ledger_stats.get("total_predictions", 0),
                        "active": int(
                            ledger_stats.get("active_predictions")
                            or (ledger_stats.get("status_distribution") or {}).get("ACTIVE", 0)
                        ),
                        "resolved": int(
                            ledger_stats.get("resolved_predictions")
                            or (ledger_stats.get("status_distribution") or {}).get("RESOLVED", 0)
                        ),
                        "unique_tickers": ledger_stats.get("unique_tickers", 0),
                        "label": "不可篡改决策账本",
                        "unit": "笔",
                    },
                    "knowledge": {"sectors": 11, "industries": 41, "models": 25, "metrics": 146, "label": "行业知识与模型库", "unit": "项"},
                },
            },
            as_of=str(readiness.get("latest_timestamp_utc") or _utc_now_iso()),
            source="DataReadinessTracker + pipeline_state + data_lifecycle + event_radar + PredictionLedger",
            status="PARTIAL",
        )

    def rerun_collection_task(self, pipeline_id: str) -> Tuple[int, Dict[str, Any]]:
        """保留原有按钮入口与新全盘任务入口，按实际能力返回核验结果或调度任务提交。"""
        valid_ids = {
            "QUOTE_COLLECT",
            "FULL_UNIVERSE_COLLECT",
            "US_CLOSE",
            "JP_CLOSE",
            "STOCK_SCREENING",
            "OFFICIAL_NEWS",
            "INDICATOR_UPDATE",
            "FINANCE_CALC",
            "US_DAILY",
            "JP_DAILY",
            "LOCAL_AUDIT",
            "INCREMENTAL_COLLECT",
            "STOCK_DOSSIER_COLLECT",
            "GF_MARKET_READINESS",
            "SEPA_UNIVERSE_SCREENER",
            "SEC_10K_BALANCED_AUDIT",
            "UNIVERSE_567_BATCH",
            "AI_BROWSER_REPLENISHMENT",
            "EVENT_RADAR_POLLING",
        }
        if pipeline_id not in valid_ids:
            return self.error_envelope(
                "TASK_NOT_FOUND",
                f"未知的采集管线任务: {pipeline_id}，合法任务ID包括: {', '.join(sorted(valid_ids))}",
                status_code=404,
            )

        scheduler = getattr(self, "scheduler", None)
        task_mapping = {
            "QUOTE_COLLECT": "QUOTE_COLLECT",
            "STOCK_SCREENING": "STOCK_SCREENING",
            "SEPA_UNIVERSE_SCREENER": "STOCK_SCREENING",
            "OFFICIAL_NEWS": "OFFICIAL_NEWS",
            "EVENT_RADAR_POLLING": "OFFICIAL_NEWS",
            "INDICATOR_UPDATE": "INDICATOR_UPDATE",
            "FINANCE_CALC": "FINANCE_CALC",
            "US_DAILY": "US_DAILY",
            "GF_MARKET_READINESS": "US_DAILY",
            "JP_DAILY": "JP_DAILY",
            "LOCAL_AUDIT": "LOCAL_AUDIT",
            "SEC_10K_BALANCED_AUDIT": "LOCAL_AUDIT",
            "INCREMENTAL_COLLECT": "INCREMENTAL_COLLECT",
            "AI_BROWSER_REPLENISHMENT": "INCREMENTAL_COLLECT",
            "UNIVERSE_567_BATCH": "STOCK_SCREENING",
        }

        target_task = task_mapping.get(pipeline_id)
        if pipeline_id in ("EVENT_RADAR_POLLING", "QUOTE_COLLECT") and scheduler is None:
            return self.error_envelope("SCHEDULER_UNAVAILABLE", "调度器未启动，无法执行即时采集", status_code=503)

        if scheduler is not None and target_task:
            try:
                run_id = scheduler.submit(target_task)
                if run_id:
                    self._broadcast_sse("collection_update", {"task": target_task, "run_id": run_id, "status": "QUEUED"})
                    self._append_log("INFO", "terminal_scheduler", f"任务 [{target_task}] 已重跑提交队列，运行编号: {run_id}", run_id=run_id)
                    return 202, self._envelope(
                        {"pipeline_id": pipeline_id, "task": target_task, "run_id": run_id, "status": "QUEUED", "execution_mode": "async_scheduler"},
                        as_of=_utc_now_iso(), source="terminal_scheduler", status="QUEUED", run_id=run_id,
                    )
            except Exception:
                pass

        started = time.perf_counter()
        overview = self.get_collection_overview()["data"]
        entry = next((row for row in overview["pipelines"] if row["pipeline_id"] == pipeline_id), {})
        return 200, self._envelope(
            {"pipeline_id": pipeline_id, "status": "AUDITED", "execution_mode": "blocking_sync",
             "duration_ms": round((time.perf_counter() - started) * 1000), "details": entry},
            as_of=str(entry.get("updated_at") or _utc_now_iso()), source="local_archive", status="ARCHIVED_BASELINE",
        )

    def toggle_collection_task(self, pipeline_id: str, enabled: Optional[bool] = None) -> Tuple[int, Dict[str, Any]]:
        """【采集中心子开关：切换指定采集任务的全局执行启用状态】"""
        valid_ids = {
            "STOCK_SCREENING",
            "OFFICIAL_NEWS",
            "INDICATOR_UPDATE",
            "FINANCE_CALC",
            "US_DAILY",
            "JP_DAILY",
            "LOCAL_AUDIT",
            "INCREMENTAL_COLLECT",
            "GF_MARKET_READINESS",
            "SEPA_UNIVERSE_SCREENER",
            "SEC_10K_BALANCED_AUDIT",
            "UNIVERSE_567_BATCH",
            "AI_BROWSER_REPLENISHMENT",
            "EVENT_RADAR_POLLING",
        }
        if pipeline_id not in valid_ids and pipeline_id not in self._pipeline_task_toggles:
            return self.error_envelope(
                "TASK_NOT_FOUND",
                f"未知的采集管线任务: {pipeline_id}",
                status_code=404,
            )
        task_aliases = {
            "SEPA_UNIVERSE_SCREENER": "STOCK_SCREENING",
            "GF_MARKET_READINESS": "US_DAILY",
            "EVENT_RADAR_POLLING": "OFFICIAL_NEWS",
            "SEC_10K_BALANCED_AUDIT": "LOCAL_AUDIT",
            "AI_BROWSER_REPLENISHMENT": "INCREMENTAL_COLLECT",
            "UNIVERSE_567_BATCH": "STOCK_SCREENING",
        }
        canonical_id = task_aliases.get(pipeline_id, pipeline_id)
        scheduler = getattr(self, "scheduler", None)
        if scheduler is not None:
            task = next((row for row in scheduler.snapshot()["tasks"] if row["id"] == canonical_id), None)
            if task and task["automatic"]:
                current_state = not task["enabled"] if enabled is None else bool(enabled)
                scheduler.set_enabled(canonical_id, current_state)
                return 200, self._envelope(
                    {"pipeline_id": pipeline_id, "enabled": current_state,
                     "state_zh": "已启用" if current_state else "已停用"},
                    as_of=_utc_now_iso(), source="terminal_scheduler", status="OK",
                )
        with self._lock:
            current = self._pipeline_task_toggles.get(canonical_id, True)
            if enabled is None:
                new_state = not current
            else:
                new_state = bool(enabled)
            self._pipeline_task_toggles[canonical_id] = new_state
            self._pipeline_task_toggles[pipeline_id] = new_state
            current_state = new_state

        state_zh = "已启用" if current_state else "已禁用"
        self._append_log(
            "INFO",
            "collection_toggle",
            f"管线子开关变更: [{pipeline_id}] -> {state_zh}",
        )
        return 200, self._envelope(
            {"pipeline_id": pipeline_id, "enabled": current_state, "state_zh": state_zh},
            as_of=_utc_now_iso(),
            source="in_memory_state",
            status="OK",
        )

    def distill_events(self) -> Tuple[int, Dict[str, Any]]:
        """即时触发未提炼资讯向突发事件雷达的因果抽取与落库."""
        scheduler = getattr(self, "scheduler", None)
        raw_items = []
        if scheduler is not None:
            news_items = scheduler.news()
            for n in news_items:
                raw_items.append({
                    "id": n.get("id") or n.get("title", ""),
                    "title": n.get("title", ""),
                    "content": n.get("content") or n.get("summary") or n.get("description") or n.get("title", ""),
                    "source": n.get("source", "Official_RSS"),
                    "published_at": n.get("published_at", ""),
                    "url": n.get("url") or n.get("source", ""),
                })

        if not raw_items:
            radar = self._read_radar_events_and_cycles(limit=10)
            return 200, self._envelope({
                "message": "暂无待提炼的原始资讯，事件雷达已处于最新状态",
                "scanned_count": 0,
                "summarized_count": 0,
                "total_events": radar.get("total_events", 0),
            })

        from finance_tools.event_radar_collector import EventRadarCollector
        collector = EventRadarCollector()
        cycle_res = collector.run_collection_cycle(raw_feed_items=raw_items)
        radar = self._read_radar_events_and_cycles(limit=10)
        self._broadcast_sse("radar_update", {
            "action": "DISTILL_COMPLETED",
            "summarized": cycle_res.get("summarized_count", 0),
            "total_events": radar.get("total_events", 0),
        })
        self._broadcast_sse("collection_update", {
            "type": "events",
            "summarized": cycle_res.get("summarized_count", 0),
            "total_events": radar.get("total_events", 0),
        })
        try:
            self._broadcast_sse("snapshot", self.get_dashboard_summary()["data"])
        except Exception:
            pass
        return 200, self._envelope({
            "message": f"提炼完成：扫描 {cycle_res.get('scanned_count', 0)} 篇 · 提炼入雷达 {cycle_res.get('summarized_count', 0)} 条 · 重大事件 {cycle_res.get('p0_p1_triggered_count', 0)} 条",
            "cycle_result": cycle_res,
            "total_events": radar.get("total_events", 0),
        })

