# -*- coding: utf-8 -*-
"""行情证据止血回归（2026-12-06）：
- 写死价格曾以行情身份写入正式目录（2026-11-07 至 11-22 共 28 批 518 个文件），排除名单改为按来源与批次配置，
  所有读取方统一用 is_excluded_quote 判定，代码里不再写死批次时间；
- 演练不得写入正式行情目录：补数脚本演练只列计划，并发采集器演练遇正式目录直接拒绝；
- 写死价格的指数脚本停用，资产名单与脚本都不再登记价格；
- 账本统计“可核实”条数（附有行情出处的记录），顶栏与合规页显示“共 N 条，其中可核实 M 条”。
只用项目内临时目录与只读配置，不读写正式 data/。
"""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.governance_and_pipeline import data_readiness_tracker as drt  # noqa: E402
from finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector import ConcurrentSheetsQuoteCollector  # noqa: E402
from finance_tools.governance_and_pipeline.market_quote_verifier import (  # noqa: E402
    PRODUCTION_DATA_ROOT,
    MarketQuoteVerifier,
    is_production_data_root,
)
from finance_tools.governance_and_pipeline.universe_definitions import REPLENISHMENT_UNIVERSE  # noqa: E402
from financial_core.engines.prediction_ledger import PredictionLedger  # noqa: E402
from scripts import collect_index_and_ai_quotes as static_script  # noqa: E402
from scripts.test_prediction_contract import _snapshot  # noqa: E402
from scripts.test_support.fixtures import archived_quote, project_temp  # noqa: E402

CONFIG = json.loads(drt.EXCLUSIONS_PATH.read_text(encoding="utf-8"))
REPLENISH_STAMPS = ("20261121T104901", "20261121T150709", "20261122T043927")


def quote_payload(ticker: str, price: float, source: str) -> dict:
    return {"source": source, "quotes": {ticker: {"ticker": ticker, "current_price": price, "is_valid": True,
                                                  "timestamp_iso": "2026-11-20T21:00:00Z"}}}


class TestExclusionConfig(unittest.TestCase):
    def test_batches_listed_by_source(self):
        pairs = [(p, g["source"]) for g in CONFIG["quote_batches"] for p in g["prefixes"]]
        self.assertEqual(len(pairs), len(set(pairs)))
        for prefix, _ in pairs:
            self.assertRegex(prefix, r"^\d{8}T\d{6}_$")
        for g in CONFIG["quote_batches"]:
            self.assertTrue(g["reason_zh"])
            self.assertGreater(g["files"], 0)
        replenisher = next(g for g in CONFIG["quote_batches"] if g["source"] == "batch_offline_universe_replenisher")
        self.assertEqual(sorted(p[:15] for p in replenisher["prefixes"]), list(REPLENISH_STAMPS))
        self.assertEqual(sum(g["files"] for g in CONFIG["quote_batches"]), 484)  # 另 34 个文件在 quote_files 逐个核价

    def test_stamps_cover_all_listed_batches(self):
        stamps = drt.excluded_quote_stamps()
        self.assertTrue(set(REPLENISH_STAMPS) <= stamps)
        self.assertIn("20261113T060000", stamps)  # 2026-11-13 演示批次仍按逐个文件核价

    def test_no_hardcoded_batch_stamps_in_readers(self):
        for rel in ("finance_tools/governance_and_pipeline/data_readiness_tracker.py",
                    "finance_tools/governance_and_pipeline/audit_dimensions/quotes_audit.py",
                    "financial_reporting/terminal_mixins/_quotes_ohlcv_mixin.py"):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"2026111\dT\d{6}|2026112\dT\d{6}", src), rel)


class TestIsExcludedQuote(unittest.TestCase):
    def test_batch_needs_prefix_and_source(self):
        name = Path("20261121T150709_000000Z_SPY_market_quote.json")
        self.assertTrue(drt.is_excluded_quote(name, quote_payload("SPY", 735.34, "batch_offline_universe_replenisher")))
        self.assertFalse(drt.is_excluded_quote(name, quote_payload("SPY", 735.34, "google_sheets_concurrent_collector")))
        later = Path("20261204T220102_219486Z_SPY_market_quote.json")
        self.assertFalse(drt.is_excluded_quote(later, quote_payload("SPY", 735.34, "batch_offline_universe_replenisher")))

    def test_single_file_needs_listed_price(self):
        name, price = next((n, p) for n, p in CONFIG["quote_files"].items() if n.startswith("20261122T131718_"))
        ticker = name.split("_", 2)[2].replace("_market_quote.json", "")
        self.assertTrue(drt.is_excluded_quote(Path(name), quote_payload(ticker, price, "google_sheets_concurrent_collector")))
        self.assertFalse(drt.is_excluded_quote(Path(name), quote_payload(ticker, price + 1.0, "google_sheets_concurrent_collector")))


class TestVerifierSkipsExcluded(unittest.TestCase):
    def test_point_in_time_lookup_falls_back_to_real_quote(self):
        root = project_temp(self, "stop-bleeding-verifier-")
        raw = root / "data" / "google-finance" / "raw"
        raw.mkdir(parents=True)
        (raw / "20261120T220000_000001Z_GLD_market_quote.json").write_text(
            json.dumps(quote_payload("GLD", 322.87, "google_sheets_concurrent_collector")), encoding="utf-8")
        (raw / "20261121T104901_000000Z_GLD_market_quote.json").write_text(
            json.dumps(quote_payload("GLD", 238.5, "batch_offline_universe_replenisher")), encoding="utf-8")
        quote = MarketQuoteVerifier(root).get_latest_quote("GLD", as_of_iso="2026-11-21T23:59:00Z")
        self.assertEqual(quote.price, 322.87)


class TestRehearsalNeverWritesProduction(unittest.TestCase):
    def test_production_root_detection(self):
        self.assertTrue(is_production_data_root(PRODUCTION_DATA_ROOT))
        self.assertTrue(is_production_data_root(ROOT / "data" / ".." / "data"))
        self.assertFalse(is_production_data_root(project_temp(self, "stop-bleeding-root-") / "data"))

    def test_collector_dry_run_refuses_production_root(self):
        collector = ConcurrentSheetsQuoteCollector.__new__(ConcurrentSheetsQuoteCollector)  # 不跑构造，避免触碰正式目录
        collector.data_root = PRODUCTION_DATA_ROOT
        with self.assertRaisesRegex(ValueError, "演练模式不能写入正式行情目录"):
            collector.collect_all(shards=[], dry_run=True)

    def test_universe_and_static_script_carry_no_prices(self):
        for ticker, meta in REPLENISHMENT_UNIVERSE.items():
            self.assertNotIn("price", meta, ticker)
        for item in static_script.RAW_TARGET_SECURITIES:
            self.assertNotIn("price", item, item["ticker"])
        with self.assertRaisesRegex(RuntimeError, "已停用"):
            static_script.collect_and_verify_all()


class TestVerifiableCount(unittest.TestCase):
    def test_stats_count_only_records_with_source(self):
        directory = project_temp(self, "stop-bleeding-ledger-")
        ledger = PredictionLedger(directory / "ledger.sqlite3")
        ledger.record_prediction(_snapshot(archived_quote(directory, "NVDA", 150.0)))
        # 模拟早期无出处记录（现已不允许写入）；用完即关，Windows 下临时目录才能清理
        with closing(sqlite3.connect(directory / "ledger.sqlite3")) as conn, conn:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(predictions)") if r[1] != "id"]
            row = dict(zip(cols, conn.execute(f"SELECT {','.join(cols)} FROM predictions").fetchone()))
            row.update(prediction_id="PRED-20261120-US-NVDA", baseline_source="")
            conn.execute(f"INSERT INTO predictions ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                         [row[c] for c in cols])
        stats = ledger.get_stats()
        self.assertEqual((stats["total_predictions"], stats["verifiable_predictions"]), (2, 1))

    def test_pages_show_verifiable_count(self):
        header = (ROOT / "web/src/components/Header.tsx").read_text(encoding="utf-8")
        self.assertIn("其中可核实", header)
        self.assertIn("ledger_verifiable_predictions", header)
        self.assertNotIn("条记录)", header)
        audit = (ROOT / "web/src/components/ComplianceAuditTab.tsx").read_text(encoding="utf-8")
        self.assertIn("verifiable_predictions", audit)
        service = (ROOT / "financial_reporting/watersource_terminal_service.py").read_text(encoding="utf-8")
        self.assertIn('"ledger_verifiable_predictions"', service)


if __name__ == "__main__":
    unittest.main()
