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
from zoneinfo import ZoneInfo

from financial_core.engines.data_lifecycle_engine import LifecyclePolicyConfig
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_core.engines.prediction_ledger import PredictionLedger

from finance_tools.governance_and_pipeline.macro_snapshot import ARCHIVE_DB_REL, load_macro_snapshot

from ._common import ROOT, _safe_read_json, _utc_now_iso

from ._pipeline_audit_mixin import _PipelineAuditMixin


def _hydrate_kanban_payloads(
    kanban: Dict[str, Any],
    quotes_map: Dict[str, Any],
    readiness: Dict[str, Any],
    data_dir: Path,
) -> Dict[str, Any]:
    """用实时行情与最新就绪快照动态刷新看板条款载荷中的宏观与个股基准数字."""
    macro_specs = []
    vix_q = quotes_map.get("^VIX") or {}
    vix_p = vix_q.get("price") or vix_q.get("raw_price")
    tnx_q = quotes_map.get("^TNX") or {}
    tnx_p = tnx_q.get("price") or tnx_q.get("raw_price")
    dxy_q = quotes_map.get("DXY") or {}
    dxy_p = dxy_q.get("price") or dxy_q.get("raw_price")
    pcr_reading = load_macro_snapshot(data_dir.parent / ARCHIVE_DB_REL).get("pcr_total")
    pcr_val = pcr_reading.value if pcr_reading else None

    macro_specs.append({
        "symbol": "^VIX",
        "parameter_name": "标普 500 波动率指数 (VIX)",
        "current_value": f"{float(vix_p):.2f}" if isinstance(vix_p, (int, float)) else "待补行情",
        "normal_range": "12.0 ~ 20.0",
        "status": ("高压警戒" if float(vix_p) >= 25.0 else "情绪平稳健康") if isinstance(vix_p, (int, float)) else "待核验",
        "template_description": "基于本地实时归档 ^VIX 行情动态读取，低于 20 代表平稳，突破 25 触发风险溢价加价。",
    })
    macro_specs.append({
        "symbol": "^TNX",
        "parameter_name": "10 年期美国国债收益率",
        "current_value": f"{float(tnx_p):.2f}%" if isinstance(tnx_p, (int, float)) else "待补行情",
        "normal_range": "3.80% ~ 4.50%",
        "status": ("利率中枢偏高" if float(tnx_p) >= 4.5 else "中枢健康震荡") if isinstance(tnx_p, (int, float)) else "待核验",
        "template_description": "全球无风险折现率定价锚，直接接入 DCF WACC 与贵金属 TIPS 弹性框架。",
    })
    macro_specs.append({
        "symbol": "DXY",
        "parameter_name": "全球美元流动性指数 (DXY)",
        "current_value": f"{float(dxy_p):.2f}" if isinstance(dxy_p, (int, float)) else "待补行情",
        "normal_range": "100.0 ~ 106.0",
        "status": "温和强势" if isinstance(dxy_p, (int, float)) else "待核验",
        "template_description": "衡量美元相对主要货币强弱，影响离岸流动性与跨国巨头汇兑盈利。",
    })
    macro_specs.append({
        "symbol": "PCR",
        "parameter_name": "Cboe 期权多空资金力量比 (PCR)",
        "current_value": f"{float(pcr_val):.2f}" if isinstance(pcr_val, (int, float)) else "待接入源",
        "normal_range": "0.60 ~ 1.00",
        "status": (
            ("对冲升温" if float(pcr_val) >= 1.0 else ("多头主导" if float(pcr_val) < 0.70 else "均衡运行"))
            if isinstance(pcr_val, (int, float)) else "待核验"
        ),
        "template_description": "来自 Cboe Daily Market Statistics 实盘期权成交比值，直接校准市场期权情绪。",
    })

    eq_completed = readiness.get("equities_completed") or []
    sepa_meta = _safe_read_json(data_dir / "screening" / "qualified_candidates.json", {})
    sepa_total = sepa_meta.get("total_qualified_count") or 0
    eq_summary = {
        "total_tracked_count": readiness.get("total_completed_count") or len(eq_completed),
        "ready_count": len(eq_completed),
        "sepa_qualified_count": sepa_total,
        "latest_date_str": readiness.get("latest_date_str"),
        "latest_timestamp_utc": readiness.get("latest_timestamp_utc"),
        "status_distribution": {tk: "行情已就绪" for tk in eq_completed[:15]},
    }

    lanes = kanban.get("lanes") or {}
    for lane in lanes.values():
        for item in lane.get("items") or []:
            pl = item.get("payload")
            if isinstance(pl, dict):
                if "equities_summary" in pl:
                    pl["equities_summary"] = eq_summary
                if "macro_indicators_template" in pl:
                    old_extra = [
                        spec for spec in (pl.get("macro_indicators_template") or [])
                        if isinstance(spec, dict) and spec.get("symbol") not in ("^VIX", "^TNX", "DXY", "PCR")
                    ]
                    pl["macro_indicators_template"] = macro_specs + old_extra
    return kanban


class TerminalPipelineMixin(_PipelineAuditMixin):
    """流水线作业调度与宏微观全量总控调度 Mixin."""

    def _map_board_to_pipeline_state(self) -> str:
        with self._lock:
            return self._pipeline_state

    def get_pipeline_status(self) -> Dict[str, Any]:
        board_status = self.board_engine.get_pipeline_status()
        kanban = self.board_engine.get_kanban_board_view()
        try:
            quotes_map, _ = self._read_latest_raw_quotes()
            readiness = self._read_readiness_snapshot() if hasattr(self, "_read_readiness_snapshot") else {}
            kanban = _hydrate_kanban_payloads(kanban, quotes_map, readiness, self.data_dir)
        except Exception:
            pass
        with self._lock:
            state = self._pipeline_state
            run_id = self._active_run_id or self._last_run_id
            stage = self._current_stage
            pct = self._progress_pct
            summary = self._last_run_summary
            active_task = self._active_pipeline_task
            cur_stock = self._current_processing_stock
            sub_runs = getattr(self, "_sub_runs", {}) or {}

        # 默认双轨子流水线状态回落
        default_audit = {
            "run_id": f"{run_id}-AUDIT" if run_id else "AUDIT-SYNC",
            "name": "本地核对同步",
            "status": "SUCCESS" if state == "SUCCESS" else ("RUNNING" if state in ("QUEUED", "RUNNING") else "IDLE"),
            "progress_pct": pct,
            "message": "三表平账、行情时效、密码学账本核验" if state != "RUNNING" else "正在核对本地财报三表与账本...",
        }
        default_ingest = {
            "run_id": f"{run_id}-INGEST" if run_id else "INGEST-FLOW",
            "name": "数据采集",
            "status": "SUCCESS" if state == "SUCCESS" else ("RUNNING" if state in ("QUEUED", "RUNNING") else "IDLE"),
            "progress_pct": pct,
            "message": "美股/日股增量补数与官方备案队列对齐" if state != "RUNNING" else "正在扫描采集补数队列...",
        }

        return self._envelope(
            {
                "pipeline_state": state,
                "is_running": state in ("QUEUED", "RUNNING", "STOPPING"),
                "active_run_id": self._active_run_id,
                "last_run_id": self._last_run_id,
                "master_run_id": run_id,
                "current_stage": stage,
                "active_pipeline_task": active_task,
                "current_processing_stock": cur_stock,
                "progress_pct": pct,
                "summary": summary,
                "local_audit_sync": sub_runs.get("local_audit_sync", default_audit),
                "data_ingestion": sub_runs.get("data_ingestion", default_ingest),
                "board_engine_status": board_status,
                "kanban_counts": kanban.get("counts", {}),
                "kanban_lanes": kanban.get("lanes", {}),
                "total_board_items": kanban.get("total_items", 0),
            },
            as_of=_utc_now_iso(),
            source="InformationPipelineBoardEngine + TerminalOrchestrator",
            status="FRESH",
            run_id=run_id,
        )

    def start_pipeline(self, mode: str = "local_audit_sync", market: str = "ALL") -> Tuple[bool, Dict[str, Any]]:
        if mode == "macro_micro_sync":
            # 2026-12-13 停用：这条流水线绕开任务清单直接调用采集器，且每一步无论成败都记为成功。
            # 现由任务清单里的任务链“全流程更新”经调度器执行（POST /api/terminal/chains/start）。
            _, error = self.error_envelope("MODE_RETIRED", "这条流水线已停用，请改用任务清单里的“全流程更新”", 410)
            return False, error
        if mode not in {"local_audit_sync", "full_market_screener", "incremental_replenish"}:
            _, error = self.error_envelope("INVALID_MODE", "未知运行模式")
            return False, error
        with self._lock:
            if self._pipeline_state in ("QUEUED", "RUNNING", "STOPPING"):
                _, err_payload = self.error_envelope(
                    "PIPELINE_ALREADY_RUNNING",
                    f"流水线当前处于 {self._pipeline_state} 状态，请勿重复启动",
                    status_code=409,
                )
                err_payload["data"] = {
                    "accepted": False,
                    "already_running": True,
                    "pipeline_state": self._pipeline_state,
                    "run_id": self._active_run_id,
                    "message": f"流水线当前处于 {self._pipeline_state} 状态，请勿重复启动",
                }
                return False, err_payload

            ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            run_id = f"RUN-{ts_tag}-{uuid.uuid4().hex[:4].upper()}"
            self._stop_event.clear()
            self._active_run_id = run_id
            self._last_run_id = run_id
            self._pipeline_state = "QUEUED"
            self._progress_pct = 5
            self._current_stage = "已入队 · 正在初始化本地核验调度槽位"
            self._last_run_summary = f"启动模式: {mode} | 市场范围: {market.upper()}"

            run_record = {
                "run_id": run_id,
                "mode": mode,
                "market": market.upper(),
                "status": "QUEUED",
                "started_at": _utc_now_iso(),
                "finished_at": None,
                "duration_ms": 0,
                "stages_completed": [],
                "message": self._last_run_summary,
            }
            self._runs.appendleft(run_record)

        self._append_log("INFO", "pipeline_orchestrator", f"[{run_id}] 收到启动指令 (mode={mode}, market={market})", run_id=run_id)
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])

        worker = threading.Thread(
            target=self._run_pipeline_worker,
            args=(run_id, mode, market),
            name=f"WaterSourceWorker-{run_id}",
            daemon=True,
        )
        with self._lock:
            self._worker_thread = worker
        worker.start()

        return True, self._envelope(
            {
                "accepted": True,
                "already_running": False,
                "pipeline_state": "QUEUED",
                "run_id": run_id,
                "mode": mode,
                "market": market.upper(),
                "message": "已提交所选任务",
            },
            as_of=_utc_now_iso(),
            source="pipeline_orchestrator",
            status="FRESH",
            run_id=run_id,
        )

    def ensure_daily_full_market_analysis(self, *, force: bool = False) -> Tuple[int, Dict[str, Any]]:
        """核验当日闭市全市场初筛是否就绪。

        只有用户手动要求（force=True）才派发采集与初筛任务；页面加载等非手动调用只报告状态，
        不派发任何任务（2026-12-12 起：页面只看不动，采集只由调度台开关与手动按钮触发）。
        """
        now_utc = datetime.now(timezone.utc)
        target_us = ExchangeCalendarEngine.resolve_target_trading_day("US", now_utc.astimezone(ZoneInfo("America/New_York")))
        target_jp = ExchangeCalendarEngine.resolve_target_trading_day("JP", now_utc.astimezone(ZoneInfo("Asia/Tokyo")))
        target_us_str = target_us.isoformat()
        target_jp_str = target_jp.isoformat()

        qc_path = self.data_dir / "screening" / "qualified_candidates.json"
        qc_data = _safe_read_json(qc_path, {}) if qc_path.is_file() else {}
        last_screened_at = str(qc_data.get("updated_at") or "")
        scanned_count = int(qc_data.get("scanned_universe_count") or 0)

        # 判断现有全市场扫描是否覆盖当前目标美/日闭市交易日（US 美东 16:00 ET 收盘 = 21:00 UTC；JP 东证 15:30 JST = 06:30 UTC）
        us_close_utc = datetime(target_us.year, target_us.month, target_us.day, 21, 0, tzinfo=timezone.utc)
        jp_close_utc = datetime(target_jp.year, target_jp.month, target_jp.day, 6, 30, tzinfo=timezone.utc)
        latest_close_utc = max(us_close_utc, jp_close_utc)

        is_up_to_date = False
        if not force and last_screened_at and scanned_count >= 1000:
            try:
                parsed_ts = datetime.fromisoformat(last_screened_at.replace("Z", "+00:00"))
                if parsed_ts.tzinfo is None:
                    parsed_ts = parsed_ts.replace(tzinfo=timezone.utc)
                is_up_to_date = parsed_ts >= latest_close_utc
            except ValueError:
                is_up_to_date = False

        scheduler = getattr(self, "scheduler", None)
        active_tasks: List[str] = []
        run_ids: Dict[str, str] = {}
        if scheduler is not None:
            snap = scheduler.snapshot()
            for row in snap.get("runs", []):
                if row.get("status") in ("QUEUED", "RUNNING") and row.get("task") in ("US_DAILY", "JP_DAILY", "QUOTE_COLLECT", "STOCK_SCREENING"):
                    active_tasks.append(str(row["task"]))

            if force:
                manual_tag = f"manual:{now_utc.strftime('%Y%m%dT%H%M%SZ')}"
                tasks_to_submit = [
                    ("US_DAILY", manual_tag),
                    ("JP_DAILY", manual_tag),
                    ("QUOTE_COLLECT", manual_tag),
                    ("STOCK_SCREENING", manual_tag),
                ]
                for task_id, slot in tasks_to_submit:
                    if task_id in getattr(scheduler, "handlers", {}):
                        rid = scheduler.submit(task_id, slot)
                        if rid:
                            run_ids[task_id] = rid

        triggered = bool(run_ids)
        status_code = 202 if triggered else 200
        if triggered:
            state = "TRIGGERED"
        elif active_tasks:
            state = "RUNNING"
        elif is_up_to_date:
            state = "UP_TO_DATE"
        else:
            state = "NEEDS_REFRESH" if scheduler is not None else "NEEDS_SCHEDULER"
        messages = {
            "TRIGGERED": f"已按手动要求启动当日全市场数据与初筛 ({target_us_str} / {target_jp_str})",
            "RUNNING": f"当日全市场分析任务正在后台运行中 ({', '.join(active_tasks)})",
            "UP_TO_DATE": f"当前全市场分析已是最新闭市基准 ({target_us_str} / {target_jp_str}，已扫 {scanned_count} 只)",
            "NEEDS_REFRESH": (
                f"当日全市场分析尚未覆盖最新收盘 ({target_us_str} / {target_jp_str})。页面不会自动采集，"
                "请在总览页手动重扫，或在采集中心开启自动调度"
            ),
            "NEEDS_SCHEDULER": "调度器未运行，无法核验或启动当日全市场分析",
        }
        msg = messages[state]
        return status_code, self._envelope(
            {
                "status": state,
                "triggered": triggered,
                "up_to_date": is_up_to_date and not triggered,
                "active_tasks": active_tasks,
                "run_ids": run_ids,
                "target_us_day": target_us_str,
                "target_jp_day": target_jp_str,
                "last_screened_at": last_screened_at,
                "scanned_universe_count": scanned_count,
                "message": msg,
            },
            as_of=_utc_now_iso(),
            source="ensure_daily_full_market_analysis",
            status="FRESH" if state == "UP_TO_DATE" else state,
        )

    def stop_pipeline(self, run_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            if self._pipeline_state not in ("QUEUED", "RUNNING", "STOPPING"):
                return self._envelope(
                    {
                        "stopped": True,
                        "pipeline_state": self._pipeline_state,
                        "run_id": self._last_run_id,
                        "message": f"流水线当前处于 {self._pipeline_state}，无需重复停止",
                    },
                    as_of=_utc_now_iso(),
                    source="pipeline_orchestrator",
                    status="FRESH",
                )
            target_id = run_id or self._active_run_id or self._last_run_id
            self._stop_event.set()
            self._pipeline_state = "STOPPING"
            self._current_stage = "正在响应协作停机信号，安全排空当前任务..."
            self.board_engine.stop_pipeline()

        self._append_log("WARN", "pipeline_orchestrator", f"[{target_id}] 收到安全停止信号，正在有序退出", run_id=target_id)
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])
        return self._envelope(
            {
                "stopped": True,
                "pipeline_state": "STOPPING",
                "run_id": target_id,
                "message": "已下发安全停机信号，当前子阶段完成后将立即转为 STOPPED",
            },
            as_of=_utc_now_iso(),
            source="pipeline_orchestrator",
            status="FRESH",
            run_id=target_id,
        )

    def _run_pipeline_worker(self, run_id: str, mode: str, market: str) -> None:
        t0 = time.perf_counter()
        with self._lock:
            self._pipeline_state = "RUNNING"
            self._progress_pct = 20
            self._current_stage = "正在执行双轨任务：本地核对同步与增量数据采集..."
            self._sub_runs = {
                "local_audit_sync": {
                    "run_id": f"{run_id}-AUDIT",
                    "name": "本地核对同步",
                    "status": "RUNNING",
                    "progress_pct": 25,
                    "message": "正在核对本地财报三表、日线报价与密码学账本哈希...",
                    "started_at": _utc_now_iso(),
                },
                "data_ingestion": {
                    "run_id": f"{run_id}-INGEST",
                    "name": "数据采集",
                    "status": "RUNNING",
                    "progress_pct": 20,
                    "message": "正在扫描增量行情补数队列与官方文件索引...",
                    "started_at": _utc_now_iso(),
                },
            }
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])

        audit_status = "SUCCESS"
        audit_msg = "本地三表平账、行情时效与密码学账本核对完成"
        if not self._stop_event.wait(0.15):
            try:
                res_status, details = self.audit_local_data()
                audit_status = res_status
                audit_msg = details.get("message", audit_msg)
            except Exception as exc:
                audit_status = "FAILED"
                audit_msg = str(exc)

        with self._lock:
            self._sub_runs["local_audit_sync"].update({
                "status": audit_status,
                "progress_pct": 100 if audit_status == "SUCCESS" else 50,
                "message": audit_msg,
                "finished_at": _utc_now_iso(),
            })
            self._progress_pct = 65
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])

        ingest_status = "SUCCESS"
        ingest_msg = "增量补数清单与归档分级生命周期对齐完成"
        if not self._stop_event.wait(0.15):
            try:
                if mode == "full_market_screener":
                    ingest_status, ingest_msg = "FAILED", "正式初筛等待已核验的日线 OHLCV 批次"
                elif mode == "incremental_replenish":
                    queue = self.get_collection_overview()["data"]["replenishment_queue"]
                    pending = queue.get("total_pending", 0)
                    ingest_status = "PARTIAL_SUCCESS" if pending else "SUCCESS"
                    ingest_msg = f"已核对本地补数清单，{pending} 家等待官方原文"
                else:
                    queue = self.get_collection_overview()["data"]["replenishment_queue"]
                    pending = queue.get("total_pending", 0)
                    ingest_status = "PARTIAL_SUCCESS" if pending else "SUCCESS"
                    ingest_msg = f"增量补数队列已核对，{pending} 家等待官方原文" if pending else "监控标的已完全归档入库"
            except Exception as exc:
                ingest_status = "FAILED"
                ingest_msg = str(exc)

        final_status = "SUCCESS"
        if audit_status == "FAILED" or ingest_status == "FAILED":
            final_status = "FAILED"
        elif audit_status == "PARTIAL_SUCCESS" or ingest_status == "PARTIAL_SUCCESS":
            final_status = "PARTIAL_SUCCESS"

        final_summary = f"本地核对: {audit_msg} | 数据采集: {ingest_msg}"

        with self._lock:
            self._sub_runs["data_ingestion"].update({
                "status": ingest_status,
                "progress_pct": 100 if ingest_status in ("SUCCESS", "PARTIAL_SUCCESS") else 50,
                "message": ingest_msg,
                "finished_at": _utc_now_iso(),
            })
            self._pipeline_state = final_status
            self._active_run_id = None
            self._progress_pct = 100 if final_status in ("SUCCESS", "PARTIAL_SUCCESS") else 0
            self._current_stage = final_summary
            self._last_run_summary = final_summary
            for record in self._runs:
                if record["run_id"] == run_id:
                    record.update(status=final_status, finished_at=_utc_now_iso(), message=final_summary)
                    break
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])

    def _run_macro_micro_pipeline(self, run_id: str, market: str) -> None:
        """已停用（deprecated，2026-12-13），没有任何入口调用，保留待确认后清理。

        原为“全盘宏微观流水线”：绕开任务清单直接调用采集器，每一步无论成败都记为成功，
        中途停止后状态停在“停止中”无法再次启动。替代实现是任务清单里的任务链“全流程更新”
        （config/scheduler_tasks.json 的 chains，scripts/_scheduler_chain_mixin.py）。
        """
        t0 = time.perf_counter()
        with self._lock:
            self._pipeline_state = "RUNNING"
            self._progress_pct = 10
            self._current_stage = "【Stage 1/6】正在同步宏观核心流动性与无风险利率锚 (TNX, VIX, DXY)..."
            self._sub_runs = {
                "macro_indicators": {
                    "run_id": f"{run_id}-MACRO",
                    "name": "宏观流动性基准",
                    "status": "RUNNING",
                    "progress_pct": 15,
                    "message": "正在获取 10Y 美债收益率、VIX 恐慌指数与大盘指标...",
                    "started_at": _utc_now_iso(),
                },
                "universe_quotes": {
                    "run_id": f"{run_id}-QUOTES",
                    "name": "全盘实时行情",
                    "status": "QUEUED",
                    "progress_pct": 0,
                    "message": "等待宏观基准就绪...",
                    "started_at": None,
                },
                "event_radar": {
                    "run_id": f"{run_id}-RADAR",
                    "name": "突发事件雷达",
                    "status": "QUEUED",
                    "progress_pct": 0,
                    "message": "等待行情同步...",
                    "started_at": None,
                },
                "kline_reconciliation": {
                    "run_id": f"{run_id}-RECON",
                    "name": "日线时序对账",
                    "status": "QUEUED",
                    "progress_pct": 0,
                    "message": "等待事件提炼...",
                    "started_at": None,
                },
                "financial_audit": {
                    "run_id": f"{run_id}-AUDIT",
                    "name": "官方三表平账",
                    "status": "QUEUED",
                    "progress_pct": 0,
                    "message": "等待日线核算...",
                    "started_at": None,
                },
                "valuation_sepa": {
                    "run_id": f"{run_id}-VALUATION",
                    "name": "SEPA与DCF估值",
                    "status": "QUEUED",
                    "progress_pct": 0,
                    "message": "等待三表平账...",
                    "started_at": None,
                },
            }
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])

        # Stage 1: 宏观基准
        if self._stop_event.is_set():
            return
        try:
            self.get_latest_indicators()
            macro_msg = "已同步 10Y 国债基准利率与 VIX 恐慌风险溢价"
        except Exception as e:
            macro_msg = f"宏观同步提示: {e}"

        with self._lock:
            self._sub_runs["macro_indicators"].update(status="SUCCESS", progress_pct=100, message=macro_msg, finished_at=_utc_now_iso())
            self._sub_runs["universe_quotes"].update(status="RUNNING", progress_pct=25, message="正在执行全盘行情报价时效验真与存证入账...", started_at=_utc_now_iso())
            self._progress_pct = 28
            self._current_stage = "【Stage 2/6】正在执行全盘行情报价时效验真与存证入账..."
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])

        # Stage 2: 全盘现价与收盘行情 (并发 Google Sheets 活表读取 + 全盘万家分片流式入账)
        if self._stop_event.is_set():
            return
        quotes_count = 0
        try:
            from finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector import ConcurrentSheetsQuoteCollector
            collector = ConcurrentSheetsQuoteCollector(data_root=self.root / "data")

            # 1. 优先并发采集 Google Sheets 真实云端活表 (6 大分片 live 报价)
            try:
                collector.collect_all(max_workers=4)
            except Exception:
                pass

            # 2. 全盘万家上市主体 (14,897家) 流式并发入账与时效验真
            stream_res = collector.stream_collect_full_universe(
                market=market,
                chunk_size=50,
                max_workers=4,
                chunk_delay=0.005,
            )
            quotes_count = stream_res.get("total_tickers_collected", 0)
            shards_count = stream_res.get("successful_shards", 0)
            quotes_msg = f"全盘行情并发流式入账完成 (覆盖 {shards_count} 分片 · 共入账 {quotes_count} 只美日标的)"
        except Exception as e:
            quotes_msg = f"行情流式并发入账提示: {e}"

        with self._lock:
            self._sub_runs["universe_quotes"].update(status="SUCCESS", progress_pct=100, message=quotes_msg, finished_at=_utc_now_iso())
            self._sub_runs["event_radar"].update(status="RUNNING", progress_pct=30, message="正在提炼突发权威资讯与重大事件因果影响...", started_at=_utc_now_iso())
            self._progress_pct = 46
            self._current_stage = "【Stage 3/6】正在提炼突发权威资讯与重大事件因果影响..."
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])

        # Stage 3: 突发事件因果提炼
        if self._stop_event.is_set():
            return
        event_msg = "事件雷达因果提炼完成"
        try:
            from finance_tools.events_and_verification.event_radar_collector import EventRadarCollector
            collector = EventRadarCollector()
            cycle_res = collector.run_collection_cycle()
            event_msg = f"提炼扫描 {cycle_res.get('scanned_count', 0)} 篇 · 重大影响 {cycle_res.get('p0_p1_triggered_count', 0)} 条"
        except Exception as e:
            event_msg = f"事件雷达提示: {e}"

        with self._lock:
            self._sub_runs["event_radar"].update(status="SUCCESS", progress_pct=100, message=event_msg, finished_at=_utc_now_iso())
            self._sub_runs["kline_reconciliation"].update(status="RUNNING", progress_pct=40, message="正在核验目标交易日全市场 250 日日线时序平账...", started_at=_utc_now_iso())
            self._progress_pct = 64
            self._current_stage = "【Stage 4/6】正在核验目标交易日全市场 250 日日线时序平账..."
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])

        # Stage 4: 日线时序自动补采与平账核算
        if self._stop_event.is_set():
            return
        recon_msg = "全市场日线时序自动归档核验完成"
        try:
            scheduler = getattr(self, "scheduler", None)
            if scheduler:
                r_us = scheduler.reconciliation_summary("US")
                r_jp = scheduler.reconciliation_summary("JP")
                triggered = []
                if r_us.get("core_matched_count", 0) < r_us.get("core_universe_count", 0):
                    if scheduler.submit("US_DAILY", f"sync:{r_us.get('target_trading_day', '')}"):
                        triggered.append("US_DAILY")
                if r_jp.get("core_matched_count", 0) < r_jp.get("core_universe_count", 0):
                    if scheduler.submit("JP_DAILY", f"sync:{r_jp.get('target_trading_day', '')}"):
                        triggered.append("JP_DAILY")
                core_info = (
                    f"美股核心 {r_us.get('core_matched_count', 0)}/{r_us.get('core_universe_count', 0)} · "
                    f"日股核心 {r_jp.get('core_matched_count', 0)}/{r_jp.get('core_universe_count', 0)}"
                )
                suffix = f" (已触发 {', '.join(triggered)} 后台自动补采)" if triggered else " (均已最新归档)"
                recon_msg = f"{core_info} · 平账差额 {r_us.get('balance_diff', 0) + r_jp.get('balance_diff', 0)}{suffix}"
        except Exception as e:
            recon_msg = f"时序对账提示: {e}"

        with self._lock:
            self._sub_runs["kline_reconciliation"].update(status="SUCCESS", progress_pct=100, message=recon_msg, finished_at=_utc_now_iso())
            self._sub_runs["financial_audit"].update(status="RUNNING", progress_pct=50, message="正在核算官方财报三表平衡与密码学账本验签...", started_at=_utc_now_iso())
            self._progress_pct = 80
            self._current_stage = "【Stage 5/6】正在核算官方财报三表平衡与密码学账本验签..."
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])

        # Stage 5: 官方三表平账与密码学验签
        if self._stop_event.is_set():
            return
        audit_msg = "三表平账与账本验签通过"
        try:
            _, details = self.audit_local_data()
            audit_msg = details.get("message", audit_msg)
        except Exception as e:
            audit_msg = f"三表验签提示: {e}"

        with self._lock:
            self._sub_runs["financial_audit"].update(status="SUCCESS", progress_pct=100, message=audit_msg, finished_at=_utc_now_iso())
            self._sub_runs["valuation_sepa"].update(status="RUNNING", progress_pct=60, message="正在动态注入宏观利率并重算多情景 DCF 估值走廊与 SEPA 状态...", started_at=_utc_now_iso())
            self._progress_pct = 92
            self._current_stage = "【Stage 6/6】正在动态注入宏观利率并重算多情景 DCF 估值走廊与 SEPA 状态..."
        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])

        # Stage 6: 宏微观联动量化估值与 SEPA 走廊重算
        if self._stop_event.is_set():
            return
        valuation_msg = "动态 DCF 估值走廊与 SEPA 状态重算完成"
        try:
            self.get_dashboard_summary()
            from financial_reporting.screener_valuation_indexer import build_screener_valuation_index
            idx_res = build_screener_valuation_index(self)
            valuation_msg = f"动态 DCF 估值走廊重算完成 · 优选估值索引已更新 ({idx_res.get('total_indexed', 0)} 档)"
        except Exception as e:
            valuation_msg = f"估值计算提示: {e}"

        elapsed = round(time.perf_counter() - t0, 2)
        final_summary = f"全盘宏微观流水线闭环同步圆满完成 (耗时 {elapsed}s · 6大环节全线贯通)"

        with self._lock:
            self._sub_runs["valuation_sepa"].update(status="SUCCESS", progress_pct=100, message=valuation_msg, finished_at=_utc_now_iso())
            self._pipeline_state = "SUCCESS"
            self._active_run_id = None
            self._progress_pct = 100
            self._current_stage = final_summary
            self._last_run_summary = final_summary
            for record in self._runs:
                if record["run_id"] == run_id:
                    record.update(status="SUCCESS", finished_at=_utc_now_iso(), message=final_summary, duration_ms=int(elapsed * 1000))
                    break

        self._broadcast_sse("pipeline_status", self.get_pipeline_status()["data"])
        self._broadcast_sse("collection_update", {"type": "macro_micro_sync", "status": "SUCCESS", "elapsed": elapsed})
        self._broadcast_sse("radar_update", {"action": "MACRO_MICRO_PIPELINE_COMPLETED"})
        try:
            self._broadcast_sse("snapshot", self.get_dashboard_summary()["data"])
        except Exception:
            pass
