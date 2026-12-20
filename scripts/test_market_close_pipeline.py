"""收盘后流水线回归：排队时间窗口、采集失败时不校准、日报与对账接在校准之后、调度器不为已成功的交易日排队。

全部离线：采集与校准用替身；文件写入项目 .cache 临时目录，不读写 data/。
"""

from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.governance_and_pipeline.append_only_store import write_append_only  # noqa: E402
from scripts import market_close_pipeline as mcp  # noqa: E402
from scripts.collect_market_close import SessionOpenError  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


AFTER_JP_CLOSE = utc("2026-12-04T07:05:00")  # 东证 16:05


class TestCloseSlot(unittest.TestCase):
    def test_hourly_slots_from_settle_until_retry_window_ends(self):
        self.assertIsNone(mcp.close_slot("JP", utc("2026-12-04T03:00:00")))  # 午休
        self.assertIsNone(mcp.close_slot("JP", utc("2026-12-04T06:40:00")))  # 收盘未满 30 分钟
        self.assertEqual(mcp.close_slot("JP", AFTER_JP_CLOSE), ("2026-12-04", "2026-12-04@2026-12-04T16"))
        self.assertEqual(mcp.close_slot("JP", utc("2026-12-04T22:10:00")), ("2026-12-04", "2026-12-04@2026-12-05T07"))  # 次日开盘前
        self.assertIsNone(mcp.close_slot("JP", utc("2026-12-05T23:00:00")))  # 周末超出重试窗口，不空转
        self.assertEqual(mcp.close_slot("US", utc("2026-12-04T21:35:00")), ("2026-12-04", "2026-12-04@2026-12-04T16"))

    def test_snapshot_list_is_core_stocks_of_the_market(self):
        jp = mcp.snapshot_tickers("JP")
        self.assertIn("8035", jp)
        self.assertNotIn("1306", jp)  # 基金
        self.assertNotIn("USDJPY", jp)
        self.assertTrue(all(not t[:1].isdigit() for t in mcp.snapshot_tickers("US")))


class _Pipeline(unittest.TestCase):
    def setUp(self):
        self.data_dir = project_temp(self, "close-pipeline-") / "data"
        self.rebuild_calls = []
        self.merge_calls = []
        self.briefing_calls = []
        self.settle_calls = []
        self.index_calls = []

    def _close(self, generated_at, stop_reason=None):
        payload = {"market": "JP", "trading_date": "2026-12-04", "generated_at": generated_at,
                   "stop_reason": stop_reason, "collected": 2, "requested": 3, "failed": ["9999"]}
        return payload, write_append_only(self.data_dir / "market_close", "2026-12-04", "JP", payload, indent=None)

    def _rebuild(self, calibration=True, failed=()):
        def rebuild(svc, market, tickers, progress):
            self.rebuild_calls.append((market, tickers))
            cal = {"status": "INSUFFICIENT_CONSTITUENTS", "constituents": 0} if calibration else None
            return {"calibration": cal, "snapshots": [{"ticker": t} for t in tickers], "failed": list(failed)}
        return rebuild

    def _merge(self, market, payload, progress):
        self.merge_calls.append((market, payload["generated_at"]))
        return {"appended": 5, "refetched": 1, "ohlcv_refreshed": 2, "ohlcv_pending": 3, "stop_reason": "rate_limited"}

    def _publish(self, market, day, *, svc, data_dir, now):
        self.briefing_calls.append((market, day))
        return {"status": "SUCCESS", "cards": ["8035"], "ledger_entries": 6}

    def _settle(self, market):
        self.settle_calls.append(market)
        return {"settled": 2, "not_due": 4, "untraceable": 0, "no_price": 0}

    def _index(self, svc, *, market):
        self.index_calls.append(market)
        return {"status": "COMPLETED", "updated": 164, "total_indexed": 539}

    def _run(self, collect, publish=None, refresh_index=None, **rebuild_kw):
        return mcp.run_close_pipeline("JP", data_dir=self.data_dir, now=AFTER_JP_CLOSE, collect=collect,
                                      rebuild=self._rebuild(**rebuild_kw), service_factory=object,
                                      merge_archive=self._merge, publish_briefing=publish or self._publish,
                                      settle=self._settle, refresh_index=refresh_index or self._index)


class TestCompleteCloseFile(_Pipeline):
    def test_latest_interrupted_summary_is_not_complete(self):
        self.assertIsNone(mcp.complete_close_file(self.data_dir, "JP", "2026-12-04"))
        _, first = self._close("2026-12-04T07:10:00+00:00")
        self.assertEqual(mcp.complete_close_file(self.data_dir, "JP", "2026-12-04"), first)
        self._close("2026-12-04T08:10:00+00:00", stop_reason="rate_limited")
        self.assertIsNone(mcp.complete_close_file(self.data_dir, "JP", "2026-12-04"))


class TestRunClosePipeline(_Pipeline):
    def test_unpublished_close_blocks_without_calibrating(self):
        def collect(*_a, **_k):
            raise SessionOpenError("JP 2026-12-04 收盘价尚未公布")
        status, result = self._run(collect)
        self.assertEqual(status, "BLOCKED")
        self.assertIn("下个整点重试", result["message"])
        self.assertEqual(self.rebuild_calls, [])
        self.assertEqual(self.merge_calls, [])

    def test_interrupted_collection_does_not_calibrate(self):
        status, result = self._run(lambda *_a, **_k: self._close("2026-12-04T07:05:00+00:00", stop_reason="rate_limited"))
        self.assertEqual(status, "PARTIAL_SUCCESS")
        self.assertIn("rate_limited", result["message"])
        self.assertEqual(self.rebuild_calls, [])
        self.assertEqual(self.merge_calls, [])  # 收盘汇总不完整，不并入日线

    def test_collects_then_calibrates_and_snapshots_core_stocks(self):
        status, result = self._run(lambda *_a, **_k: self._close("2026-12-04T07:05:00+00:00"))
        self.assertEqual(status, "SUCCESS")
        self.assertEqual(self.rebuild_calls, [("JP", mcp.snapshot_tickers("JP"))])
        self.assertEqual((result["trading_date"], result["collected"]), ("2026-12-04", 2))
        self.assertIn("收盘价 2/3 只", result["message"])
        self.assertEqual(self.merge_calls, [("JP", "2026-12-04T07:05:00+00:00")])
        self.assertIn("日线归档接上 5 只", result["message"])
        self.assertIn("余 3 只量价下次收盘后续刷", result["message"])  # 限流不影响完成状态
        self.assertEqual((self.briefing_calls, self.settle_calls), ([("JP", "2026-12-04")], ["JP"]))
        self.assertIn("日报推荐 1 只、入账 6 条", result["message"])
        self.assertIn("到期对账 2 条，在途 4 条", result["message"])
        self.assertEqual(self.index_calls, ["JP"])
        self.assertIn("列表页估值索引重算 164 只", result["message"])

    def test_index_refresh_failure_keeps_success(self):
        self._close("2026-12-04T07:01:00+00:00")

        def refresh(*_a, **_k):
            raise OSError("索引文件被占用")
        status, result = self._run(None, refresh_index=refresh)
        self.assertEqual(status, "SUCCESS")
        self.assertIn("列表页估值索引重算失败（OSError: 索引文件被占用），下次收盘后再算", result["message"])

    def test_briefing_failure_is_partial_and_retried(self):
        self._close("2026-12-04T07:01:00+00:00")

        def publish(*_a, **_k):
            raise ValueError("研报结构校验失败")
        status, result = self._run(None, publish=publish)
        self.assertEqual(status, "PARTIAL_SUCCESS")
        self.assertIn("日报或对账失败（ValueError: 研报结构校验失败），下个整点重试", result["message"])
        self.assertEqual((self.settle_calls, self.index_calls), ([], []))

    def test_existing_complete_close_skips_collection(self):
        self._close("2026-12-04T07:01:00+00:00")

        def collect(*_a, **_k):
            raise AssertionError("已有完整收盘汇总时不应重采")
        status, result = self._run(collect)
        self.assertEqual(status, "SUCCESS")
        self.assertIn("跳过采集", result["message"])
        self.assertEqual(self.merge_calls, [("JP", "2026-12-04T07:01:00+00:00")])  # 用已存在的收盘汇总并入

    def test_local_briefing_with_failed_upload_keeps_close_eligible_for_retry(self):
        self._close("2026-12-04T07:01:00+00:00")
        briefing = {
            "status": "PARTIAL_SUCCESS", "cards": ["8035"], "ledger_entries": 6,
            "artifacts": [{"cloud_delivery_status": "UPLOAD_FAILED", "pdf_status": "VERIFIED"}],
        }
        status, result = self._run(None, publish=lambda *_a, **_k: briefing)
        self.assertEqual(status, "PARTIAL_SUCCESS")
        self.assertEqual(result["briefing"], briefing)
        self.assertIn("日报交付待完成，下个整点重试", result["message"])
        self.assertEqual((self.settle_calls, self.index_calls), (["JP"], ["JP"]))

    def test_missing_calibration_retries_but_single_snapshot_failure_does_not(self):
        self._close("2026-12-04T07:01:00+00:00")
        self.assertEqual(self._run(None, calibration=False)[0], "PARTIAL_SUCCESS")  # 下个整点重试
        self.assertEqual(self.briefing_calls, [])  # 没有市场校准不出日报
        status, result = self._run(None, failed=["8035"])  # 个别股票数据问题，重试无益
        self.assertEqual(status, "SUCCESS")
        self.assertIn("未生成 1 只", result["message"])


class TestSchedulerSkipsCompletedDays(unittest.TestCase):
    def test_close_slot_requeued_hourly_until_a_run_succeeds(self):
        import scripts.terminal_scheduler as ts

        sched = ts.TerminalScheduler(project_temp(self, "close-sched-"), None, True,
                                     handlers={t: (lambda _r: ("SUCCESS", {})) for t in ts.TASKS})

        def enqueue(hour):
            slots = [("JP_CLOSE", f"2026-12-04@2026-12-04T{hour}")]
            with patch.object(ts, "due_slots", lambda _now: iter(slots)), \
                    patch.object(ts, "catchup_daily_slots", lambda _now: iter(())):
                sched._enqueue_due(AFTER_JP_CLOSE)
            with sched._connect() as conn:
                return conn.execute("SELECT run_id FROM runs WHERE slot=?", (slots[0][1],)).fetchone()

        def finish(row, status):
            with sched._connect() as conn:
                conn.execute("UPDATE runs SET status=? WHERE run_id=?", (status, row["run_id"]))

        finish(enqueue("16"), "BLOCKED")  # 收盘价未公布
        finish(enqueue("17"), "PARTIAL_SUCCESS")  # 日报上传失败
        finish(enqueue("18"), "SUCCESS")  # 下个整点重试成功
        self.assertIsNone(enqueue("19"))  # 当日已完成，不再排队


if __name__ == "__main__":
    unittest.main()
