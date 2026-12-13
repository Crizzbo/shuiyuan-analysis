"""覆盖队列并行、定时去重及异常重启恢复。"""

from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from scripts.terminal_scheduler import (
    NEW_YORK,
    TASK_REGISTRY,
    TOKYO,
    TerminalScheduler,
    catchup_daily_slots,
    due_slots,
    provider_symbol,
)


class TerminalSchedulerTest(unittest.TestCase):
    def test_targeted_manual_retry_while_automatic_disabled(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, None, False)
            scheduler.set_enabled("__automatic__", False)
            first, status = scheduler.submit_with_status("STOCK_DOSSIER_COLLECT", target_ticker="FIX.T")
            self.assertEqual(status, "QUEUED")
            self.assertEqual(scheduler.submit_with_status("STOCK_DOSSIER_COLLECT", target_ticker="FIX.T"), (first, "QUEUED"))
            with scheduler._connect() as conn:
                row = conn.execute("SELECT * FROM runs WHERE run_id=?", (first,)).fetchone()
                self.assertEqual(row["trigger"], "manual")
                conn.execute("UPDATE runs SET status='FAILED' WHERE run_id=?", (first,))
            retry, status = scheduler.submit_with_status("STOCK_DOSSIER_COLLECT", target_ticker="FIX.T")
            self.assertNotEqual(first, retry)
            self.assertEqual(status, "QUEUED")

    def test_schedule_slots_cross_tokyo_midnight(self):
        self.assertEqual(dict(due_slots(datetime(2026, 11, 16, 7, 30, tzinfo=TOKYO)))["JP_DAILY"], "2026-11-16")
        for month, day, tokyo_hour in ((7, 13, 21), (11, 16, 22)):
            tokyo_time = datetime(2026, month, day, tokyo_hour, tzinfo=TOKYO)
            self.assertEqual(dict(due_slots(tokyo_time))["US_DAILY"], tokyo_time.date().isoformat())
        self.assertNotIn("US_DAILY", dict(due_slots(datetime(2026, 11, 16, 9, 30, tzinfo=NEW_YORK))))
        self.assertNotIn("JP_DAILY", dict(due_slots(datetime(2026, 11, 14, 7, 30, tzinfo=TOKYO))))

    def test_daily_budget_rotation_survives_restart(self):
        def collect(run_id, jobs, sources, **kwargs):
            return [dict(job, status="collected", record_count=250) for job in jobs]

        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, None, False)
            codes = [f"{n:04d}" for n in range(1300, 1400)]
            with patch("scripts.terminal_scheduler.market_symbols", return_value=codes):
                first = scheduler.submit("JP_DAILY", "2026-11-16")
                with patch.object(scheduler, "_collect_jobs", side_effect=collect) as execute:
                    scheduler._run({"task": "JP_DAILY", "run_id": first, "slot": "2026-11-16"})
                request = execute.call_args.args[1][0]
                self.assertEqual(request["params"]["end"], "2026-11-16")
                self.assertEqual(request["params"]["symbol"], "1300.T")
                result = scheduler.snapshot()["runs"][0]["result"]
                self.assertEqual((result["universe_count"], result["archived_symbols"]), (100, 43))
                reopened = TerminalScheduler(directory, None, False)
                with patch.object(reopened, "_collect_jobs", side_effect=collect) as execute:
                    reopened._execute_market_daily({"task": "JP_DAILY", "run_id": "next", "slot": "2026-11-17"})
                self.assertEqual(execute.call_args.args[1][0]["id"], "1343")
        self.assertEqual(provider_symbol("JP", "130A"), "130A.T")
        self.assertEqual(provider_symbol("US", "BRK.B"), "BRK-B")

    def test_two_workers_and_persisted_runs(self):
        barrier = threading.Barrier(2, timeout=5)

        def run(_):
            barrier.wait()
            return "SUCCESS", {"message": "完成"}

        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, None, False, handlers={"US_DAILY": run, "JP_DAILY": run})
            first = scheduler.submit("US_DAILY", "2026-11-13")
            self.assertIsNone(scheduler.submit("US_DAILY", "2026-11-13"))
            self.assertEqual(scheduler.submit("US_DAILY"), first)
            second = scheduler.submit("JP_DAILY")
            with scheduler._connect() as conn:
                conn.execute("UPDATE runs SET status='RUNNING' WHERE run_id=?", (first,))

            scheduler.start()
            try:
                for _ in range(100):
                    runs = {row["run_id"]: row["status"] for row in scheduler.snapshot()["runs"]}
                    if runs == {first: "SUCCESS", second: "SUCCESS"}:
                        break
                    threading.Event().wait(0.05)
                self.assertEqual(runs, {first: "SUCCESS", second: "SUCCESS"})
            finally:
                scheduler.close()

            reopened = TerminalScheduler(directory, None, False)
            self.assertIsNone(reopened.submit("US_DAILY", "2026-11-13"))
            self.assertEqual(len(reopened.snapshot()["runs"]), 2)

    def test_source_checkpoint_survives_partial_run(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, None, False)
            path = Path(directory, "response.json")
            path.write_text('{"records": [1]}', encoding="utf-8")
            result = {
                "status": "collected", "record_count": 1, "artifacts": [],
                "result_path": path.relative_to(Path.cwd()).as_posix(),
                "result_sha256": sha256(path.read_bytes()).hexdigest(),
            }
            jobs = [{"id": "first"}, {"id": "second"}]
            with patch("scripts.terminal_scheduler.Archive"):
                with patch("scripts.terminal_scheduler.run_plan", side_effect=[[result], RuntimeError("中断")]):
                    with self.assertRaisesRegex(RuntimeError, "中断"):
                        scheduler._collect_jobs("test-run", jobs, {})
                reopened = TerminalScheduler(directory, None, False)
                with patch("scripts.terminal_scheduler.run_plan", return_value=[result]) as fetch:
                    self.assertEqual(reopened._collect_jobs("test-run", jobs, {}), [result, result])
                    fetch.assert_called_once()
                    self.assertEqual(fetch.call_args.args[0]["jobs"], [jobs[1]])
                path.write_text(json.dumps({"records": [2]}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "摘要不匹配"):
                    reopened._collect_jobs("test-run", jobs, {})

    def test_screening_and_finance_missing_inputs_are_blocked(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, lambda: ("BLOCKED", {"message": "账本未通过"}), False)
            with patch.object(scheduler, "_archived_records", return_value=[]):
                status, result = scheduler._execute({"task": "STOCK_SCREENING", "run_id": "screen"})
                self.assertEqual((status, result["trend_inputs"]), ("BLOCKED", {}))
            status, result = scheduler._execute({"task": "FINANCE_CALC", "run_id": "calc"})
            self.assertEqual((status, result["message"]), ("BLOCKED", "账本未通过"))

    def test_reconciliation_summary_and_target_day_derivation(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, None, False)
            codes = ["AAPL", "MSFT", "NONE."]
            with patch("scripts.terminal_scheduler.market_symbols", return_value=codes):
                recon = scheduler.reconciliation_summary("US", target_date="2026-11-13")
                self.assertEqual(recon["universe_count"], 3)
                self.assertEqual(recon["unmapped_count"], 1)
                self.assertEqual(recon["unmapped_symbols"], ["NONE."])
                self.assertTrue(recon["is_balanced"])
                self.assertEqual(recon["target_trading_day"], "2026-11-13")

    def test_news_keeps_unverified_headline_and_archive_source(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, None, False)
            result = {"status": "collected", "record_count": 1}
            sources = {"sources": {"rss": {"feeds": [{"authority": "official", "url": "https://example.test/feed"}]}}}
            with patch("scripts.terminal_scheduler.read", return_value=sources):
                with patch.object(scheduler, "_collect_jobs", return_value=[result]) as collect:
                    status, summary = scheduler._execute({"task": "OFFICIAL_NEWS", "run_id": "news"})
            self.assertEqual((status, summary["items"]), ("SUCCESS", [result]))
            self.assertEqual(collect.call_args.args[0], "news")
            item = {"artifacts": [{"origin_url": "https://example.test/feed"}]}
            with patch.object(scheduler, "_archived_records", return_value=[(item, [{"title": "公告"}])]):
                article, = scheduler.news()
            self.assertEqual(article["verification_status"], "Pending_Verification")
            self.assertEqual(article["source"], "https://example.test/feed")

    def test_automatic_switch_and_manual_batch_logs_persist(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, None)
            scheduled_run = scheduler.submit("US_DAILY", "2026-11-13")
            scheduler.set_enabled("__automatic__", False)
            self.assertIsNone(scheduler.submit("JP_DAILY", "2026-11-13"))
            started = scheduler.start_chain(TASK_REGISTRY.chains[0].id)
            reopened = TerminalScheduler(directory, None)
            snapshot = reopened.snapshot()
            runs = {row["run_id"]: row["status"] for row in snapshot["runs"]}
            self.assertFalse(snapshot["automatic_enabled"])
            self.assertEqual(runs[scheduled_run], "CANCELLED")
            # 关闭自动调度不影响手动开始的任务链：第一阶段的任务照常排队并留下日志
            steps = snapshot["chains"][0]["latest_run"]["steps"]
            first_stage = [step for step in steps if step["stage"] == 0]
            self.assertEqual(snapshot["chains"][0]["latest_run"]["chain_run_id"], started["chain_run_id"])
            self.assertEqual({step["task"] for step in first_stage}, set(TASK_REGISTRY.chains[0].stages[0].tasks))
            self.assertTrue(all(runs[step["run_id"]] == "QUEUED" for step in first_stage))
            self.assertTrue(all(reopened.logs("ALL", step["run_id"], 10) for step in first_stage))

    def test_hourly_quote_collect_enqueued_once_per_hour(self):
        """每小时行情只能有一个槽位：整点槽与补偿槽不得同时生成 QUOTE_COLLECT（曾导致每小时双触发）。"""
        for hour in range(24):
            now = datetime(2026, 11, 30, hour, 15, tzinfo=TOKYO)
            quote_slots = [slot for task, slot in (*due_slots(now), *catchup_daily_slots(now)) if task == "QUOTE_COLLECT"]
            self.assertEqual(len(quote_slots), 1, f"{hour}:15 JST 生成了 {quote_slots}")

    def test_catchup_slots_and_core_priority_reconciliation(self):
        # 1. 在任意非早盘窗口（例如 01:30 JST）仍应自动推导出最近闭市日的 sync 补偿槽位
        midnight_jst = datetime(2026, 11, 26, 1, 30, tzinfo=TOKYO)
        slots = dict(catchup_daily_slots(midnight_jst))
        self.assertEqual(slots["JP_DAILY"], "sync:2026-11-25")
        self.assertEqual(slots["US_DAILY"], "sync:2026-11-24")

        # 2. 全盘 >200 标的时应优先抓核心池 (AAPL/NVDA) 并把 end 延伸到闭市次日，且在入库后再对账
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, None, False)
            codes = [f"AAA{n:03d}" for n in range(1, 251)] + ["AAPL", "NVDA"]

            def collect_with_file(run_id, jobs, sources, **kwargs):
                res = []
                for job in jobs:
                    fpath = Path(directory, f"{job['id']}.json")
                    recs = [{"Date": "2026-11-25", "Open": 100.0, "High": 105.0, "Low": 99.0, "Close": 104.0, "Volume": 100000}]
                    raw = json.dumps({"records": recs}).encode("utf-8")
                    fpath.write_bytes(raw)
                    res.append({
                        **job,
                        "status": "collected",
                        "record_count": 1,
                        "artifacts": [],
                        "result_path": fpath.relative_to(Path.cwd()).as_posix(),
                        "result_sha256": sha256(raw).hexdigest(),
                    })
                return res

            fake_now = datetime(2026, 11, 25, 16, 0, tzinfo=NEW_YORK)
            with patch("scripts.terminal_scheduler.market_symbols", return_value=codes), \
                 patch.object(scheduler, "_collect_jobs", side_effect=collect_with_file) as mock_collect:
                status, result = scheduler._execute_market_daily({
                    "task": "US_DAILY",
                    "run_id": "catchup-run",
                    "slot": "sync:2026-11-25",
                    "created_at": fake_now.isoformat(),
                })
                first_call_jobs = mock_collect.call_args_list[0].args[1]
                first_ids = [j["id"] for j in first_call_jobs[:2]]
                self.assertEqual(set(first_ids), {"AAPL", "NVDA"})
                # 目标闭市日为 2026-11-25 美股收盘后，应将 end 设到 2026-11-26 以包含目标日柱线
                self.assertEqual(first_call_jobs[0]["params"]["end"], "2026-11-26")
                # 验证在入库后立即执行的对账已计入本轮新采样的核心标的
                self.assertGreaterEqual(result["reconciliation"]["core_matched_count"], 2)
                recon_summary = scheduler.reconciliation_summary("US", target_date="2026-11-25")
                self.assertGreaterEqual(recon_summary["core_matched_count"], 2)
                self.assertEqual(recon_summary["core_coverage_rate_pct"], 100.0)

    def test_dispatch_survives_database_lock_and_recovers_failed_sync(self):
        import sqlite3 as sq

        def ok_handler(_run):
            return "SUCCESS", {"message": "锁恢复后执行成功"}

        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(
                directory, None, True, handlers={"US_DAILY": ok_handler, "JP_DAILY": ok_handler, "OFFICIAL_NEWS": ok_handler, "INDICATOR_UPDATE": ok_handler, "INCREMENTAL_COLLECT": ok_handler, "STOCK_SCREENING": ok_handler}
            )
            with scheduler._connect() as conn:
                jm = conn.execute("PRAGMA journal_mode").fetchone()[0]
                self.assertEqual(str(jm).lower(), "wal")
                conn.execute(
                    "INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?)",
                    ("locked-run", "US_DAILY", "sync:2026-11-25", "scheduled", "FAILED",
                     "2026-11-25T21:00:00+00:00", "2026-11-25T21:00:00+00:00", "2026-11-25T21:02:47+00:00",
                     json.dumps({"message": "database is locked"})),
                )

            calls = {"n": 0}
            orig_due = due_slots

            def flaky_due(now):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise sq.OperationalError("database is locked")
                return orig_due(now)

            with patch("scripts.terminal_scheduler.due_slots", side_effect=flaky_due), \
                 patch("scripts.terminal_scheduler.catchup_daily_slots", return_value=[]):
                scheduler.start()
                try:
                    # 触发第 1 次唤醒遭遇锁报错后，立刻第 2 次唤醒验证线程未崩溃并跑完已恢复的 locked-run
                    scheduler.wake.set()
                    for _ in range(100):
                        rows = {r["run_id"]: r["status"] for r in scheduler.snapshot()["runs"]}
                        if rows.get("locked-run") == "SUCCESS":
                            break
                        scheduler.wake.set()
                        threading.Event().wait(0.05)
                    self.assertEqual(rows.get("locked-run"), "SUCCESS")
                finally:
                    scheduler.close()

    def test_universe_filter_and_spark_batch_sweep_reconciliation(self):
        from financial_core.engines.market_reconciliation_engine import MarketReconciliationEngine
        from financial_core.engines.universe_filter_engine import classify_jp_ticker, classify_us_ticker, filter_active_equities

        report = filter_active_equities(
            [
                {"ticker": "AAPL", "title": "Apple Inc."},
                {"ticker": "SWAGW", "title": "Stran Warrant"},
                {"ticker": "KCAC-UN", "title": "Unit"},
                {"ticker": "OAK-PA", "title": "Preferred"},
                {"ticker": "NONE.", "title": "Invalid"},
            ],
            "US",
        )
        self.assertEqual(report.active_common_codes, ["AAPL"])
        self.assertEqual(classify_us_ticker("SWAGW"), "warrant")
        self.assertEqual(classify_jp_ticker("130A"), "common_or_etf")
        self.assertEqual(classify_jp_ticker("25935"), "preferred_special")

        # close_series 模式应计入 matched_count，而显式 Volume=0 仍计入 no_trade_count
        recon = MarketReconciliationEngine.reconcile_target_day(
            market="US",
            target_date="2026-11-25",
            universe_symbols=["AAPL", "HALT"],
            archived_records={
                "AAPL": [{"Date": "2026-11-25", "Close": 231.5, "price_basis": "close_series"}],
                "HALT": [{"Date": "2026-11-25", "Close": 10.0, "Volume": 0}],
            },
        )
        self.assertEqual((recon.matched_count, recon.no_trade_count), (1, 1))
        self.assertTrue(recon.is_balanced)

    def test_two_stage_sepa_screening_and_rss_cooldown(self):
        """验证两段式初筛区分 close_series/OHLCV，以及异常 RSS 源独立 6h 冷却降噪."""
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            scheduler = TerminalScheduler(directory, None, False)
            try:
                # 1. 构造 1 只 Stage-2 全 OHLCV 标的 + 1 只 Stage-2 close_series 标的
                ohlcv_bars = []
                close_bars = []
                for i in range(255):
                    dt = (datetime(2026, 1, 1) + timedelta(days=i)).strftime("%Y-%m-%d")
                    base = 100.0 + i * 0.35
                    # 末段做一次收窄回撤+地量
                    if i >= 245:
                        hi, lo, cl, vol = base * 1.01, base * 0.99, base, 450_000.0
                    else:
                        hi, lo, cl, vol = base * 1.04, base * 0.96, base, 1_500_000.0
                    ohlcv_bars.append({"Date": dt, "Open": base, "High": hi, "Low": lo, "Close": cl, "Volume": vol})
                    close_bars.append({"Date": dt, "Close": cl, "price_basis": "close_series"})

                archived = [
                    ({"id": "FULL1", "provider": "yfinance"}, ohlcv_bars),
                    ({"id": "CLOS1", "provider": "yfinance"}, close_bars),
                ]
                with patch.object(scheduler, "_archived_records", side_effect=lambda task: archived if task == "US_DAILY" else []):
                    status, result = scheduler._execute({"task": "STOCK_SCREENING", "run_id": "screen-2stage"})
                self.assertIn(status, ("SUCCESS", "PARTIAL_SUCCESS"))
                self.assertEqual(result["stage_a_count"], 2)
                self.assertIn("FULL1", result["trend_inputs"])
                self.assertGreaterEqual(result["pivot_ready_count"] + result["watchlist_count"], 2)

                # 2. RSS 首轮失败 -> 进入 6h 冷却，次轮仅抓取健康源
                sources = {
                    "sources": {
                        "rss": {
                            "feeds": [
                                {"authority": "official", "url": "https://bad.example.test/rss"},
                                {"authority": "official", "url": "https://ok.example.test/rss"},
                            ]
                        }
                    }
                }
                with patch("scripts.terminal_scheduler.read", return_value=sources):
                    with patch.object(
                        scheduler,
                        "_collect_jobs",
                        side_effect=[
                            [
                                {"id": "rss-0", "status": "upstream_error", "artifacts": [{"origin_url": "https://bad.example.test/rss"}]},
                                {"id": "rss-1", "status": "collected", "record_count": 0, "artifacts": [{"origin_url": "https://ok.example.test/rss"}]},
                            ],
                            [
                                {"id": "rss-1", "status": "collected", "record_count": 0, "artifacts": [{"origin_url": "https://ok.example.test/rss"}]},
                            ],
                        ],
                    ) as mock_collect:
                        s1, _ = scheduler._execute({"task": "OFFICIAL_NEWS", "run_id": "news-cd-1"})
                        s2, r2 = scheduler._execute({"task": "OFFICIAL_NEWS", "run_id": "news-cd-2"})
                self.assertEqual(len(mock_collect.call_args_list[1].args[1]), 1)
                self.assertEqual(mock_collect.call_args_list[1].args[1][0]["params"]["url"], "https://ok.example.test/rss")
                self.assertEqual(r2["cooled_feeds_count"], 1)
                self.assertEqual(s1, "BLOCKED")  # record_count=0 -> collected=0
                self.assertEqual(s2, "BLOCKED")
            finally:
                scheduler.close()


if __name__ == "__main__":
    unittest.main()

