# -*- coding: utf-8 -*-
"""生产级特性与交易员工作区持久化专项验收测试."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting.trader_workspace_store import TraderWorkspaceStore  # noqa: E402
from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts.serve_watersource_terminal import WatersourceRequestHandler  # noqa: E402
from scripts.test_support.frozen_clock import pinned_to_quote_archive


class _MemorySocket:
    def __init__(self, raw_request: bytes) -> None:
        self._rfile = io.BytesIO(raw_request)
        self._wfile = io.BytesIO()

    def makefile(self, mode: str, *_args, **_kwargs):
        return self._rfile if "r" in mode else self._wfile

    def sendall(self, data: bytes) -> None:
        self._wfile.write(data)

    def close(self) -> None:
        return None

    def response_bytes(self) -> bytes:
        return self._wfile.getvalue()


def _parse_raw_http(raw: bytes) -> tuple[int, dict[str, str], bytes]:
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("utf-8", errors="replace").split("\r\n")
    status = int(lines[0].split()[1])
    headers: dict[str, str] = {}
    for ln in lines[1:]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            headers[k.strip()] = v.strip()
    return status, headers, body


@pinned_to_quote_archive
class TestProductionHardeningAndWorkspace(unittest.TestCase):
    """覆盖服务端工作区持久化、并发安全、HTTP 安全边界与就绪探针."""

    service: WatersourceTerminalService
    server: object

    @classmethod
    def setUpClass(cls) -> None:
        svc = WatersourceTerminalService(PROJECT_ROOT)
        html_path = PROJECT_ROOT / "web" / "dist" / "index.html"

        class _InProcessServer:
            service = svc
            frontend_html_path = html_path
            _lock = threading.Lock()
            _count = 0

            def record_request(self, status_code: int, elapsed_ms: float) -> None:
                with self._lock:
                    self._count += 1

            def metrics_snapshot(self):
                with self._lock:
                    return {"requests_total": self._count, "errors_5xx": 0, "avg_latency_ms": 1.0}

        cls.service = svc
        cls.server = _InProcessServer()

    def _raw_http(
        self,
        path: str,
        method: str = "GET",
        raw_body: bytes | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], dict]:
        headers = [f"{method} {path} HTTP/1.1", "Host: 127.0.0.1", "Connection: close"]
        body = raw_body or b""
        if raw_body is not None:
            headers.append("Content-Type: application/json")
            if not extra_headers or "Content-Length" not in extra_headers:
                headers.append(f"Content-Length: {len(body)}")
        if extra_headers:
            for k, v in extra_headers.items():
                headers.append(f"{k}: {v}")
        raw_req = ("\r\n".join(headers) + "\r\n\r\n").encode("utf-8") + body
        sock = _MemorySocket(raw_req)
        WatersourceRequestHandler(sock, ("127.0.0.1", 0), self.server)
        status, resp_hdrs, resp_body = _parse_raw_http(sock.response_bytes())
        return status, resp_hdrs, json.loads(resp_body.decode("utf-8"))

    def test_sqlite_workspace_store_persistence_and_constraints(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "trader_workspace.sqlite3"
            store = TraderWorkspaceStore(db_path)

            # 首次启动默认种子自选股
            wl = store.get_watchlist_tickers()
            self.assertIn("NVDA", wl)
            self.assertIn("8035", wl)

            # 自选增删与跨实例持久性
            store.mutate_watchlist(action="add", ticker="TYO:6857", alert_above=12000.0)
            store2 = TraderWorkspaceStore(db_path)
            self.assertIn("6857", store2.get_watchlist_tickers())

            # 日股必须遵守 100 股整数手 (単元株)
            with self.assertRaises(ValueError):
                store2.open_position(
                    ticker="8035",
                    market="JP",
                    shares=50,
                    entry_price=8000.0,
                    stop_price=7440.0,
                )

            pos = store2.open_position(
                ticker="8035",
                market="JP",
                shares=100,
                entry_price=8000.0,
                stop_price=7440.0,
                target_price=9680.0,
            )
            self.assertEqual(pos["status"], "OPEN")
            closed = store2.close_position(pos["position_id"], exit_price=8800.0)
            self.assertEqual(closed["status"], "CLOSED")
            self.assertEqual(closed["exit_price"], 8800.0)
            self.assertTrue(store2.delete_position(pos["position_id"]))

    def test_concurrent_workspace_writes_are_thread_safe(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TraderWorkspaceStore(Path(tmpdir) / "concurrent_ws.sqlite3")
            errors: list[Exception] = []

            def _worker(idx: int) -> None:
                try:
                    pos = store.open_position(
                        ticker="NVDA",
                        market="US",
                        shares=10 + idx,
                        entry_price=150.0,
                        stop_price=139.5,
                        target_price=181.5,
                    )
                    store.close_position(pos["position_id"], exit_price=160.0)
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=_worker, args=(i,)) for i in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(errors, [])
            self.assertEqual(len(store.list_positions(status="CLOSED")), 8)

    def test_http_security_headers_readiness_and_guards(self) -> None:
        # 1. /api/ready 与安全响应头
        status, hdrs, ready_body = self._raw_http("/api/ready")
        self.assertEqual(status, 200)
        self.assertTrue(ready_body["ok"])
        self.assertTrue(ready_body["data"]["ready"])
        self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(hdrs.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertTrue(hdrs.get("X-Request-Id"))

        # 2. /api/health 返回运行时度量与工作区统计
        h_status, _, h_body = self._raw_http("/api/health")
        self.assertEqual(h_status, 200)
        self.assertIn("uptime_seconds", h_body["data"])
        self.assertTrue(h_body["data"]["workspace_db_ok"])
        self.assertIn("http_metrics", h_body["data"])

        # 3. 静态资产路径穿越防御
        trav_status, _, trav_body = self._raw_http("/assets/../../serve_watersource_terminal.py")
        self.assertEqual(trav_status, 404)
        self.assertFalse(trav_body["ok"])

        # 4. 超大 Content-Length 返回 413 PAYLOAD_TOO_LARGE
        big_status, _, big_body = self._raw_http(
            "/api/analytics/position-size",
            method="POST",
            raw_body=b"{}",
            extra_headers={"Content-Length": "2097152"},
        )
        self.assertEqual(big_status, 413)
        self.assertEqual(big_body["error"]["code"], "PAYLOAD_TOO_LARGE")

        # 5. 非法非对象 JSON 数组返回 400 INVALID_JSON
        arr_status, _, arr_body = self._raw_http(
            "/api/analytics/position-size",
            method="POST",
            raw_body=b"[1, 2, 3]",
        )
        self.assertEqual(arr_status, 400)
        self.assertEqual(arr_body["error"]["code"], "INVALID_JSON")

    def test_trader_workspace_http_lifecycle(self) -> None:
        opened_id: str | None = None
        try:
            st, _, open_res = self._raw_http(
                "/api/trader/positions",
                method="POST",
                raw_body=json.dumps({
                    "action": "open",
                    "ticker": "NVDA",
                    "market": "US",
                    "shares": 25,
                    "entry_price": 140.0,
                    "stop_price": 130.0,
                    "target_price": 170.0,
                    "note": "integration-test",
                }).encode("utf-8"),
            )
            self.assertEqual(st, 200)
            self.assertTrue(open_res["ok"])
            matches = [
                p for p in open_res["data"]["positions"]
                if p.get("ticker") == "NVDA" and p.get("note") == "integration-test"
            ]
            self.assertGreater(len(matches), 0)
            opened_id = matches[0]["position_id"]
            self.assertEqual(matches[0]["risk_amount_at_stop"], 250.0)
            self.assertIsNotNone(matches[0]["current_price"])

            # GET /api/trader/workspace 应包含刚开仓记录
            get_st, _, ws_res = self._raw_http("/api/trader/workspace")
            self.assertEqual(get_st, 200)
            self.assertTrue(any(p["position_id"] == opened_id for p in ws_res["data"]["positions"]))

            # 模拟平仓与绩效/导出接口检验 (入场 140 -> 离场 170 = 3R 盈利)
            cl_st, _, cl_res = self._raw_http(
                "/api/trader/positions",
                method="POST",
                raw_body=json.dumps({"action": "close", "position_id": opened_id, "exit_price": 170.0}).encode("utf-8"),
            )
            self.assertEqual(cl_st, 200)
            self.assertGreaterEqual(cl_res["data"]["summary"]["win_rate_pct"], 0.0)

            exp_st, _, exp_res = self._raw_http("/api/trader/workspace/export")
            self.assertEqual(exp_st, 200)
            self.assertEqual(exp_res["data"]["schema_version"], "watersource-trader-workspace/v1")
            self.assertTrue(any(p["position_id"] == opened_id for p in exp_res["data"]["closed_positions"]))
        finally:
            if opened_id:
                self._raw_http(
                    "/api/trader/positions",
                    method="POST",
                    raw_body=json.dumps({"action": "delete", "position_id": opened_id}).encode("utf-8"),
                )

    def test_watchlist_price_alert_triggers_on_monitor(self) -> None:
        try:
            # 将 NVDA 突破上限设为 1.0 (低于当前价 -> 触发 PRICE_ALERT_ABOVE)
            st1, _, _ = self._raw_http(
                "/api/trader/watchlist",
                method="POST",
                raw_body=json.dumps({"action": "alerts", "ticker": "NVDA", "alert_above": 1.0}).encode("utf-8"),
            )
            self.assertEqual(st1, 200)

            mon_st, _, mon_res = self._raw_http("/api/markets/watchlist-monitor?tickers=NVDA")
            self.assertEqual(mon_st, 200)
            row = mon_res["data"]["items"][0]
            self.assertTrue(row["alert_triggered"])
            self.assertEqual(row["alert_tag"], "PRICE_ALERT_ABOVE")
            self.assertEqual(row["alert_above"], 1.0)

            # 将 NVDA 跌破下限设为 999999.0 (清空上线 -> 触发 PRICE_ALERT_BELOW)
            st2, _, _ = self._raw_http(
                "/api/trader/watchlist",
                method="POST",
                raw_body=json.dumps({"action": "alerts", "ticker": "NVDA", "alert_above": None, "alert_below": 999999.0}).encode("utf-8"),
            )
            self.assertEqual(st2, 200)

            mon_st2, _, mon_res2 = self._raw_http("/api/markets/watchlist-monitor?tickers=NVDA")
            self.assertEqual(mon_st2, 200)
            row2 = mon_res2["data"]["items"][0]
            self.assertTrue(row2["alert_triggered"])
            self.assertEqual(row2["alert_tag"], "PRICE_ALERT_BELOW")
        finally:
            self._raw_http(
                "/api/trader/watchlist",
                method="POST",
                raw_body=json.dumps({"action": "alerts", "ticker": "NVDA", "alert_above": None, "alert_below": None}).encode("utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
