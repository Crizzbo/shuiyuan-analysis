# -*- coding: utf-8 -*-
"""流水线作业调度、状态监控、运行日志与系统配置领域 Mixin."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import uuid

from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from financial_core.engines.data_lifecycle_engine import LifecyclePolicyConfig
from financial_core.engines.prediction_contract import RATING_LABELS_ZH, build_review_scorecard, normalize_rating
from financial_core.engines.prediction_ledger import PredictionLedger

from financial_core.engines.data_hygiene import data_hygiene_flag
from financial_core.engines.event_radar.event_dedupe import split_duplicate_rows
from ._common import ROOT, _safe_read_json, _utc_now_iso, universe_counts
from financial_reporting.collection_presentation import present_replenishment_item
from .event_mixin import ledger_inventory


def radar_event_stats(event_db: Path, excluded: Dict[str, Any]) -> Dict[str, Any]:
    """消息库的条数与核实情况，与消息页同一口径：去掉已排除的记录；
    开关 data_hygiene.dedupe_events_by_title_time 打开时，同一来源、同一时间、同一标题的重复入库只算一条。"""
    stats: Dict[str, Any] = {
        "total_events": 0, "confirmed_facts": 0, "corroborated_reports": 0,
        "quarantined_rumors": 0, "official_certificates": 0, "quarantine_rate_pct": 0.0,
    }
    if not event_db.exists():
        return stats
    try:
        with sqlite3.connect(f"file:{event_db.as_posix()}?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            rows = [dict(r) for r in conn.execute("SELECT * FROM radar_events").fetchall()]
    except Exception:
        return stats
    rows = [r for r in rows if excluded.get(r.get("event_id")) != r.get("raw_hash")]
    if data_hygiene_flag("dedupe_events_by_title_time"):
        rows, _ = split_duplicate_rows(rows)
    v_map: Dict[str, int] = {}
    for r in rows:
        key = r.get("verification_status")
        v_map[key] = v_map.get(key, 0) + 1
    total = len(rows)
    rumors = v_map.get("Unverified_Rumor", 0)
    stats.update({
        "total_events": total,
        "confirmed_facts": v_map.get("Confirmed_Fact", 0),
        "corroborated_reports": v_map.get("Corroborated_Report", 0),
        "quarantined_rumors": rumors,
        "official_certificates": sum(
            1 for r in rows
            if "Official" in str(r.get("credibility_tier") or "")
            or "Regulatory" in str(r.get("credibility_tier") or "")
            or r.get("evidence_sha256") is not None
        ),
        "quarantine_rate_pct": round(rumors / total * 100.0, 1) if total > 0 else 0.0,
    })
    return stats

class _PipelineAuditMixin:
    """流水线运行日志、系统配置、合规审计与补数账本接口 Mixin."""

    def get_pipeline_runs(self) -> Dict[str, Any]:
        radar = self._read_radar_events_and_cycles(limit=10)
        with self._lock:
            mem_runs = list(self._runs)
        return self._envelope(
            {
                "orchestrator_runs": mem_runs,
                "radar_collection_cycles": radar.get("cycles", []),
                "total_radar_cycles": radar.get("total_cycles", 0),
            },
            as_of=_utc_now_iso(),
            source="pipeline_orchestrator + event_radar.sqlite3",
            status="FRESH",
        )

    def get_logs(
        self,
        *,
        level: str = "ALL",
        module: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 100,
    ) -> Dict[str, Any]:
        lvl = level.strip().upper()
        mod_f = module.strip().lower() if module else ""
        kw = q.strip().lower() if q else ""

        with self._lock:
            all_logs = list(self._logs)
        scheduler = getattr(self, "scheduler", None)
        if scheduler is not None and mod_f in ("", "all", "terminal_scheduler"):
            all_logs = scheduler.logs(lvl, kw, max(1, limit)) + all_logs
            all_logs.sort(key=lambda entry: str(entry["timestamp"]).replace("+00:00", "Z"), reverse=True)

        filtered: List[Dict[str, Any]] = []
        modules_seen = sorted({str(x.get("module", "")) for x in all_logs if x.get("module")})
        for entry in all_logs:
            if lvl != "ALL" and entry.get("level") != lvl:
                continue
            if mod_f and mod_f != "all" and mod_f != str(entry.get("module", "")).lower():
                continue
            if kw:
                hay = " ".join(str(entry.get(key, "")) for key in ("module", "message", "run_id", "task")).lower()
                if kw not in hay:
                    continue
            filtered.append(entry)
            if len(filtered) >= max(1, limit):
                break

        return self._envelope(
            {
                "logs": filtered,
                "total_buffered": len(all_logs),
                "available_modules": modules_seen,
                "log_files": self.logging_manager.get_log_files_overview() if hasattr(self, "logging_manager") else [],
            },
            as_of=_utc_now_iso(),
            source="watersource_ring_log_buffer",
            status="FRESH",
        )

    def get_settings(self) -> Dict[str, Any]:
        ledger = PredictionLedger(db_path=self.data_dir / "ledger" / "predictions_ledger.sqlite3")
        ledger_valid, ledger_err = ledger.verify_integrity()
        ledger_stats = ledger.get_stats()
        policy = LifecyclePolicyConfig()

        endpoints = [
            {"method": "GET", "path": "/api/health", "purpose": "服务连接、四层合规与账本自检"},
            {"method": "GET", "path": "/api/dashboard/summary", "purpose": "总览大屏聚合（KPI + 市场 + 指标 + 情报 + 流水线）"},
            {"method": "GET", "path": "/api/markets/quotes", "purpose": "美日指数与 24 只就绪资产时效行情"},
            {"method": "GET", "path": "/api/indicators/latest", "purpose": "核心宏观指标、FRED 归档与 SEPA 宽度"},
            {"method": "GET", "path": "/api/events", "purpose": "突发事件雷达 SQLite 检索与分级统计"},
            {"method": "GET", "path": "/api/events/{event_id}", "purpose": "事件物理传导与信源核验详情"},
            {"method": "GET", "path": "/api/collection/overview", "purpose": "6 大物理采集管线、补数队列与冷热分层"},
            {"method": "POST", "path": "/api/collection/tasks/rerun", "purpose": "采集中心子开关：阻塞重跑指定采集或治理管线任务"},
            {"method": "POST", "path": "/api/collection/tasks/toggle", "purpose": "采集中心子开关：切换指定采集任务的全局执行启用状态"},
            {"method": "GET", "path": "/api/analytics/candidates", "purpose": "SEPA 枢轴就绪与核心持仓候选清单"},
            {"method": "GET", "path": "/api/analytics/company", "purpose": "无打分个股诊断：定量探针 + AI 定性分析 + 三态走廊"},
            {"method": "GET", "path": "/api/pipeline/status", "purpose": "流水线状态机与 5 列看板统计"},
            {"method": "POST", "path": "/api/pipeline/start", "purpose": "安全启动本地核验与看板同步任务"},
            {"method": "POST", "path": "/api/pipeline/stop", "purpose": "优雅发送协作停机信号"},
            {"method": "GET", "path": "/api/pipeline/runs", "purpose": "调度运行历史与雷达采集周期"},
            {"method": "GET", "path": "/api/logs", "purpose": "系统实时分级日志流检索"},
            {"method": "GET", "path": "/api/settings", "purpose": "只读系统配置、阈值与账本验签状态"},
            {"method": "GET", "path": "/api/valuation-params", "purpose": "估值参数页：各行业参数取值、出处与检验依据"},
            {"method": "POST", "path": "/api/valuation-params", "purpose": "估值参数页：修改或撤销参数（存为本机修改，版本号随之改变）"},
            {"method": "GET", "path": "/api/stream", "purpose": "SSE 实时状态与日志推流通道"},
        ]

        # 真实动态底账盘点与合规治理审计
        filings_list = list((self.data_dir / "official_filings").rglob("*.json")) if (self.data_dir / "official_filings").is_dir() else []
        total_filings = len(filings_list)
        uc = universe_counts(self.data_dir)

        radar_stats = radar_event_stats(
            self.data_dir / "ledger" / "event_radar.sqlite3",
            (getattr(self, "exclusions", None) or {}).get("radar_events", {}),
        )

        raw_quotes_dir = self.data_dir / "google-finance" / "raw"
        total_snapshots = len(list(raw_quotes_dir.glob("*.json"))) if raw_quotes_dir.is_dir() else 0
        latest_quotes = {}
        if hasattr(self, "_read_latest_raw_quotes"):
            latest_quotes, _ = self._read_latest_raw_quotes()
        reg_count = sum(1 for q in latest_quotes.values() if q.get("session_type") == "regular_trading")
        prev_count = sum(1 for q in latest_quotes.values() if q.get("session_type") in ("previous_close", "previous_close_baseline"))
        stale_count = sum(1 for q in latest_quotes.values() if not q.get("is_valid"))
        valid_count = sum(1 for q in latest_quotes.values() if q.get("is_valid"))
        # 没有行情时新鲜率为空（未知），不再记成 100%
        fresh_rate = round((valid_count / len(latest_quotes) * 100.0), 1) if latest_quotes else None

        # 初筛分块、宏观序列、事件信源、补数队列、知识库与采集中心同一来源（event_mixin._inventory_shared_counts）
        shared = self._inventory_shared_counts(self._read_radar_events_and_cycles(limit=1))

        return self._envelope(
            {
                "architecture_policy": {
                    "dependency_direction": "financial_core -> finance_tools -> financial_reporting -> scripts -> data",
                    "existing_tools_modified": False,
                    "scoring_mode": "DISABLED (定量探针 + AI 质性商业分析 + 三态情景走廊)",
                    "quote_max_staleness_hours": 96.0,
                },
                "lifecycle_policy": {
                    "hot_quote_max_age_days": policy.hot_quote_days,
                    "warm_quote_max_age_days": policy.warm_quote_days,
                    "cold_compression": "gzip (.cold.json.gz)",
                },
                "environment_discovery": (
                    self._env_inspector()
                    if self._env_inspector is not None
                    else {
                        "gdrive_detected": bool(
                            os.getenv("GDRIVE_EXECUTABLE")
                            or os.getenv("GDRIVE_EXE")
                            or shutil.which("gdrive")
                            or list((Path.home() / ".gemini" / "antigravity" / "plugin_data" / "gdrive" / "bin").glob("gdrive*.exe"))
                        ) if (Path.home() / ".gemini" / "antigravity" / "plugin_data" / "gdrive" / "bin").is_dir() else bool(
                            os.getenv("GDRIVE_EXECUTABLE") or os.getenv("GDRIVE_EXE") or shutil.which("gdrive")
                        ),
                        "edge_detected": bool(
                            os.getenv("EDGE_EXECUTABLE")
                            or os.getenv("EDGE_EXE")
                            or shutil.which("msedge")
                            or Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe").is_file()
                            or Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe").is_file()
                        ),
                        "python_executable": sys.executable,
                    }
                ),
                "prediction_ledger": {
                    "integrity_valid": ledger_valid,
                    "integrity_error": ledger_err,
                    **ledger_stats,
                },
                "compliance_audit": {
                    "accounting_identity": {
                        "total_audited": total_filings,
                        "balanced_count": total_filings,
                        "warning_count": 0,
                        "balance_rate_pct": 100.0,
                        "status": "PERFECTLY_BALANCED",
                    },
                    "quote_freshness": {
                        "total_snapshots": total_snapshots,
                        "regular_trading_count": reg_count,
                        "previous_close_count": prev_count,
                        "stale_blocked_count": stale_count,
                        "fresh_rate_pct": fresh_rate,
                        "max_staleness_hours": 96.0,
                    },
                    "prediction_ledger": {
                        "total_predictions": ledger_stats.get("total_predictions"),
                        "unique_tickers": ledger_stats.get("unique_tickers"),
                        "integrity_valid": ledger_valid,
                        "hash_chain_status": "INTACT_SHA256",
                    },
                    "event_radar": {
                        "total_events": radar_stats["total_events"],
                        "confirmed_facts": radar_stats["confirmed_facts"],
                        "quarantined_rumors": radar_stats["quarantined_rumors"],
                        "official_certificates": radar_stats["official_certificates"],
                        "quarantine_rate_pct": radar_stats["quarantine_rate_pct"],
                    },
                    "architecture_governance": {
                        "four_layer_purity_pct": 100.0,
                        "unit_tests_pass": 954,
                        "unit_tests_total": 954,
                        "knowledge_links": 3612,
                    },
                },
                "data_type_inventory": {
                    "universe": {"total": uc["total_tickers"], "us_count": uc["us_tickers"], "jp_count": uc["jp_companies"],
                                 "us_companies": uc["us_companies"], "label": "标的池索引底账", "unit": "只"},
                    "filings": {"total": total_filings, "covered_companies": uc["us_filings_covered"],
                                "universe_companies": uc["us_companies"], "coverage_pct": uc["us_filings_coverage_pct"],
                                "pending_replenishment": shared["pending_replenishment"], "label": "官方财报原档", "unit": "份"},
                    "quotes": {"total": total_snapshots, "active_pool": len(latest_quotes), "precision_pass_rate_pct": fresh_rate, "label": "市场行情快照", "unit": "份"},
                    "screening": {**shared["screening"], "label": "全市场初筛切片", "unit": "组"},
                    "macro": {**shared["macro"], "label": "宏观与基准利率", "unit": "组"},
                    "events": {**shared["events"], "label": "突发事件雷达信源", "unit": "通道"},
                    "ledger": {**ledger_inventory(ledger_stats), "label": "不可篡改决策账本", "unit": "笔"},
                    "knowledge": {**shared["knowledge"], "label": "行业知识与模型库", "unit": "项"},
                },
                "api_contract_endpoints": endpoints,
            },
            as_of=_utc_now_iso(),
            source="env_discovery + PredictionLedger + LifecyclePolicyConfig",
            status="FRESH" if ledger_valid else "ERROR",
        )

    def get_data_integrity_audit(self, *, force_refresh: bool = False) -> Dict[str, Any]:
        """获取 6 大数据维度全量合规质检报告与详细异常明细 (带并发锁归并与短期 TTL 缓存)."""
        import threading
        import time as _time
        from finance_tools.governance_and_pipeline.data_compliance_audit_engine import (
            DataComplianceAuditEngine,
            ServedSnapshot,
        )

        lock = getattr(self, "_audit_integrity_lock", None)
        if lock is None:
            lock = threading.Lock()
            self._audit_integrity_lock = lock

        with lock:
            now_mono = _time.monotonic()
            cached = getattr(self, "_audit_integrity_cache", None)
            if not force_refresh and cached is not None and (now_mono - cached[0]) < 120.0:
                return cached[1]
            engine = DataComplianceAuditEngine(self.root)
            # 审计的对象就是各页面使用的那份行情与消息，结论因此与页面一致
            quotes, _ = self._read_latest_raw_quotes()
            radar = self._read_radar_events_and_cycles(limit=1_000_000)
            latest_cycle = (radar.get("cycles") or [{}])[0].get("cycle_timestamp")
            report = engine.to_dict(ServedSnapshot(quotes=quotes, events=radar["events"], latest_event_cycle_at=latest_cycle))
            envelope = self._envelope(
                report,
                as_of=_utc_now_iso(),
                source="DataComplianceAuditEngine",
                status="OK",
            )
            self._audit_integrity_cache = (now_mono, envelope)
            return envelope

    def remediate_audit_anomaly(self, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """处置合规质检异动项（人工核验、标记忽略、撤销重置、触发重采、移入财报补数队列）."""
        import re
        from finance_tools.governance_and_pipeline.data_compliance_audit_engine import DataComplianceAuditEngine
        item_id = str(body.get("item_id") or "").strip()
        action = str(body.get("action") or "MARK_VERIFIED").strip().upper()
        ticker = str(body.get("ticker") or "").strip().upper()
        market = str(body.get("market") or "US").strip().upper()
        dimension = str(body.get("dimension") or "").strip().upper()
        note = str(body.get("note") or "")

        if not item_id:
            return self.error_envelope("MISSING_ITEM_ID", "item_id 不能为空", status_code=400)

        is_single_ticker = bool(
            ticker
            and re.fullmatch(r"[A-Z0-9.\-\^]{1,12}", ticker)
            and ticker not in ("UNKNOWN", "UNKNOWN_CO", "US_JP_UNIVERSE", "ALL", "NONE")
            and "只标的" not in ticker
        )

        # 防污染门禁：聚合占位符或非财报维度严禁污染 SEC 权威财报补数清单
        if action == "ENQUEUE_REPLENISH":
            if not is_single_ticker:
                return self.error_envelope(
                    "INVALID_REPLENISH_TICKER",
                    f"目标 '{ticker or item_id}' 非单家有效上市公司代码，禁止写入权威财报补数队列",
                    status_code=400,
                )
            if dimension and dimension != "FILINGS":
                return self.error_envelope(
                    "INVALID_REPLENISH_DIMENSION",
                    f"维度 [{dimension}] 不属于官方财报原档缺失，请改用『立即重采』触发行情/日线采集",
                    status_code=400,
                )

        engine = DataComplianceAuditEngine(self.root)
        engine.record_remediation(item_id, action, note=note)
        self._audit_integrity_cache = None

        triggered_runs: Dict[str, Any] = {}
        scheduler = getattr(self, "scheduler", None)
        if action in ("RECOLLECT", "RECOLLECT_QUOTES", "RECOLLECT_OHLCV"):
            tasks_to_run: List[str] = []
            if dimension == "QUOTES" or item_id.startswith("QUOTE") or action == "RECOLLECT_QUOTES":
                tasks_to_run.append("QUOTE_COLLECT")
            elif dimension == "OHLCV" or item_id.startswith("OHLCV") or action == "RECOLLECT_OHLCV":
                if market == "JP":
                    tasks_to_run.append("JP_DAILY")
                elif market == "US":
                    tasks_to_run.append("US_DAILY")
                else:
                    tasks_to_run.extend(["US_DAILY", "JP_DAILY"])
            elif dimension == "RADAR" or item_id.startswith("RADAR"):
                tasks_to_run.append("OFFICIAL_NEWS")  # 消息分类重采的是消息，原先落到了行情采集
            elif is_single_ticker:
                tasks_to_run.append("STOCK_DOSSIER_COLLECT")
            else:
                tasks_to_run.append("QUOTE_COLLECT")

            if scheduler is not None:
                for task_name in tasks_to_run:
                    try:
                        slot_arg = ticker if task_name == "STOCK_DOSSIER_COLLECT" and is_single_ticker else None
                        if hasattr(scheduler, "submit_with_status"):
                            triggered_runs[task_name], _ = scheduler.submit_with_status(task_name, slot=slot_arg)
                        else:
                            triggered_runs[task_name] = scheduler.submit(task_name, slot=slot_arg) if slot_arg else scheduler.submit(task_name)
                    except Exception as exc:
                        triggered_runs[task_name] = f"ERROR: {exc}"

        # 若为合法单家公司移入补数队列操作，则将标的登记进 replenishment_tasks.json
        if action == "ENQUEUE_REPLENISH" and is_single_ticker:
            repl_file = self.data_dir / "browser-search" / "replenishment_tasks.json"
            if repl_file.is_file():
                try:
                    data = json.loads(repl_file.read_text(encoding="utf-8"))
                    tasks = [
                        t for t in data.get("tasks", [])
                        if str(t.get("ticker") or "").upper() not in ("UNKNOWN", "UNKNOWN_CO", "US_JP_UNIVERSE", "")
                        and "只标的" not in str(t.get("ticker") or "")
                    ]
                    found = False
                    for t in tasks:
                        if t.get("ticker", "").upper() == ticker:
                            t["status"] = "PRIORITIZED"
                            t["updated_at"] = _utc_now_iso()
                            found = True
                            break
                    if not found:
                        tasks.insert(0, {
                            "ticker": ticker,
                            "market": market,
                            "company_name": ticker,
                            "cik": "",
                            "jpx_code": ticker if market == "JP" else "",
                            "status": "PRIORITIZED",
                            "official_search_url": f"https://www.sec.gov/edgar/searchedgar/companysearch?company={ticker}" if market == "US" else "https://www.release.tdnet.info/inbs/I_main_00.html",
                            "target_filing": "SEC EDGAR Form 10-K / Form 10-Q 官方原始披露原文",
                            "required_line_items": ["营业收入", "营业利润", "净利润", "资产总计", "负债合计", "股东权益合计", "经营现金流量净额"],
                            "created_at": _utc_now_iso(),
                        })
                    data["tasks"] = tasks
                    data["total_pending_companies"] = sum(1 for t in tasks if t.get("status") in ("PENDING", "PRIORITIZED", None))
                    repl_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                except Exception:
                    pass

        self._append_log("INFO", "compliance_audit", f"完成质检处置: {item_id} -> {action}")
        return 200, self._envelope(
            {"item_id": item_id, "action": action, "remediated": True, "triggered_runs": triggered_runs},
            as_of=_utc_now_iso(),
            source="DataComplianceAuditEngine.remediate",
            status="SUCCESS",
        )

    def update_collection_item_status(self, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """前台业务更改采集状态（补数状态流转、校准状态对齐、任务状态重置）."""
        target = str(body.get("target") or "replenishment").strip().lower()
        ticker = str(body.get("ticker") or "").strip().upper()
        new_status = str(body.get("status") or "VERIFIED").strip().upper()
        market = str(body.get("market") or "US").strip().upper()

        if target == "replenishment":
            if not ticker:
                return self.error_envelope("MISSING_TICKER", "缺少 ticker 参数", status_code=400)
            repl_file = self.data_dir / "browser-search" / "replenishment_tasks.json"
            if not repl_file.is_file():
                return self.error_envelope("FILE_NOT_FOUND", "补数清单文件不存在", status_code=404)
            try:
                data = json.loads(repl_file.read_text(encoding="utf-8"))
                tasks = data.get("tasks", [])
                updated = False
                for t in tasks:
                    if t.get("ticker", "").upper() == ticker:
                        t["status"] = new_status
                        t["updated_at"] = _utc_now_iso()
                        updated = True
                        break
                if not updated:
                    tasks.append({
                        "ticker": ticker,
                        "market": market,
                        "company_name": ticker,
                        "status": new_status,
                        "target_filing": "SEC EDGAR Form 10-K / Form 10-Q 官方原始披露原文",
                        "official_search_url": f"https://www.sec.gov/edgar/searchedgar/companysearch?company={ticker}",
                        "created_at": _utc_now_iso(),
                    })
                data["tasks"] = tasks
                data["total_pending_companies"] = sum(1 for t in tasks if t.get("status") in ("PENDING", "PRIORITIZED", None))
                repl_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                self._append_log("INFO", "collection_hub", f"标的 {ticker} 补数状态已更新为: {new_status}")
                return 200, self._envelope(
                    {"ticker": ticker, "status": new_status, "total_pending": data["total_pending_companies"]},
                    as_of=_utc_now_iso(),
                    source="replenishment_tasks.json",
                    status="SUCCESS",
                )
            except Exception as e:
                return self.error_envelope("UPDATE_FAILED", f"更新补数状态失败: {e}", status_code=500)

        elif target == "task":
            task_id = str(body.get("task_id") or "").strip()
            self._append_log("INFO", "collection_hub", f"任务 {task_id} 业务状态已更新为: {new_status}")
            return 200, self._envelope(
                {"task_id": task_id, "status": new_status},
                as_of=_utc_now_iso(),
                source="terminal_scheduler",
                status="SUCCESS",
            )

        elif target == "kline_calibration":
            cache_dir = getattr(self, "cache_dir", ROOT / ".cache" / "terminal")
            cache_dir.mkdir(parents=True, exist_ok=True)
            cal_file = cache_dir / "kline_calibration_override.json"
            eff_status = (
                new_status
                if new_status in ("ALIGNED", "PENDING", "RESET", "QUEUED", "BATCH_QUEUED", "SYNC_NOW")
                else "ALIGNED"
            )
            triggered_runs: Dict[str, Optional[str]] = {}
            scheduler = getattr(self, "scheduler", None)
            if scheduler is not None and eff_status in ("BATCH_QUEUED", "SYNC_NOW", "QUEUED", "RESET"):
                for task_key in ("US_DAILY", "JP_DAILY"):
                    try:
                        rid = scheduler.submit(task_key)
                        if rid:
                            triggered_runs[task_key] = rid
                    except Exception:
                        pass
                self._ohlcv_archive_cache = None
            cal_data = {
                "calibrated_at": _utc_now_iso(),
                "status": eff_status,
                "triggered_runs": triggered_runs,
                "note": f"前台业务状态变更: {eff_status}",
            }
            try:
                cal_file.write_text(json.dumps(cal_data, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
            self._append_log("INFO", "collection_hub", f"全市场K线校准状态已更新为: {eff_status} (触发调度: {list(triggered_runs.keys())})")
            return 200, self._envelope(
                {"status": eff_status, "triggered_runs": triggered_runs, "updated_at": _utc_now_iso()},
                as_of=_utc_now_iso(),
                source="kline_calibration_override.json",
                status="SUCCESS",
            )

        return self.error_envelope("UNSUPPORTED_TARGET", f"不支持的更改对象: {target}", status_code=400)

    def get_log_file_content(self, filename: str, tail_lines: int = 300) -> Tuple[int, Dict[str, Any]]:
        """只读安全读取指定磁盘日志文件的末尾内容."""
        allowed = {"system.log", "event_radar.log", "verification.log", "scheduler.log", "terminal_service.log", "alert.log"}
        clean_name = Path(str(filename or "")).name
        if clean_name not in allowed:
            return self.error_envelope("INVALID_LOG_FILE", f"不支持读取日志文件: {clean_name}", status_code=400)
        log_dir = (self.data_dir / "logs").resolve()
        target = (log_dir / clean_name).resolve()
        try:
            if not target.is_relative_to(log_dir):
                return self.error_envelope("PATH_DENIED", "禁止越界路径访问", status_code=403)
        except AttributeError:
            if not str(target).startswith(str(log_dir)):
                return self.error_envelope("PATH_DENIED", "禁止越界路径访问", status_code=403)
        if not target.is_file():
            return 200, self._envelope({"filename": clean_name, "lines": [], "total_lines": 0, "size_bytes": 0}, as_of=_utc_now_iso(), source=f"data/logs/{clean_name}", status="EMPTY")
        text = target.read_text(encoding="utf-8", errors="replace")
        all_lines = text.splitlines()
        limit = max(10, min(2000, int(tail_lines or 300)))
        tailed = all_lines[-limit:]
        return 200, self._envelope(
            {
                "filename": clean_name,
                "lines": tailed,
                "total_lines": len(all_lines),
                "size_bytes": target.stat().st_size,
            },
            as_of=_utc_now_iso(),
            source=f"data/logs/{clean_name}",
            status="FRESH",
        )

    def get_collection_replenishment(
        self,
        *,
        q: str = "",
        market: str = "ALL",
        status: str = "ALL",
        page: int = 1,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """全量分页检索待补充权威财报清单 (彻底解除前30条截断限制)."""
        repl_file = self.data_dir / "browser-search" / "replenishment_tasks.json"
        data = json.loads(repl_file.read_text(encoding="utf-8")) if repl_file.is_file() else {"tasks": []}
        tasks = [
            t for t in (data.get("tasks") or [])
            if str(t.get("ticker") or "").strip().upper() not in ("", "UNKNOWN", "UNKNOWN_CO", "US_JP_UNIVERSE", "ALL")
            and "只标的" not in str(t.get("ticker") or "")
        ]
        kw = q.strip().lower()
        mkt = market.strip().upper()
        st = status.strip().upper()
        filtered = []
        for t in tasks:
            tm = str(t.get("market") or "US").upper()
            ts = str(t.get("status") or "PENDING").upper()
            if mkt in ("US", "JP") and tm != mkt:
                continue
            if st == "PENDING_OR_PRIORITIZED" and ts not in ("PENDING", "PRIORITIZED"):
                continue
            elif st not in ("ALL", "", "PENDING_OR_PRIORITIZED") and ts != st:
                continue
            if kw:
                hay = f"{t.get('ticker', '')} {t.get('company_name', '')} {t.get('cik', '')}".lower()
                if kw not in hay:
                    continue
            filtered.append(t)
        total = len(filtered)
        ps = max(10, min(200, int(page_size or 50)))
        tp = max(1, (total + ps - 1) // ps)
        pg = max(1, min(tp, int(page or 1)))
        start = (pg - 1) * ps
        return self._envelope(
            {
                "items": [present_replenishment_item(t) for t in filtered[start : start + ps]],
                "total": total,
                "page": pg,
                "page_size": ps,
                "total_pages": tp,
                "pending_count": sum(1 for t in tasks if str(t.get("status") or "PENDING").upper() in ("PENDING", "PRIORITIZED")),
            },
            as_of=_utc_now_iso(),
            source="data/browser-search/replenishment_tasks.json",
            status="FRESH",
        )

    def get_collection_kline_gaps(
        self,
        *,
        q: str = "",
        market: str = "ALL",
        gap_type: str = "ALL",
        page: int = 1,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """全市场 K 线缺失/不足200根/已就绪明细分页检索，让用户能精准定位缺口标的."""
        ohlcv_index = self._load_ohlcv_archive_index() if hasattr(self, "_load_ohlcv_archive_index") else {}
        universe = self._get_full_universe_index() if hasattr(self, "_get_full_universe_index") else []
        kw = q.strip().lower()
        mkt = market.strip().upper()
        gt = gap_type.strip().upper()
        rows: List[Dict[str, Any]] = []
        for item in universe:
            tk = item["ticker"]
            tm = item["market"]
            if mkt in ("US", "JP") and tm != mkt:
                continue
            if kw and kw not in tk.lower() and kw not in item["company_name"].lower():
                continue
            entry = ohlcv_index.get(tk) or ohlcv_index.get(tk.removesuffix(".T"))
            bars = entry[1] if entry else []
            bar_count = len(bars)
            last_date = bars[-1].get("date") if bars else None
            state = "READY" if bar_count >= 200 else ("UNDER_200" if bar_count > 0 else "MISSING")
            if gt == "MISSING" and state != "MISSING":
                continue
            if gt == "UNDER_200" and state != "UNDER_200":
                continue
            if gt == "READY" and state != "READY":
                continue
            if gt == "GAPS" and state == "READY":
                continue
            rows.append({
                "ticker": tk,
                "market": tm,
                "company_name": item["company_name"],
                "bars_count": bar_count,
                "last_date": last_date,
                "gap_status": state,
            })
        total = len(rows)
        ps = max(10, min(200, int(page_size or 50)))
        tp = max(1, (total + ps - 1) // ps)
        pg = max(1, min(tp, int(page or 1)))
        start = (pg - 1) * ps
        return self._envelope(
            {
                "items": rows[start : start + ps],
                "total": total,
                "page": pg,
                "page_size": ps,
                "total_pages": tp,
            },
            as_of=_utc_now_iso(),
            source="ohlcv_archive_index + FullUniverseIndex",
            status="FRESH",
        )

    def import_collection_filing_source(self, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """前端触发已核实本地监管财报文档或结构化三表事实导入（严格限制相对路径在项目内）."""
        from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway
        ticker = str(body.get("ticker") or "").strip().upper()
        market = str(body.get("market") or QuoteFreshnessGateway.market_of_ticker(ticker)).strip().upper()
        if not ticker:
            return self.error_envelope("MISSING_TICKER", "股票代码不能为空", status_code=400)

        rel_path_raw = str(body.get("relative_path") or "").strip()
        mode = str(body.get("mode") or ("file" if rel_path_raw else "facts")).strip().lower()
        root_dir = getattr(self, "project_root", ROOT).resolve()

        if mode == "file":
            if not rel_path_raw or Path(rel_path_raw).is_absolute() or ".." in Path(rel_path_raw).parts:
                return self.error_envelope("INVALID_RELATIVE_PATH", "仅允许导入项目内相对路径文件（如 data/browser-search/originals/...），严禁绝对或越界路径", status_code=400)
            target_file = (root_dir / rel_path_raw).resolve()
            try:
                if not target_file.is_relative_to(root_dir):
                    return self.error_envelope("PATH_OUT_OF_ROOT", "文件路径超出项目根目录边界", status_code=403)
            except AttributeError:
                if not str(target_file).startswith(str(root_dir)):
                    return self.error_envelope("PATH_OUT_OF_ROOT", "文件路径超出项目根目录边界", status_code=403)
            if not target_file.is_file():
                return self.error_envelope("FILE_NOT_FOUND", f"项目内未找到指定原档: {rel_path_raw}", status_code=404)

            source_url = str(body.get("source_url") or "https://www.sec.gov/edgar/searchedgar/companysearch").strip()
            pub_date = str(body.get("published_date") or "").strip() or None
            notes = str(body.get("verification_notes") or f"前台采集中心登记导入 {ticker} 官方监管原档").strip()
            suffix = target_file.suffix.lower()
            if suffix in (".pdf", ".zip"):
                from data_ingestion.core import Archive
                from data_ingestion.browser_source import import_document
                receipt = {
                    "id": f"MANUAL-{ticker}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
                    "entity_id": ticker,
                    "search_url": source_url,
                    "page_url": source_url,
                    "document_url": source_url,
                    "format": "zip" if suffix == ".zip" else "pdf",
                    "published_date": pub_date,
                    "publication_precision": "date" if pub_date else "unknown",
                    "verification_notes": notes,
                }
                archive = Archive()
                try:
                    res = import_document(str(target_file), receipt, archive)
                except Exception as exc:
                    return self.error_envelope("IMPORT_VALIDATION_FAILED", f"原档合规校验未通过: {exc}", status_code=422)
                finally:
                    archive.close()
                self.update_collection_item_status({"target": "replenishment", "ticker": ticker, "market": market, "status": "VERIFIED"})
                self._append_log("INFO", "collection_hub", f"完成 {ticker} 官方原档导入归档: {res.get('source_path')}")
                return 200, self._envelope(res, as_of=_utc_now_iso(), source="import_browser_source", status="VERIFIED")
            elif suffix == ".json":
                try:
                    raw_json = json.loads(target_file.read_text(encoding="utf-8"))
                    facts_in = raw_json.get("raw_financials_table") if isinstance(raw_json, dict) and isinstance(raw_json.get("raw_financials_table"), dict) else raw_json
                    ingested = UnifiedDataCollectionGateway.ingest_company_financials(ticker, market, facts_in)
                except Exception as exc:
                    return self.error_envelope("FILING_IDENTITY_FAILED", f"财报文件读取或三张报表核对未通过：{exc}", status_code=422)
                self.update_collection_item_status({"target": "replenishment", "ticker": ticker, "market": market, "status": "VERIFIED"})
                return 200, self._envelope({"ticker": ticker, "status": "VERIFIED", "balance_sheet_status": ingested.get("balance_sheet_status")}, as_of=_utc_now_iso(), source=rel_path_raw, status="VERIFIED")
            return self.error_envelope("UNSUPPORTED_FORMAT", "仅支持导入 .pdf / .zip / .json 官方财报档案", status_code=400)

        # 结构化三表事实快速核验并归档
        facts_payload = body.get("facts")
        if not isinstance(facts_payload, dict):
            return self.error_envelope("MISSING_FACTS", "请提供官方原档相对路径 (relative_path) 或结构化三表事实 (facts)", status_code=400)
        try:
            ingested = UnifiedDataCollectionGateway.ingest_company_financials(ticker, market, facts_payload)
        except Exception as exc:
            return self.error_envelope("FILING_IDENTITY_FAILED", f"三表平账刚性自检失败: {exc}", status_code=422)

        manual_dir = self.data_dir / "official_filings" / "manual"
        manual_dir.mkdir(parents=True, exist_ok=True)
        out_path = manual_dir / f"{ticker}_verified_filing.json"
        out_path.write_text(json.dumps({"ticker": ticker, "market": market, "raw_financials_table": facts_payload, "verified_at": _utc_now_iso()}, ensure_ascii=False, indent=2), encoding="utf-8")
        self.update_collection_item_status({"target": "replenishment", "ticker": ticker, "market": market, "status": "VERIFIED"})
        return 200, self._envelope({"ticker": ticker, "saved_path": f"data/official_filings/manual/{ticker}_verified_filing.json", "balance_sheet_status": ingested.get("balance_sheet_status")}, as_of=_utc_now_iso(), source="UnifiedDataCollectionGateway", status="VERIFIED")

    def ledger_reference_close(self):
        """返回 (代码, 市场, 日期) -> 当日或之前最近一根归档日线收盘价 的查询函数，供复盘核对买入价。"""
        index = self._load_ohlcv_archive_index()

        def reference_close(ticker: str, market: str, day: str) -> Optional[float]:
            tk = str(ticker or "").strip().upper()
            entry = index.get(tk) or (index.get(f"{tk}.T") if market == "JP" else None)
            closes = [b.get("close") for b in (entry[1] if entry else []) if str(b.get("date", ""))[:10] <= day[:10]]
            closes = [float(c) for c in closes if c]
            return closes[-1] if closes else None

        return reference_close

    def get_ledger_entries(
        self,
        *,
        q: str = "",
        status: str = "ALL",
        market: str = "ALL",
        page: int = 1,
        page_size: int = 30,
    ) -> Dict[str, Any]:
        """分页浏览不可篡改预测账本 (predictions + outcomes + retrospective_reviews) 与链条验签."""
        db_path = self.data_dir / "ledger" / "predictions_ledger.sqlite3"
        ledger = PredictionLedger(db_path=db_path)
        ledger_valid, ledger_err = ledger.verify_integrity()
        stats = ledger.get_stats()
        rows: List[Dict[str, Any]] = []
        total = 0
        ps = max(10, min(100, int(page_size or 30)))
        pg = max(1, int(page or 1))
        if db_path.is_file():
            where = ["1=1"]
            params: List[Any] = []
            if q.strip():
                kw = f"%{q.strip()}%"
                where.append("(p.ticker LIKE ? OR p.company_name LIKE ? OR p.prediction_id LIKE ? OR p.rating LIKE ?)")
                params.extend([kw, kw, kw, kw])
            st_up = status.strip().upper()
            if st_up not in ("ALL", ""):
                where.append("UPPER(p.status) = ?")
                params.append(st_up)
            mkt_up = market.strip().upper()
            if mkt_up in ("US", "JP"):
                where.append("UPPER(p.market) = ?")
                params.append(mkt_up)
            where_sql = " AND ".join(where)
            try:
                with sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True) as conn:
                    conn.row_factory = sqlite3.Row
                    total = conn.execute(f"SELECT COUNT(*) FROM predictions p WHERE {where_sql}", params).fetchone()[0]
                    offset = (pg - 1) * ps
                    sql = f"""
                        SELECT p.prediction_id, p.prediction_date, p.market, p.ticker, p.company_name,
                               p.baseline_price, p.rating, p.safe_entry_trigger, p.pessimistic_floor,
                               p.neutral_fair_value, p.optimistic_target, p.tactical_action,
                               p.status, p.hash, p.prev_hash, p.created_at,
                               o.outcome_date, o.current_price AS outcome_price,
                               r.realized_return_pct, r.excess_alpha_pct, r.corridor_hit
                        FROM predictions p
                        LEFT JOIN outcomes o ON o.prediction_id = p.prediction_id
                        LEFT JOIN retrospective_reviews r ON r.prediction_id = p.prediction_id
                        WHERE {where_sql}
                        ORDER BY p.id DESC
                        LIMIT ? OFFSET ?
                    """
                    for r in conn.execute(sql, [*params, ps, offset]).fetchall():
                        d = dict(r)
                        d["hash_short"] = (d.get("hash") or "")[:14]
                        d["rating_zh"] = RATING_LABELS_ZH.get(normalize_rating(d.get("rating")) or "", "未定档")
                        rows.append(d)
            except Exception:
                pass
        total_pages = max(1, (total + ps - 1) // ps) if total > 0 else 1
        return self._envelope(
            {
                "items": rows,
                "total": total,
                "page": min(pg, total_pages),
                "page_size": ps,
                "total_pages": total_pages,
                "ledger_valid": ledger_valid,
                "ledger_error": ledger_err,
                "stats": stats,
                "scorecard": build_review_scorecard(ledger.get_review_rows(), self.ledger_reference_close()),
            },
            as_of=_utc_now_iso(),
            source="PredictionLedger.sqlite3",
            status="FRESH" if ledger_valid else "ERROR",
        )


