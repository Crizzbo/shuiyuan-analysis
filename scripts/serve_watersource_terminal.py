# -*- coding: utf-8 -*-
"""水源分析终端本地 HTTP + SSE 服务网关 (WaterSource Terminal Server).

架构与安全约束：
1. 纯 Python 标准库实现 (`http.server.ThreadingHTTPServer`)，零新增第三方 Web 框架依赖。
2. 零修改既有金融工具：仅调用 `financial_reporting.watersource_terminal_service.WatersourceTerminalService`
   并通过回调函数向其注入 `scripts.env_discovery` 环境探测信息（严格保持四层单向依赖）。
3. 严格 1:1 前后端契约对齐：提供 14 个 REST 端点 + `/api/stream` SSE 实时推流通道 + `/` 前端原型托管。
"""

from __future__ import annotations

import argparse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import math
import mimetypes
from pathlib import Path
import queue
import re
import signal
import sys
import threading
import time
from typing import Any, Dict, Iterable, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse
import uuid
import webbrowser

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REACT_DIST_DIR = PROJECT_ROOT / "web" / "dist"
LATENCY_WINDOW = 500  # 耗时分位数按最近这么多个请求计算
EVENTS_MAX_LIMIT = 2000  # 事件页一次可取回的事件数上限（全量约 1.6MB/千条）
# 请求头里的主机名必须在白名单内才处理。只比较“来源与主机名是否相同”挡不住域名重绑定：
# 恶意网页把自己的域名解析到本机后，两者都是它的域名，比较照样相等。
# 默认只认本机地址；监听在指定地址时该地址自动加入，其余主机名须在启动时用 --allowed-host 明确列出。
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
WILDCARD_BIND_HOSTS = frozenset({"", "0.0.0.0", "::"})
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.logging import setup_terminal_logging
from financial_core.stock_analysis import OptionCheckError
from financial_reporting.stock_analysis import OPTION_QUERY_KEYS, build_option_check, build_stock_analysis
from financial_reporting.watersource_terminal_service import WatersourceTerminalService
from scripts import env_discovery
from scripts._scheduler_config import refresh_domains
from scripts.terminal_scheduler import AUTOMATIC_TASKS, TASKS, TerminalScheduler


def _inspect_env() -> Dict[str, Any]:
    return {
        "gdrive_detected": bool(env_discovery.get_gdrive_executable()),
        "edge_detected": bool(env_discovery.get_edge_executable()),
        "python_executable": env_discovery.get_python_executable(),
    }


def _safe_int(value: Optional[str], default: int, *, min_val: int = 1, max_val: int = 500) -> int:
    if value is None or not str(value).strip():
        return default
    try:
        parsed = int(value)
        return max(min_val, min(max_val, parsed))
    except ValueError:
        return default


class _PayloadTooLargeError(ValueError):
    """请求体超出服务允许的最大字节阈值."""


def resolve_allowed_hosts(bind_host: str, extra_hosts: Iterable[str] = ()) -> frozenset:
    """可用来访问本服务的主机名：本机地址、监听的指定地址，以及启动时明确列出的主机名."""
    named = {bind_host} - WILDCARD_BIND_HOSTS
    return LOOPBACK_HOSTS | {h.strip().lower() for h in (*named, *extra_hosts) if h.strip()}


class WatersourceHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        RequestHandlerClass: Any,
        service: WatersourceTerminalService,
        frontend_html_path: Path,
        allowed_hosts: Iterable[str] = (),
    ):
        self.service = service
        self.frontend_html_path = frontend_html_path
        self.allowed_hosts = resolve_allowed_hosts(server_address[0], allowed_hosts)
        self._metrics_lock = threading.Lock()
        self._requests_total = 0
        self._errors_5xx = 0
        self._latency_ms_sum = 0.0
        self._recent_latencies_ms: deque = deque(maxlen=LATENCY_WINDOW)
        super().__init__(server_address, RequestHandlerClass)

    def record_request(self, status_code: int, elapsed_ms: float) -> None:
        with self._metrics_lock:
            self._requests_total += 1
            if status_code >= 500:
                self._errors_5xx += 1
            self._latency_ms_sum += max(0.0, float(elapsed_ms))
            self._recent_latencies_ms.append(max(0.0, float(elapsed_ms)))

    def metrics_snapshot(self) -> Dict[str, Any]:
        """请求耗时：平均值会被少数冷启动重计算（个股首次估值、全盘审计）拉到几十秒，
        因此另给最近请求的中位数与 95% 分位，页面以中位数代表日常响应。"""
        with self._metrics_lock:
            avg_ms = round(self._latency_ms_sum / self._requests_total, 2) if self._requests_total > 0 else 0.0
            recent = sorted(self._recent_latencies_ms)
            return {
                "requests_total": self._requests_total,
                "errors_5xx": self._errors_5xx,
                "avg_latency_ms": avg_ms,
                "median_latency_ms": round(recent[len(recent) // 2], 1) if recent else 0.0,
                "p95_latency_ms": round(recent[min(len(recent) - 1, int(len(recent) * 0.95))], 1) if recent else 0.0,
                "latency_window": len(recent),
            }


class WatersourceRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "WaterSourceTerminal/1.0"

    def handle(self) -> None:
        try:
            super().handle()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            self.close_connection = True

    def log_message(self, format: str, *args: Any) -> None:
        # 访问记录写入服务日志文件。成功的请求只写文件：页面上的日志缓冲只有 500 条，
        # 页面自身的轮询请求会把业务日志全部挤掉；出错的请求照常显示在页面上。
        try:
            msg = format % args
            if "/api/stream" not in msg and "/assets/" not in msg:
                status = str(args[1]) if len(args) > 1 else ""
                succeeded = status[:1] in ("2", "3")
                logging.getLogger("WatersourceHTTPServer").log(
                    logging.INFO if succeeded else logging.WARNING,
                    f"{getattr(self, 'command', 'HTTP')} {getattr(self, 'path', '')} - {msg}",
                    extra={"file_only": succeeded},
                )
        except Exception:
            pass

    def _allowed_hosts(self) -> frozenset:
        return getattr(self.server, "allowed_hosts", LOOPBACK_HOSTS)

    def _reject_untrusted_host(self) -> bool:
        """请求头里的主机名不在白名单内时回 403 并返回 True；所有请求入口先过这一关."""
        if urlparse(f"//{self.headers.get('Host') or ''}").hostname in self._allowed_hosts():
            return False
        self._send_json(*self.server.service.error_envelope("HOST_DENIED", "只接受发往本机地址的请求", 403))
        return True

    def _send_cors_headers(self) -> None:
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).hostname in self._allowed_hosts():
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Accept")

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        req_id = getattr(self, "_request_id", None)
        if req_id:
            self.send_header("X-Request-Id", req_id)

    def _send_json(self, status_code: int, payload: Dict[str, Any]) -> None:
        try:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers()
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        finally:
            t0 = getattr(self, "_req_t0", None)
            if t0 is not None and hasattr(self.server, "record_request"):
                self.server.record_request(status_code, (time.perf_counter() - t0) * 1000.0)

    def _send_file(
        self,
        file_path: Path,
        content_type: Optional[str] = None,
        *,
        cache_control: str = "no-cache",
    ) -> None:
        if not file_path.is_file():
            code, err = self.server.service.error_envelope(
                "FILE_NOT_FOUND", f"未找到静态文件: {file_path.name}", status_code=404
            )
            self._send_json(code, err)
            return
        try:
            body = file_path.read_bytes()
            ct = content_type or mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
            if ct.startswith("text/") or ct in ("application/javascript", "application/json"):
                ct = f"{ct}; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache_control)
            self._send_security_headers()
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def _send_html(self, html_path: Path) -> None:
        self._send_file(html_path, "text/html; charset=utf-8")

    def _read_json_body(self) -> Dict[str, Any]:
        length_str = self.headers.get("Content-Length")
        if not length_str:
            return {}
        try:
            length = int(length_str)
        except ValueError as exc:
            raise ValueError("Content-Length 请求头非法") from exc
        if length < 0:
            raise ValueError("Content-Length 不能为负数")
        if length > 1_048_576:
            raise _PayloadTooLargeError("请求体超过 1MB 安全上限")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("JSON 请求体顶层必须为对象 ({})")
        return parsed

    def _write_sse_frame(self, event_name: str, data_obj: Any) -> bool:
        try:
            payload_str = json.dumps(data_obj, ensure_ascii=False)
            frame = f"event: {event_name}\ndata: {payload_str}\n\n".encode("utf-8")
            self.wfile.write(frame)
            self.wfile.flush()
            return True
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return False

    def _handle_sse_stream(self) -> None:
        svc: WatersourceTerminalService = self.server.service
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self._send_cors_headers()
        self.end_headers()

        sub_q = svc.subscribe_sse()
        try:
            # 初始推送握手与最新状态快照
            if not self._write_sse_frame("pipeline_status", svc.get_pipeline_status()["data"]):
                return
            if not self._write_sse_frame("snapshot", svc.get_dashboard_summary()["data"]):
                return

            last_heartbeat = time.monotonic()
            while True:
                try:
                    msg = sub_q.get(timeout=1.0)
                    ev_name = str(msg.get("event") or "message")
                    ev_payload = msg.get("payload")
                    if not self._write_sse_frame(ev_name, ev_payload):
                        break
                except queue.Empty:
                    now = time.monotonic()
                    if now - last_heartbeat >= 15.0:
                        last_heartbeat = now
                        if not self._write_sse_frame(
                            "heartbeat",
                            {
                                "pipeline_state": svc.get_pipeline_status()["data"]["pipeline_state"],
                                "ts": time.time(),
                            },
                        ):
                            break
        finally:
            svc.unsubscribe_sse(sub_q)

    def do_OPTIONS(self) -> None:
        if self._reject_untrusted_host():
            return
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self._send_cors_headers()
        self.end_headers()

    def _q1(self, qs: Dict[str, list], name: str, default: Optional[str] = None) -> Optional[str]:
        vals = qs.get(name)
        return vals[0] if vals else default

    def _serve_static_path(self, path: str) -> bool:
        svc: WatersourceTerminalService = self.server.service
        if path in ("/", "/index.html", "/watersource_terminal_prototype.html"):
            react_index = REACT_DIST_DIR / "index.html"
            if react_index.is_file():
                self._send_file(react_index, "text/html; charset=utf-8")
            elif getattr(self.server, "frontend_html_path", None) and self.server.frontend_html_path.is_file():
                self._send_file(self.server.frontend_html_path, "text/html; charset=utf-8")
            else:
                self._send_json(*svc.error_envelope("WEB_BUILD_REQUIRED", "请先运行 python scripts/build_web.py", 503))
            return True

        if path.startswith("/assets/"):
            rel = path[len("/assets/") :].lstrip("/")
            assets_root = (REACT_DIST_DIR / "assets").resolve()
            asset_file = (assets_root / rel).resolve()
            if asset_file.is_relative_to(assets_root) and asset_file.is_file():
                # 带哈希的打包产物永久强缓存，避免重复回源
                cache_hdr = (
                    "public, max-age=31536000, immutable"
                    if re.search(r"-[A-Za-z0-9_-]{6,}\.(?:js|css)$", asset_file.name)
                    else "no-cache"
                )
                self._send_file(asset_file, cache_control=cache_hdr)
                return True
            self._send_json(*svc.error_envelope("ASSET_NOT_FOUND", f"未找到静态资源: {rel}", status_code=404))
            return True

        if path in ("/favicon.svg", "/favicon.ico"):
            fav_file = (REACT_DIST_DIR / path.lstrip("/")).resolve()
            if fav_file.is_file():
                self._send_file(fav_file)
            else:
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self._send_cors_headers()
                self.end_headers()
            return True

        if path.count("/") == 1 and not path.startswith("/api/"):
            dist_root = REACT_DIST_DIR.resolve()
            potential_file = (dist_root / path.lstrip("/")).resolve()
            if potential_file.is_relative_to(dist_root) and potential_file.is_file():
                self._send_file(potential_file)
                return True
        return False

    def _handle_terminal_get(self, path: str) -> None:
        svc: WatersourceTerminalService = self.server.service
        scheduler = getattr(svc, "scheduler", None)
        if scheduler is None:
            self._send_json(*svc.error_envelope("SCHEDULER_UNAVAILABLE", "调度器未启动", 503))
            return
        if path.endswith("/tasks"):
            data = scheduler.snapshot()
        elif path.endswith("/market-archives"):
            data = {
                "items": scheduler.market_archives(),
                "reconciliation": {
                    "us": scheduler.reconciliation_summary("US"),
                    "jp": scheduler.reconciliation_summary("JP"),
                },
            }
        else:
            data = {"items": scheduler.news()}
        self._send_json(200, svc._envelope(data, as_of="", source="terminal_scheduler", status="OK"))

    def do_GET(self) -> None:
        self._request_id = uuid.uuid4().hex[:8]
        self._req_t0 = time.perf_counter()
        svc: WatersourceTerminalService = self.server.service
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = parse_qs(parsed.query)
        if self._reject_untrusted_host():
            return

        try:
            if path in ("/api/terminal/tasks", "/api/terminal/news", "/api/terminal/market-archives"):
                self._handle_terminal_get(path)
                return
            if self._serve_static_path(path):
                return
            if path == "/api/stream":
                self._handle_sse_stream()
                return

            if path == "/api/health":
                metrics = self.server.metrics_snapshot() if hasattr(self.server, "metrics_snapshot") else None
                self._send_json(200, svc.get_health(http_metrics=metrics))
                return
            if path == "/api/ready":
                self._send_json(*svc.get_readiness())
                return
            if path in ("/api/audit/data-integrity", "/api/audit/integrity"):
                force_refresh = (self._q1(qs, "refresh") or "").lower() in ("1", "true", "yes")
                self._send_json(200, svc.get_data_integrity_audit(force_refresh=force_refresh))
                return

            zero_arg_get = {
                "/api/dashboard/summary": svc.get_dashboard_summary,
                "/api/indicators/latest": svc.get_latest_indicators,
                "/api/collection/overview": svc.get_collection_overview,
                "/api/finance/companies": svc.get_finance_companies,
                "/api/companies/names": svc.get_company_names,
                "/api/pipeline/status": svc.get_pipeline_status,
                "/api/pipeline/runs": svc.get_pipeline_runs,
                "/api/settings": svc.get_settings,
                "/api/valuation-params": svc.get_valuation_params_catalog,
                "/api/audit/overview": svc.get_settings,
                "/api/terminal/ledger/verify": svc.get_settings,
                "/api/trader/workspace": svc.get_trader_workspace,
                "/api/trader/workspace/export": svc.export_trader_workspace,
            }
            if path in zero_arg_get:
                self._send_json(200, zero_arg_get[path]())
                return

            if path in ("/api/market/statistics", "/api/markets/statistics"):
                self._send_json(200, svc._envelope(svc.get_market_statistics(), as_of="", source="market_statistics_engine", status="OK"))
                return
            if path == "/api/markets/quotes":
                self._send_json(200, svc.get_market_quotes(market=(self._q1(qs, "market", "ALL") or "ALL").upper()))
                return
            if path == "/api/markets/sparkline":
                ticker = (self._q1(qs, "ticker") or "").strip()
                if not ticker:
                    self._send_json(*svc.error_envelope("MISSING_TICKER", "请提供查询参数 ?ticker=...", status_code=400))
                    return
                self._send_json(200, svc.get_ticker_sparkline(ticker))
                return
            if path == "/api/markets/watchlist-monitor":
                raw_tks = (self._q1(qs, "tickers") or "").strip()
                tks_list = [t.strip() for t in re.split(r"[,;\s]+", raw_tks) if t.strip()] if raw_tks else None
                self._send_json(200, svc.get_watchlist_monitor(tks_list))
                return
            if path in ("/api/terminal/quotes/stream-chunk-status", "/api/quotes/stream-chunk-status"):
                self._send_json(*svc.get_stream_chunk_status())
                return
            if path == "/api/events":
                limit = _safe_int(self._q1(qs, "limit"), 50, min_val=1, max_val=EVENTS_MAX_LIMIT)
                res = svc.get_events(
                    severity=self._q1(qs, "severity"),
                    verification_status=self._q1(qs, "verification_status"),
                    date=self._q1(qs, "date"),
                    q=self._q1(qs, "q"),
                    limit=limit,
                )
                self._send_json(200, res)
                return
            if path.startswith("/api/events/"):
                ev_id = unquote(path[len("/api/events/") :]).strip()
                if not ev_id:
                    self._send_json(*svc.error_envelope("MISSING_EVENT_ID", "事件 ID 不能为空", status_code=400))
                    return
                detail = svc.get_event_detail(ev_id)
                if detail is None:
                    self._send_json(*svc.error_envelope("EVENT_NOT_FOUND", f"未找到事件: {ev_id}", status_code=404))
                    return
                self._send_json(200, detail)
                return
            if path == "/api/stock/analysis":
                # 个股分析新主干：事实包 → 行业方法与数学分析 → 结论（只读，不触发任何采集）
                ticker = (self._q1(qs, "ticker") or "").strip()
                if not ticker:
                    self._send_json(*svc.error_envelope("MISSING_TICKER", "请提供查询参数 ?ticker=...", status_code=400))
                    return
                result = build_stock_analysis(svc, ticker)
                self._send_json(200, svc._envelope(result, as_of=result["generated_at"], source="stock_analysis", status="OK"))
                return
            if path == "/api/stock/option-check":
                # 核算用户填写的一张期权合约（只读，不触发任何采集）；条款不合规时把中文原因返回给页面
                ticker = (self._q1(qs, "ticker") or "").strip()
                if not ticker:
                    self._send_json(*svc.error_envelope("MISSING_TICKER", "请提供查询参数 ?ticker=...", status_code=400))
                    return
                try:
                    result = build_option_check(svc, ticker, {key: self._q1(qs, key) for key in OPTION_QUERY_KEYS})
                except OptionCheckError as exc:
                    self._send_json(*svc.error_envelope("OPTION_INPUT_INVALID", str(exc), status_code=400))
                    return
                self._send_json(200, svc._envelope(result, as_of=result["generated_at"], source="stock_option_check", status="OK"))
                return
            if path == "/api/finance/models":
                self._send_json(200, svc.get_finance_models(ticker=(self._q1(qs, "ticker") or "NVDA").strip()))
                return
            if path in ("/api/finance/auto-calculate", "/api/analytics/company"):
                ticker = (self._q1(qs, "ticker") or "").strip()
                if not ticker:
                    self._send_json(*svc.error_envelope("MISSING_TICKER", "请提供查询参数 ?ticker=...", status_code=400))
                    return
                if path == "/api/finance/auto-calculate":
                    self._send_json(*svc.auto_calculate_company_valuation(ticker))
                else:
                    self._send_json(200, svc.get_company_analysis(ticker))
                return
            if path == "/api/analytics/candidates":
                limit = _safe_int(self._q1(qs, "limit"), 20, min_val=1, max_val=100)
                raw_tickers = self._q1(qs, "tickers") or ""
                tickers_filter = [t.strip().upper() for t in raw_tickers.split(",") if t.strip()] if raw_tickers else None
                filings_only = (self._q1(qs, "filings_only", "false") or "false").lower() in ("true", "1")
                value_only = (self._q1(qs, "value_only", "false") or "false").lower() in ("true", "1")
                q_yoy_only = (self._q1(qs, "q_yoy_only", "false") or "false").lower() in ("true", "1")
                include_odd_lot = (self._q1(qs, "include_odd_lot", "false") or "false").lower() in ("true", "1")
                raw_budget = (self._q1(qs, "max_budget_jpy") or "").strip()
                try:
                    max_budget_jpy = float(raw_budget) if raw_budget else None
                    if max_budget_jpy is not None and (not math.isfinite(max_budget_jpy) or max_budget_jpy <= 0):
                        max_budget_jpy = None
                except ValueError:
                    max_budget_jpy = None
                self._send_json(200, svc.get_analytics_candidates(
                    market=(self._q1(qs, "market", "ALL") or "ALL").upper(),
                    asset_category=self._q1(qs, "asset_category", "ALL") or "ALL",
                    limit=limit,
                    page=_safe_int(self._q1(qs, "page"), 1, min_val=1, max_val=10000),
                    page_size=_safe_int(self._q1(qs, "page_size"), limit, min_val=1, max_val=100),
                    q=(self._q1(qs, "q") or "").strip(),
                    sepa_stage=(self._q1(qs, "sepa_stage", "ALL") or "ALL").upper(),
                    filings_only=filings_only,
                    value_only=value_only,
                    q_yoy_only=q_yoy_only,
                    tickers=tickers_filter,
                    sort_by=(self._q1(qs, "sort_by", "default") or "default").lower(),
                    max_budget_jpy=max_budget_jpy,
                    include_odd_lot=include_odd_lot,
                ))
                return
            if path == "/api/logs":
                self._send_json(200, svc.get_logs(
                    level=self._q1(qs, "level", "ALL") or "ALL",
                    module=self._q1(qs, "module"),
                    q=self._q1(qs, "q"),
                    limit=_safe_int(self._q1(qs, "limit"), 500, min_val=1, max_val=2000),
                ))
                return
            if path == "/api/logs/file":
                self._send_json(*svc.get_log_file_content(
                    filename=(self._q1(qs, "filename") or "").strip(),
                    tail_lines=_safe_int(self._q1(qs, "tail"), 300, min_val=10, max_val=2000),
                ))
                return
            if path == "/api/collection/replenishment":
                self._send_json(200, svc.get_collection_replenishment(
                    q=(self._q1(qs, "q") or "").strip(),
                    market=(self._q1(qs, "market", "ALL") or "ALL").upper(),
                    status=(self._q1(qs, "status", "ALL") or "ALL").upper(),
                    page=_safe_int(self._q1(qs, "page"), 1, min_val=1, max_val=1000),
                    page_size=_safe_int(self._q1(qs, "page_size"), 50, min_val=10, max_val=200),
                ))
                return
            if path == "/api/collection/kline-gaps":
                self._send_json(200, svc.get_collection_kline_gaps(
                    q=(self._q1(qs, "q") or "").strip(),
                    market=(self._q1(qs, "market", "ALL") or "ALL").upper(),
                    gap_type=(self._q1(qs, "gap_type", "ALL") or "ALL").upper(),
                    page=_safe_int(self._q1(qs, "page"), 1, min_val=1, max_val=10000),
                    page_size=_safe_int(self._q1(qs, "page_size"), 50, min_val=10, max_val=200),
                ))
                return
            if path == "/api/ledger/entries":
                self._send_json(200, svc.get_ledger_entries(
                    q=(self._q1(qs, "q") or "").strip(),
                    status=(self._q1(qs, "status", "ALL") or "ALL").upper(),
                    market=(self._q1(qs, "market", "ALL") or "ALL").upper(),
                    page=_safe_int(self._q1(qs, "page"), 1, min_val=1, max_val=10000),
                    page_size=_safe_int(self._q1(qs, "page_size"), 30, min_val=10, max_val=100),
                ))
                return
            if path in ("/api/tasks/config", "/api/terminal/tasks/config"):
                self._send_json(200, svc.get_terminal_tasks_config())
                return
            if path == "/api/knowledge/catalog":
                self._send_json(200, svc.get_knowledge_catalog(
                    q=(self._q1(qs, "q") or "").strip(),
                    category=(self._q1(qs, "category", "ALL") or "ALL").strip(),
                    limit=_safe_int(self._q1(qs, "limit"), 80, min_val=1, max_val=300),
                ))
                return
            if path == "/api/knowledge/doc":
                self._send_json(*svc.get_knowledge_document((self._q1(qs, "item") or "").strip()))
                return

            self._send_json(*svc.error_envelope("NOT_FOUND", f"未知接口路径: {path}", status_code=404))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception as exc:
            logging.getLogger("WatersourceHTTPServer").exception(f"GET {self.path} 异常: {exc}")
            self._send_json(*svc.error_envelope("INTERNAL_ERROR", f"服务端处理异常: {exc}", status_code=500))

    def _handle_scheduler_post(self, path: str, body: Dict[str, Any]) -> None:
        svc: WatersourceTerminalService = self.server.service
        scheduler = getattr(svc, "scheduler", None)
        if scheduler is None:
            self._send_json(*svc.error_envelope("SCHEDULER_UNAVAILABLE", "调度器未启动", 503))
            return

        if path == "/api/terminal/chains/start":
            try:
                started = scheduler.start_chain(str(body.get("chain") or ""))
            except ValueError as error:
                self._send_json(*svc.error_envelope("UNKNOWN_CHAIN", str(error), 400))
                return
            self._send_json(202, svc._envelope(started, as_of="", source="terminal_scheduler", status="QUEUED"))
            return
        if path == "/api/terminal/chains/stop":
            stopped = scheduler.cancel_chain(str(body.get("chain_run_id") or ""))
            self._send_json(200, svc._envelope({"stopped": stopped}, as_of="", source="terminal_scheduler", status="FRESH"))
            return
        if path == "/api/terminal/tasks/automatic":
            if not isinstance(body.get("enabled"), bool):
                self._send_json(*svc.error_envelope("INVALID_SCHEDULE", "enabled 必须为布尔值", 400))
                return
            if body["enabled"]:
                scheduler.scheduled = True
            scheduler.set_enabled("__automatic__", body["enabled"])
            self._send_json(200, svc._envelope(scheduler.snapshot(), as_of="", source="terminal_scheduler", status="OK"))
            return

        task = body.get("task")
        if not isinstance(task, str) or task not in TASKS:
            self._send_json(*svc.error_envelope("INVALID_TASK", "未知任务", 400))
            return
        if path.endswith("/run"):
            ticker_arg = body.get("ticker") or body.get("target_ticker") or ""
            target_ticker = ticker_arg.strip().upper() if isinstance(ticker_arg, str) else ""
            if task == "STOCK_DOSSIER_COLLECT" and not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,14}", target_ticker):
                self._send_json(*svc.error_envelope("INVALID_TICKER", "请提供合法的股票代码", 400))
                return
            run_id, status = scheduler.submit_with_status(
                task, target_ticker=target_ticker if task == "STOCK_DOSSIER_COLLECT" else None,
            )
            self._send_json(200, svc._envelope({"run_id": run_id, "status": status, "task": task, "ticker": target_ticker}, as_of="", source="terminal_scheduler", status=status, run_id=run_id))
            return
        if task not in AUTOMATIC_TASKS or not isinstance(body.get("enabled"), bool):
            self._send_json(*svc.error_envelope("INVALID_SCHEDULE", "请指定支持定时的任务及启用状态", 400))
            return
        scheduler.set_enabled(task, body["enabled"])
        self._send_json(200, svc._envelope({"enabled": body["enabled"]}, as_of="", source="terminal_scheduler", status="OK"))

    def do_POST(self) -> None:
        self._request_id = uuid.uuid4().hex[:8]
        self._req_t0 = time.perf_counter()
        svc: WatersourceTerminalService = self.server.service
        path = urlparse(self.path).path.rstrip("/") or "/"
        if self._reject_untrusted_host():
            return

        try:
            # 主机名已在白名单内；写操作另须同源（带来源的请求，来源必须就是本服务地址）
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).netloc != self.headers.get("Host"):
                self._send_json(*svc.error_envelope("ORIGIN_DENIED", "操作需要同源请求", 403))
                return
            body = self._read_json_body()
        except _PayloadTooLargeError as exc:
            self._send_json(*svc.error_envelope("PAYLOAD_TOO_LARGE", str(exc), status_code=413))
            return
        except Exception as exc:
            self._send_json(*svc.error_envelope("INVALID_JSON", f"JSON 请求体解析失败: {exc}", status_code=400))
            return

        try:
            direct_post = {
                "/api/finance/calculate": lambda: svc.calculate_finance(body),
                "/api/analytics/position-size": lambda: svc.calculate_position_size_api(body),
                "/api/trader/watchlist": lambda: svc.mutate_trader_watchlist(body),
                "/api/trader/positions": lambda: svc.mutate_trader_positions(body),
                "/api/tasks/config": lambda: svc.update_terminal_tasks_config(body),
                "/api/terminal/tasks/config": lambda: svc.update_terminal_tasks_config(body),
                "/api/audit/remediate": lambda: svc.remediate_audit_anomaly(body),
                "/api/audit/action": lambda: svc.remediate_audit_anomaly(body),
                "/api/collection/status/update": lambda: svc.update_collection_item_status(body),
                "/api/collection/items/status": lambda: svc.update_collection_item_status(body),
                "/api/collection/import-source": lambda: svc.import_collection_filing_source(body),
                "/api/events/distill": svc.distill_events,
                "/api/valuation-params": lambda: svc.update_valuation_param(body),
                "/api/terminal/events/distill": svc.distill_events,
            }
            if path in direct_post:
                self._send_json(*direct_post[path]())
                return
            if path == "/api/pipeline/refresh-value-index":
                raw_t = body.get("tickers")
                t_list = [str(x).strip().upper() for x in raw_t if str(x).strip()] if isinstance(raw_t, list) else None
                self._send_json(*svc.refresh_screener_valuation_index(target_tickers=t_list))
                return

            if path == "/api/finance/auto-calculate":
                ticker = str(body.get("ticker") or "").strip()
                adjustments = body.get("adjustments") if isinstance(body.get("adjustments"), dict) else None
                self._send_json(*svc.auto_calculate_company_valuation(ticker, adjustments=adjustments))
                return
            if path in ("/api/terminal/chains/start", "/api/terminal/chains/stop", "/api/terminal/tasks/automatic", "/api/terminal/tasks/run", "/api/terminal/tasks/schedule"):
                self._handle_scheduler_post(path, body)
                return
            if path in ("/api/terminal/quotes/batch-collect", "/api/quotes/batch-collect"):
                self._send_json(*svc.batch_collect_stock_quotes(body.get("tickers") or [], force_refresh=bool(body.get("force_refresh", False))))
                return
            if path in ("/api/terminal/quotes/stream-chunk-collect", "/api/quotes/stream-chunk-collect"):
                self._send_json(*svc.stream_chunk_collect_quotes(
                    start_chunk=_safe_int(body.get("start_chunk"), 1, min_val=1, max_val=150),
                    end_chunk=_safe_int(body.get("end_chunk"), 5, min_val=1, max_val=150),
                    dry_run=bool(body.get("dry_run", False)),
                    max_workers=_safe_int(body.get("max_workers"), 4, min_val=1, max_val=16),
                ))
                return
            if path in ("/api/terminal/quotes/full-universe", "/api/quotes/full-universe"):
                self._send_json(*svc.stream_collect_full_universe_quotes(
                    market=str(body.get("market") or "ALL").upper(),
                    chunk_size=_safe_int(body.get("chunk_size"), 50, min_val=10, max_val=200),
                    limit_chunks=_safe_int(body.get("limit_chunks"), 0, min_val=0, max_val=500) or None,
                    dry_run=bool(body.get("dry_run", False)),
                    max_workers=_safe_int(body.get("max_workers"), 4, min_val=1, max_val=16),
                ))
                return
            if path in ("/api/terminal/ledger/verify", "/api/ledger/verify"):
                self._send_json(200, svc.get_settings())
                return
            if path == "/api/pipeline/start":
                accepted, res = svc.start_pipeline(mode=str(body.get("mode") or "local_audit_sync"), market=str(body.get("market") or "ALL"))
                self._send_json(200 if accepted else 409, res)
                return
            if path == "/api/pipeline/ensure-daily-analysis":
                self._send_json(*svc.ensure_daily_full_market_analysis(force=bool(body.get("force", False))))
                return
            if path == "/api/pipeline/stop":
                run_id = body.get("run_id")
                self._send_json(200, svc.stop_pipeline(run_id=str(run_id) if run_id else None))
                return
            if path == "/api/collection/tasks/rerun":
                pipeline_id = str(body.get("pipeline_id") or body.get("task_id") or "").strip()
                if not pipeline_id:
                    self._send_json(*svc.error_envelope("MISSING_TASK_ID", "请提供 pipeline_id 或 task_id 参数", status_code=400))
                    return
                self._send_json(*svc.rerun_collection_task(pipeline_id))
                return
            if path == "/api/collection/tasks/toggle":
                pipeline_id = str(body.get("pipeline_id") or body.get("task_id") or "").strip()
                if not pipeline_id:
                    self._send_json(*svc.error_envelope("MISSING_TASK_ID", "请提供 pipeline_id 或 task_id 参数", status_code=400))
                    return
                self._send_json(*svc.toggle_collection_task(pipeline_id, enabled=body.get("enabled")))
                return

            self._send_json(*svc.error_envelope("NOT_FOUND", f"未知 POST 接口路径: {path}", status_code=404))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception as exc:
            logging.getLogger("WatersourceHTTPServer").exception(f"POST {self.path} 异常: {exc}")
            self._send_json(*svc.error_envelope("INTERNAL_ERROR", f"服务端处理异常: {exc}", status_code=500))


def create_terminal_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    service: Optional[WatersourceTerminalService] = None,
    frontend_html_path: Optional[Path] = None,
    allowed_hosts: Iterable[str] = (),
) -> WatersourceHTTPServer:
    svc = service or WatersourceTerminalService(project_root=PROJECT_ROOT, env_inspector=_inspect_env)
    html_path = frontend_html_path or (PROJECT_ROOT / "financial_reporting" / "watersource_terminal_prototype.html")
    return WatersourceHTTPServer((host, port), WatersourceRequestHandler, service=svc, frontend_html_path=html_path,
                                 allowed_hosts=allowed_hosts)


def main() -> None:
    parser = argparse.ArgumentParser(description="启动水源分析终端 (WaterSource Terminal) HTTP+SSE 服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址 (默认 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="监听端口 (默认 8765)")
    parser.add_argument("--allowed-host", action="append", default=[], metavar="主机名",
                        help="除本机地址与监听地址外，额外允许用来访问本服务的主机名或地址，可重复指定")
    parser.add_argument("--open", action="store_true", help="启动后自动在默认浏览器打开终端")
    parser.add_argument("--manual-only", action="store_true", help="关闭定时触发，保留手动任务")
    args = parser.parse_args()

    server = create_terminal_server(host=args.host, port=args.port, allowed_hosts=args.allowed_host)
    # 进程入口唯一挂载正式物理日志文件（data/logs/*.log）；服务构造本身不再写文件
    setup_terminal_logging(service_callback=server.service._append_log, log_dir=PROJECT_ROOT / "data" / "logs")

    last_snap_broadcast = 0.0

    def _on_scheduler_status(run_id: str, task: str, status: str, result: Dict[str, Any]) -> None:
        nonlocal last_snap_broadcast
        server.service._broadcast_sse("collection_update", {"task": task, "run_id": run_id, "status": status, "result": result,
                                                            "domains": refresh_domains(task)})
        if status in ("SUCCESS", "FINISHED", "IDLE", "PARTIAL_SUCCESS"):
            server.service._dashboard_summary_cache = None
            server.service._audit_integrity_cache = None
            now_mono = time.monotonic()
            if (now_mono - last_snap_broadcast) >= 2.0:
                last_snap_broadcast = now_mono
                try:
                    server.service._broadcast_sse("snapshot", server.service.get_dashboard_summary()["data"])
                except Exception:
                    pass

    scheduler = TerminalScheduler(
        PROJECT_ROOT / ".cache/terminal",
        audit=server.service.audit_local_data,
        scheduled=not args.manual_only,
        on_status_change=_on_scheduler_status,
    )
    server.service.scheduler = scheduler
    scheduler.start()
    def _warmup() -> None:
        """启动预热：大盘、数据审计，以及个股页与候选列表共用的完备度快照和全市场名录
        （重启后首建要解析上千份底账），在后台先建好，首个打开页面的人不用等。各项失败互不影响。"""
        svc = server.service
        for step in (svc.get_dashboard_summary, svc.get_data_integrity_audit,
                     svc._read_readiness_snapshot, svc._get_full_universe_index):
            try:
                step()
            except Exception:
                logging.getLogger("WatersourceHTTPServer").exception(f"启动预热 {step.__name__} 失败")

    threading.Thread(target=_warmup, name="terminal-summary-warmup", daemon=True).start()
    actual_host, actual_port = server.server_address
    url = f"http://{actual_host}:{actual_port}/"
    print(f"[WaterSource Terminal] 服务已启动: {url}")
    print("[WaterSource Terminal] 按 Ctrl+C 优雅停止服务")

    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    def _graceful_signal_handler(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _graceful_signal_handler)
            except Exception:
                pass

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[WaterSource Terminal] 正在停止服务...")
    finally:
        server.server_close()
        scheduler.close()


if __name__ == "__main__":
    main()
