# -*- coding: utf-8 -*-
"""终端刷新性能回归（2026-12-06）：
- 日线索引按 market_archive 内容签名（行数, 最大 rowid）判断变化：同库任务状态写入不再让索引整份重建；
  筛选流程改为整行重写，任何归档写入都会改变签名；
- 最新行情索引：行情文件写后不改，解析结果按路径缓存，到期重建只读新增文件；并发请求只重建一次；
- 数据完备度快照同样按文件缓存判定结果（原先 30 秒过期后重读全部约 1.7 万个文件，个股页每次多 3.5 秒）；
- 全市场名录签名不受任务状态写入影响，同一时间只建一次；服务启动时在后台预热名录与完备度；
- 后台推送写明哪类数据变了（config/terminal_refresh_domains.json），前端各页只在用到的类别变了时刷新，
  公司页正在调估值时后台刷新不动输入。
只用项目内临时目录，不读写正式 data/。
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.governance_and_pipeline.data_readiness_tracker import DataReadinessTracker  # noqa: E402
from financial_reporting.terminal_mixins._quotes_ohlcv_mixin import _archive_content_sig  # noqa: E402
from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts._scheduler_config import TASKS, refresh_domains  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

CONFIG = json.loads((ROOT / "config" / "terminal_refresh_domains.json").read_text(encoding="utf-8"))
FRONT = (ROOT / "web" / "src" / "utils" / "refreshDomains.ts").read_text(encoding="utf-8")
FRONT_DOMAINS = set(re.findall(r"'(\w+)'", FRONT.split("export const REFRESH_DOMAINS = [", 1)[1].split("]", 1)[0]))


def write_quote(raw: Path, stamp: str, ticker: str, price: float) -> Path:
    path = raw / f"{stamp}_000001Z_{ticker}_market_quote.json"
    path.write_text(json.dumps({"source": "google_sheets_concurrent_collector", "quotes": {ticker: {
        "ticker": ticker, "current_price": price, "is_valid": True, "currency": "USD", "market": "US",
        "timestamp_iso": "2026-12-04T21:00:00Z", "session_type": "previous_close_baseline"}}}), encoding="utf-8")
    return path


def run_sql(db: Path, sql: str) -> None:
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(sql)


class TestArchiveSignature(unittest.TestCase):
    def test_only_archive_writes_change_signature(self):
        db = project_temp(self, "refresh-sig-") / "queue.sqlite3"
        run_sql(db, "CREATE TABLE market_archive (market TEXT NOT NULL, symbol TEXT NOT NULL, result TEXT NOT NULL,"
                    " PRIMARY KEY(market, symbol))")
        run_sql(db, "CREATE TABLE runs (id INTEGER PRIMARY KEY, status TEXT)")
        run_sql(db, "INSERT OR REPLACE INTO market_archive VALUES ('US', 'NVDA', '{}')")
        first = _archive_content_sig(db)
        run_sql(db, "INSERT INTO runs (status) VALUES ('RUNNING')")
        self.assertEqual(_archive_content_sig(db), first)  # 任务状态写入不影响日线索引
        run_sql(db, "INSERT OR REPLACE INTO market_archive VALUES ('US', 'NVDA', '{\"v\": 2}')")
        self.assertNotEqual(_archive_content_sig(db), first)  # 同一标的整行重写也会改变签名
        self.assertIsNone(_archive_content_sig(db.with_name("missing.sqlite3")))

    def test_screening_rewrites_rows(self):
        src = (ROOT / "scripts" / "_scheduler_screening_mixin.py").read_text(encoding="utf-8")
        self.assertNotIn("UPDATE market_archive", src)


class TestLatestQuoteIndex(unittest.TestCase):
    def setUp(self):
        self.root = project_temp(self, "refresh-quotes-")
        self.raw = self.root / "data" / "google-finance" / "raw"
        self.raw.mkdir(parents=True)
        write_quote(self.raw, "20261204T210000", "NVDA", 140.0)
        write_quote(self.raw, "20261204T210000", "AAPL", 300.0)
        self.svc = WatersourceTerminalService(project_root=self.root, auto_seed_board=False)

    def test_rebuild_reads_only_new_files(self):
        self.svc._read_latest_raw_quotes()
        new = write_quote(self.raw, "20261204T220000", "NVDA", 150.0)
        reads = []
        real = Path.read_bytes

        def spy(path):
            reads.append(path.name)
            return real(path)

        with patch.object(Path, "read_bytes", spy):
            quotes, _ = self.svc._read_latest_raw_quotes()
        self.assertEqual([n for n in reads if n.endswith("_market_quote.json")], [new.name])
        self.assertEqual((quotes["NVDA"]["raw_price"], quotes["AAPL"]["raw_price"]), (150.0, 300.0))

    def test_concurrent_callers_share_one_rebuild(self):
        original = WatersourceTerminalService._rebuild_latest_raw_quotes
        calls = []

        def slow_rebuild(svc, *args):
            calls.append(1)
            time.sleep(0.2)
            return original(svc, *args)

        with patch.object(WatersourceTerminalService, "_rebuild_latest_raw_quotes", slow_rebuild):
            threads = [threading.Thread(target=self.svc._read_latest_raw_quotes) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(calls), 1)


class TestReadinessScanCache(unittest.TestCase):
    def setUp(self):
        self.raw = project_temp(self, "refresh-readiness-") / "raw"
        self.raw.mkdir()
        write_quote(self.raw, "20261204T210000", "NVDA", 140.0)
        self.now = datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)

    def scan(self):
        return DataReadinessTracker(self.raw)._scan_newest_valid_quotes(self.now)

    def test_rescan_reads_only_new_files(self):
        self.scan()
        new = write_quote(self.raw, "20261204T220000", "AAPL", 300.0)
        reads = []
        real = Path.read_bytes

        def spy(path):
            reads.append(path.name)
            return real(path)

        with patch.object(Path, "read_bytes", spy):
            newest = self.scan()
        self.assertEqual(reads, [new.name])
        self.assertEqual(sorted(newest), ["AAPL", "NVDA"])

    def test_unfinished_file_is_read_again(self):
        path = self.raw / "20261204T230000_000001Z_MSFT_market_quote.json"
        path.write_text('{"source": "google_sheets', encoding="utf-8")  # 正在写入
        self.assertNotIn("MSFT", self.scan())
        path.unlink()
        write_quote(self.raw, "20261204T230000", "MSFT", 450.0)
        self.assertIn("MSFT", self.scan())


class TestUniverseIndex(unittest.TestCase):
    def setUp(self):
        self.root = project_temp(self, "refresh-universe-")
        (self.root / "data" / "google-finance" / "raw").mkdir(parents=True)
        self.db = self.root / ".cache" / "terminal" / "queue.sqlite3"
        self.db.parent.mkdir(parents=True)
        run_sql(self.db, "CREATE TABLE market_archive (market TEXT NOT NULL, symbol TEXT NOT NULL, result TEXT NOT NULL,"
                         " PRIMARY KEY(market, symbol))")
        run_sql(self.db, "CREATE TABLE runs (id INTEGER PRIMARY KEY, status TEXT)")
        self.svc = WatersourceTerminalService(project_root=self.root, auto_seed_board=False)

    def test_task_status_writes_keep_signature(self):
        before = self.svc._compute_universe_cache_sig()
        run_sql(self.db, "INSERT INTO runs (status) VALUES ('RUNNING')")
        self.assertEqual(self.svc._compute_universe_cache_sig(), before)
        run_sql(self.db, "INSERT OR REPLACE INTO market_archive VALUES ('US', 'NVDA', '{}')")
        self.assertNotEqual(self.svc._compute_universe_cache_sig(), before)

    def test_concurrent_callers_share_one_build(self):
        original = WatersourceTerminalService._build_full_universe_index
        calls = []

        def slow_build(svc, *args):
            calls.append(1)
            time.sleep(0.2)
            return original(svc, *args)

        with patch.object(WatersourceTerminalService, "_build_full_universe_index", slow_build):
            threads = [threading.Thread(target=self.svc._get_full_universe_index) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(calls), 1)

    def test_startup_warms_universe_and_readiness(self):
        serve = (ROOT / "scripts" / "serve_watersource_terminal.py").read_text(encoding="utf-8")
        warmup = serve.split("def _warmup()", 1)[1].split("threading.Thread(target=_warmup", 1)[0]
        for step in ("svc._read_readiness_snapshot", "svc._get_full_universe_index"):
            self.assertIn(step, warmup)


class TestRefreshDomains(unittest.TestCase):
    def test_every_task_maps_to_known_domains(self):
        for task in TASKS:
            domains = refresh_domains(task)
            self.assertTrue(domains, task)
            self.assertLessEqual(set(domains), FRONT_DOMAINS, task)

    def test_backend_and_frontend_domains_match(self):
        produced = {d for ds in (*CONFIG["dimension_domains"].values(), *CONFIG["task_domains"].values()) for d in ds}
        self.assertEqual(produced, FRONT_DOMAINS)

    def test_push_and_pages_wired(self):
        serve = (ROOT / "scripts" / "serve_watersource_terminal.py").read_text(encoding="utf-8")
        self.assertIn('"domains": refresh_domains(task)', serve)
        app = (ROOT / "web" / "src" / "App.tsx").read_text(encoding="utf-8")
        self.assertNotIn("setRefreshKey", app)
        for page in ("dashboard", "intelligence", "collection", "analytics", "logs"):
            self.assertIn(f"pageRefreshKey('{page}', refreshCounters)", app)
        self.assertIn("intelligence: ['events']", FRONT)

    def test_background_refresh_keeps_custom_valuation(self):
        hook = (ROOT / "web" / "src" / "hooks" / "useCompanyAnalytics.ts").read_text(encoding="utf-8")
        self.assertIn("if (background && customizingRef.current) return", hook)


if __name__ == "__main__":
    unittest.main()
