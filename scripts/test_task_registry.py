# -*- coding: utf-8 -*-
"""后台任务清单回归：任务只在 config/scheduler_tasks.json 定义一次。

覆盖：调度器的几张表都由清单推出、每个任务都有执行入口与分组、旧别名只在清单里登记、
清单写错时直接报错、代码与页面里不再另写任务名单。
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.task_registry import REGISTRY_PATH, load_task_registry, parse_registry  # noqa: E402
from scripts import _scheduler_config as cfg  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402


class TestTaskRegistry(unittest.TestCase):
    def setUp(self):
        self.registry = load_task_registry()

    def test_scheduler_tables_are_derived_from_the_registry(self):
        tasks = self.registry.tasks
        self.assertEqual(list(cfg.TASKS), [t.id for t in tasks])
        self.assertEqual(cfg.TASKS["OFFICIAL_NEWS"], (self.registry.get("OFFICIAL_NEWS").name, self.registry.get("OFFICIAL_NEWS").schedule))
        self.assertEqual(cfg.AUTOMATIC_TASKS, {t.id for t in tasks if t.automatic})
        self.assertEqual(set(cfg.COLLECTION_TASKS), {t.id for t in tasks if t.track == "collection"})
        self.assertEqual(cfg.START_COLLECTION_TASKS, ("US_DAILY", "JP_DAILY", "OFFICIAL_NEWS"))
        # 自动任务必须有到期规则；手动任务不得被自动排队
        from datetime import datetime, timezone
        due = {task for hour in range(24 * 7) for task, _slot in (
            *cfg.due_slots(datetime(2026, 12, 7, tzinfo=timezone.utc).replace(hour=hour % 24, day=7 + hour // 24)),
            *cfg.catchup_daily_slots(datetime(2026, 12, 7, tzinfo=timezone.utc).replace(hour=hour % 24, day=7 + hour // 24)))}
        self.assertEqual(due, cfg.AUTOMATIC_TASKS)

    def test_every_task_has_a_handler_group_and_page_fields(self):
        from scripts.terminal_scheduler import TerminalScheduler

        scheduler = TerminalScheduler(project_temp(self, "tasks-"), None, scheduled=False)
        snapshot = scheduler.snapshot()
        self.assertEqual(set(scheduler.handlers), set(cfg.TASKS))
        self.assertEqual([g["id"] for g in snapshot["groups"]], [g.id for g in self.registry.groups])
        used_groups = set()
        for task in snapshot["tasks"]:
            used_groups.add(task["group"])
            for key in ("name", "schedule", "description", "serves_stock_analysis", "dimension_name"):
                self.assertTrue(task[key], f"{task['id']} 缺 {key}")
            self.assertIsInstance(task["enabled"], bool)
        self.assertEqual(used_groups, {g.id for g in self.registry.groups})  # 没有空分组
        self.assertEqual([t["id"] for t in snapshot["tasks"] if t["needs_ticker"]], ["STOCK_DOSSIER_COLLECT"])
        self.assertEqual(snapshot["executor"], "none")

    def test_aliases_resolve_only_through_the_registry(self):
        resolve = self.registry.resolve
        self.assertEqual(resolve("OFFICIAL_NEWS"), "OFFICIAL_NEWS")
        self.assertEqual(resolve("EVENT_RADAR_POLLING"), "OFFICIAL_NEWS")
        self.assertEqual(resolve(" GF_MARKET_READINESS "), "US_DAILY")
        self.assertIsNone(resolve("INVALID_TASK_999"))
        self.assertIsNone(resolve(""))
        # 别名对照表不得再出现在代码里
        aliases = [alias for task in self.registry.tasks for alias in task.aliases]
        for rel in ("scripts/serve_watersource_terminal.py", "financial_reporting/terminal_mixins/event_mixin.py",
                    "financial_reporting/watersource_terminal_service.py", "scripts/_scheduler_config.py"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertEqual([alias for alias in aliases if alias in text], [], rel)

    def test_user_facing_text_has_no_hardcoded_counts_or_codes(self):
        for task in self.registry.tasks:
            text = " ".join((task.name, task.schedule, task.dimension_name, task.description, task.serves_stock_analysis))
            for banned in ("14,8", "万家", "SEPA", "VCP", "WACC", "OHLCV", "Token", "ΔE", "SHA"):
                self.assertNotIn(banned, text, task.id)

    def test_broken_registry_fails_loudly(self):
        raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))

        def broken(change):
            data = copy.deepcopy(raw)
            change(data)
            with self.assertRaises(ValueError):
                parse_registry(data)

        broken(lambda d: d.pop("version"))
        broken(lambda d: d.update(tasks=[]))
        broken(lambda d: d["tasks"].append(dict(d["tasks"][0])))                  # 任务重名
        broken(lambda d: d["tasks"][1].update(aliases=[d["tasks"][0]["id"]]))     # 别名与任务名冲突
        broken(lambda d: d["tasks"][0].update(group="made_up"))
        broken(lambda d: d["tasks"][0].update(track="cloud"))
        broken(lambda d: d["tasks"][0].update(automatic="yes"))
        broken(lambda d: d["tasks"][0].pop("description"))
        broken(lambda d: d["groups"].append(dict(d["groups"][0])))


if __name__ == "__main__":
    unittest.main()
