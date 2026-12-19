# -*- coding: utf-8 -*-
"""操作安全回归（docs/44 调查报告的三项功能修复）：
- 不带名单调用指定行情采集一律拒绝，不再变成全市场采集；“ALL”按普通股票代码处理；
- 只读打开预测账本不改动账本文件，旧结构的账本照常能读、能验签，第一次记账时才补齐结构；
- 终端服务只接受发往本机地址（或启动时明确允许的主机名）的请求，写操作另须同源。
只用项目内临时目录与内存数据，不读写 data/，不访问网络。
"""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.prediction_ledger import PredictionLedger  # noqa: E402
from financial_core.engines.retrospective_review_engine import HistoricalPredictionSnapshot  # noqa: E402
from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts.serve_watersource_terminal import (  # noqa: E402
    LOOPBACK_HOSTS,
    WatersourceRequestHandler,
    resolve_allowed_hosts,
)
from scripts.test_support.fixtures import archived_quote, project_temp  # noqa: E402
from scripts.test_watersource_terminal_api import _MemorySocket, _parse_http_raw  # noqa: E402


class TestBatchCollectNeedsExplicitTickers(unittest.TestCase):
    """指定行情采集必须带名单；全市场采集只有专用入口。"""

    def setUp(self) -> None:
        root = project_temp(self, "collect-guard-")
        (root / "data" / "google-finance" / "raw").mkdir(parents=True)
        self.svc = WatersourceTerminalService(project_root=root, auto_seed_board=False)

    def test_empty_list_is_refused(self) -> None:
        with patch.object(self.svc, "stream_collect_full_universe_quotes") as full_market:
            for tickers in ([], "", "  ,\n ", None, ["", "  "]):
                status, body = self.svc.batch_collect_stock_quotes(tickers)
                self.assertEqual(status, 400, tickers)
                self.assertFalse(body["ok"])
                self.assertEqual(body["error"]["code"], "MISSING_TICKERS")
            full_market.assert_not_called()

    def test_all_is_an_ordinary_ticker(self) -> None:
        with (
            patch.object(self.svc, "stream_collect_full_universe_quotes") as full_market,
            patch("data_ingestion.providers.fetch_yahoo_spark_batch", return_value={}),
            patch("finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector."
                  "ConcurrentSheetsQuoteCollector.collect_all", return_value=[]),
        ):
            status, body = self.svc.batch_collect_stock_quotes("ALL")
        full_market.assert_not_called()
        self.assertEqual(status, 200)
        self.assertEqual([item["ticker"] for item in body["data"]["items"]], ["ALL"])

    def test_source_failures_are_logged_not_swallowed(self) -> None:
        with (
            patch("data_ingestion.providers.fetch_yahoo_spark_batch", side_effect=RuntimeError("备用源不可用")),
            patch("finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector."
                  "ConcurrentSheetsQuoteCollector.collect_all", side_effect=RuntimeError("表格不可用")),
        ):
            status, _ = self.svc.batch_collect_stock_quotes(["NVDA"])
        self.assertEqual(status, 200)
        warnings = [log["message"] for log in self.svc._logs if log["level"] == "WARN"]
        self.assertTrue(any("表格不可用" in m for m in warnings), warnings)
        self.assertTrue(any("备用源不可用" in m for m in warnings), warnings)


def _prediction(source: str, day: str = "04") -> HistoricalPredictionSnapshot:
    return HistoricalPredictionSnapshot(
        prediction_id=f"PRED-202612{day}-US-NVDA", prediction_date=f"2026-12-{day}", market="US",
        ticker="NVDA", company_name="NVIDIA", baseline_price=150.0, rating="BUY",
        safe_entry_trigger=140.0, pessimistic_floor=120.0, pessimistic_event="资本开支放缓",
        neutral_fair_value=170.0, optimistic_target=200.0, optimistic_event="新品放量",
        tactical_action="分批建仓", baseline_source=source,
    )


class TestOpeningLedgerLeavesFileUntouched(unittest.TestCase):
    """旧结构的账本：只读使用不改文件，第一次记账才补齐结构。"""

    def setUp(self) -> None:
        self.dir = project_temp(self, "ledger-readonly-")
        self.db = self.dir / "ledger.sqlite3"
        self.source = archived_quote(self.dir, "NVDA", 150.0)
        # 造一本旧结构的账本：一条没有行情出处的旧记录，预测表没有“买入价出处”这一列，也还没有事件账
        with patch("financial_core.engines.prediction_ledger.verify_baseline_evidence"):
            PredictionLedger(self.db).record_prediction(_prediction(""))
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("ALTER TABLE predictions DROP COLUMN baseline_source")
            conn.execute("DROP TABLE ledger_events")
            conn.execute("PRAGMA user_version = 0")
        self.assertNotIn("baseline_source", self._prediction_columns())

    def _prediction_columns(self) -> set:
        with sqlite3.connect(self.db) as conn:
            return {row[1] for row in conn.execute("PRAGMA table_info(predictions)")}

    def test_read_only_use_does_not_change_the_file(self) -> None:
        before = self.db.read_bytes()
        ledger = PredictionLedger(self.db)
        self.assertTrue(ledger.verify_integrity().is_valid)
        stats = ledger.get_stats()
        self.assertEqual((stats["total_predictions"], stats["verifiable_predictions"]), (1, 0))
        self.assertEqual(ledger.get_prediction("PRED-20261204-US-NVDA").baseline_source, "")
        self.assertEqual(len(ledger.get_unsettled_predictions("US")), 1)
        self.assertEqual(len(ledger.get_unsourced_active_predictions()), 1)
        self.assertEqual(ledger.get_review_rows(), [])
        # 重复登记同一条已有预测也不算写入
        with patch("financial_core.engines.prediction_ledger.verify_baseline_evidence"):
            ledger.record_prediction(_prediction(""))
        self.assertEqual(self.db.read_bytes(), before)

    def test_first_new_record_completes_the_structure(self) -> None:
        ledger = PredictionLedger(self.db)
        ledger.record_prediction(_prediction(self.source, day="05"))
        self.assertIn("baseline_source", self._prediction_columns())
        self.assertEqual(ledger.get_prediction("PRED-20261205-US-NVDA").baseline_source, self.source)
        self.assertEqual(ledger.get_stats()["verifiable_predictions"], 1)
        self.assertEqual(len(ledger.get_unsourced_active_predictions()), 1)
        self.assertTrue(ledger.verify_integrity().is_valid)

    def test_new_ledger_is_complete_from_the_start(self) -> None:
        fresh = self.dir / "fresh.sqlite3"
        PredictionLedger(fresh)
        with sqlite3.connect(fresh) as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(predictions)")}
            outcome_columns = {row[1] for row in conn.execute("PRAGMA table_info(outcomes)")}
        self.assertIn("baseline_source", columns)
        self.assertIn("hash", outcome_columns)
        before = fresh.read_bytes()
        PredictionLedger(fresh).verify_integrity()
        self.assertEqual(fresh.read_bytes(), before)


class TestRequestsMustTargetThisMachine(unittest.TestCase):
    """主机名白名单：域名重绑定时请求头里的主机名与来源都是对方域名，旧的“两者相同”比较拦不住。"""

    POST = "/api/terminal/quotes/batch-collect"

    def setUp(self) -> None:
        root = project_temp(self, "host-guard-")
        (root / "data" / "google-finance" / "raw").mkdir(parents=True)

        class _Server:
            service = WatersourceTerminalService(project_root=root, auto_seed_board=False)
            frontend_html_path = ROOT / "financial_reporting" / "watersource_terminal_prototype.html"
            allowed_hosts = LOOPBACK_HOSTS

        self.server = _Server()

    def send(self, method: str, path: str, host: str, origin: str = "", body: dict | None = None):
        payload = json.dumps(body).encode("utf-8") if body is not None else b""
        lines = [f"{method} {path} HTTP/1.1", f"Host: {host}", "Connection: close"]
        if origin:
            lines.append(f"Origin: {origin}")
        if body is not None:
            lines += ["Content-Type: application/json", f"Content-Length: {len(payload)}"]
        sock = _MemorySocket(("\r\n".join(lines) + "\r\n\r\n").encode("utf-8") + payload)
        WatersourceRequestHandler(sock, ("127.0.0.1", 0), self.server)
        status, headers, raw = _parse_http_raw(sock.get_response_bytes())
        error = (json.loads(raw).get("error") or {}).get("code") if raw.startswith(b"{") else None
        return status, error, headers.get("Access-Control-Allow-Origin")

    def test_rebound_domain_is_refused_for_every_method(self) -> None:
        evil = ("evil.example:8765", "http://evil.example:8765")
        self.assertEqual(self.send("POST", self.POST, *evil, body={"tickers": ["NVDA"]}), (403, "HOST_DENIED", None))
        self.assertEqual(self.send("GET", "/api/health", *evil), (403, "HOST_DENIED", None))
        self.assertEqual(self.send("OPTIONS", self.POST, *evil), (403, "HOST_DENIED", None))
        self.assertEqual(self.send("GET", "/api/health", "")[:2], (403, "HOST_DENIED"))

    def test_local_addresses_still_work(self) -> None:
        for host in ("127.0.0.1:8765", "localhost:5173", "[::1]:8765", "LOCALHOST"):
            self.assertEqual(self.send("GET", "/api/health", host)[0], 200, host)
        # 同源写操作照常进入业务处理（这里故意不带名单，得到业务层的拒绝而不是来源拒绝）
        status, error, allow = self.send("POST", self.POST, "127.0.0.1:8765", "http://127.0.0.1:8765", {"tickers": []})
        self.assertEqual((status, error, allow), (400, "MISSING_TICKERS", "http://127.0.0.1:8765"))

    def test_cross_site_write_is_still_refused(self) -> None:
        status, error, allow = self.send("POST", self.POST, "127.0.0.1:8765", "http://evil.example", {"tickers": []})
        self.assertEqual((status, error, allow), (403, "ORIGIN_DENIED", None))
        # 本机另一个端口上的页面也不能代为发起写操作
        self.assertEqual(self.send("POST", self.POST, "127.0.0.1:8765", "http://localhost:3000", {"tickers": []})[:2],
                         (403, "ORIGIN_DENIED"))

    def test_extra_hosts_must_be_listed_at_startup(self) -> None:
        self.assertEqual(resolve_allowed_hosts("127.0.0.1"), LOOPBACK_HOSTS)
        self.assertEqual(resolve_allowed_hosts("0.0.0.0"), LOOPBACK_HOSTS)  # 监听全部地址不等于放行全部主机名
        self.assertEqual(resolve_allowed_hosts("192.168.1.5") - LOOPBACK_HOSTS, {"192.168.1.5"})
        self.server.allowed_hosts = resolve_allowed_hosts("0.0.0.0")
        self.assertEqual(self.send("GET", "/api/health", "research-box:8765")[0], 403)
        self.server.allowed_hosts = resolve_allowed_hosts("0.0.0.0", ["Research-Box"])
        self.assertEqual(self.send("GET", "/api/health", "research-box:8765")[0], 200)


if __name__ == "__main__":
    unittest.main()
