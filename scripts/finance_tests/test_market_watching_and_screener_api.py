# -*- coding: utf-8 -*-
"""选股候选筛选排序、自选盯盘看盘台与 K 线/仓位 HTTP 接口集成测试 (内存零网络分发)."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts.serve_watersource_terminal import WatersourceRequestHandler  # noqa: E402


class _MemorySocket:
    """提供给 WatersourceRequestHandler 的纯内存读写通道，兼容全局离线沙箱."""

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


class TestMarketWatchingAndScreenerAPI(unittest.TestCase):
    """围绕选股、盯盘与交易风控端到端 HTTP 契约测试."""

    service: WatersourceTerminalService
    server: object

    @classmethod
    def setUpClass(cls) -> None:
        svc = WatersourceTerminalService(PROJECT_ROOT)
        html_path = PROJECT_ROOT / "web" / "dist" / "index.html"

        class _InProcessServer:
            service = svc
            frontend_html_path = html_path

        cls.service = svc
        cls.server = _InProcessServer()

    def _dispatch(self, path: str, method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        headers = [f"{method} {path} HTTP/1.1", "Host: 127.0.0.1", "Connection: close"]
        if payload is not None:
            headers.extend(["Content-Type: application/json", f"Content-Length: {len(body)}"])
        raw_req = ("\r\n".join(headers) + "\r\n\r\n").encode("utf-8") + body
        sock = _MemorySocket(raw_req)
        WatersourceRequestHandler(sock, ("127.0.0.1", 0), self.server)
        head, _, resp_body = sock.response_bytes().partition(b"\r\n\r\n")
        status_line = head.decode("utf-8", errors="replace").split("\r\n")[0]
        return int(status_line.split()[1]), json.loads(resp_body.decode("utf-8"))

    def test_screener_sort_modes_and_trader_telemetry(self) -> None:
        status, res_pivot = self._dispatch(
            "/api/analytics/candidates?market=ALL&sepa_stage=ALL&sort_by=sepa_pivot_near&page_size=20"
        )
        self.assertEqual(status, 200)
        self.assertTrue(res_pivot.get("ok"))
        cands = res_pivot["data"]["candidates"]
        self.assertGreater(len(cands), 0)
        sample = cands[0]
        for key in ("ticker", "market", "company_name", "rs_rank", "pivot_price", "dist_to_pivot_pct", "vcp_code"):
            self.assertIn(key, sample)

        status_rs, res_rs = self._dispatch("/api/analytics/candidates?market=ALL&sort_by=rs_desc&page_size=15")
        self.assertEqual(status_rs, 200)
        rs_vals = [float(item["rs_rank"]) for item in res_rs["data"]["candidates"] if item.get("rs_rank") is not None]
        if len(rs_vals) >= 2:
            self.assertEqual(rs_vals, sorted(rs_vals, reverse=True))

    def test_company_analysis_kline_and_execution_plan_us_and_jp(self) -> None:
        for ticker, exp_market, exp_lot in (("NVDA", "US", 1), ("8035", "JP", 100)):
            status, payload = self._dispatch(f"/api/analytics/company?ticker={ticker}")
            self.assertEqual(status, 200)
            self.assertTrue(payload.get("ok"))
            data = payload["data"]
            self.assertEqual(data["market"], exp_market)

            probe = data["quantitative_probes"]["timing_and_ohlcv_probe"]
            bars = probe.get("ohlcv_bars") or []
            self.assertGreaterEqual(len(bars), 60, f"{ticker} expected >=60 OHLCV bars for charting")
            self.assertLessEqual(len(bars), 250)
            self.assertIn("ma50", bars[-1])
            self.assertIn("vol_ratio", bars[-1])

            plan = data.get("trading_execution_plan")
            self.assertIsNotNone(plan, f"{ticker} should build trading_execution_plan")
            self.assertEqual(plan["status"], "READY")
            self.assertEqual(len(plan["trend_criteria_checks"]), 8)
            self.assertIn("price_levels", plan)
            self.assertEqual(plan["default_sizing"]["institutional"]["lot_size"], exp_lot)

    def test_watchlist_monitor_endpoint(self) -> None:
        status, payload = self._dispatch("/api/markets/watchlist-monitor?tickers=NVDA,TYO:8035,SMH")
        self.assertEqual(status, 200)
        self.assertTrue(payload.get("ok"))
        data = payload["data"]
        self.assertEqual(data["total"], 3)
        self.assertEqual(len(data["items"]), 3)
        tickers_returned = [item["ticker"] for item in data["items"]]
        self.assertEqual(tickers_returned, ["NVDA", "8035", "SMH"])
        for item in data["items"]:
            self.assertIn("alert_tag", item)
            self.assertIn("alert_zh", item)
            self.assertIsInstance(item.get("sparkline_data"), list)

    def test_position_size_api_contract_and_error_guards(self) -> None:
        status, ok_us = self._dispatch(
            "/api/analytics/position-size",
            method="POST",
            payload={
                "account_capital": 150000,
                "risk_budget_pct": 1.0,
                "entry_price": 120.0,
                "stop_price": 111.6,
                "target_price": 145.2,
                "market": "US",
                "profile": "Standard_Institutional",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(ok_us.get("ok"))
        self.assertEqual(ok_us["data"]["lot_size"], 1)
        self.assertTrue(ok_us["data"]["is_executable"])
        self.assertGreater(ok_us["data"]["shares"], 0)

        status_jp, ok_jp = self._dispatch(
            "/api/analytics/position-size",
            method="POST",
            payload={
                "account_capital": 20000000,
                "risk_budget_pct": 1.0,
                "entry_price": 25000,
                "stop_price": 23250,
                "market": "JP",
            },
        )
        self.assertEqual(status_jp, 200)
        self.assertEqual(ok_jp["data"]["lot_size"], 100)
        self.assertEqual(ok_jp["data"]["shares"] % 100, 0)

        bad_status, bad_body = self._dispatch(
            "/api/analytics/position-size",
            method="POST",
            payload={
                "account_capital": -100,
                "risk_budget_pct": 1.0,
                "entry_price": 120.0,
                "stop_price": 110.0,
                "market": "US",
            },
        )
        self.assertEqual(bad_status, 400)
        self.assertFalse(bad_body.get("ok"))


if __name__ == "__main__":
    unittest.main()
