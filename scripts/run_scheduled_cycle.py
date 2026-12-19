# -*- coding: utf-8 -*-
"""系统定时任务入口：运行一轮到期任务与补偿任务后退出。

由 Windows 任务计划在东京时间 07:00（美股收盘后）与 16:00（日股收盘后）调用，
不依赖网页服务是否开着。与网页服务内的常驻调度共用同一把执行器锁：
服务正在运行时本次直接跳过，由服务负责。

用法：python scripts/run_scheduled_cycle.py [--max-hours 3]
退出码：0 完成或跳过；2 超时仍有任务未启动（留待下次接续）；3 有任务失败或受阻
（见 terminal_scheduler.CYCLE_EXIT_CODES；同时超时与失败时按失败计）。
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.logging import setup_terminal_logging  # noqa: E402
from scripts.terminal_scheduler import CYCLE_EXIT_CODES, CYCLE_MAX_SECONDS, TerminalScheduler  # noqa: E402

STATE_DIR = PROJECT_ROOT / ".cache" / "terminal"
LOG = logging.getLogger("scheduled_cycle")


def _lazy_audit():
    """本地账本核验（仅手动任务用到，按需才构造终端服务）。"""
    from financial_reporting.watersource_terminal_service import WatersourceTerminalService

    return WatersourceTerminalService(project_root=PROJECT_ROOT).audit_local_data()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="运行一轮到期与补偿任务后退出（供系统定时任务调用）")
    parser.add_argument("--max-hours", type=float, default=CYCLE_MAX_SECONDS / 3600, help="启动新任务的时限（小时）")
    args = parser.parse_args(argv)

    setup_terminal_logging(log_dir=PROJECT_ROOT / "data" / "logs")
    LOG.info("定时运行开始")
    summary = TerminalScheduler(STATE_DIR, audit=_lazy_audit).run_cycle(max_seconds=args.max_hours * 3600)
    for run in summary["runs"]:
        LOG.info("%s [%s] %s %s", run["task"], run["slot"], run["status"], run["message"])
    LOG.info("定时运行结束：%s · %s", summary["status"], summary["message"])
    return CYCLE_EXIT_CODES[summary["status"]]


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        # 由任务计划以无窗口方式运行，异常只能落在日志里
        LOG.critical("定时运行异常退出", exc_info=True)
        sys.exit(1)
