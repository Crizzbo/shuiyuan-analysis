# -*- coding: utf-8 -*-
"""水源分析终端前后端统一服务聚合器 (WatersourceTerminalService).

位于 `financial_reporting/` 层，向下调用 `finance_tools/` 与 `financial_core/`，
通过 Mixin 拆分承载估值、个股档案、事件雷达、行情、大盘及流水线调度。
"""
from __future__ import annotations

from collections import deque
from dataclasses import asdict
import json
from pathlib import Path
import queue
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from financial_core.engines.forensics_and_trailing_exit_engine import ForensicsAndTrailingExitEngine
from financial_core.engines.prediction_ledger import PredictionLedger
from financial_core.pipeline.information_pipeline_board_engine import InformationPipelineBoardEngine
from finance_tools.governance_and_pipeline.data_readiness_tracker import DataReadinessTracker
from finance_tools.governance_and_pipeline.service import calculate
from finance_tools.logging import setup_terminal_logging
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway
from financial_reporting.task_registry import load_task_registry
from financial_reporting.trader_workspace_store import TraderWorkspaceStore, normalize_trader_ticker
from financial_reporting.terminal_mixins import (
    TerminalCompanyAnalysisMixin,
    TerminalDashboardMixin,
    TerminalEventMixin,
    TerminalKnowledgeMixin,
    TerminalPipelineMixin,
    TerminalQuotesMixin,
    TerminalValuationMixin,
)
from financial_core.engines.filing_mapper import OfficialFilingMapper  # noqa: F401
from financial_reporting.terminal_mixins._common import (  # noqa: F401
    PIPELINE_STATES,
    ROOT,
    _safe_read_json,
    _utc_now_iso,
)



class WatersourceTerminalService(
    TerminalValuationMixin,
    TerminalCompanyAnalysisMixin,
    TerminalEventMixin,
    TerminalKnowledgeMixin,
    TerminalQuotesMixin,
    TerminalDashboardMixin,
    TerminalPipelineMixin,
):
    """水源分析终端前后端统一服务聚合门面."""
    def __init__(
        self,
        project_root: Optional[Path] = None,
        auto_seed_board: bool = False,  # 看板引擎自带的演示条目只在显式要求时装入（演示与测试用），正式服务不装
        env_inspector: Optional[Callable[[], Dict[str, Any]]] = None,
    ):
        self.root = Path(project_root).resolve() if project_root else ROOT
        self.data_dir = self.root / "data"
        self.exclusions = _safe_read_json(ROOT / "config/terminal-evidence-exclusions.json", {})
        self._lock = threading.RLock()
        self._started_at_monotonic = time.monotonic()
        self._started_at_iso = _utc_now_iso()
        self.trader_workspace = TraderWorkspaceStore(self.root / ".cache" / "terminal" / "trader_workspace.sqlite3")
        self._env_inspector = env_inspector

        # 复用既有信息看板引擎（不改原源码，外层包装）
        self.board_engine = InformationPipelineBoardEngine()
        if not auto_seed_board:
            self.board_engine._store.clear()
            self.board_engine.stop_pipeline(reason="本次启动后尚未执行")

        # 流水线外层运行态与历史状态机
        self._pipeline_state: str = "IDLE"
        self._active_run_id: Optional[str] = None
        # 启动时没有执行过任何流水线：不设运行编号，状态如实为“尚未执行”
        self._last_run_id: Optional[str] = None
        self._current_stage: str = "本次启动后尚未执行"
        self._progress_pct: int = 0
        self._last_run_summary: str = "本次启动后尚未执行"
        self._active_pipeline_task: Optional[str] = None
        self._current_processing_stock: Optional[str] = None
        self._completed_pipeline_tasks: set = set()
        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None

        self._runs: deque = deque(maxlen=40)
        self._logs: deque = deque(maxlen=500)
        self._subscribers: List[queue.Queue] = []
        self._universe_cache: Optional[List[Dict[str, Any]]] = None

        # 只挂载 Python 日志 → 终端 SSE 桥接；物理日志文件由进程入口挂载（见 serve_watersource_terminal.main），
        # 避免测试或库调用构造服务时把日志写进正式 data/logs。
        self.logging_manager = setup_terminal_logging(
            service_callback=self._append_log,
            log_dir=self.data_dir / "logs",
            attach_files=False,
        )
        # 两条子流水线的初始状态：没有执行过，就不写成“已通过”
        self._sub_runs: Dict[str, Dict[str, Any]] = {
            key: {"run_id": None, "name": name, "status": "IDLE", "progress_pct": 0,
                  "message": "本次启动后尚未执行", "started_at": None, "finished_at": None}
            for key, name in (("local_audit_sync", "本地底账全量核对与同步"), ("data_ingestion", "全盘数据采集与归档"))
        }

        # 初始化基础日志与基线运行记录
        self._init_baseline_state()

    # =========================================================================
    # 公共信封与内部日志/SSE 广播基础设施
    # =========================================================================

    def _envelope(
        self,
        data: Any,
        *,
        as_of: str,
        source: str,
        status: str,
        run_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            eff_run_id = run_id or self._active_run_id or self._last_run_id
        return {
            "ok": True,
            "data": data,
            "meta": {
                "as_of": as_of,
                "updated_at": _utc_now_iso(),
                "source": source,
                "status": status,
                "run_id": eff_run_id,
            },
            "error": None,
        }

    # =========================================================================
    # 估值参数页：按行业查看参数与依据，页面修改存为本机修改
    # =========================================================================

    def get_valuation_params_catalog(self) -> Dict[str, Any]:
        from financial_reporting.valuation_param_catalog import build_valuation_param_catalog

        return self._envelope(build_valuation_param_catalog(), as_of=_utc_now_iso(),
                              source="config/valuation_params.json + config/valuation_params.local.json", status="OK")

    def update_valuation_param(self, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        from financial_reporting.valuation_param_catalog import apply_param_change, build_valuation_param_catalog

        try:
            change = apply_param_change(body or {})
        except (ValueError, KeyError, TypeError) as exc:
            return self.error_envelope("INVALID_VALUATION_PARAM", str(exc), status_code=400)
        return 200, self._envelope({"change": change, "catalog": build_valuation_param_catalog()}, as_of=_utc_now_iso(),
                                   source="config/valuation_params.local.json", status="OK")

    def error_envelope(self, code: str, message: str, status_code: int = 400) -> Tuple[int, Dict[str, Any]]:
        with self._lock:
            eff_run_id = self._active_run_id or self._last_run_id
        return status_code, {
            "ok": False,
            "data": None,
            "meta": {
                "as_of": _utc_now_iso(),
                "updated_at": _utc_now_iso(),
                "source": "watersource_terminal_service",
                "status": "ERROR",
                "run_id": eff_run_id,
            },
            "error": {
                "code": code,
                "message": message,
            },
        }

    def _append_log(
        self,
        level: str,
        module: str,
        message: str,
        *,
        run_id: Optional[str] = None,
        timestamp: Optional[str] = None,
        broadcast: bool = True,
    ) -> Dict[str, Any]:
        entry = {
            "log_id": f"LOG-{uuid.uuid4().hex[:8].upper()}",
            "timestamp": timestamp or _utc_now_iso(),
            "level": level.upper(),
            "module": module,
            "message": message,
            "run_id": run_id or self._active_run_id or self._last_run_id,
        }
        with self._lock:
            self._logs.appendleft(entry)
        if broadcast:
            self._broadcast_sse("log_entry", entry)
        return entry

    def subscribe_sse(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=128)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe_sse(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def _broadcast_sse(self, event_name: str, payload: Dict[str, Any]) -> None:
        packet = {"event": event_name, "payload": payload, "sent_at": _utc_now_iso()}
        with self._lock:
            dead: List[queue.Queue] = []
            for q in self._subscribers:
                try:
                    q.put_nowait(packet)
                except queue.Full:
                    try:
                        q.get_nowait()
                        q.put_nowait(packet)
                    except Exception:
                        dead.append(q)
            for d in dead:
                if d in self._subscribers:
                    self._subscribers.remove(d)

    def _init_baseline_state(self) -> None:
        # 从看板引擎导入初始日志到环形缓冲，确保首次进入即可见真实流水线审计轨迹
        board_res = self.board_engine.query_messages(page=1, page_size=20)
        board_items = board_res.get("items", []) if isinstance(board_res, dict) else []
        for item in reversed(board_items):
            for raw_line in item.get("logs", []):
                self._logs.appendleft(
                    {
                        "log_id": f"SEED-{uuid.uuid4().hex[:8].upper()}",
                        "timestamp": item.get("timestamp", _utc_now_iso()),
                        "level": "WARN" if item.get("stage_status") == "blocked" else "INFO",
                        "module": item.get("category", "pipeline_board"),
                        "message": f"[{item.get('ticker') or 'SYS'}] {raw_line}",
                        "run_id": self._last_run_id,
                    }
                )
        self._append_log(
            "INFO",
            "terminal_service",
            "终端服务已启动",
            broadcast=False,
        )

    # =========================================================================
    # 底层真实底账读取器 (只读)
    # =========================================================================

    def _read_readiness_snapshot(self) -> Dict[str, Any]:
        tracker = DataReadinessTracker(raw_dir=self.data_dir / "google-finance" / "raw")
        return asdict(tracker.inspect_latest_readiness())

    def audit_local_data(self) -> Tuple[str, Dict[str, Any]]:
        readiness = self._read_readiness_snapshot()
        path = self.data_dir / "ledger/predictions_ledger.sqlite3"
        if not path.is_file():
            return "BLOCKED", {"message": "缺少预测账本", "readiness": readiness}
        valid, error = PredictionLedger(db_path=path).verify_integrity()
        return ("SUCCESS" if valid else "FAILED"), {
            "message": (f"预测账本验签通过，行情归档覆盖 {readiness['total_completed_count']} 个标的"
                        if valid else f"预测账本验签失败：{error}"),
            "readiness": readiness,
        }

    def calculate_finance(self, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        # 计算器使用用户输入的情景假设，复用工程计算登记与校验。
        method, params = body.get("method"), body.get("parameters")
        if not isinstance(method, str) or method not in {"multistage_dcf", "fixed_dcf", "wacc", "cashflow", "financial_ratio"}:
            return self.error_envelope("UNSUPPORTED_CALCULATION", "不支持的计算模型")
        try:
            calculation = calculate(method, params)
        except (ValueError, TypeError, ArithmeticError) as exc:
            return self.error_envelope("INVALID_CALCULATION_INPUT", str(exc))
        return 200, self._envelope(
            calculation, as_of=_utc_now_iso(), source="finance_tools.service",
            status="USER_ASSUMPTIONS",
        )

    @staticmethod
    def _scheduler_automatic_enabled(scheduler: Any) -> Optional[bool]:
        """自动调度总开关是否打开；没有调度器或读不到时返回 None（页面显示“未知”，不猜）."""
        if scheduler is None or not hasattr(scheduler, "snapshot"):
            return None
        try:
            return bool(scheduler.snapshot().get("automatic_enabled"))
        except Exception:
            return None

    def get_health(self, http_metrics: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        readiness = self._read_readiness_snapshot()
        ledger = PredictionLedger(db_path=self.data_dir / "ledger" / "predictions_ledger.sqlite3")
        ledger_valid, ledger_err = ledger.verify_integrity()
        ledger_stats = ledger.get_stats()
        ws_health = self.trader_workspace.health_check() if hasattr(self, "trader_workspace") else {"ok": False}
        scheduler = getattr(self, "scheduler", None)
        with self._lock:
            sse_clients = len(self._subscribers)
            uptime_sec = round(max(0.0, time.monotonic() - getattr(self, "_started_at_monotonic", time.monotonic())), 1)

        payload: Dict[str, Any] = {
            "service_connected": True,
            "environment": "LOCAL_WORKSTATION",
            "architecture_layers_ok": True,
            "uptime_seconds": uptime_sec,
            "started_at": getattr(self, "_started_at_iso", _utc_now_iso()),
            "ledger_valid": ledger_valid,
            "ledger_error": ledger_err,
            "ledger_total_predictions": ledger_stats.get("total_predictions", 0),
            "ledger_verifiable_predictions": ledger_stats.get("verifiable_predictions", 0),
            "workspace_db_ok": bool(ws_health.get("ok")),
            "watchlist_count": ws_health.get("watchlist_count", 0),
            "open_positions_count": ws_health.get("open_positions", 0),
            "sse_subscribers": sse_clients,
            "scheduler_alive": bool(scheduler and getattr(scheduler, "thread", None) and scheduler.thread.is_alive()),
            # 线程在跑不等于会定时执行：总开关关着（或以只手动方式启动）时任务只在手动点击时执行
            "scheduler_automatic_enabled": self._scheduler_automatic_enabled(scheduler),
            # 线程存活不代表仍在工作：以最近调度心跳（服务或系统定时任务）判断定时采集是否停止
            "scheduler_heartbeat": scheduler.heartbeat_status() if scheduler is not None else None,
            "latest_data_ts": readiness.get("latest_timestamp_utc"),
            "ready_asset_count": readiness.get("total_completed_count", 0),
            "pipeline_state": self.get_pipeline_status()["data"]["pipeline_state"],
        }
        if http_metrics:
            payload["http_metrics"] = http_metrics

        return self._envelope(
            payload,
            as_of=readiness.get("latest_timestamp_utc", _utc_now_iso()),
            source="watersource_terminal_health",
            status="PREVIOUS_CLOSE",
        )

    def get_readiness(self) -> Tuple[int, Dict[str, Any]]:
        """生产级就绪探针 (/api/ready): 校验账本完整性、工作区数据库、全市场索引与前端包."""
        ledger_path = self.data_dir / "ledger" / "predictions_ledger.sqlite3"
        ledger_ok = False
        if ledger_path.is_file():
            ledger_ok, _ = PredictionLedger(db_path=ledger_path).verify_integrity()
        ws_ok = False
        try:
            ws_ok = bool(self.trader_workspace.health_check().get("ok"))
        except Exception:
            ws_ok = False
        universe_ok = (
            (self.data_dir / "universe" / "sec_company_tickers.json").is_file()
            or (self.data_dir / "universe" / "jpx_company_tickers.json").is_file()
        )
        frontend_ok = (
            (self.root / "web" / "dist" / "index.html").is_file()
            or (self.root / "financial_reporting" / "watersource_terminal_prototype.html").is_file()
        )
        checks = {
            "ledger_valid": ledger_ok,
            "workspace_db_ok": ws_ok,
            "universe_index_ready": universe_ok,
            "frontend_bundle_ready": frontend_ok,
        }
        all_ready = ledger_ok and ws_ok and universe_ok
        code = 200 if all_ready else 503
        return code, self._envelope(
            {"ready": all_ready, "checks": checks},
            as_of=_utc_now_iso(),
            source="watersource_readiness_probe",
            status="READY" if all_ready else "DEGRADED",
        )

    def get_trader_workspace(self) -> Dict[str, Any]:
        """获取服务端持久化自选清单与实盘/模拟持仓台账，并动态对齐最新行情与 Chandelier 止盈警戒."""
        wl_rows = self.trader_workspace.list_watchlist()
        pos_rows = self.trader_workspace.list_positions()
        quotes_map, as_of_iso = self._read_latest_raw_quotes()

        chandelier_cache: Dict[str, Optional[float]] = {}
        enriched_positions: List[Dict[str, Any]] = []
        us_deployed = 0.0
        us_pnl = 0.0
        us_realized = 0.0
        us_risk = 0.0
        jp_deployed = 0.0
        jp_pnl = 0.0
        jp_realized = 0.0
        jp_risk = 0.0
        open_count = 0
        closed_count = 0
        win_count = 0
        closed_r_list: List[float] = []

        for pos in pos_rows:
            tk = normalize_trader_ticker(pos["ticker"])
            mkt = str(pos.get("market") or "US").upper()
            q = quotes_map.get(tk) or {}
            cur_px: Optional[float] = (
                float(q["price"])
                if (q.get("is_valid") and isinstance(q.get("price"), (int, float)) and q["price"] > 0)
                else None
            )
            if cur_px is None:
                entry_bars = self._load_single_ticker_ohlcv(tk)
                if entry_bars and entry_bars[1]:
                    cur_px = float(entry_bars[1][-1]["close"])

            if tk not in chandelier_cache:
                ch_val: Optional[float] = None
                entry_bars = self._load_single_ticker_ohlcv(tk)
                if entry_bars and entry_bars[0] == "daily_archive" and len(entry_bars[1]) >= 22:
                    bars = entry_bars[1]
                    try:
                        ce = ForensicsAndTrailingExitEngine().compute_chandelier_exit(
                            ticker=tk,
                            as_of_date=bars[-1]["date"],
                            high_series=[float(b["high"]) for b in bars],
                            low_series=[float(b["low"]) for b in bars],
                            close_series=[float(b["close"]) for b in bars],
                        )
                        ch_val = round(float(ce.ratchet_stop_price), 2)
                    except Exception:
                        ch_val = None
                chandelier_cache[tk] = ch_val
            chandelier_stop = chandelier_cache[tk]

            entry_px = float(pos["entry_price"])
            stop_px = float(pos["stop_price"])
            target_px = float(pos["target_price"]) if pos.get("target_price") is not None else None
            shares = int(pos["shares"])
            is_open = pos["status"] == "OPEN"
            ref_px = cur_px if is_open else (float(pos["exit_price"]) if pos.get("exit_price") else cur_px)

            unit_risk = max(1e-6, entry_px - stop_px)
            risk_at_stop = round(unit_risk * shares, 2)
            deployed = round(entry_px * shares, 2)
            pnl: Optional[float] = None
            pnl_pct: Optional[float] = None
            r_mult: Optional[float] = None
            if ref_px is not None and ref_px > 0:
                pnl = round((ref_px - entry_px) * shares, 2)
                pnl_pct = round(((ref_px - entry_px) / entry_px) * 100.0, 2)
                r_mult = round((ref_px - entry_px) / unit_risk, 2)

            alert_tag = "CLOSED"
            alert_zh = "已平仓归档"
            if is_open:
                open_count += 1
                if ref_px is not None:
                    if ref_px <= stop_px:
                        alert_tag = "STOP_BREACHED"
                        alert_zh = "跌破硬止损 (需立即离场)"
                    elif chandelier_stop is not None and ref_px <= chandelier_stop and ref_px > entry_px:
                        alert_tag = "CHANDELIER_BREACHED"
                        alert_zh = "跌破 22D 移动止盈"
                    elif target_px is not None and ref_px >= target_px:
                        alert_tag = "TARGET_REACHED"
                        alert_zh = "触及目标靶心"
                    elif pnl is not None and pnl > 0:
                        alert_tag = "IN_PROFIT"
                        alert_zh = "浮盈持仓守利中"
                    else:
                        alert_tag = "HOLD"
                        alert_zh = "止损上方持仓观察"
                else:
                    alert_tag = "HOLD"
                    alert_zh = "持仓跟踪中"

                if mkt == "JP":
                    jp_deployed += deployed
                    jp_risk += risk_at_stop
                    jp_pnl += float(pnl or 0.0)
                else:
                    us_deployed += deployed
                    us_risk += risk_at_stop
                    us_pnl += float(pnl or 0.0)
            else:
                closed_count += 1
                if pnl is not None and pnl > 0:
                    win_count += 1
                if r_mult is not None:
                    closed_r_list.append(r_mult)
                if mkt == "JP":
                    jp_realized += float(pnl or 0.0)
                else:
                    us_realized += float(pnl or 0.0)

            enriched_positions.append({
                **pos,
                "current_price": round(cur_px, 2) if cur_px is not None else None,
                "chandelier_stop_price": chandelier_stop,
                "position_value": deployed,
                "risk_amount_at_stop": risk_at_stop,
                "unrealized_pnl": pnl,
                "unrealized_pnl_pct": pnl_pct,
                "r_multiple": r_mult,
                "alert_tag": alert_tag,
                "alert_zh": alert_zh,
            })

        win_rate = round((win_count / closed_count) * 100.0, 1) if closed_count > 0 else None
        avg_r = round(sum(closed_r_list) / len(closed_r_list), 2) if closed_r_list else None

        return self._envelope(
            {
                "watchlist": [r["ticker"] for r in wl_rows],
                "watchlist_items": wl_rows,
                "positions": enriched_positions,
                "summary": {
                    "open_count": open_count,
                    "closed_count": closed_count,
                    "win_count": win_count,
                    "win_rate_pct": win_rate,
                    "avg_r_multiple": avg_r,
                    "us": {
                        "currency_symbol": "$",
                        "deployed_capital": round(us_deployed, 2),
                        "risk_at_stop": round(us_risk, 2),
                        "unrealized_pnl": round(us_pnl, 2),
                        "realized_pnl": round(us_realized, 2),
                    },
                    "jp": {
                        "currency_symbol": "¥",
                        "deployed_capital": round(jp_deployed, 2),
                        "risk_at_stop": round(jp_risk, 2),
                        "unrealized_pnl": round(jp_pnl, 2),
                        "realized_pnl": round(jp_realized, 2),
                    },
                },
            },
            as_of=as_of_iso,
            source="trader_workspace_store + quotes_raw",
            status="FRESH",
        )

    def export_trader_workspace(self) -> Dict[str, Any]:
        """导出全量交易员工作区快照 (自选预警 + 开放持仓 + 闭环复盘台账 + 胜率期望统计)."""
        ws_env = self.get_trader_workspace()
        ws = ws_env["data"]
        positions = ws.get("positions", [])
        return self._envelope(
            {
                "schema_version": "watersource-trader-workspace/v1",
                "exported_at": _utc_now_iso(),
                "watchlist_items": ws.get("watchlist_items", []),
                "open_positions": [p for p in positions if p.get("status") == "OPEN"],
                "closed_positions": [p for p in positions if p.get("status") == "CLOSED"],
                "summary": ws.get("summary", {}),
            },
            as_of=ws_env["meta"]["as_of"],
            source="trader_workspace_export",
            status="FRESH",
        )

    def mutate_trader_watchlist(self, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        try:
            self.trader_workspace.mutate_watchlist(
                action=str(body.get("action") or "toggle"),
                ticker=body.get("ticker"),
                tickers=body.get("tickers") if isinstance(body.get("tickers"), list) else None,
                alert_above=body.get("alert_above"),
                alert_below=body.get("alert_below"),
                note=body.get("note"),
            )
        except ValueError as exc:
            return self.error_envelope("INVALID_WATCHLIST_REQUEST", str(exc), status_code=400)
        return 200, self.get_trader_workspace()

    def mutate_trader_positions(self, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        act = str(body.get("action") or "open").strip().lower()
        try:
            if act == "open":
                shares_raw = body.get("shares")
                if isinstance(shares_raw, bool):
                    raise ValueError("shares 非法")
                shares = int(shares_raw)
                self.trader_workspace.open_position(
                    ticker=str(body.get("ticker") or ""),
                    market=str(body.get("market") or "US"),
                    shares=shares,
                    entry_price=float(body.get("entry_price") or 0),
                    stop_price=float(body.get("stop_price") or 0),
                    target_price=body.get("target_price"),
                    profile=str(body.get("profile") or "Standard_Institutional"),
                    risk_budget_pct=float(body.get("risk_budget_pct") or 1.0),
                    note=str(body.get("note") or ""),
                )
            elif act == "close":
                self.trader_workspace.close_position(
                    position_id=str(body.get("position_id") or ""),
                    exit_price=float(body.get("exit_price") or 0),
                )
            elif act == "delete":
                removed = self.trader_workspace.delete_position(str(body.get("position_id") or ""))
                if not removed:
                    return self.error_envelope("POSITION_NOT_FOUND", "未找到对应持仓记录", status_code=404)
            else:
                raise ValueError(f"不支持的持仓操作: {act}")
        except KeyError as exc:
            return self.error_envelope("POSITION_NOT_FOUND", str(exc), status_code=404)
        except (ValueError, TypeError) as exc:
            return self.error_envelope("INVALID_POSITION_REQUEST", str(exc), status_code=400)
        return 200, self.get_trader_workspace()

    def get_terminal_tasks_config(self) -> Dict[str, Any]:
        """后台任务清单（只读）：分组与每个任务的名称、排程说明、用途。唯一定义在 config/scheduler_tasks.json。"""
        registry = load_task_registry()
        return self._envelope(
            {"version": registry.version,
             "groups": [{"id": g.id, "label": g.label, "hint": g.hint} for g in registry.groups],
             "tasks": {task.id: task.public() for task in registry.tasks}},
            as_of="", source="config/scheduler_tasks.json", status="OK",
        )

    def update_terminal_tasks_config(self, new_config: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """deprecated：旧版页面可在此改写一份任务参数，但调度器从不读取它，改了不生效。
        任务清单改为只在 config/scheduler_tasks.json 维护；定时开关走 /api/terminal/tasks/schedule。"""
        return self.error_envelope(
            "TASK_CONFIG_READ_ONLY", "任务清单在 config/scheduler_tasks.json 里维护，页面不提供修改；定时开关请在采集中心切换", 405)


