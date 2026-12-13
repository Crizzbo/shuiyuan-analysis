# -*- coding: utf-8 -*-
"""任务链回归：几项任务按阶段先后执行，每一步的状态取自该任务自己的执行记录。

覆盖：前一阶段全部结束才开始下一阶段、某一步失败后面照常执行且整条链记为部分完成、
同一条链不重复开始、停止后排队的步骤取消且后面的阶段不再开始、沿用已在排队的任务、
停用的旧流水线入口不再接受启动。全部用假的任务执行函数，不联网。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.task_registry import load_task_registry  # noqa: E402
from scripts.terminal_scheduler import TASKS, TerminalScheduler  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

CHAIN = load_task_registry().chains[0]
STAGE_OF = {task: index for index, stage in enumerate(CHAIN.stages) for task in stage.tasks}


class TestTaskChain(unittest.TestCase):
    def scheduler(self, failing=()):
        """调度器配假的执行函数：记录执行顺序，failing 里的任务返回失败。"""
        self.order = []

        def handler(run):
            self.order.append(run["task"])
            if run["task"] in failing:
                return "FAILED", {"message": "来源没有返回数据"}
            return "SUCCESS", {"message": "完成"}

        return TerminalScheduler(project_temp(self, "chain-"), None, scheduled=False, handlers={task: handler for task in TASKS})

    def latest(self, scheduler):
        view, = scheduler.snapshot()["chains"]
        return view["latest_run"]

    def test_stages_run_in_order_and_steps_read_real_run_records(self):
        scheduler = self.scheduler()
        self.assertIsNone(self.latest(scheduler))                                 # 还没执行过
        started = scheduler.start_chain(CHAIN.id)
        self.assertTrue(started["started"])
        waiting = self.latest(scheduler)
        self.assertEqual((waiting["status"], waiting["stage"], waiting["finished_at"]), ("RUNNING", 0, None))
        self.assertEqual({step["status"] for step in waiting["steps"] if step["stage"] == 0}, {"QUEUED"})
        self.assertEqual({(step["status"], step["run_id"]) for step in waiting["steps"] if step["stage"] > 0}, {("WAITING", None)})

        scheduler.run_cycle()
        done = self.latest(scheduler)
        self.assertEqual(done["status"], "SUCCESS")
        self.assertIsNotNone(done["finished_at"])
        self.assertEqual([step["task"] for step in done["steps"]], list(STAGE_OF))  # 步骤顺序与清单一致
        self.assertEqual({step["status"] for step in done["steps"]}, {"SUCCESS"})
        self.assertTrue(all(step["message"] == "完成" and step["started_at"] and step["finished_at"] for step in done["steps"]))
        self.assertEqual(sorted(self.order), sorted(STAGE_OF))                    # 每项任务只执行一次
        stages_seen = [STAGE_OF[task] for task in self.order]
        self.assertEqual(stages_seen, sorted(stages_seen))                        # 后一阶段不会早于前一阶段
        self.assertTrue(any("步成功" in row["message"] and row["task_name"] == CHAIN.name
                            for row in scheduler.logs("ALL", done["chain_run_id"], 20)))

    def test_failed_step_is_shown_as_failed_and_later_stages_still_run(self):
        failing = CHAIN.stages[0].tasks[0]
        scheduler = self.scheduler(failing=(failing,))
        scheduler.start_chain(CHAIN.id)
        scheduler.run_cycle()
        done = self.latest(scheduler)
        by_task = {step["task"]: step for step in done["steps"]}
        self.assertEqual(done["status"], "PARTIAL_SUCCESS")
        self.assertEqual((by_task[failing]["status"], by_task[failing]["message"]), ("FAILED", "来源没有返回数据"))
        self.assertEqual({step["status"] for task, step in by_task.items() if task != failing}, {"SUCCESS"})

    def test_same_chain_does_not_start_twice_and_reuses_queued_tasks(self):
        scheduler = self.scheduler()
        shared = CHAIN.stages[0].tasks[0]
        manual = scheduler.submit(shared)                                         # 用户先手动排了其中一项
        first = scheduler.start_chain(CHAIN.id)
        again = scheduler.start_chain(CHAIN.id)
        self.assertEqual((again["started"], again["chain_run_id"]), (False, first["chain_run_id"]))
        steps = {step["task"]: step for step in self.latest(scheduler)["steps"]}
        self.assertEqual(steps[shared]["run_id"], manual)                         # 沿用那一次，不重复排队
        scheduler.run_cycle()
        self.assertEqual(self.order.count(shared), 1)
        self.assertTrue(scheduler.start_chain(CHAIN.id)["started"])               # 结束后可以再开始
        with self.assertRaises(ValueError):
            scheduler.start_chain("MADE_UP_CHAIN")

    def test_stop_cancels_queued_steps_and_later_stages_never_start(self):
        scheduler = self.scheduler()
        started = scheduler.start_chain(CHAIN.id)
        self.assertTrue(scheduler.cancel_chain(started["chain_run_id"]))
        self.assertFalse(scheduler.cancel_chain(started["chain_run_id"]))         # 已结束的不能再停
        stopped = self.latest(scheduler)
        self.assertEqual(stopped["status"], "CANCELLED")
        self.assertEqual({step["status"] for step in stopped["steps"] if step["stage"] == 0}, {"CANCELLED"})
        self.assertEqual({step["status"] for step in stopped["steps"] if step["stage"] > 0}, {"SKIPPED"})
        scheduler.run_cycle()
        self.assertEqual(self.order, [])                                          # 没有任何任务被执行

    def test_cancelled_scheduled_step_does_not_stall_the_chain(self):
        """链沿用了一项定时排队的任务，随后自动调度被关掉：那一步记为已取消，链继续往下走。"""
        scheduler = TerminalScheduler(project_temp(self, "chain-"), None, scheduled=True,
                                      handlers={task: (lambda run: ("SUCCESS", {"message": "完成"})) for task in TASKS})
        shared = CHAIN.stages[0].tasks[0]
        scheduled = scheduler.submit(shared, "2026-12-13T10")
        scheduler.start_chain(CHAIN.id)
        scheduler.set_enabled("__automatic__", False)
        scheduler.scheduled = False                                               # 本轮不再补登定时任务
        scheduler.run_cycle()
        done = self.latest(scheduler)
        by_task = {step["task"]: step for step in done["steps"]}
        self.assertEqual((by_task[shared]["run_id"], by_task[shared]["status"]), (scheduled, "CANCELLED"))
        self.assertEqual(done["status"], "PARTIAL_SUCCESS")
        self.assertEqual({step["status"] for task, step in by_task.items() if task != shared}, {"SUCCESS"})

    def test_http_start_stop_and_retired_pipeline_entry(self):
        """接口契约（内存分派，不开端口）：开始、重复开始、停止、未知任务链；旧流水线入口不再接受启动。"""
        import json

        from financial_reporting.watersource_terminal_service import WatersourceTerminalService
        from scripts.test_watersource_terminal_api import _InProcessDispatcher

        class _Server:
            service = WatersourceTerminalService(ROOT)
            frontend_html_path = ROOT / "financial_reporting" / "watersource_terminal_prototype.html"

        _Server.service.scheduler = self.scheduler()
        dispatcher = _InProcessDispatcher(_Server())

        def call(path, body=None):
            code, _headers, raw = dispatcher.request(path, method="POST" if body is not None else "GET", body=body)
            return code, json.loads(raw.decode("utf-8"))

        code, started = call("/api/terminal/chains/start", {"chain": CHAIN.id})
        self.assertEqual((code, started["data"]["started"]), (202, True))
        code, again = call("/api/terminal/chains/start", {"chain": CHAIN.id})
        self.assertEqual((code, again["data"]["started"], again["data"]["chain_run_id"]), (202, False, started["data"]["chain_run_id"]))
        code, tasks = call("/api/terminal/tasks")
        view, = tasks["data"]["chains"]
        self.assertEqual((code, view["name"], view["latest_run"]["status"]), (200, CHAIN.name, "RUNNING"))
        self.assertEqual([stage["tasks"] for stage in view["stages"]], [list(stage.tasks) for stage in CHAIN.stages])
        code, stopped = call("/api/terminal/chains/stop", {"chain_run_id": started["data"]["chain_run_id"]})
        self.assertEqual((code, stopped["data"]["stopped"]), (200, True))
        self.assertEqual(call("/api/terminal/tasks")[1]["data"]["chains"][0]["latest_run"]["status"], "CANCELLED")
        code, unknown = call("/api/terminal/chains/start", {"chain": "MADE_UP_CHAIN"})
        self.assertEqual((code, unknown["error"]["code"]), (400, "UNKNOWN_CHAIN"))
        self.assertEqual(self.order, [])                                          # 全程没有任何任务被执行

        code, retired = call("/api/pipeline/start", {"mode": "macro_micro_sync", "market": "ALL"})
        self.assertEqual((code, retired["error"]["code"]), (409, "MODE_RETIRED"))


if __name__ == "__main__":
    unittest.main()
