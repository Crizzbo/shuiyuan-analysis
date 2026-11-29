"""全市场平账调度进程排他锁与企业状态契约模型 (Layer 1: financial_core).

从 normalized_reconciliation_engine 剥离并发进程锁与 ReconciliationRecord 数据结构，
纯相对/标准库实现，防止并发调度写入损坏平账状态。
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import sys
import time
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STATE_PATH = ROOT / "data" / "pipeline_state" / "universe_reconciliation_progress.json"
LEGACY_SEC_STATE_PATH = ROOT / "data" / "pipeline_state" / "sec_collection_progress.json"
DEFAULT_LOCK_PATH = ROOT / "data" / "pipeline_state" / "reconciliation_pipeline.lock"
DEFAULT_GAP_MANIFEST_PATH = ROOT / "data" / "browser-search" / "replenishment_tasks.json"


class ProcessLockError(RuntimeError):
    """流水线进程锁冲突异常 (已有其他任务在并发执行或存在未清理死锁)."""


def is_pid_alive(pid: int) -> bool:
    """跨平台探测指定进程 ID 是否真实存活."""
    if pid <= 0:
        return False
    try:
        if sys.platform == "win32":
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x00100000 | 0x1000, False, pid)
            if handle == 0:
                return False
            kernel32.CloseHandle(handle)
            return True
        os.kill(pid, 0)
        return True
    except Exception:
        return False


class ReconciliationProcessLock:
    """原子化文件排他锁管理器，防止定时任务并发冲突与网络风暴."""

    def __init__(self, lock_path: Optional[Path] = None, max_age_seconds: float = 7200.0):
        self.lock_path = lock_path or DEFAULT_LOCK_PATH
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_age_seconds = max_age_seconds
        self.lock_token = f"{os.getpid()}_{random.randint(100000, 999999)}_{time.time_ns()}"
        self._acquired = False

    def acquire(self, timeout_sec: float = 5.0) -> bool:
        start_t = time.time()
        while True:
            if not self.lock_path.exists():
                try:
                    lock_info = {
                        "pid": os.getpid(),
                        "token": self.lock_token,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "timestamp": time.time(),
                        "host_platform": sys.platform,
                    }
                    tmp_file = self.lock_path.with_suffix(f".lock_{os.getpid()}_{time.time_ns()}.tmp")
                    tmp_file.write_text(json.dumps(lock_info, indent=2), encoding="utf-8")
                    tmp_file.replace(self.lock_path)
                    self._acquired = True
                    return True
                except Exception:
                    pass

            try:
                raw = json.loads(self.lock_path.read_text(encoding="utf-8"))
                lock_pid = int(raw.get("pid", 0))
                lock_token = raw.get("token", "")
                lock_t = float(raw.get("timestamp", 0.0))
                if not is_pid_alive(lock_pid) or (time.time() - lock_t > self.max_age_seconds):
                    try:
                        self.lock_path.unlink()
                        continue
                    except Exception:
                        pass
                elif lock_pid == os.getpid() and lock_token == self.lock_token:
                    self._acquired = True
                    return True
            except Exception:
                try:
                    self.lock_path.unlink()
                    continue
                except Exception:
                    pass

            if time.time() - start_t > timeout_sec:
                raise ProcessLockError(
                    f"平账调度任务被锁定阻断: 锁文件 {self.lock_path} 被正在运行的任务占用。"
                )
            time.sleep(0.1)

    def release(self) -> None:
        if self._acquired and self.lock_path.exists():
            try:
                raw = json.loads(self.lock_path.read_text(encoding="utf-8"))
                if int(raw.get("pid", 0)) == os.getpid() and raw.get("token") == self.lock_token:
                    self.lock_path.unlink()
            except Exception:
                pass
            self._acquired = False

    def __enter__(self) -> "ReconciliationProcessLock":
        self.acquire()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.release()


@dataclass
class ReconciliationRecord:
    """企业全生命周期平账事实状态记录."""

    ticker: str
    market: str
    company_name: str
    tier: str
    cik: str = ""
    jpx_code: str = ""
    sector: str = ""
    status: str = "PENDING"
    fiscal_year: int = 0
    fiscal_year_end: str = ""
    form: str = ""
    accounting_standard: str = "US-GAAP"
    currency: str = "USD"
    total_assets: float = 0.0
    total_liabilities: float = 0.0
    stockholders_equity: float = 0.0
    revenue: float = 0.0
    gross_profit: float = 0.0
    operating_income: float = 0.0
    net_income: float = 0.0
    operating_cash_flow: float = 0.0
    capex: float = 0.0
    free_cash_flow: float = 0.0
    is_balanced: bool = False
    balance_sheet_diff: float = 0.0
    balance_sheet_rel_ratio: float = 0.0
    deficiency_reason: str = ""
    source_filing: str = ""
    updated_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
