# -*- coding: utf-8 -*-
"""服务刚启动时不报告没有发生过的事：没有执行过的流水线不写成“已通过”，日志不带假的运行编号。"""

from __future__ import annotations

import logging
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.logging.terminal_logger import LOG_FILE_LABELS, TerminalLogBridgeHandler, DEDICATED_LOG_ROUTING
from financial_reporting.watersource_terminal_service import WatersourceTerminalService
from scripts.test_support.fixtures import project_temp

WEB_SRC = PROJECT_ROOT / "web" / "src"


class TestStartupState(unittest.TestCase):
    def setUp(self) -> None:
        self.svc = WatersourceTerminalService(project_root=project_temp(self, "startup-"))

    def test_pipeline_that_never_ran_is_not_reported_as_passed(self) -> None:
        envelope = self.svc.get_pipeline_status()
        status = envelope["data"]
        self.assertIsNone(envelope["meta"]["run_id"])
        self.assertIsNone(status["last_run_id"])
        self.assertFalse(status["is_running"])
        for key in ("local_audit_sync", "data_ingestion"):
            sub = status[key]
            self.assertEqual((sub["status"], sub["progress_pct"], sub["run_id"]), ("IDLE", 0, None), key)
            self.assertIsNone(sub["finished_at"])
            self.assertNotIn("通过", sub["message"])

    def test_no_demo_board_items_unless_asked_for(self) -> None:
        status = self.svc.get_pipeline_status()["data"]
        self.assertEqual(status["total_board_items"], 0)
        self.assertFalse(status["board_engine_status"]["is_running"])
        self.assertEqual(status["board_engine_status"]["active_tasks_count"], 0)

    def test_startup_log_has_no_made_up_run_id_or_demo_lines(self) -> None:
        logs = self.svc.get_logs(limit=1000)["data"]["logs"]
        self.assertTrue(logs)
        for entry in logs:
            self.assertIsNone(entry["run_id"])
            self.assertFalse(str(entry["log_id"]).startswith("SEED-"))

    def test_news_recollect_submits_the_news_task(self) -> None:
        # 消息分类的“重新采集”原先落到行情采集任务上
        submitted = []

        class FakeScheduler:
            def submit_with_status(self, task, slot=None):
                submitted.append(task)
                return "RUN-TEST", True

        self.svc.scheduler = FakeScheduler()
        status, _ = self.svc.remediate_audit_anomaly(
            {"item_id": "RADAR-CYCLE-STALE", "action": "RECOLLECT", "dimension": "RADAR", "ticker": "消息库", "market": "GLOBAL"})
        self.assertEqual(status, 200)
        self.assertEqual(submitted, ["OFFICIAL_NEWS"])
        # 处置记录落在这个服务自己的目录里，不落到全局项目目录
        self.assertTrue((self.svc.root / ".cache" / "terminal" / "audit_remediations.json").is_file())


class TestPageLogBuffer(unittest.TestCase):
    def test_file_only_records_stay_out_of_the_page_buffer(self) -> None:
        seen = []
        handler = TerminalLogBridgeHandler(lambda **entry: seen.append(entry))
        logger = logging.getLogger("WatersourceHTTPServer.test_file_only")
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        self.addCleanup(logger.removeHandler, handler)

        logger.info("GET /api/logs - 200", extra={"file_only": True})
        logger.info("GET /api/missing - 404", extra={"file_only": False})
        logger.info("任务开始执行")
        self.assertEqual([entry["message"] for entry in seen], ["GET /api/missing - 404", "任务开始执行"])

    def test_successful_requests_are_marked_file_only(self) -> None:
        source = (PROJECT_ROOT / "scripts" / "serve_watersource_terminal.py").read_text(encoding="utf-8")
        self.assertIn('succeeded = status[:1] in ("2", "3")', source)
        self.assertIn('extra={"file_only": succeeded}', source)
        self.assertIn("logging.INFO if succeeded else logging.WARNING", source)

    def test_every_log_file_has_a_plain_name(self) -> None:
        self.assertEqual(set(LOG_FILE_LABELS), {"system.log", *DEDICATED_LOG_ROUTING})


class TestPageWording(unittest.TestCase):
    """系统日志页与审计页不写没有数据支撑的说法，也不显示内部代号。"""

    FILES = ("components/LogsTab.tsx", "components/ComplianceAuditTab.tsx", "components/audit/AuditDimensionsGrid.tsx",
             "components/audit/AuditRulesAndAnomaliesPanel.tsx", "components/audit/auditMeta.ts")
    BANNED = ("审计中枢", "审计台", "无死角", "熔断", "受控隔离", "100% VALID", "100% 达标", "零逆向依赖", "SSE 实时",
              "专属分流通道", "落盘体系", "PASS 通过", "WARN 预警", "FAIL 阻断", "ID: {", "绝不外泄", "完全合规",
              "持久化入底账", "权威")

    def test_no_unbacked_claims_or_internal_codes(self) -> None:
        for name in self.FILES:
            text = "\n".join(line for line in (WEB_SRC / name).read_text(encoding="utf-8").splitlines()
                             if not line.strip().startswith(("*", "//", "/*", "{/*")))
            for phrase in self.BANNED:
                self.assertNotIn(phrase, text, f"{name} 里出现了 {phrase}")

    def test_audit_labels_come_from_one_table(self) -> None:
        panel = (WEB_SRC / "components/audit/AuditRulesAndAnomaliesPanel.tsx").read_text(encoding="utf-8")
        grid = (WEB_SRC / "components/audit/AuditDimensionsGrid.tsx").read_text(encoding="utf-8")
        for text in (panel, grid):
            for label in ("'通过'", "'预警'", "'不通过'", "'未查验'", "'数据错误'", "'数据过期'"):
                self.assertNotIn(label, text)
        self.assertIn("ruleStatusMeta", panel)
        self.assertIn("AUDIT_ISSUE_TYPES", panel)
        self.assertIn("overallStatusMeta", grid)


if __name__ == "__main__":
    unittest.main()
