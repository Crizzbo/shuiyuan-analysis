"""单只股票补数与归档写库：状态只能从实际结果推出（审查发现 1）。

审查实测：行情拉取抛出“429 限流”时，单只股票补数仍记为成功，消息写“平账自检通过”（并没有做平账）；
什么都没找到时写“已加入补数队列”（并没有入队）；归档写库失败被吞掉，消息仍写“新归档 N 个”。
全部用替身，不访问网络、不碰正式队列库。
"""

from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.terminal_scheduler import TerminalScheduler, TASKS  # noqa: E402

VALUED = (200, {"data": {"valuation_corridor": {"current_price": 150.0, "base_fair_value": {"value_per_share": 170.0}}}})
NOT_VALUED = (404, {"ok": False, "error": {"code": "NO_FILING", "message": "缺少官方财报底账"}})


class TestStockBackfillStatus(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.sched = TerminalScheduler(tmp.name, None, False, handlers={t: (lambda r: ("SUCCESS", {})) for t in TASKS})
        self.sched._record_item = lambda *a, **k: None

    def run_backfill(self, sync, valuation, dossier=None):
        with patch.object(self.sched, "sync_symbol_ohlcv", sync), \
             patch("financial_reporting.watersource_terminal_service.WatersourceTerminalService") as svc, \
             patch("financial_reporting.data_collection_gateway.UnifiedDataCollectionGateway."
                   "load_verified_batch_dossier", return_value=dossier):
            svc.return_value.auto_calculate_company_valuation.return_value = valuation
            return self.sched._execute_stock_dossier_collect({"run_id": "r1", "slot": "manual:NVDA"})

    def test_quote_failure_is_not_success(self):
        def rate_limited(*_a, **_k):
            raise RuntimeError("429 限流")

        status, result = self.run_backfill(rate_limited, VALUED)
        self.assertEqual(status, "PARTIAL_SUCCESS")
        self.assertIn("日线没有更新（RuntimeError: 429 限流），按本地已有数据估值", result["message"])
        self.assertNotIn("平账", result["message"])

    def test_failed_sync_result_is_read(self):
        status, result = self.run_backfill(lambda *_a, **_k: {"status": "failed", "error": "超时"}, VALUED)
        self.assertEqual(status, "PARTIAL_SUCCESS")
        self.assertIn("日线没有更新（failed：超时）", result["message"])

    def test_success_only_when_bars_arrived(self):
        status, result = self.run_backfill(lambda *_a, **_k: {"status": "collected", "record_count": 250}, VALUED)
        self.assertEqual((status, result["message"]), ("SUCCESS", "NVDA · 日线已更新 · 现价 150.0 · 中性估值 170.0"))

    def test_nothing_found_says_what_is_missing(self):
        status, result = self.run_backfill(lambda *_a, **_k: {"status": "collected", "record_count": 250}, NOT_VALUED)
        self.assertEqual(status, "BLOCKED")
        self.assertNotIn("队列", result["message"])
        self.assertIn("本地没有这家公司的官方财报档案", result["message"])

    def test_valuation_error_is_reported(self):
        status, result = self.run_backfill(lambda *_a, **_k: {"status": "collected", "record_count": 250}, NOT_VALUED,
                                           dossier={"raw_financials_table": {"source": "10-K"}})
        self.assertEqual(status, "PARTIAL_SUCCESS")
        self.assertIn("估值没有算出来：缺少官方财报底账", result["message"])


class TestArchiveWriteFailureSurfaces(unittest.TestCase):
    def test_no_swallowed_archive_writes_remain(self):
        source = (ROOT / "scripts" / "_scheduler_execution_mixin.py").read_text(encoding="utf-8")
        self.assertNotIn("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)\", new_archive_rows)\n"
                         "                self._invalidate_caches(archive_changed=True)\n            except Exception:", source)
        self.assertEqual(source.count("写库失败不吞"), 3)

    def test_locked_archive_fails_the_run(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)

        def writes_archive(run):
            with sched._connect() as conn:
                conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", [("US", "NVDA", "{}")])
            return "SUCCESS", {"message": "本轮新归档 1 个"}

        sched = TerminalScheduler(tmp.name, None, False, handlers={**{t: (lambda r: ("SUCCESS", {})) for t in TASKS},
                                                                    "QUOTE_COLLECT": writes_archive})
        with sqlite3.connect(sched.path) as conn:
            conn.execute("DROP TABLE market_archive")  # 写库必然失败
        run_id = sched.submit("QUOTE_COLLECT")
        sched._run({"run_id": run_id, "task": "QUOTE_COLLECT", "slot": "manual"})
        with sqlite3.connect(sched.path) as conn:
            status = conn.execute("SELECT status FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]
        self.assertEqual(status, "FAILED")


if __name__ == "__main__":
    unittest.main()
