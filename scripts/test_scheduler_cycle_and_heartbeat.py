"""调度器稳定性：不空转、一次性运行、心跳与线程崩溃留痕。

全部在临时目录内运行，任务处理器为假函数，不访问网络、不触碰正式队列库。
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import scripts.terminal_scheduler as ts
from scripts.terminal_scheduler import TerminalScheduler, TASKS

SLOTS = [("QUOTE_COLLECT", "2026-12-04T07"), ("OFFICIAL_NEWS", "2026-12-04T07")]


def _ok(_run):
    return "SUCCESS", {"message": "完成"}


def _scheduler(directory, handlers=None):
    return TerminalScheduler(directory, None, True, handlers=handlers or {t: _ok for t in TASKS})


class TestSchedulerStability(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def test_dispatch_loop_waits_instead_of_spinning(self):
        # 槽位已登记时再次提交不得唤醒循环；修复前每秒空转约 15 轮（设计为 5 秒一轮）
        calls = {"n": 0}

        def counting(_now):
            calls["n"] += 1
            return iter(SLOTS)

        with patch.object(ts, "due_slots", counting), patch.object(ts, "catchup_daily_slots", lambda _now: iter(())):
            sched = _scheduler(self.dir)
            sched.start()
            try:
                time.sleep(1.5)  # 首轮登记并执行完两个假任务
                before = calls["n"]
                time.sleep(6)
                rounds = calls["n"] - before
            finally:
                sched.close()
        self.assertLessEqual(rounds, 3, f"6 秒内轮询 {rounds} 次，调度循环在空转")

    def test_run_cycle_runs_due_tasks_then_returns(self):
        with patch.object(ts, "due_slots", lambda _now: iter(SLOTS)), \
             patch.object(ts, "catchup_daily_slots", lambda _now: iter(())):
            sched = _scheduler(self.dir)
            summary = sched.run_cycle(max_seconds=60)
        self.assertEqual(summary["status"], "COMPLETED")
        self.assertEqual(sorted((r["task"], r["status"]) for r in summary["runs"]),
                         [("OFFICIAL_NEWS", "SUCCESS"), ("QUOTE_COLLECT", "SUCCESS")])
        beat = sched.heartbeat_status()
        self.assertEqual(beat["mode"], "cycle")
        self.assertFalse(beat["stale"])
        self.assertIsNone(sched.leader)  # 执行器锁已释放，网页服务随后可正常启动

    def test_run_cycle_reports_failures_instead_of_completed(self):
        """审查实测：两个任务都抛异常，整轮仍报“完成”、退出码 0。现在整轮记为失败并列出失败的任务。"""
        def boom(_run):
            raise RuntimeError("429 限流")

        def blocked(_run):
            return "BLOCKED", {"message": "缺少前提"}

        handlers = {**{t: _ok for t in TASKS}, "QUOTE_COLLECT": boom, "OFFICIAL_NEWS": blocked}
        with patch.object(ts, "due_slots", lambda _now: iter(SLOTS)), \
             patch.object(ts, "catchup_daily_slots", lambda _now: iter(())):
            sched = _scheduler(self.dir, handlers)
            summary = sched.run_cycle(max_seconds=60)
        self.assertEqual((summary["status"], summary["failed_count"]), ("FAILED", 2))
        self.assertIn("2 个失败或受阻", summary["message"])
        self.assertEqual(ts.CYCLE_EXIT_CODES[summary["status"]], 3)
        failures = sched.recent_failures()
        self.assertEqual(sorted((f["task"], f["status"]) for f in failures),
                         [("OFFICIAL_NEWS", "BLOCKED"), ("QUOTE_COLLECT", "FAILED")])
        self.assertIn("429 限流", next(f["message"] for f in failures if f["task"] == "QUOTE_COLLECT"))

    def test_cycle_summary_counts_each_outcome(self):
        runs = [{"task": "A", "status": "SUCCESS"}, {"task": "B", "status": "PARTIAL_SUCCESS"},
                {"task": "C", "status": "QUEUED"}, {"task": "D", "status": "FAILED"}]
        summary = ts.summarize_cycle(runs)
        self.assertEqual(summary["status"], "FAILED")  # 同时超时与失败时按失败计
        self.assertEqual(summary["message"], "本轮执行 3 个任务，1 个失败或受阻（D），1 个只完成一部分，1 个超时未启动，留待下次")
        self.assertEqual(ts.summarize_cycle(runs[:3])["status"], "TIMEOUT_PARTIAL")
        self.assertEqual(ts.summarize_cycle(runs[:2])["status"], "COMPLETED")

    def test_run_cycle_yields_to_running_service(self):
        with patch.object(ts, "due_slots", lambda _now: iter(())), \
             patch.object(ts, "catchup_daily_slots", lambda _now: iter(())):
            service = _scheduler(self.dir)
            service.start()
            try:
                summary = _scheduler(self.dir).run_cycle(max_seconds=5)
            finally:
                service.close()
        self.assertEqual(summary["status"], "SKIPPED")

    def test_service_yields_while_another_executor_runs_then_takes_over(self):
        """系统定时任务正在跑一轮时启动网页服务：服务照常启动、不执行任务，只转告运行状态；对方结束后自动接手。"""
        seen = []
        other = _scheduler(self.dir)
        other._acquire_leader()  # 模拟另一个进程握着执行权
        service = ts.TerminalScheduler(self.dir, None, scheduled=True, handlers={"QUOTE_COLLECT": lambda run: ("SUCCESS", {"message": "ok"})},
                                       on_status_change=lambda run_id, task, status, result: seen.append((task, status)))
        with patch.object(ts, "due_slots", lambda _now: iter(())), \
             patch.object(ts, "catchup_daily_slots", lambda _now: iter(())):
            service.start()  # 不抛错
            try:
                self.assertEqual(service.executor_state(), "external")
                self.assertEqual(service.snapshot()["executor"], "external")
                run_id = service.submit("QUOTE_COLLECT")  # 页面手动提交：只入队
                first = service._follow(None)
                self.assertEqual(first[run_id], "QUEUED")
                # 对方进程把任务跑完：让路的一方看到变化并转告页面，自己没有执行
                with other._connect() as conn:
                    conn.execute("UPDATE runs SET status='SUCCESS', result='{\"message\": \"对方完成\"}' WHERE run_id=?", (run_id,))
                service._follow(first)
                self.assertIn(("QUOTE_COLLECT", "SUCCESS"), seen)
                self.assertNotIn(("QUOTE_COLLECT", "RUNNING"), seen)
                # 对方释放执行权后，服务在下一轮自动接手
                other._release_leader()
                service.wake.set()
                for _ in range(100):
                    if service.executor_state() == "self":
                        break
                    time.sleep(0.05)
                self.assertEqual(service.executor_state(), "self")
            finally:
                service.close()
        self.assertEqual(service.executor_state(), "none")

    def test_heartbeat_marked_stale_after_ten_minutes(self):
        sched = _scheduler(self.dir)
        self.assertTrue(sched.heartbeat_status()["stale"])  # 从未运行
        sched._beat(force=True)
        now = datetime.now(timezone.utc)
        self.assertFalse(sched.heartbeat_status(now + timedelta(minutes=9))["stale"])
        self.assertTrue(sched.heartbeat_status(now + timedelta(minutes=11))["stale"])

    def test_dispatch_thread_crash_is_logged(self):
        sched = _scheduler(self.dir)
        with patch.object(sched, "_tick", side_effect=SystemExit("模拟线程退出")), \
             self.assertLogs("scripts.terminal_scheduler", level="CRITICAL") as logs:
            sched.start()
            sched.thread.join(timeout=5)
        sched._release_leader()
        self.assertFalse(sched.thread.is_alive())
        self.assertIn("调度线程异常退出", "\n".join(logs.output))


class TestScheduledCycleEntry(unittest.TestCase):
    """系统定时任务：任务定义与入口脚本（不注册、不执行真实采集）。"""

    def test_task_definition_runs_cycle_at_tokyo_open_and_close_times(self):
        import xml.etree.ElementTree as ET
        from scripts import manage_terminal as mt

        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        for wake in (True, False):
            xml_text = mt.build_schedule_xml(Path("C:/py/pythonw.exe"), wake, "2026-12-05")
            root = ET.fromstring(xml_text.split("?>", 1)[1])  # 去掉 UTF-16 声明行，按文本解析
            boundaries = [e.text for e in root.findall(".//t:CalendarTrigger/t:StartBoundary", ns)]
            self.assertEqual(boundaries, ["2026-12-05T07:00:00+09:00", "2026-12-05T16:00:00+09:00"])
            self.assertEqual(root.find(".//t:StartWhenAvailable", ns).text, "true")  # 错过后开机补跑
            self.assertEqual(root.find(".//t:WakeToRun", ns).text, "true" if wake else "false")
            self.assertEqual(root.find(".//t:MultipleInstancesPolicy", ns).text, "IgnoreNew")
            self.assertIn("run_scheduled_cycle.py", root.find(".//t:Exec/t:Arguments", ns).text)

    def test_entry_exit_codes(self):
        from scripts import run_scheduled_cycle as entry

        for status, code in (("COMPLETED", 0), ("SKIPPED", 0), ("TIMEOUT_PARTIAL", 2), ("FAILED", 3)):
            fake = type("Fake", (), {"run_cycle": lambda self, max_seconds: {"status": status, "message": "", "runs": [
                {"task": "QUOTE_COLLECT", "slot": "x", "status": "SUCCESS", "message": "ok"}]}})
            with patch.object(entry, "TerminalScheduler", lambda *a, **k: fake()), \
                 patch.object(entry, "setup_terminal_logging"):  # 不写正式日志
                self.assertEqual(entry.main([]), code)

    def test_health_reports_scheduler_heartbeat(self):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            sched = _scheduler(directory)
            sched._beat(force=True)
            svc = WatersourceTerminalService()
            svc.scheduler = sched
            beat = svc.get_health()["data"]["scheduler_heartbeat"]
        self.assertEqual(beat["mode"], "service")
        self.assertFalse(beat["stale"])

    def test_health_reports_whether_automatic_schedule_is_on(self):
        """线程在跑但总开关关着（只手动启动）时，健康信息要如实说定时不生效"""
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            svc = WatersourceTerminalService()
            svc.scheduler = TerminalScheduler(directory, None, False, handlers={t: _ok for t in TASKS})
            self.assertIs(svc.get_health()["data"]["scheduler_automatic_enabled"], False)
            svc.scheduler = _scheduler(directory)
            self.assertIs(svc.get_health()["data"]["scheduler_automatic_enabled"], True)
            svc.scheduler = None
            self.assertIsNone(svc.get_health()["data"]["scheduler_automatic_enabled"])


if __name__ == "__main__":
    unittest.main()
