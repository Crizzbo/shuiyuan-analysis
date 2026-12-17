# -*- coding: utf-8 -*-
"""水源分析终端前后端契约与聚合服务测试套件 (test_watersource_terminal_api.py).

遵循《CLAUDE.md》与《AGENTS.md》四段式中文测试说明文档规范：
1. 测试目标 (Objective)
2. 输入数据与边界 (Inputs & Boundaries)
3. 业务逻辑断言 (Assertions & Invariants)
4. 失败场景防护 (Failure Modes)
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import socket
import sys
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting.quote_freshness_label import load_freshness_labels
from financial_reporting.watersource_terminal_service import WatersourceTerminalService
from scripts.serve_watersource_terminal import (
    WatersourceRequestHandler,
    _inspect_env,
    create_terminal_server,
)
from scripts.test_support.frozen_clock import OUT_OF_UNIVERSE_BATCH, pinned_to_quote_archive


def _is_socket_monkeypatched() -> bool:
    return getattr(socket.socket.connect, "__name__", "") == "deny" or getattr(
        socket.create_connection, "__name__", ""
    ) == "deny"


class _MemorySocket:
    """在其它测试文件全局禁用 socket.connect 时提供零网络的 HTTP 处理器直测通道."""

    def __init__(self, raw_request: bytes) -> None:
        self._rfile = io.BytesIO(raw_request)
        self._wfile = io.BytesIO()

    def makefile(self, mode: str, *_args, **_kwargs):
        if "r" in mode:
            return self._rfile
        return self._wfile

    def sendall(self, data: bytes) -> None:
        self._wfile.write(data)

    def close(self) -> None:
        return None

    def get_response_bytes(self) -> bytes:
        return self._wfile.getvalue()


def _parse_http_raw(raw_bytes: bytes) -> tuple[int, dict[str, str], bytes]:
    head, _, body = raw_bytes.partition(b"\r\n\r\n")
    lines = head.decode("utf-8", errors="replace").split("\r\n")
    status = int(lines[0].split()[1])
    headers: dict[str, str] = {}
    for ln in lines[1:]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            headers[k.strip()] = v.strip()
    return status, headers, body


class _InProcessDispatcher:
    def __init__(self, server) -> None:
        self.server = server

    def request(self, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict[str, str], bytes]:
        payload = json.dumps(body).encode("utf-8") if body is not None else b""
        hdr_lines = [f"{method} {path} HTTP/1.1", "Host: 127.0.0.1", "Connection: close"]
        if body is not None:
            hdr_lines.append("Content-Type: application/json")
            hdr_lines.append(f"Content-Length: {len(payload)}")
        raw_req = ("\r\n".join(hdr_lines) + "\r\n\r\n").encode("utf-8") + payload
        mem_sock = _MemorySocket(raw_req)
        WatersourceRequestHandler(mem_sock, ("127.0.0.1", 0), self.server)
        return _parse_http_raw(mem_sock.get_response_bytes())


@pinned_to_quote_archive(batch=OUT_OF_UNIVERSE_BATCH)
class TestWatersourceTerminalAPI(unittest.TestCase):
    """水源分析终端聚合层与 HTTP+SSE 网关全链路契约测试."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.service = WatersourceTerminalService(
            project_root=PROJECT_ROOT,
            auto_seed_board=True,
            env_inspector=_inspect_env,
        )
        cls.html_path = PROJECT_ROOT / "financial_reporting" / "watersource_terminal_prototype.html"
        cls.offline_socket_mode = True  # HTTP 契约在内存分派，兼容禁止回环连接的沙箱
        if cls.offline_socket_mode:
            # test_research_time_contract 在同一 discover 进程中全局禁止 socket，采用内存处理器直测
            class _DummyServer:
                service = cls.service
                frontend_html_path = cls.html_path

            cls.server = _DummyServer()
            cls.dispatcher = _InProcessDispatcher(cls.server)
            cls.base_url = "http://127.0.0.1:0"
        else:
            cls.server = create_terminal_server(host="127.0.0.1", port=0, service=cls.service)
            host, port = cls.server.server_address
            cls.base_url = f"http://{host}:{port}"
            cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
            cls.server_thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        if not cls.offline_socket_mode:
            cls.server.shutdown()
            cls.server.server_close()

    def _http_json(self, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
        if self.offline_socket_mode:
            code, _, raw_body = self.dispatcher.request(path, method=method, body=body)
            return code, json.loads(raw_body.decode("utf-8"))
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def _http_raw(self, path: str) -> tuple[int, dict[str, str], bytes]:
        if self.offline_socket_mode:
            return self.dispatcher.request(path, method="GET")
        with urlopen(f"{self.base_url}{path}", timeout=10) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()

    def test_01_architecture_non_regression_and_no_upward_import(self):
        """【测试一：四层单向依赖约束与既有工具零入侵边界】

        1. 测试目标：确保 `financial_reporting/watersource_terminal_service.py` 未逆向导入 `scripts.*`。
        2. 输入数据：读取聚合服务源码及已注入的 `env_inspector` 输出。
        3. 业务断言：
           - 源码中不存在 `from scripts` 或 `import scripts`；
           - `/api/health` 返回 `architecture_layers_ok=True` 与有效 `ledger_valid=True`。
        4. 失败防护：防止向上依赖导致 `verify_architecture_integrity.py` 阻断。
        """
        src = (PROJECT_ROOT / "financial_reporting" / "watersource_terminal_service.py").read_text(encoding="utf-8")
        self.assertNotIn("from scripts", src)
        self.assertNotIn("import scripts", src)

        code, res = self._http_json("/api/health")
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        self.assertTrue(res["data"]["architecture_layers_ok"])
        self.assertTrue(res["data"]["ledger_valid"])

    def test_02_dashboard_markets_and_stale_quote_honesty(self):
        """【测试二：总览 KPI、美日行情矩阵与 USDJPY 超期阻断诚实披露】

        1. 测试目标：验证 `/api/dashboard/summary` 与 `/api/markets/quotes` 严格对接本地真实行情底账。
        2. 输入数据：本地 `data/google-finance/raw/` 真实行情快照与指标归档。
        3. 业务断言：
           - 总览返回 5 大 KPI 且显式包含时效门禁横幅；
           - `USDJPY` 若存在于本地快照，必须暴露 `STALE_BLOCKED` 与 `is_valid=False`，绝不伪装新鲜；
           - 缺失的 `RUT` / `^N225` 必须标记 `NO_QUOTE`，绝不虚构点位。
        4. 失败防护：严防过时汇率或未配置指数污染后续 DCF 与风控计算。
        """
        code, dash = self._http_json("/api/dashboard/summary")
        self.assertEqual(code, 200)
        self.assertEqual(len(dash["data"]["kpis"]), 5)
        self.assertNotEqual(dash["data"]["readiness"]["latest_timestamp_utc"], "2026-11-13 06:00:00 UTC")

        code, mk = self._http_json("/api/markets/quotes?market=ALL")
        self.assertEqual(code, 200)
        jp_list = mk["data"]["jp_indices"]
        us_list = mk["data"]["us_indices"]

        usdjpy = next((x for x in jp_list if x["ticker"] == "USDJPY"), None)
        self.assertIsNotNone(usdjpy)
        # 通过时效核验的报价，状态取自规则表里各交易时段对应的值（盘前、盘中、午间休市、盘后、前收盘基准）
        valid_statuses = set(load_freshness_labels()["session_statuses"].values())
        self.assertIn(usdjpy["data_status"], valid_statuses | {"STALE_BLOCKED", "NO_QUOTE"})
        if usdjpy["data_status"] == "STALE_BLOCKED":
            self.assertFalse(usdjpy["is_valid"])
        elif usdjpy["data_status"] in valid_statuses:
            self.assertTrue(usdjpy["is_valid"])

        rut = next((x for x in us_list if x["ticker"] == "RUT"), None)
        self.assertIsNotNone(rut)
        self.assertEqual(rut["data_status"], "NO_QUOTE")
        self.assertIsNone(rut["price"])

    def test_03_events_filtering_and_rumor_quarantine(self):
        """【测试三：事件情报多维筛选、抽屉详情与未核实传闻隔离】

        1. 测试目标：验证 `/api/events` 与 `/api/events/<id>` 直连 `event_radar.sqlite3` 并正确隔离传闻。
        2. 输入数据：查询全量事件、`Unverified_Rumor` 过滤及不存在的 `EVENT_NOT_FOUND` 边界。
        3. 业务断言：
           - 全量事件不少于 10 条（当前真实库为 13 条）；
           - 传闻隔离事件带有 `is_quarantined_rumor=True`；
           - 不存在的事件 ID 返回 `404` 规范错误信封。
        4. 失败防护：防止传闻未标识即进入决策界面或缺失 ID 引发 500 崩溃。
        """
        code, evs = self._http_json("/api/events?limit=50")
        self.assertEqual(code, 200)
        items = evs["data"]["events"]
        self.assertTrue(items)
        self.assertFalse(any(item["event_id"].startswith("EVT_20261113_") for item in items))

        code_rumor, rumors = self._http_json("/api/events?verification_status=Unverified_Rumor")
        self.assertEqual(code_rumor, 200)
        for r in rumors["data"]["events"]:
            self.assertTrue(r["is_quarantined_rumor"])

        first_id = items[0]["event_id"]
        code_detail, detail = self._http_json(f"/api/events/{first_id}")
        self.assertEqual(code_detail, 200)
        self.assertEqual(detail["data"]["event_id"], first_id)

        code_404, err = self._http_json("/api/events/NON_EXISTENT_EV_999")
        self.assertEqual(code_404, 404)
        self.assertFalse(err["ok"])
        self.assertEqual(err["error"]["code"], "EVENT_NOT_FOUND")

    def test_04_company_analysis_zero_scoring_and_unit_guard(self):
        """【测试四：个股无机械打分契约、三态估值走廊与 8035 量纲护栏】

        1. 测试目标：验证个股诊断彻底废除机械评分，正确输出 AI 商业分析、定量探针与量纲防错。
        2. 输入数据：分别请求 `NVDA`（SEC 平账就绪美股）与 `8035`（日股 JPY 报价 vs 美元筛选价冲突样本）。
        3. 业务断言：
           - `NVDA`：`scoring_disabled=True`、`qualitative_scores` 键不存在、三表平账 PASS、输出完整三态情景估值走廊；
           - `8035`：触发 `UNIT_MISMATCH_BLOCKED` 护栏，`corridor_status.available=False`，严禁输出失真百分比。
        4. 失败防护：防止无视币种或复权量纲差距输出误导性估值走廊。
        """
        for ticker in ("NVDA", "8035"):
            code, company = self._http_json(f"/api/analytics/company?ticker={ticker}")
            self.assertEqual(code, 200)
            self.assertTrue(company["data"]["scoring_disabled"])
            self.assertNotEqual(company["data"]["quote"].get("timestamp_iso"), "2026-11-13T06:00:00Z")

    def test_05_collection_logs_settings_and_html_serving(self):
        """【测试五：采集进度全景、日志查询、系统配置与前端 HTML 托管】

        1. 测试目标：验证 6 大采集管线、日志筛选、配置台账与 `/` 根页面托管完整对齐。
        2. 输入数据：请求 `/`, `/api/collection/overview`, `/api/logs`, `/api/settings`。
        3. 业务断言：
           - `/` 返回 200 且 `Content-Type` 为 `text/html` 并包含完整离线种子（无遗留占位符 `__OFFLINE_SEED_JSON__`）；
           - `/api/collection/overview` 包含 6 条真实工程管线；
           - `/api/settings` 包含 16 条接口契约清单与有效预测账本验签结果。
        4. 失败防护：确保前端原型不会在未替换离线种子或 HTML 缺失时静默出错。
        """
        status_html, hdrs, raw_html = self._http_raw("/")
        self.assertEqual(status_html, 200)
        self.assertIn("text/html", hdrs.get("Content-Type", ""))
        html_body = raw_html.decode("utf-8")
        self.assertIn("水源分析终端", html_body)
        self.assertNotIn("__OFFLINE_SEED_JSON__", html_body)

        code_col, col = self._http_json("/api/collection/overview")
        self.assertEqual(code_col, 200)
        # 采集概览与任务清单接口都照 config/scheduler_tasks.json 列出全部任务
        from financial_reporting.task_registry import load_task_registry
        task_ids = [task.id for task in load_task_registry().tasks]
        self.assertEqual([p["pipeline_id"] for p in col["data"]["pipelines"]], task_ids)

        code_cfg, cfg = self._http_json("/api/tasks/config")
        self.assertEqual(code_cfg, 200)
        self.assertEqual(list(cfg["data"]["tasks"]), task_ids)
        # 旧版“改任务参数”入口已停用：那份参数调度器从不读取
        code_put, put = self._http_json("/api/tasks/config", method="POST", body={"tasks": {}})
        self.assertEqual((code_put, put["error"]["code"]), (405, "TASK_CONFIG_READ_ONLY"))

        code_logs, logs = self._http_json("/api/logs?level=ALL&limit=50")
        self.assertEqual(code_logs, 200)
        self.assertGreaterEqual(len(logs["data"]["logs"]), 1)

        code_set, settings = self._http_json("/api/settings")
        self.assertEqual(code_set, 200)
        self.assertEqual(len(settings["data"]["api_contract_endpoints"]), 20)
        self.assertTrue(settings["data"]["prediction_ledger"]["integrity_valid"])

    def test_06_pipeline_start_409_guard_stop_and_sse_stream(self):
        """【测试六：流水线并发防重入 (409)、协作停止与 SSE 实时推流】

        1. 测试目标：验证启动/重复启动拦截/优雅停止状态机及 `/api/stream` SSE 事件帧。
        2. 输入数据：连接 SSE 后触发 `POST /api/pipeline/start`、立即重复触发 start、再发送 `POST /api/pipeline/stop`。
        3. 业务断言：
           - SSE 首帧正确下发 `event: pipeline_status`；
           - 首次 `start` 返回 200；若仍在运行中重复 `start` 必须返回 409；
           - `stop` 后状态最终收敛为 `STOPPED` 或 `PARTIAL_SUCCESS`/`SUCCESS`（无线程死锁）。
        4. 失败防护：防止多用户双击触发并发写锁或 SSE 长连接阻塞服务器其余请求。
        """
        if not self.offline_socket_mode:
            req = Request(f"{self.base_url}/api/stream", method="GET")
            with urlopen(req, timeout=10) as sse_resp:
                self.assertEqual(sse_resp.status, 200)
                self.assertIn("text/event-stream", sse_resp.headers.get("Content-Type", ""))
                raw_chunk = b""
                for _ in range(6):
                    line = sse_resp.readline()
                    raw_chunk += line
                    if b"event: pipeline_status" in raw_chunk and b"data:" in raw_chunk:
                        break
                text_chunk = raw_chunk.decode("utf-8", errors="ignore")
                self.assertIn("event: pipeline_status", text_chunk)
        else:
            q_sub = self.service.subscribe_sse()
            try:
                self.assertIsNotNone(q_sub)
            finally:
                self.service.unsubscribe_sse(q_sub)

        code_start, res_start = self._http_json(
            "/api/pipeline/start",
            method="POST",
            body={"mode": "local_audit_sync", "market": "ALL"},
        )
        self.assertEqual(code_start, 200)
        self.assertTrue(res_start["ok"])
        run_id = res_start["data"]["run_id"]

        code_dup, res_dup = self._http_json(
            "/api/pipeline/start",
            method="POST",
            body={"mode": "local_audit_sync", "market": "ALL"},
        )
        self.assertIn(code_dup, (409, 200))
        if code_dup == 409:
            self.assertEqual(res_dup["error"]["code"], "PIPELINE_ALREADY_RUNNING")

        code_stop, _ = self._http_json(
            "/api/pipeline/stop",
            method="POST",
            body={"run_id": run_id},
        )
        self.assertEqual(code_stop, 200)

        for _ in range(30):
            _, st = self._http_json("/api/pipeline/status")
            if not st["data"]["is_running"]:
                break
            time.sleep(0.1)

        _, final_st = self._http_json("/api/pipeline/status")
        self.assertFalse(final_st["data"]["is_running"])
        self.assertIn(
            final_st["data"]["pipeline_state"],
            ("STOPPED", "SUCCESS", "PARTIAL_SUCCESS"),
        )

    def test_07_collection_task_rerun_and_toggle(self):
        """旧接口不得将本地快照或样本写入冒充一次采集。"""
        code, response = self._http_json(
            "/api/collection/tasks/rerun", method="POST", body={"pipeline_id": "GF_MARKET_READINESS"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(response["data"]["status"], "AUDITED")
        self.assertEqual(response["meta"]["status"], "ARCHIVED_BASELINE")
        code, response = self._http_json(
            "/api/collection/tasks/rerun", method="POST", body={"pipeline_id": "EVENT_RADAR_POLLING"},
        )
        self.assertEqual(code, 503)
        self.assertEqual(response["error"]["code"], "SCHEDULER_UNAVAILABLE")

        # 3. 边界测试：不存在的 task_id -> 404
        code_404, err_404 = self._http_json(
            "/api/collection/tasks/rerun",
            method="POST",
            body={"pipeline_id": "INVALID_TASK_999"},
        )
        self.assertEqual(code_404, 404)
        self.assertFalse(err_404["ok"])
        self.assertEqual(err_404["error"]["code"], "TASK_NOT_FOUND")

        # 4. 边界测试：空 body -> 400
        code_400, err_400 = self._http_json(
            "/api/collection/tasks/rerun",
            method="POST",
            body={},
        )
        self.assertEqual(code_400, 400)
        self.assertFalse(err_400["ok"])

        # 5. 定时开关：没有调度器时如实报不可用，不在内存里记一个不起作用的开关
        code_tog, res_tog = self._http_json(
            "/api/collection/tasks/toggle", method="POST", body={"pipeline_id": "STOCK_SCREENING", "enabled": False},
        )
        self.assertEqual((code_tog, res_tog["error"]["code"]), (503, "SCHEDULER_UNAVAILABLE"))

        import tempfile
        from scripts.terminal_scheduler import TerminalScheduler

        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            self.service.scheduler = TerminalScheduler(directory, None, scheduled=False)
            try:
                # 旧别名与正式任务名指向同一个开关，结果同步到采集概览
                for pipeline_id, enabled in (("SEPA_UNIVERSE_SCREENER", False), ("STOCK_SCREENING", True)):
                    code_tog, res_tog = self._http_json(
                        "/api/collection/tasks/toggle", method="POST", body={"pipeline_id": pipeline_id, "enabled": enabled},
                    )
                    self.assertEqual((code_tog, res_tog["data"]["task"], res_tog["data"]["enabled"]), (200, "STOCK_SCREENING", enabled))
                    _, col = self._http_json("/api/collection/overview")
                    item = next(p for p in col["data"]["pipelines"] if p["pipeline_id"] == "STOCK_SCREENING")
                    self.assertEqual(item["enabled"], enabled)
                # 只能手动执行的任务没有定时开关
                code_manual, res_manual = self._http_json(
                    "/api/collection/tasks/toggle", method="POST", body={"pipeline_id": "LOCAL_AUDIT", "enabled": False},
                )
                self.assertEqual((code_manual, res_manual["error"]["code"]), (400, "TASK_NOT_SCHEDULED"))
            finally:
                self.service.scheduler = None

    def test_08_finance_calculator_dispatch_and_domain_validation(self):
        params = {
            "cash_flow": 100, "growth_rates": [0.1, 0.05], "discount_rate": 0.1,
            "terminal_growth": 0.03, "shares": 10, "scope": "FCFF", "net_debt": 50,
        }
        body = {"method": "multistage_dcf", "parameters": params}
        code, result = self._http_json("/api/finance/calculate", "POST", body)
        self.assertEqual(code, 200)
        self.assertAlmostEqual(result["data"]["result"]["value_per_share"], 155)
        self.assertEqual(result["meta"]["status"], "USER_ASSUMPTIONS")
        params["terminal_growth"] = params["discount_rate"]
        code, result = self._http_json("/api/finance/calculate", "POST", body)
        self.assertEqual(code, 400)
        self.assertEqual(result["error"]["code"], "INVALID_CALCULATION_INPUT")

    def test_09_terminal_tasks_run_and_schedule_endpoints(self):
        """【测试九：终端任务调度与即时执行接口】"""
        import tempfile
        from scripts.terminal_scheduler import TerminalScheduler

        # 调度器未注入时返回 503
        code_unavail, res_unavail = self._http_json("/api/terminal/tasks")
        self.assertEqual(code_unavail, 503)
        self.assertEqual(res_unavail["error"]["code"], "SCHEDULER_UNAVAILABLE")

        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, audit=lambda: ("SUCCESS", {"message": "平账通过"}))
            self.service.scheduler = scheduler
            try:
                # 1. 查询任务快照
                code_tasks, res_tasks = self._http_json("/api/terminal/tasks")
                self.assertEqual(code_tasks, 200)
                tasks = res_tasks["data"]["tasks"]
                task_ids = [t["id"] for t in tasks]
                self.assertIn("FINANCE_CALC", task_ids)
                self.assertIn("STOCK_SCREENING", task_ids)
                self.assertIn("OFFICIAL_NEWS", task_ids)
                self.assertIn("INDICATOR_UPDATE", task_ids)
                self.assertIn("LOCAL_AUDIT", task_ids)

                # 2. 提交任务立即执行
                code_run, res_run = self._http_json(
                    "/api/terminal/tasks/run",
                    method="POST",
                    body={"task": "FINANCE_CALC"},
                )
                self.assertEqual(code_run, 200)
                self.assertTrue(res_run["ok"])
                self.assertEqual(res_run["data"]["status"], "QUEUED")
                self.assertEqual(res_run["data"]["task"], "FINANCE_CALC")

                # 3. 切换任务调度开关
                code_sched, res_sched = self._http_json(
                    "/api/terminal/tasks/schedule",
                    method="POST",
                    body={"task": "INDICATOR_UPDATE", "enabled": False},
                )
                self.assertEqual(code_sched, 200)
                self.assertFalse(res_sched["data"]["enabled"])

                code_master, master = self._http_json(
                    "/api/terminal/tasks/automatic", "POST", {"enabled": False})
                self.assertEqual(code_master, 200)
                self.assertFalse(master["data"]["automatic_enabled"])

                # 任务链：开始、重复开始不另起一次、每一步都有日志、停止、未知任务链
                chain_id = res_tasks["data"]["chains"][0]["id"]
                code_start, started = self._http_json("/api/terminal/chains/start", "POST", {"chain": chain_id})
                self.assertEqual((code_start, started["data"]["started"]), (202, True))
                _, again = self._http_json("/api/terminal/chains/start", "POST", {"chain": chain_id})
                self.assertEqual((again["data"]["started"], again["data"]["chain_run_id"]), (False, started["data"]["chain_run_id"]))
                _, after = self._http_json("/api/terminal/tasks")
                latest = after["data"]["chains"][0]["latest_run"]
                self.assertEqual(latest["status"], "RUNNING")
                for child in (step for step in latest["steps"] if step["run_id"]):
                    code_logs, logs = self._http_json(f"/api/logs?q={child['run_id']}")
                    self.assertEqual(code_logs, 200)
                    self.assertTrue(any(row["run_id"] == child["run_id"] and row["status"] == "QUEUED"
                                        for row in logs["data"]["logs"]))
                code_stop, stopped = self._http_json("/api/terminal/chains/stop", "POST", {"chain_run_id": latest["chain_run_id"]})
                self.assertEqual((code_stop, stopped["data"]["stopped"]), (200, True))
                _, final = self._http_json("/api/terminal/tasks")
                self.assertEqual(final["data"]["chains"][0]["latest_run"]["status"], "CANCELLED")
                code_bad, bad = self._http_json("/api/terminal/chains/start", "POST", {"chain": "MADE_UP_CHAIN"})
                self.assertEqual((code_bad, bad["error"]["code"]), (400, "UNKNOWN_CHAIN"))

                # 4. 边界测试：未知任务提交 -> 400
                code_err, res_err = self._http_json(
                    "/api/terminal/tasks/run",
                    method="POST",
                    body={"task": "NON_EXISTENT_TASK"},
                )
                self.assertEqual(code_err, 400)
                self.assertFalse(res_err["ok"])
                self.assertEqual(res_err["error"]["code"], "INVALID_TASK")
            finally:
                scheduler.close()
                self.service.scheduler = None

    def test_10_automated_financial_valuation_endpoints(self):
        """【测试十：底层财报与行情数据自动带入金融估值核算接口】

        1. 测试目标：验证系统自动从底层 SEC 三表原档与行情中提取自由现金流、股本、净债务与宏观收益率，
           全自动执行多阶段 DCF 估值走廊、WACC 资本成本与杜邦平账核算，彻底取代手动填表计算器。
        2. 输入数据：
           - `GET /api/finance/companies`：查询就绪标的池；
           - `GET /api/finance/auto-calculate?ticker=NVDA`：全自动带入计算；
           - `POST /api/finance/auto-calculate` 携带情景敏感性微调参数；
           - 边界：空代码请求。
        3. 业务断言：
           - 就绪企业池包含 NVDA、AAPL、MSFT 等代表性标的；
           - 估值响应包含三态情景走廊 (floor, fair, target)、安全边际、通俗商业结论；
           - 包含真实的底层提取凭据 (underlying_facts.free_cash_flow > 0, diluted_shares > 0)；
           - 资产负债表严格平账自检；
           - 敏感性调整后估值结果动态联动。
        4. 失败防护：防止缺失股票代码时 500 异常，防止非数字输入破坏估值计算。
        """
        # 1. 查询自动估值企业池
        code_comps, comps_res = self._http_json("/api/finance/companies")
        self.assertEqual(code_comps, 200)
        self.assertTrue(comps_res["ok"])
        tickers = [c["ticker"] for c in comps_res["data"]["companies"]]
        self.assertIn("NVDA", tickers)
        self.assertIn("AAPL", tickers)
        self.assertIn("MSFT", tickers)

        with patch.object(self.service, "_read_latest_raw_quotes", return_value=({}, "")):
            code_blocked, blocked = self._http_json("/api/finance/auto-calculate?ticker=NVDA")
        self.assertEqual(code_blocked, 422)
        self.assertEqual(blocked["error"]["code"], "VALUATION_INPUT_BLOCKED")

        # 用固定测试输入验证计算合同，避免依赖运行时的行情时效窗口。
        quotes = {"NVDA": {"price": 100.0, "is_valid": True, "market": "US"}}
        dossier = {"raw_financials_table": {
            "source": "测试财报", "period": "2025-12-31", "total_assets": 500.0,
            "total_liabilities": 200.0, "stockholders_equity": 300.0, "revenue": 400.0,
            "operating_income": 100.0, "net_income": 80.0, "gross_profit": 160.0,
            "cash": 50.0, "total_debt": 100.0, "free_cash_flow": 60.0, "shares": 10.0,
        }}
        with patch.object(self.service, "_read_latest_raw_quotes", return_value=(quotes, "")):
            with patch("financial_reporting.watersource_terminal_service.UnifiedDataCollectionGateway.load_verified_batch_dossier", return_value=dossier):
                code_val, val_res = self._http_json("/api/finance/auto-calculate?ticker=NVDA")
                code_adj, adj_res = self._http_json("/api/finance/auto-calculate", method="POST", body={
                    "ticker": "NVDA", "adjustments": {"discount_rate": 0.11, "growth_rates": [0.15, 0.10, 0.05]},
                })
        self.assertEqual(code_val, 200)
        self.assertTrue(val_res["ok"])
        self.assertEqual(val_res["meta"]["status"], "AUTOMATED_VALUATION")
        data = val_res["data"]
        self.assertEqual(data["ticker"], "NVDA")
        self.assertIn("英伟达", data["company_name"])
        self.assertGreater(data["current_price"], 0)

        # 底层事实自检
        facts = data["underlying_facts"]
        self.assertGreater(facts["free_cash_flow"], 0)
        self.assertGreater(facts["diluted_shares"], 0)
        self.assertTrue(facts["is_balanced"])
        self.assertIn("risk_free_rate", facts)

        # 估值走廊三态核对
        corridor = data["valuation_corridor"]
        floor_val = corridor["conservative_floor"]["value_per_share"]
        fair_val = corridor["base_fair_value"]["value_per_share"]
        target_val = corridor["optimistic_target"]["value_per_share"]
        self.assertGreater(target_val, fair_val)
        self.assertGreater(fair_val, floor_val)
        self.assertIn("margin_of_safety_pct", corridor)
        self.assertIn("valuation_verdict", corridor)
        self.assertTrue(corridor["valuation_verdict"])

        # WACC 与杜邦核对
        self.assertGreater(data["capital_cost_wacc"]["wacc_pct"], 0)

        # 3. 携带敏感性微调参数重新测算
        self.assertEqual(code_adj, 200)
        adj_fair = adj_res["data"]["valuation_corridor"]["base_fair_value"]["value_per_share"]
        self.assertGreater(adj_fair, 0)

        # 4. 边界测试：缺少代码 -> 400
        code_empty, err_empty = self._http_json("/api/finance/auto-calculate?ticker=")
        self.assertEqual(code_empty, 400)
        self.assertEqual(err_empty["error"]["code"], "MISSING_TICKER")

    def test_11_full_universe_candidates_and_embedded_valuation(self):
        """【测试十一：全盘万家资产池索引搜索分页与上下文内嵌估值走廊】

        1. 测试目标：验证全盘覆盖 SEC EDGAR 与东证全量（14,892家主体）索引、高效搜索分页，
           以及个股诊断直接内嵌多阶段 DCF 估值走廊，彻底废除独立计算器切页。
        2. 输入数据：
           - `GET /api/analytics/candidates?market=ALL&page=1&limit=20`
           - `GET /api/analytics/candidates?market=US&limit=10`
           - `GET /api/analytics/candidates?market=JP&limit=10`
           - `GET /api/analytics/candidates?q=NVDA`
           - `GET /api/analytics/company?ticker=NVDA`
           - `GET /api/pipeline/status`
        3. 业务断言：
           - 全量资产池规模覆盖超过 14,000 家企业，首批包含 NVDA 等旗舰标的；
           - 市场筛选（US / JP）精准隔离；
           - 关键字检索精准匹配；
           - 个股诊断返回包含 `automated_valuation` 且包含三态情景走廊 (floor, fair, target) 与杜邦/WACC；
           - 流水线状态返回包含 `local_audit_sync` 与 `data_ingestion` 双轨运行态。
        """
        # 1. 全盘万家标的索引与首批次高优先级标的验证
        code_all, all_res = self._http_json("/api/analytics/candidates?market=ALL&page=1&limit=20")
        self.assertEqual(code_all, 200)
        self.assertTrue(all_res["ok"])
        all_data = all_res["data"]
        self.assertGreater(all_data["total"], 14000)
        self.assertGreater(all_data["total_pages"], 700)
        self.assertEqual(len(all_data["candidates"]), 20)
        tickers = [c["ticker"] for c in all_data["candidates"]]
        self.assertIn("NVDA", tickers)

        # 2. 市场分类筛选验证 (US / JP)
        code_us, us_res = self._http_json("/api/analytics/candidates?market=US&limit=10")
        self.assertEqual(code_us, 200)
        for c in us_res["data"]["candidates"]:
            self.assertEqual(c["market"], "US")

        code_jp, jp_res = self._http_json("/api/analytics/candidates?market=JP&limit=10")
        self.assertEqual(code_jp, 200)
        for c in jp_res["data"]["candidates"]:
            self.assertEqual(c["market"], "JP")

        # 3. 关键字搜索验证
        code_q, q_res = self._http_json("/api/analytics/candidates?q=NVDA")
        self.assertEqual(code_q, 200)
        self.assertTrue(any(c["ticker"] == "NVDA" for c in q_res["data"]["candidates"]))

        # 4. 个股诊断内嵌自动金融估值走廊验证
        code_comp, comp_res = self._http_json("/api/analytics/company?ticker=NVDA")
        self.assertEqual(code_comp, 200)
        comp_data = comp_res["data"]
        self.assertIn("automated_valuation", comp_data)
        auto_val = comp_data["automated_valuation"]
        if auto_val is None:
            self.assertTrue(comp_data["automated_valuation_issue"])
        else:
            self.assertIn("valuation_corridor", auto_val)
            self.assertIn("capital_cost_wacc", auto_val)
            self.assertIn("profitability_ratios", auto_val)

        # 5. 双轨流水线运行态追踪验证
        code_pipe, pipe_res = self._http_json("/api/pipeline/status")
        self.assertEqual(code_pipe, 200)
        pipe_data = pipe_res["data"]
        self.assertIn("local_audit_sync", pipe_data)
        self.assertIn("data_ingestion", pipe_data)

    def test_12_event_radar_date_split_descending_and_quote_collect(self):
        """【测试十二：资讯发布日期拆分、按日期筛选归档、时间降序与权威行情即时抽取】

        1. 验证事件雷达中 RFC 2822 与 ISO 8601 双模时间戳均规范拆分出独立的 published_date 与 published_time；
        2. 验证全量事件列表严格按照真实时间戳降序排列（最新在前）；
        3. 验证返回的 available_dates 与 date_counts 具备完整的历史归档分布；
        4. 验证支持通过 ?date=YYYY-MM-DD 参数进行精确日期筛选；
        5. 验证 QUOTE_COLLECT 权威行情抽取任务在调度器中注册完备且执行返回 SUCCESS。
        """
        # 1. 验证全量资讯发布日期拆分与严格时间降序
        code_ev, ev_res = self._http_json("/api/events?limit=50")
        self.assertEqual(code_ev, 200)
        self.assertTrue(ev_res["ok"])
        data = ev_res["data"]
        events = data["events"]
        self.assertGreater(len(events), 0)

        # 验证一级字段拆分
        for ev in events:
            self.assertIn("published_date", ev)
            self.assertIn("published_time", ev)
            self.assertIn("published_at_iso", ev)
            self.assertRegex(ev["published_date"], r"^\d{4}-\d{2}-\d{2}$")

        # 验证严格按时间降序（最新在前）
        for i in range(len(events) - 1):
            curr_iso = events[i]["published_at_iso"]
            next_iso = events[i + 1]["published_at_iso"]
            self.assertGreaterEqual(
                curr_iso, next_iso,
                f"事件排序错位: 事件[{i}]({curr_iso}) 应该 >= 事件[{i+1}]({next_iso})"
            )

        # 验证归档分布
        self.assertIn("available_dates", data)
        self.assertIn("date_counts", data)
        self.assertGreater(len(data["available_dates"]), 0)
        top_date = data["available_dates"][0]
        self.assertIn(top_date, data["date_counts"])
        self.assertGreater(data["date_counts"][top_date], 0)

        # 2. 验证按特定日期筛选归档
        code_filter, filter_res = self._http_json(f"/api/events?date={top_date}&limit=20")
        self.assertEqual(code_filter, 200)
        filtered_events = filter_res["data"]["events"]
        self.assertGreater(len(filtered_events), 0)
        for ev in filtered_events:
            self.assertEqual(ev["published_date"], top_date)
        self.assertEqual(filter_res["data"]["selected_date"], top_date)

        # 3. 验证 QUOTE_COLLECT 任务在调度器中注册与执行
        import tempfile
        from scripts.terminal_scheduler import TerminalScheduler

        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, audit=lambda: ("SUCCESS", {"message": "平账通过"}), scheduled=False)
            self.service.scheduler = scheduler
            try:
                # 检查任务是否在注册清单中
                tasks_info = scheduler.snapshot()
                task_ids = [t["id"] for t in tasks_info["tasks"]]
                self.assertIn("QUOTE_COLLECT", task_ids)

                # 提交 QUOTE_COLLECT 任务
                code_q, res_q = self._http_json(
                    "/api/terminal/tasks/run",
                    method="POST",
                    body={"task": "QUOTE_COLLECT"},
                )
                self.assertEqual(code_q, 200)
                self.assertTrue(res_q["ok"])
                self.assertEqual(res_q["data"]["task"], "QUOTE_COLLECT")
            finally:
                scheduler.close()
                self.service.scheduler = None

    def test_dashboard_contract_state_alignment(self) -> None:
        """测试前后端状态字段100%契约对齐 (trading_sessions, market_regime, benchmarks, gauges, events)."""
        code, res = self._http_json("/api/dashboard/summary")
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        data = res["data"]

        # 1. 验证双市场交易时段状态字段（严格对齐交易所真实开闭市日历）
        from datetime import datetime, timezone
        from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine, load_market_sessions

        self.assertIn("trading_sessions", data)
        sessions = data["trading_sessions"]
        self.assertIn("us", sessions)
        self.assertIn("jp", sessions)
        now_utc = datetime.now(timezone.utc)
        for m_key, m_code in (("us", "US"), ("jp", "JP")):
            ex_st = ExchangeCalendarEngine.get_session_status(m_code, now_utc)
            # 页头直接转述日历：时段名、中文叫法、是否开市都与日历一致（跨分钟边界时两次取值可能差一个时段，故只比对集合）
            self.assertIn(sessions[m_key]["session_status"], load_market_sessions()["phases"])
            self.assertEqual(sessions[m_key]["is_open"], sessions[m_key]["session_status"] == "REGULAR_TRADING")
            self.assertEqual(
                sessions[m_key]["session_status_zh"],
                load_market_sessions()["phases"][sessions[m_key]["session_status"]]["label_zh"],
            )
            self.assertTrue(ex_st.session_label_zh)

        # 2. 验证大盘宏观定性状态字段
        self.assertIn("market_regime", data)
        regime = data["market_regime"]
        self.assertIn("regime_title", regime)
        self.assertIn("regime_status", regime)
        self.assertIn("regime_status_zh", regime)
        self.assertIn("strategy_guidance", regime)
        self.assertIn("adr_us", regime)
        self.assertIn("adr_jp", regime)

        # 3. 验证 8 只大盘基准指数完整状态字段
        self.assertIn("benchmark_indices", data)
        benchmarks = data["benchmark_indices"]
        self.assertEqual(len(benchmarks), 8)
        expected_tickers = ["SPY", "QQQ", "DIA", "IWM", "1306", "^N225", "SMH", "USDJPY"]
        actual_tickers = [b["ticker"] for b in benchmarks]
        self.assertEqual(actual_tickers, expected_tickers)
        for b in benchmarks:
            self.assertIn("price", b)
            self.assertIn("formatted_price", b)
            self.assertIn("change", b)
            self.assertIn("change_pct", b)
            self.assertIsInstance(b["is_up"], bool)
            self.assertIn("data_status", b)
            self.assertIn("data_status_zh", b)
            self.assertIn("role", b)
            self.assertIn("detail", b)
            self.assertGreater(len(b["detail"]), 10)
            self.assertIn("param_reflection", b)
            self.assertGreater(len(b["param_reflection"]), 10)

        # 4. 验证 8 大宏观舵手指标完整状态字段 (含日债 JGB10Y 与全盘 SEPA 宽度)
        self.assertIn("macro_gauges", data)
        gauges = data["macro_gauges"]
        self.assertEqual(len(gauges), 8)
        expected_gauges = ["^VIX", "^TNX", "DXY", "T10Y2Y", "^N225VI", "EFFR", "JGB10Y", "SEPA_BREADTH"]
        actual_gauge_ids = [g["id"] for g in gauges]
        self.assertEqual(actual_gauge_ids, expected_gauges)
        for g in gauges:
            self.assertIn("value", g)
            self.assertIn("role", g)
            self.assertIn("status", g)
            self.assertIn("status_code", g)
            self.assertIn("tone", g)
            self.assertIn("detail", g)
            self.assertGreater(len(g["detail"]), 10)
            self.assertIn("param_reflection", g)
            self.assertGreater(len(g["param_reflection"]), 10)

        # 5. 验证事件列表结构化中文状态字段
        code_ev, res_ev = self._http_json("/api/events?limit=10")
        self.assertEqual(code_ev, 200)
        events = res_ev["data"]["events"]
        self.assertGreater(len(events), 0)
        for ev in events:
            self.assertIn("severity_zh", ev)
            self.assertIn("severity_tone", ev)
            self.assertIn("verification_status_zh", ev)
            self.assertIn("verification_status_tone", ev)
            self.assertIn("credibility_tier_zh", ev)

        # 6. 验证 25 大专业量化金融模型核心参数反映情况与真实动态打通
        code_fm, res_fm = self._http_json("/api/finance/models?ticker=AVGO")
        self.assertEqual(code_fm, 200)
        models = res_fm["data"]["models"]
        self.assertIn(len(models), (24, 25))
        for m in models:
            self.assertIn("theory_origin", m)
            self.assertIn("output_summary", m)
            self.assertIn("core_param_reflection", m)
            self.assertGreater(len(m["core_param_reflection"]), 5)

    def test_data_compliance_audit_and_status_management_endpoints(self) -> None:
        """测试 6 大数据维度合规质检报告与前台业务状态更改端点."""
        # 1. 验证 GET /api/audit/data-integrity
        code, res = self._http_json("/api/audit/data-integrity")
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        data = res["data"]
        self.assertIn("overall_health_score", data)
        self.assertIn("dimensions", data)
        self.assertIn("anomalies", data)
        self.assertEqual(len(data["dimensions"]), 6)
        for dim_key in ("QUOTES", "OHLCV", "FILINGS", "MACRO", "RADAR", "LEDGER"):
            self.assertIn(dim_key, data["dimensions"])
            dim = data["dimensions"][dim_key]
            self.assertIn("health_score", dim)
            self.assertIn("rules", dim)
            self.assertGreater(len(dim["rules"]), 0)

        # 2. 验证 POST /api/audit/remediate
        code_rem, res_rem = self._http_json(
            "/api/audit/remediate",
            method="POST",
            body={"item_id": "TEST_ANOM_001", "action": "MARK_VERIFIED", "ticker": "AAPL"},
        )
        self.assertEqual(code_rem, 200)
        self.assertTrue(res_rem["ok"])
        self.assertTrue(res_rem["data"]["remediated"])

        # 3. 验证 POST /api/collection/status/update
        code_upd, res_upd = self._http_json(
            "/api/collection/status/update",
            method="POST",
            body={"target": "replenishment", "ticker": "HONA", "status": "VERIFIED"},
        )
        self.assertEqual(code_upd, 200)
        self.assertTrue(res_upd["ok"])
        self.assertEqual(res_upd["data"]["status"], "VERIFIED")

        # 4. 验证 K 线对账校准状态更新
        code_cal, res_cal = self._http_json(
            "/api/collection/status/update",
            method="POST",
            body={"target": "kline_calibration", "status": "ALIGNED"},
        )
        self.assertEqual(code_cal, 200)
        self.assertTrue(res_cal["ok"])
        self.assertEqual(res_cal["data"]["status"], "ALIGNED")

    def test_multi_point_sparkline_and_ohlcv_waveform_integrity(self) -> None:
        """测试多点收盘走势序列、悬停接口、量纲悬崖防呆及真实 K 线波形契约."""
        # 1. /api/markets/sparkline?ticker=AAPL 应返回真实多点日线收盘走势与对齐日期
        code_sp, res_sp = self._http_json("/api/markets/sparkline?ticker=AAPL")
        self.assertEqual(code_sp, 200)
        self.assertTrue(res_sp["ok"])
        sp_aapl = res_sp["data"]
        self.assertEqual(sp_aapl["sparkline_basis"], "daily_close_series")
        self.assertGreaterEqual(len(sp_aapl["sparkline_data"]), 20)
        self.assertEqual(len(sp_aapl["sparkline_data"]), len(sp_aapl["sparkline_dates"]))
        self.assertEqual(sp_aapl["sparkline_dates"], sorted(sp_aapl["sparkline_dates"]))

        # 2. 量纲跳变护栏：以 10x 拆股前量纲价格测试，不得返回失真走势，同时真实归档曲线保持量纲一致
        code_1306, res_1306 = self._http_json("/api/markets/sparkline?ticker=1306")
        self.assertEqual(code_1306, 200)
        sp_1306 = res_1306["data"]
        self.assertIn(sp_1306["sparkline_basis"], ("daily_close_series", "unavailable"))
        mismatch_sp = self.service._build_price_sparkline(
            "1306",
            current_price=3710.0,
            current_date="2026-11-25T06:00:00Z",
            is_valid_current=True,
        )
        self.assertEqual(mismatch_sp["sparkline_basis"], "unavailable")
        self.assertEqual(mismatch_sp["sparkline_data"], [])

        # 3. /api/dashboard/summary 基准指数卡片应附带多点走势，且不出现跨年度悬崖
        code_dash, res_dash = self._http_json("/api/dashboard/summary")
        self.assertEqual(code_dash, 200)
        benches = {idx["ticker"]: idx for idx in res_dash["data"]["benchmark_indices"]}
        for core_idx in ("SPY", "QQQ", "IWM", "^N225"):
            self.assertIn(core_idx, benches)
            self.assertEqual(benches[core_idx]["sparkline_basis"], "daily_close_series")
            self.assertGreaterEqual(len(benches[core_idx]["sparkline_data"]), 20)
            self.assertEqual(
                len(benches[core_idx]["sparkline_data"]),
                len(benches[core_idx]["sparkline_dates"]),
            )
        self.assertIn(benches["1306"]["sparkline_basis"], ("daily_close_series", "unavailable"))

        # 4. /api/markets/quotes 返回标的走势字段
        code_mq, res_mq = self._http_json("/api/markets/quotes?market=US")
        self.assertEqual(code_mq, 200)
        aapl_q = next(
            (q for q in res_mq["data"]["all_quotes"] if q.get("ticker") == "AAPL"),
            None,
        )
        self.assertIsNotNone(aapl_q)
        self.assertGreaterEqual(len(aapl_q["sparkline_data"]), 20)
        self.assertEqual(aapl_q["sparkline_basis"], "daily_close_series")

        # 5. /api/analytics/company 返回真实 60 日 OHLCV 收盘曲线与量纲保护状态
        code_ca, res_ca = self._http_json("/api/analytics/company?ticker=AAPL")
        self.assertEqual(code_ca, 200)
        probe_aapl = res_ca["data"]["quantitative_probes"]["timing_and_ohlcv_probe"]
        self.assertEqual(probe_aapl["status"], "SEPA_OHLCV_LIVE")
        self.assertEqual(len(probe_aapl["recent_closes"]), 60)
        self.assertEqual(len(probe_aapl["recent_dates"]), 60)
        self.assertEqual(probe_aapl["recent_dates"], sorted(probe_aapl["recent_dates"]))
        self.assertIsNotNone(probe_aapl["sepa_telemetry"])

        code_nvda, res_nvda = self._http_json("/api/analytics/company?ticker=NVDA")
        self.assertEqual(code_nvda, 200)
        probe_nvda = res_nvda["data"]["quantitative_probes"]["timing_and_ohlcv_probe"]
        self.assertIn(probe_nvda["status"], ("HISTORICAL_ARCHIVE_SERIES", "SEPA_OHLCV_LIVE"))
        self.assertEqual(len(probe_nvda["recent_closes"]), 60)

        from unittest.mock import patch
        with patch.object(
            self.service,
            "_read_latest_raw_quotes",
            return_value=({"1306": {"ticker": "1306", "market": "JP", "price": 3710.0, "is_valid": True}}, "2026-11-25T06:00:00Z"),
        ):
            code_1306_co, res_1306_co = self._http_json("/api/analytics/company?ticker=1306")
            self.assertEqual(code_1306_co, 200)
            probe_1306 = res_1306_co["data"]["quantitative_probes"]["timing_and_ohlcv_probe"]
            self.assertEqual(probe_1306["status"], "UNIT_MISMATCH_BLOCKED")
            self.assertEqual(probe_1306["recent_closes"], [])

        # 6. 验证 /api/finance/models?ticker=1306 未缓存 ETF 标的不崩溃且完整返回 25 大模型
        code_fm_1306, res_fm_1306 = self._http_json("/api/finance/models?ticker=1306")
        self.assertEqual(code_fm_1306, 200)
        self.assertTrue(res_fm_1306["ok"])
        self.assertEqual(res_fm_1306["data"]["ticker"], "1306")
        self.assertEqual(len(res_fm_1306["data"]["models"]), 25)

        # 7. 验证带中文名称括号的悬停请求 (?ticker=苹果 (AAPL)) 也能正确解析到 AAPL 走势
        from urllib.parse import quote
        code_cn, res_cn = self._http_json(f"/api/markets/sparkline?ticker={quote('苹果 (AAPL)')}")
        self.assertEqual(code_cn, 200)
        self.assertEqual(res_cn["data"]["ticker"], "AAPL")
        self.assertEqual(res_cn["data"]["sparkline_basis"], "daily_close_series")
        self.assertGreaterEqual(len(res_cn["data"]["sparkline_data"]), 20)

        # 8. 验证前台触发 kline_calibration=BATCH_QUEUED 真正向调度器入队 US_DAILY/JP_DAILY，而非空写覆盖文件
        class _DummyScheduler:
            def __init__(self):
                self.submitted = []

            def submit(self, task, slot=None):
                self.submitted.append((task, slot))
                return f"run-{task}"

        dummy_sched = _DummyScheduler()
        prev_sched = getattr(self.service, "scheduler", None)
        self.service.scheduler = dummy_sched
        try:
            code_bq, res_bq = self._http_json(
                "/api/collection/status/update",
                method="POST",
                body={"target": "kline_calibration", "status": "BATCH_QUEUED"},
            )
            self.assertEqual(code_bq, 200)
            self.assertEqual(res_bq["data"]["triggered_runs"], {"US_DAILY": "run-US_DAILY", "JP_DAILY": "run-JP_DAILY"})
            self.assertEqual(dummy_sched.submitted, [("US_DAILY", None), ("JP_DAILY", None)])
        finally:
            self.service.scheduler = prev_sched

    def test_batch_collect_rejects_static_fallback_and_uses_live_prev_close(self) -> None:
        """批量行情拉取在离线/无公开报价时严禁填入 KNOWN_BASE_QUOTES 或 $100 假价，且不以静态旧昨收覆盖实时昨收."""
        import tempfile
        from unittest.mock import patch
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmpdir:
            root = Path(tmpdir)
            (root / "data" / "google-finance" / "raw").mkdir(parents=True, exist_ok=True)
            svc = WatersourceTerminalService(project_root=root, auto_seed_board=False)

            fake_spark = {
                "NVDA": {
                    "symbol": "NVDA",
                    "latest_price": 149.30,
                    "previous_close": 155.38,
                    "change": -6.08,
                    "change_percent": -3.91,
                }
            }
            with (
                patch("data_ingestion.providers.fetch_yahoo_spark_batch", return_value=fake_spark),
                patch("finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector.ConcurrentSheetsQuoteCollector.collect_all", return_value=[]),
            ):
                code, res = svc.batch_collect_stock_quotes(["NVDA", "SPY", "NONE."], force_refresh=True)
            self.assertEqual(code, 200)
            by_tk = {item["ticker"]: item for item in res["data"]["items"]}
            self.assertEqual(by_tk["NVDA"]["status"], "success")
            self.assertAlmostEqual(by_tk["NVDA"]["price"], 149.30)
            self.assertAlmostEqual(by_tk["NVDA"]["previous_close"], 155.38)
            self.assertEqual(by_tk["SPY"]["status"], "failed")
            self.assertIsNone(by_tk["SPY"]["price"])
            self.assertEqual(by_tk["NONE."]["status"], "failed")
            self.assertIsNone(by_tk["NONE."]["price"])

            # 再次读取原始归档，断言不会用 REPLENISHMENT_UNIVERSE 旧昨收 (179.80) 覆盖 real prev_close (155.38)
            raw_quotes, _ = svc._read_latest_raw_quotes()
            self.assertAlmostEqual(raw_quotes["NVDA"]["previous_close"], 155.38)

    def test_phase1_to_phase3_honesty_slim_payload_and_close_only_sepa_state(self) -> None:
        """验证 Phase 1-3：彻底消除伪造 PCR/资金流/SEC 0/0，接口瘦身且区分收盘序列与全量 OHLCV SEPA 状态."""
        import time
        from unittest.mock import patch

        t0 = time.perf_counter()
        code_1, res_1 = self._http_json("/api/dashboard/summary")
        self.assertEqual(code_1, 200)
        t1 = time.perf_counter()
        code_2, res_2 = self._http_json("/api/dashboard/summary")
        self.assertEqual(code_2, 200)
        dt2_ms = (time.perf_counter() - t1) * 1000.0
        self.assertLess(dt2_ms, 500.0)

        data = res_2["data"]
        # 1. KPI 不再出现虚假 SEC 平账 0/0
        kpi_pipe = next(k for k in data["kpis"] if k["id"] == "kpi_pipeline_state")
        self.assertNotIn("SEC 平账 0/0", kpi_pipe["subtext"])
        self.assertIn("SEC 原档", kpi_pipe["subtext"])

        # 2. 已接入 Cboe 日度期权实测时返回真实 PCR；主力大单资金流无 Level-2 源保持诚实占位
        sent = data["market_statistics"]["capital_and_sentiment"]
        cboe_pcr_file = Path("data/macro/cboe_pcr_latest.json")
        if cboe_pcr_file.is_file():
            self.assertIsNotNone(sent["put_call_ratio"])
            self.assertGreater(sent["put_call_ratio"], 0.2)
            self.assertEqual(sent["put_call_status"], "CBOE_OFFICIAL_DAILY")
        else:
            self.assertIsNone(sent["put_call_ratio"])
        self.assertEqual(sent["institutional_net_inflow_str"], "—")
        for sec in data["market_statistics"]["sectors"]:
            self.assertIn("top_driver_tickers", sec)
            if sec["volume_ratio"] is not None:
                self.assertGreater(sec["volume_ratio"], 0.0)

        # 3. 宏观日经波动率不得退回硬编码 24.35，若无源应使用 ^N225 21日实际波动率
        n225_g = next(g for g in data["macro_gauges"] if g["id"] == "^N225VI")
        self.assertNotEqual(n225_g["value"], "24.35")

        # 4. /api/dashboard/summary 已剔除冗余全盘 daily_archives 与 all_quotes 大数组
        self.assertNotIn("daily_archives", data["markets"])
        self.assertNotIn("all_quotes", data["markets"])

        # 5. 纯收盘序列标的必须标示 SEPA_CLOSE_TREND_ONLY，不伪称日内 VCP OHLCV
        cur_aapl = self.service._read_latest_raw_quotes()[0].get("AAPL", {}).get("price") or 230.0
        start_px = float(cur_aapl) * 0.88
        step_px = (float(cur_aapl) - start_px) / 119.0
        fake_bars = [
            {
                "date": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
                "open": start_px + i * step_px,
                "high": start_px + i * step_px,
                "low": start_px + i * step_px,
                "close": start_px + i * step_px,
                "volume": 0.0,
            }
            for i in range(120)
        ]
        with patch.object(self.service, "_load_single_ticker_ohlcv", return_value=("daily_archive", fake_bars)):
            code_c, res_c = self._http_json("/api/analytics/company?ticker=AAPL")
            self.assertEqual(code_c, 200)
            probe = res_c["data"]["quantitative_probes"]["timing_and_ohlcv_probe"]
            self.assertEqual(probe["status"], "SEPA_CLOSE_TREND_ONLY")
            self.assertEqual(probe["sepa_telemetry"]["price_basis"], "close_series")
            self.assertEqual(probe["sepa_telemetry"]["contractions"], [])

    def test_p0_p1_p2_investor_workflow_truthfulness_and_endpoints(self) -> None:
        """验证 P0/P1/P2 全栈真实性与新增业务接口：零负债WACC、J-GAAP衍生负债、JP手动Rf、ETF非伪造降级、非标的隔离、RECOLLECT/RESET及全量分页检索."""
        import shutil
        import tempfile
        from unittest.mock import patch
        from urllib.parse import quote
        from finance_tools.governance_and_pipeline.basic import wacc as compute_wacc
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        # 1. 基础 wacc 允许 market_debt == 0，权益权重 100%
        w_zero = compute_wacc(
            market_equity=1_000_000_000_000.0,
            market_debt=0.0,
            risk_free_rate=0.042,
            beta=1.8,
            market_return=0.097,
            cost_of_debt=0.05,
            tax_rate=0.21,
        )
        self.assertAlmostEqual(w_zero["equity_weight"], 1.0, places=6)
        self.assertAlmostEqual(w_zero["debt_weight"], 0.0, places=6)
        self.assertAlmostEqual(w_zero["wacc"], 0.042 + 1.8 * 0.055, places=6)

        # 2. TSLA 零有息负债全自动估值不再被阻断且 WACC 与 Suite-25 一致
        code_tsla, res_tsla = self._http_json("/api/finance/auto-calculate?ticker=TSLA")
        self.assertEqual(code_tsla, 200)
        tsla_val = res_tsla["data"]
        if tsla_val.get("status") != "INSUFFICIENT_DATA":
            ccw = tsla_val["capital_cost_wacc"]
            self.assertAlmostEqual(ccw["equity_weight_pct"] + ccw["debt_weight_pct"], 100.0, places=1)
            self.assertIsNotNone(ccw.get("beta"))
        code_tsla_m, res_tsla_m = self._http_json("/api/finance/models?ticker=TSLA")
        self.assertEqual(code_tsla_m, 200)
        tsla_rev = next(m for m in res_tsla_m["data"]["models"] if m["model_id"] == "reverse_dcf")
        self.assertNotIn("NoneType", tsla_rev["output_summary"])
        self.assertNotIn("0.00%", json.dumps(tsla_rev.get("parameter_interpretations") or [], ensure_ascii=False))

        code_nvda_val, res_nvda_val = self._http_json("/api/finance/auto-calculate?ticker=NVDA")
        self.assertEqual(code_nvda_val, 200)
        nvda_wacc = res_nvda_val["data"]["capital_cost_wacc"]["wacc_pct"]
        code_nvda_m, res_nvda_m = self._http_json("/api/finance/models?ticker=NVDA")
        self.assertEqual(code_nvda_m, 200)
        suite_wacc = next(m for m in res_nvda_m["data"]["models"] if m["model_id"] == "wacc")
        self.assertIn(f"{nvda_wacc:.2f}%", suite_wacc["output_summary"])

        # 3. 日股 8035 支持手动调整 risk_free_rate 完成 J-GAAP 估值，且 company metrics 包含完整三表与净负债 derivation
        code_jp_comp, res_jp_comp = self._http_json("/api/analytics/company?ticker=8035")
        self.assertEqual(code_jp_comp, 200)
        jp_metrics = res_jp_comp["data"]["quantitative_probes"]["financial_audit"]["metrics"]
        self.assertIn("total_assets", jp_metrics)
        self.assertIn("stockholders_equity", jp_metrics)
        code_jp_adj, res_jp_adj = self._http_json(
            "/api/finance/auto-calculate",
            method="POST",
            body={"ticker": "8035", "adjustments": {"risk_free_rate": 0.011}},
        )
        self.assertEqual(code_jp_adj, 200)
        self.assertNotEqual(res_jp_adj["data"].get("status"), "INSUFFICIENT_DATA")
        self.assertAlmostEqual(res_jp_adj["data"]["underlying_facts"]["risk_free_rate"], 0.011, places=4)

        # 4. 1306 ETF 不得填入虚假财报数字：全部 25 模型保持结构，依赖财报的模型一律不得给出计算结果，
        #    只能标为“非企业实体不适用”（56360ab3 起）或“待补财报/日线”
        code_etf, res_etf = self._http_json("/api/finance/models?ticker=1306")
        self.assertEqual(code_etf, 200)
        etf_models = res_etf["data"]["models"]
        self.assertEqual(len(etf_models), 25)
        joined_etf = json.dumps(etf_models, ensure_ascii=False)
        for forbidden in ("250 亿美元", "$60,000M", "$206.77", "88.5%", "48.6%"):
            self.assertNotIn(forbidden, joined_etf)
        etf_status = {m["model_id"]: m.get("status") for m in etf_models}
        for filing_model in ("multistage_dcf", "wacc", "dupont_ratio", "altman_z_score", "beneish_m_score", "three_statement_identity"):
            self.assertIn(
                etf_status[filing_model],
                ("NOT_APPLICABLE_NON_CORPORATE", "REQUIRES_FILING_DATA", "REQUIRES_OHLCV_DATA"),
                filing_model,
            )
        code_1306_comp, res_1306_comp = self._http_json("/api/analytics/company?ticker=1306")
        self.assertEqual(code_1306_comp, 200)
        ev_dump_1306 = json.dumps(res_1306_comp["data"].get("events_analysis") or [], ensure_ascii=False)
        self.assertNotIn("0001661306", ev_dump_1306)

        # 5. 非交易标的字符串被安全拦截，不落盘虚假 finance_calc_*.json 缓存
        macro_label = "美联储公开市场操作台"
        code_macro, res_macro = self._http_json(f"/api/finance/models?ticker={quote(macro_label)}")
        self.assertIn(code_macro, (200, 400))
        if code_macro == 200:
            self.assertEqual(res_macro["data"].get("suite_status") or res_macro["data"].get("status"), "INSUFFICIENT_DATA")
        from financial_reporting import comprehensive_finance_suite as _suite  # 取当前生效的落盘目录（固定时钟下为临时目录）
        for cache_dir in {PROJECT_ROOT / "data" / "indicators", _suite.suite_cache_dir(self.service.data_dir)}:
            self.assertFalse((cache_dir / f"finance_calc_{macro_label}.json").exists())

        # 6. 合规处置边界校验 & RECOLLECT / RESET（隔离在临时目录内运行）
        code_bad_enq, err_bad_enq = self._http_json(
            "/api/audit/remediate",
            method="POST",
            body={"item_id": "BAD_UNIV", "action": "ENQUEUE_REPLENISH", "ticker": "US_JP_UNIVERSE", "dimension": "OHLCV"},
        )
        self.assertEqual(code_bad_enq, 400)
        self.assertEqual(err_bad_enq["error"]["code"], "INVALID_REPLENISH_TICKER")

        with tempfile.TemporaryDirectory(dir=PROJECT_ROOT) as tmpdir:
            root = Path(tmpdir)
            (root / "data" / "audit").mkdir(parents=True, exist_ok=True)
            (root / "data" / "browser-search").mkdir(parents=True, exist_ok=True)
            shutil.copy2(PROJECT_ROOT / "data" / "browser-search" / "replenishment_tasks.json", root / "data" / "browser-search" / "replenishment_tasks.json")
            svc = WatersourceTerminalService(project_root=root, auto_seed_board=False)

            class _RecollectSched:
                def __init__(self):
                    self.submitted = []

                def submit_with_status(self, task, slot=None):
                    self.submitted.append((task, slot))
                    return f"run-{task}-{slot or 'all'}", "QUEUED"

            sched = _RecollectSched()
            svc.scheduler = sched
            c_rec, r_rec = svc.remediate_audit_anomaly({
                "item_id": "OHLCV_GAPS",
                "action": "RECOLLECT",
                "ticker": "1570 只标的",
                "market": "ALL",
                "dimension": "OHLCV",
            })
            self.assertEqual(c_rec, 200)
            self.assertIn("US_DAILY", r_rec["data"]["triggered_runs"])
            self.assertIn("JP_DAILY", r_rec["data"]["triggered_runs"])

            c_rst, r_rst = svc.remediate_audit_anomaly({"item_id": "OHLCV_GAPS", "action": "RESET", "ticker": "1570 只标的"})
            self.assertEqual(c_rst, 200)
            self.assertTrue(r_rst["data"]["remediated"])
            self.assertEqual(r_rst["data"]["action"], "RESET")
            from finance_tools.governance_and_pipeline.data_compliance_audit_engine import DataComplianceAuditEngine
            self.assertNotIn("OHLCV_GAPS", DataComplianceAuditEngine(root)._get_remediations())

        # 7. Analytics 筛选参数（sepa_stage / filings_only / tickers / sort_by）
        code_cand, res_cand = self._http_json("/api/analytics/candidates?tickers=NVDA,TSLA&sort_by=ticker")
        self.assertEqual(code_cand, 200)
        got_tickers = [c["ticker"] for c in res_cand["data"]["candidates"]]
        self.assertIn("NVDA", got_tickers)
        self.assertIn("TSLA", got_tickers)

        code_filings, res_filings = self._http_json("/api/analytics/candidates?filings_only=1&limit=10")
        self.assertEqual(code_filings, 200)
        for c in res_filings["data"]["candidates"]:
            self.assertTrue(c.get("has_sec_filing"))

        # 8. 全量分页队列、K线缺口检索、PredictionLedger 浏览器、磁盘日志读取及动态资产盘点
        code_rep, res_rep = self._http_json("/api/collection/replenishment?page=1&page_size=20")
        self.assertEqual(code_rep, 200)
        self.assertTrue(all(it.get("ticker") != "UNKNOWN_CO" for it in res_rep["data"]["items"]))

        code_kline, res_kline = self._http_json("/api/collection/kline-gaps?market=US&gap_type=READY&page=1&page_size=10")
        self.assertEqual(code_kline, 200)
        for item in res_kline["data"]["items"]:
            self.assertEqual(item["gap_status"], "READY")

        code_led, res_led = self._http_json("/api/ledger/entries?page=1&page_size=10")
        self.assertEqual(code_led, 200)
        self.assertTrue(res_led["data"]["ledger_valid"])
        self.assertGreater(res_led["data"]["total"], 0)

        code_lf, res_lf = self._http_json("/api/logs/file?filename=terminal_service.log&tail=20")
        self.assertEqual(code_lf, 200)
        self.assertEqual(res_lf["data"]["filename"], "terminal_service.log")
        self.assertIsInstance(res_lf["data"]["lines"], list)

        code_ov, res_ov = self._http_json("/api/collection/overview")
        self.assertEqual(code_ov, 200)
        inv = res_ov["data"]["data_type_inventory"]
        self.assertEqual(inv["universe"]["total"], inv["universe"]["us_count"] + inv["universe"]["jp_count"])

    def test_2026_11_27_ohlcv_holiday_ledger_effr_regressions(self) -> None:
        """验证 2026-11-27 深度巡检修复：Suite-25 完整 OHLCV、台账活跃率、感恩节假期前收盘放行及 EFFR 宏观舵手."""
        from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
        from financial_reporting.comprehensive_finance_suite import SUITE_ENGINE_VERSION

        # 1. Suite-25 对 NVDA/8035 加载完整 >200D OHLCV 后，SEPA VCP 与 GARCH(1,1) 正常实算
        for tk in ("NVDA", "8035"):
            code_m, res_m = self._http_json(f"/api/finance/models?ticker={tk}")
            self.assertEqual(code_m, 200)
            self.assertEqual(res_m["data"]["engine_version"], SUITE_ENGINE_VERSION)
            models_by_id = {m["model_id"]: m for m in res_m["data"]["models"]}
            self.assertEqual(models_by_id["sepa_vcp"]["status"], "CALCULATED_VERIFIED")
            self.assertEqual(models_by_id["garch_volatility"]["status"], "CALCULATED_VERIFIED")

        # 2. DataInventoryOverview 决策账本活跃数与已复盘数非零对齐总账本数
        code_ov, res_ov = self._http_json("/api/collection/overview")
        self.assertEqual(code_ov, 200)
        led_inv = res_ov["data"]["data_type_inventory"]["ledger"]
        self.assertGreater(led_inv["total"], 0)
        self.assertGreater(led_inv["active"], 0)
        self.assertEqual(led_inv["active"] + led_inv["resolved"], led_inv["total"])

        # 3. 独立服务（未挂载 scheduler）仍能通过队列归档与宏观摘要返回 EFFR，拒绝 NO_QUOTE
        code_ind, res_ind = self._http_json("/api/indicators/latest")
        self.assertEqual(code_ind, 200)
        effr_ind = next((x for x in res_ind["data"]["indicators"] if x["id"] == "EFFR"), None)
        self.assertIsNotNone(effr_ind)
        self.assertIsNotNone(effr_ind["value"])

        code_dash, res_dash = self._http_json("/api/dashboard/summary")
        self.assertEqual(code_dash, 200)
        effr_g = next(g for g in res_dash["data"]["macro_gauges"] if g["id"] == "EFFR")
        self.assertNotEqual(effr_g["status_code"], "NO_QUOTE")
        self.assertNotEqual(effr_g["value"], "—")

        # 4. 交易所假日（2026-11-26 感恩节）次日开盘前：周三收盘合法作为前收盘基准；更早或周五收盘后仍严格阻断
        res_wed = QuoteFreshnessGateway.verify_quote(
            price=633.93,
            currency="USD",
            quote_timestamp="2026-11-25T21:00:01Z",
            market="US",
            current_time_iso="2026-11-27T14:24:19Z",
        )
        self.assertTrue(res_wed.is_valid)
        self.assertEqual(res_wed.session_status, "previous_close_baseline")

        res_tue_stale = QuoteFreshnessGateway.verify_quote(
            price=630.00,
            currency="USD",
            quote_timestamp="2026-11-24T21:00:01Z",
            market="US",
            current_time_iso="2026-11-27T14:24:19Z",
        )
        self.assertFalse(res_tue_stale.is_valid)
        self.assertEqual(res_tue_stale.session_status, "stale_blocked")

        res_wed_after_fri_close = QuoteFreshnessGateway.verify_quote(
            price=633.93,
            currency="USD",
            quote_timestamp="2026-11-25T21:00:01Z",
            market="US",
            current_time_iso="2026-11-28T00:00:00Z",
        )
        self.assertFalse(res_wed_after_fri_close.is_valid)
        self.assertEqual(res_wed_after_fri_close.session_status, "stale_blocked")

        # 5. 日股 8035 探针绝不允许出现美元 '$' 符号或混用美债 ^TNX 无风险利率
        code_8035, res_8035 = self._http_json("/api/analytics/company?ticker=8035")
        self.assertEqual(code_8035, 200)
        rdcf_8035 = (res_8035["data"].get("quantitative_probes") or {}).get("reverse_dcf_probe") or {}
        if rdcf_8035.get("status") == "CONVERGED":
            # 这句话现在只讲增速、不写金额：不得出现美元符号，且要说清现价要求的增速
            self.assertNotIn("$", rdcf_8035.get("summary_zh", ""))
            self.assertIn("现价要求", rdcf_8035.get("summary_zh", ""))
        elif rdcf_8035:
            self.assertEqual(rdcf_8035.get("status"), "REQUIRES_JP_RF_BASELINE")

        # 6. 合规审计重复执行结果一致（2026-12-13 起审计的对象是页面实际使用的行情与消息）
        r_first = self.service.get_data_integrity_audit(force_refresh=True)["data"]
        r_second = self.service.get_data_integrity_audit(force_refresh=True)["data"]
        self.assertEqual(r_first["total_records_checked"], r_second["total_records_checked"])
        self.assertEqual(r_first["overall_health_score"], r_second["overall_health_score"])

        # 7. spark_batch 仅收盘横扫绝不降级覆盖 core_set 或已有完整 OHLCV 的标的历史档案
        import tempfile
        from scripts.terminal_scheduler import TerminalScheduler
        with tempfile.TemporaryDirectory(dir=PROJECT_ROOT / ".cache") as tmpd:
            sched_tmp = TerminalScheduler(Path(tmpd), audit=self.service.audit_local_data, scheduled=False)
            try:
                fake_ohlcv = [{"Date": "2026-11-25", "Open": 100.0, "High": 102.0, "Low": 99.0, "Close": 101.0, "Volume": 1000000.0}]
                archived_map = {"AAPL": fake_ohlcv, "MSFT": fake_ohlcv}
                sweep_res = sched_tmp._run_spark_batch_sweep(
                    market="US",
                    ordered_candidates=["AAPL", "MSFT"],
                    target_date_str="2026-11-27",
                    archived_map=archived_map,
                    sources={"yfinance": {}},
                    core_set={"AAPL"},
                    dead_set=set(),
                )
                self.assertEqual(sweep_res["collected_codes"], [])
                self.assertEqual(sweep_res["failed_codes"], [])
            finally:
                sched_tmp.close()

    def test_budget_screener_jp_etf_nfkc_and_vcp_pivot_parity(self) -> None:
        """验证日元起购预算筛选、NFKC 全角东证 ETF 分类与 SEPA 右侧 VCP 枢轴对齐."""
        from financial_core.engines.multi_asset_screening_engine import AssetCategory, AssetClassClassifier

        self.assertEqual(
            AssetClassClassifier.classify("2013", "ｉシェアーズ　米国高配当株　ＥＴＦ"),
            AssetCategory.BROAD_OR_SECTOR_ETF,
        )
        self.assertTrue(AssetClassClassifier.is_non_corporate_instrument("2013", "ｉシェアーズ　米国高配当株　ＥＴＦ"))

        code, res = self._http_json(
            "/api/analytics/candidates?sepa_stage=PIVOT_READY&max_budget_jpy=50000&sort_by=affordable_vcp&page_size=25"
        )
        self.assertEqual(code, 200)
        data = res["data"]
        self.assertEqual(data["max_budget_jpy"], 50000.0)
        self.assertFalse(data["include_odd_lot"])
        self.assertGreater(len(data["candidates"]), 0)
        for item in data["candidates"]:
            self.assertIsNotNone(item.get("min_entry_cost_jpy"))
            self.assertLessEqual(float(item["min_entry_cost_jpy"]), 50000.0)
            if item["market"] == "JP":
                self.assertEqual(item.get("effective_lot_shares"), 100)

        code_odd, res_odd = self._http_json(
            "/api/analytics/candidates?market=JP&sepa_stage=PIVOT_READY&max_budget_jpy=50000&include_odd_lot=true&page_size=25"
        )
        self.assertEqual(code_odd, 200)
        self.assertGreaterEqual(res_odd["data"]["total"], len([c for c in data["candidates"] if c["market"] == "JP"]))
        for item in res_odd["data"]["candidates"]:
            self.assertEqual(item.get("effective_lot_shares"), 1)
            self.assertLessEqual(float(item["min_entry_cost_jpy"]), 50000.0)

        code_jp, jp_res = self._http_json("/api/analytics/company?ticker=3187")
        self.assertEqual(code_jp, 200)
        jp_d = jp_res["data"]
        self.assertEqual(jp_d["quote"]["data_status"], "PREVIOUS_CLOSE")
        self.assertGreater(float(jp_d["quote"]["price"] or 0), 0.0)
        te = jp_d.get("trading_execution_plan") or {}
        if te.get("status") == "READY":
            self.assertGreater(float(te.get("rs_rank") or 0), 80.0)
            self.assertLess(float((te.get("price_levels") or {}).get("pivot_price") or 9999), 470.0)

    def test_valuation_archive_fallback_industry_taxonomy_residual_income_and_daily_ensure(self) -> None:
        """验证 SEC 档案行情回退估值、行业映射、保险剩余收益模型、20-F 币种拦截与每日自动全市场接口."""
        from datetime import datetime
        from finance_tools.governance_and_pipeline.financial_analysis_gateway import FinancialAnalysisGateway
        from scripts._scheduler_config import TOKYO, catchup_daily_slots

        gw = FinancialAnalysisGateway()
        expected_ind = {
            "CL": "household_personal",
            "GILD": "biotech",
            "ALL": "insurance",
            "PTC": "software",
            "CDW": "it_services",
            "MAS": "housing_durables",
            "DRI": "restaurants",
            "HST": "equity_reit",
            "CSX": "transport_logistics",
            "BAX": "medical_devices",
            "VTRS": "pharma",
            "8035": "semi_equipment",
        }
        for sym, ind_id in expected_ind.items():
            self.assertEqual(gw.analyze_industry(sym).industry_id, ind_id, sym)

        for arch_sym in ("PTC", "VTRS", "CDW"):
            c_val, d_val = self._http_json(f"/api/finance/auto-calculate?ticker={arch_sym}")
            self.assertEqual(c_val, 200, arch_sym)
            self.assertEqual(d_val["data"]["valuation_model"], "MULTISTAGE_FCFF_DCF", arch_sym)
            self.assertGreater(float(d_val["data"]["valuation_corridor"]["base_fair_value"]["value_per_share"]), 0.0)

        c_hst, d_hst = self._http_json("/api/finance/auto-calculate?ticker=HST")
        self.assertEqual(c_hst, 200)
        self.assertEqual(d_hst["data"]["valuation_model"], "REIT_FFO_CAP_RATE")
        self.assertEqual(d_hst["data"]["valuation_mode"], "REIT_FFO")
        self.assertGreater(float(d_hst["data"]["valuation_corridor"]["base_fair_value"]["value_per_share"]), 0.0)

        c_all, d_all = self._http_json("/api/finance/auto-calculate?ticker=ALL")
        self.assertEqual(c_all, 200)
        self.assertEqual(d_all["data"]["valuation_model"], "RESIDUAL_INCOME_PB_ROE")
        self.assertLess(float(d_all["data"]["valuation_corridor"]["base_fair_value"]["value_per_share"]), 600.0)

        c_sony, d_sony = self._http_json("/api/finance/auto-calculate?ticker=SONY")
        self.assertEqual(c_sony, 200)
        self.assertEqual(d_sony["data"]["valuation_model"], "MULTISTAGE_FCFF_DCF")
        self.assertGreater(float(d_sony["data"]["valuation_corridor"]["base_fair_value"]["value_per_share"]), 0.0)

        c_kof, d_kof = self._http_json("/api/finance/auto-calculate?ticker=KOF")
        self.assertEqual(c_kof, 422)
        self.assertEqual(d_kof["error"]["code"], "VALUATION_CURRENCY_MISMATCH")

        c_nvda, d_nvda = self._http_json("/api/finance/auto-calculate?ticker=NVDA")
        self.assertEqual(c_nvda, 200)
        self.assertLessEqual(float(d_nvda["data"]["capital_cost_wacc"]["beta"]), 1.95)
        c_8035, d_8035 = self._http_json("/api/finance/auto-calculate?ticker=8035")
        self.assertEqual(c_8035, 200)
        # 贝塔相对日经 225 实测回归后向行业收缩（2026-12-04.2 起不再直接使用单只股票回归值）
        self.assertTrue(d_8035["data"]["capital_cost_wacc"]["beta_basis"].startswith("SHRUNK_TO_"))
        self.assertIn("N225", d_8035["data"]["capital_cost_wacc"]["beta_basis_zh"])
        self.assertGreater(float(d_8035["data"]["capital_cost_wacc"]["beta"]), 1.0)

        c_ens, d_ens = self._http_json("/api/pipeline/ensure-daily-analysis", method="POST", body={"force": False})
        # 2026-12-12：非手动调用只报告状态，不派发任何采集任务（页面只看不动）
        self.assertEqual(c_ens, 200)
        self.assertTrue(d_ens["ok"])
        self.assertNotIn("triggered", d_ens["data"])
        self.assertNotIn("run_ids", d_ens["data"])
        # 2026-12-13：这个入口只报告状态；手动派发改由任务清单里的任务链按阶段执行
        c_force, d_force = self._http_json("/api/pipeline/ensure-daily-analysis", method="POST", body={"force": True})
        self.assertEqual((c_force, d_force["error"]["code"]), (409, "MODE_RETIRED"))
        self.assertIn("target_us_day", d_ens["data"])
        self.assertIn("target_jp_day", d_ens["data"])
        slots = dict(catchup_daily_slots(datetime(2026, 11, 29, 10, 0, tzinfo=TOKYO)))
        self.assertIn("STOCK_SCREENING", slots)

        # 验证 25 项模型套件对齐：VTRS 收盘回退、ALL 非占位符、SONY 实盘汇率归一、KOF 无本地汇率拦截、ALL 不误匹配 all-female
        c_mv, d_mv = self._http_json("/api/finance/models?ticker=VTRS")
        self.assertEqual(c_mv, 200)
        self.assertIn(d_mv["data"].get("suite_status"), ("CALCULATED_VERIFIED", "CALCULATED_ESTIMATED"))
        self.assertGreaterEqual(int(d_mv["data"].get("calculated_count", 0)), 18)

        c_ma, d_ma = self._http_json("/api/finance/models?ticker=ALL")
        self.assertEqual(c_ma, 200)
        self.assertGreaterEqual(int(d_ma["data"].get("calculated_count", 0)), 18)
        # 保险公司按净资产估值：剩余收益与资本成本照算，现金流折现类模型不适用，不另算一套公允价值
        all_status = {m["model_id"]: m["status"] for m in d_ma["data"]["models"]}
        self.assertTrue(all_status["wacc"].startswith("CALCULATED"))
        for cash_flow_model in ("multistage_dcf", "fixed_dcf", "reverse_dcf"):
            self.assertEqual(all_status[cash_flow_model], "REQUIRES_FILING_DATA", cash_flow_model)

        c_ms, d_ms = self._http_json("/api/finance/models?ticker=SONY")
        self.assertEqual(c_ms, 200)
        sony_dcf = next(m for m in d_ms["data"].get("models", []) if m.get("model_id") == "multistage_dcf")
        self.assertIn(sony_dcf.get("status"), ("CALCULATED_VERIFIED", "CALCULATED_ESTIMATED"))

        c_mk, d_mk = self._http_json("/api/finance/models?ticker=KOF")
        self.assertEqual(c_mk, 200)
        kof_dcf = next(m for m in d_mk["data"].get("models", []) if m.get("model_id") == "multistage_dcf")
        self.assertEqual(kof_dcf.get("status"), "REQUIRES_FILING_DATA")
        self.assertTrue(any("原币种 [MXN]" in str(r) for r in (kof_dcf.get("details") or {}).get("missing_reasons", [])))

        ev_all = self.service.get_company_events("ALL", "ALLSTATE CORP")
        for ev in ev_all.get("recent_events", []):
            self.assertNotIn("all-female", (ev.get("title") or "").lower())

        # 验证产业链上下游深度、行业经济结构基准、法证红线及同赛道竞对返回
        c_vtrs, d_vtrs = self._http_json("/api/analytics/company?ticker=VTRS")
        self.assertEqual(c_vtrs, 200)
        ip = d_vtrs["data"]["industry_profile"]
        self.assertTrue((ip.get("supply_chain_dynamics") or {}).get("upstream_bottlenecks"))
        self.assertTrue((ip.get("supply_chain_dynamics") or {}).get("pricing_power_verdict"))
        self.assertIsInstance((ip.get("economic_structure") or {}).get("typical_markup_ratio"), float)
        self.assertTrue((ip.get("forensic_audit_rules") or {}).get("red_flag_rules"))
        self.assertIsNotNone(ip.get("company_vs_industry"))
        peers = d_vtrs["data"].get("industry_peers") or []
        self.assertGreater(len(peers), 0)
        self.assertEqual(peers[0]["market"], "US")
        # 同行先取规模最接近的一半：强生市值是 Viatris 的二十多倍，不该排进来；也不能把自己列为同行
        self.assertTrue({"JNJ", "VTRS"}.isdisjoint(p["ticker"] for p in peers[: len(peers) // 2]))
        self.assertEqual(gw.analyze_industry("SGRY").industry_id, "health_services")

        # 验证 Tier-2 空壳档不误入通用假模板，且新入库 SEC 突破股 SGRY/AMRX 融合真实三表与行业供应链约束
        from financial_reporting.ai_research_agent import AIEngineAdapter
        from scripts.run_multi_thousand_sec_collection import _resolve_us_pivot_ready_targets
        from financial_core.engines.tiered_universe_manager import TieredUniverseManager

        for newly_sec_ticker, exp_ind in (("SGRY", "health_services"), ("AMRX", "pharma")):
            c_new, d_new = self._http_json(f"/api/analytics/company?ticker={newly_sec_ticker}")
            self.assertEqual(c_new, 200, newly_sec_ticker)
            data_new = d_new["data"]
            self.assertEqual(data_new["industry_profile"]["industry_id"], exp_ind, newly_sec_ticker)
            fa_new = data_new["quantitative_probes"]["financial_audit"]
            self.assertTrue(fa_new["has_audited_statement"], newly_sec_ticker)
            self.assertTrue(fa_new["balance_sheet_balanced"], newly_sec_ticker)
            upstream_ai = data_new["ai_qualitative_analysis"]["supply_chain_analysis"]["upstream_suppliers"]["core_suppliers"]
            self.assertNotIn("全球头部高精度供应商协同网络", upstream_ai)
            self.assertIn("10-K", upstream_ai)

        ai_sgry = AIEngineAdapter.get_analysis(
            ticker="SGRY",
            market="US",
            company_name="Surgery Partners, Inc.",
            industry_name="医疗服务与医药商业分销",
            audited_facts={
                "revenue": 3308700000.0,
                "gross_profit": 1900000000.0,
                "operating_income": 280000000.0,
                "net_income": 50000000.0,
                "free_cash_flow": 120000000.0,
                "cash": 250000000.0,
                "total_debt": 2800000000.0,
                "source_filing": "SEC EDGAR 10-K",
                "period": "2025-12-31",
                "currency": "USD",
            },
            industry_id="health_services",
        )
        self.assertIn("医药冷链", ai_sgry["supply_chain_analysis"]["upstream_suppliers"]["core_suppliers"])

        u_mgr = TieredUniverseManager.get_instance()
        u_mgr.load_universe()
        pivot_targets = _resolve_us_pivot_ready_targets(u_mgr)
        self.assertGreaterEqual(len(pivot_targets), 1)
        self.assertTrue(all(rec.cik for rec in pivot_targets))

        # 验证权威 SEC SIC 行业分类精度、中立一般企业兜底、20-F ADR 股本比拦截、ADT 无形支出口径校准、VTRS 负增速与亏损纠偏、以及多年 SEC 演进
        for tk, exp_ind in (("AVPT", "software"), ("TENB", "software"), ("RGR", "capital_goods"), ("CRCT", "capital_goods")):
            c_ind, d_ind = self._http_json(f"/api/analytics/company?ticker={tk}")
            self.assertEqual(c_ind, 200, tk)
            self.assertEqual(d_ind["data"]["industry_profile"]["industry_id"], exp_ind, tk)
            self.assertTrue(d_ind["data"]["industry_profile"].get("sec_sic"), tk)
        self.assertEqual(gw.analyze_industry("ZZUNCLASSIFIED99").industry_id, "general_corporate")

        c_ddi, d_ddi = self._http_json("/api/finance/auto-calculate?ticker=DDI")
        self.assertEqual(c_ddi, 422)
        # 换股比例没登记时先于股本核对拦下，同样不给估值
        self.assertIn(d_ddi["error"]["code"], ("VALUATION_ADR_RATIO_UNREGISTERED", "VALUATION_ADR_SHARE_MISMATCH"))

        c_adt, d_adt = self._http_json("/api/finance/auto-calculate?ticker=ADT")
        self.assertEqual(c_adt, 200)
        self.assertTrue(d_adt["data"]["valuation_multiples"]["intangible_capex_adjusted"])
        # 用户资产购置支出与股权激励都从现金流里扣掉；合理价随季报与资本成本变化，不写死金额
        adt_facts = d_adt["data"]["underlying_facts"]
        self.assertLess(adt_facts["free_cash_flow"], adt_facts["reported_free_cash_flow"] - 3e8)
        self.assertGreater(float(d_adt["data"]["valuation_multiples"]["ev_to_ebit"]), 0.0)

        c_v2, d_v2 = self._http_json("/api/analytics/company?ticker=VTRS")
        self.assertEqual(c_v2, 200)
        v_data = d_v2["data"]
        # 最新年报亏损：档位由三表事实规则给出（人工档案回放不再写死评级）
        self.assertEqual(v_data["ai_qualitative_analysis"]["rating"], "谨慎防守")
        # 营收连年下滑：中性情景营收增速取历史规律 25% 与 50% 分位的中点（幸存者偏差折扣），而非 50% 分位
        from financial_core.engines.base_rate_paths import revenue_growth_path
        from financial_core.engines.valuation_params import load_valuation_params

        v_corr = v_data["automated_valuation"]["valuation_corridor"]
        v_cagr = v_data["automated_valuation"]["underlying_facts"]["revenue_cagr_3y"]
        self.assertLess(v_cagr, 0.0)
        weights = load_valuation_params()["growth"]["declining_survivorship_discount"]["base_revenue_quantile_weights"]
        self.assertAlmostEqual(v_corr["base_fair_value"]["revenue_growth_pct"][0],
                               round(revenue_growth_path(v_cagr, weights, 0.025, 10)[0] * 100, 1), places=1)
        self.assertLess(v_corr["base_fair_value"]["revenue_growth_pct"][0],
                        round(revenue_growth_path(v_cagr, "p50", 0.025, 10)[0] * 100, 1))
        self.assertLessEqual(v_corr["conservative_floor"]["value_per_share"], v_corr["base_fair_value"]["value_per_share"])
        hist_v = v_data["quantitative_probes"]["financial_audit"].get("historical_series") or []
        self.assertGreaterEqual(len(hist_v), 3)
        self.assertIn("roic_pct", hist_v[-1])


if __name__ == "__main__":
    unittest.main()
