"""终端任务队列。SQLite 保留每次运行，工作线程与浏览器连接独立。"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import logging
import math
import os
from pathlib import Path
import re
import sqlite3
from statistics import fmean
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import uuid
from zoneinfo import ZoneInfo

from data_ingestion.core import Archive, encode, project_path
from finance_tools.events_and_verification.event_radar_collector import EventRadarCollector, RadarDatabaseManager
from financial_core.engines.event_radar_engine import EVENT_CATEGORY_ZH
from financial_core.engines.event_radar.source_registry import load_registry as load_news_source_registry
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_core.engines.market_reconciliation_engine import MarketReconciliationEngine
from financial_core.engines.universe_filter_engine import (
    classify_jp_ticker,
    classify_us_ticker,
    to_yahoo_symbol,
)
from scripts.ingest_data import read, run_plan

from scripts._scheduler_config import (
    AUTOMATIC_TASKS,
    BENCHMARKS,
    COLLECTION_TASKS,
    MARKET_SESSIONS,
    NEW_YORK,
    PROJECT_ROOT,
    TASK_METADATA,
    TASK_REGISTRY,
    TASKS,
    TOKYO,
    _UNIVERSE_CODES_CACHE,
    catchup_daily_slots,
    due_slots,
    market_symbols,
    provider_symbol,
    utc_now,
)

HEARTBEAT_INTERVAL_SECONDS = 60  # 心跳写入节流
HEARTBEAT_STALE_MINUTES = 10  # 超过此时长无心跳即视为调度停止
CYCLE_MAX_SECONDS = 3 * 3600  # 一次性运行的启动新任务时限
FAILED_RUN_STATUSES = ("FAILED", "BLOCKED")  # 没做成的任务：出错，或缺前提做不了
# 一轮定时运行的结果 → 进程退出码；Windows 任务计划把非 0 显示为“上次运行未成功”
CYCLE_EXIT_CODES = {"COMPLETED": 0, "SKIPPED": 0, "TIMEOUT_PARTIAL": 2, "FAILED": 3}


def summarize_cycle(runs):
    """一轮运行的汇总：有任务失败或受阻时整轮记为 FAILED（即使同时有超时未启动的），否则看是否超时。"""
    pending = sum(r["status"] == "QUEUED" for r in runs)
    failed = [r["task"] for r in runs if r["status"] in FAILED_RUN_STATUSES]
    partial = sum(r["status"] == "PARTIAL_SUCCESS" for r in runs)
    parts = [f"本轮执行 {len(runs) - pending} 个任务"]
    if failed:
        parts.append(f"{len(failed)} 个失败或受阻（{'、'.join(failed)}）")
    if partial:
        parts.append(f"{partial} 个只完成一部分")
    if pending:
        parts.append(f"{pending} 个超时未启动，留待下次")
    return {
        "status": "FAILED" if failed else ("TIMEOUT_PARTIAL" if pending else "COMPLETED"),
        "message": "，".join(parts),
        "runs": runs,
        "failed_count": len(failed),
        "partial_count": partial,
        "pending_count": pending,
    }


from scripts._scheduler_chain_mixin import CHAIN_NAMES, CHAIN_SCHEMA, _SchedulerChainMixin
from scripts._scheduler_execution_mixin import _SchedulerExecutionMixin
from scripts._scheduler_screening_mixin import _SchedulerScreeningMixin


class TerminalScheduler(_SchedulerScreeningMixin, _SchedulerExecutionMixin, _SchedulerChainMixin):
    def __init__(self, state_dir, audit, scheduled=True, handlers=None, on_status_change=None):
        self.path = Path(state_dir) / "queue.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.scheduled = scheduled
        self.audit = audit
        self.on_status_change = on_status_change
        self.handlers = handlers or {task: self._execute for task in TASKS}
        self.stopping = threading.Event()
        self.wake = threading.Event()
        self.thread = None
        self.leader = None
        self._mode = "service"
        self._last_beat = float("-inf")
        self._archive_version = 0
        self._archives_cache: Optional[Tuple[Tuple[int, int, float], List[Dict[str, Any]]]] = None
        self._recon_cache: Dict[Tuple[str, str], Tuple[Tuple[int, int, float], Dict[str, Any]]] = {}
        self._snapshot_cache: Optional[Tuple[int, float, Dict[str, Any]]] = None
        with self._connect() as conn:
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
            except sqlite3.OperationalError:
                pass
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY, task TEXT NOT NULL, slot TEXT,
                    trigger TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                    started_at TEXT, finished_at TEXT, result TEXT, UNIQUE(task, slot)
                );
                CREATE TABLE IF NOT EXISTS settings (task TEXT PRIMARY KEY, enabled INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS task_log (
                    id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, run_id TEXT,
                    task TEXT NOT NULL, status TEXT NOT NULL, level TEXT NOT NULL,
                    message TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS checkpoints (
                    run_id TEXT NOT NULL, job_id TEXT NOT NULL, result TEXT NOT NULL,
                    PRIMARY KEY(run_id, job_id)
                );
                CREATE TABLE IF NOT EXISTS market_cursor (
                    market TEXT PRIMARY KEY, last_symbol TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS heartbeat (
                    mode TEXT PRIMARY KEY, beat_at TEXT NOT NULL, pid INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS market_archive (
                    market TEXT NOT NULL, symbol TEXT NOT NULL, result TEXT NOT NULL,
                    PRIMARY KEY(market, symbol)
                );
            """ + CHAIN_SCHEMA)
            conn.executemany("INSERT OR IGNORE INTO settings VALUES (?, 1)", [(task,) for task in TASKS])
            conn.execute("INSERT OR IGNORE INTO settings VALUES ('__automatic__', 1)")
        self._backfill_archive_vol_ratio()
        self._prune_oversized_run_results()

    def _log(self, conn, task, status, message, run_id=None):
        level = {"FAILED": "ERROR", "BLOCKED": "WARN", "PARTIAL_SUCCESS": "WARN"}.get(status, "INFO")
        conn.execute("INSERT INTO task_log(timestamp,run_id,task,status,level,message) VALUES (?,?,?,?,?,?)",
                     (utc_now(), run_id, task, status, level, message))

    @staticmethod
    def _task_to_module(task: Optional[str]) -> str:
        t = (task or "").upper()
        if "NEWS" in t:
            return "event_radar"
        if "DAILY" in t or "QUOTE" in t or "CLOSE" in t:
            return "market_quotes"
        if "SCREENING" in t:
            return "screening_engine"
        if "INDICATOR" in t:
            return "indicators_engine"
        if "FINANCE" in t:
            return "finance_engine"
        if "AUDIT" in t:
            return "audit_ledger"
        return "terminal_scheduler"

    def logs(self, level, query, limit):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM task_log WHERE (?='ALL' OR level=?) "
                "AND instr(lower(message || ' ' || task || ' ' || coalesce(run_id,'')), ?) > 0 "
                "ORDER BY id DESC LIMIT ?", (level, level, query, limit),
            ).fetchall()
        return [{"log_id": f"task-{row['id']}", "timestamp": row["timestamp"],
                 "module": self._task_to_module(row["task"]),
                 "level": row["level"], "run_id": row["run_id"], "message": row["message"],
                 "task": row["task"], "task_name": TASKS.get(row["task"], (CHAIN_NAMES.get(row["task"], "自动调度总开关"),))[0],
                 "status": row["status"]} for row in rows]

    def _notify(self, run_id, task, status, result):
        if self.on_status_change:
            try:
                self.on_status_change(run_id, task, status, result)
            except Exception:
                logging.getLogger(__name__).exception("任务状态推送失败：%s", run_id)

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.path, timeout=30.0)) as conn, conn:
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA busy_timeout=30000")
            except sqlite3.OperationalError:
                pass
            yield conn

    def _acquire_leader(self):
        """单执行器跨进程互斥（锁库与队列分开，HTTP 仍可读写运行记录）；已有执行器时抛 RuntimeError。

        取得执行权后，把上一个执行器遗留的“运行中”任务与锁冲突失败的补偿任务重新排队。
        """
        # 让路后由调度线程取得执行权、由主线程在关闭时释放，这个连接只用来占锁，允许跨线程关闭
        lock = sqlite3.connect(self.path.with_name("executor.sqlite3"), timeout=0, check_same_thread=False)
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            lock.close()
            raise RuntimeError("已有终端调度器正在运行") from None
        self.leader = lock
        with self._connect() as conn:
            for row in conn.execute("SELECT run_id, task FROM runs WHERE status='RUNNING'"):
                self._log(conn, row["task"], "QUEUED", "服务重启，任务已重新排队", row["run_id"])
            conn.execute("UPDATE runs SET status='QUEUED', started_at=NULL WHERE status='RUNNING'")
            for row in conn.execute(
                "SELECT run_id, task FROM runs WHERE status='FAILED' AND slot LIKE 'sync:%' "
                "AND instr(coalesce(result,''), 'database is locked') > 0"
            ):
                self._log(conn, row["task"], "QUEUED", "锁冲突补偿恢复，任务已重新排队", row["run_id"])
            conn.execute(
                "UPDATE runs SET status='QUEUED', started_at=NULL, finished_at=NULL, result=NULL "
                "WHERE status='FAILED' AND slot LIKE 'sync:%' "
                "AND instr(coalesce(result,''), 'database is locked') > 0"
            )

    def _release_leader(self):
        if self.leader is not None:
            self.leader.close()
            self.leader = None

    def start(self):
        """常驻模式（网页服务内）：后台线程每 5 秒检查一次到期任务。

        执行权被别的进程占着（系统定时任务正在跑一轮）时不报错：本进程先只读队列、照常响应页面，
        对方结束后自动接手调度。
        """
        if self.thread is not None:
            return
        self._mode = "service"
        self._try_lead()
        self.thread = threading.Thread(target=self._dispatch, name="terminal-dispatch")
        self.thread.start()

    def _try_lead(self) -> bool:
        """取得执行权；已被占用时返回 False。"""
        if self.leader is not None:
            return True
        try:
            self._acquire_leader()
        except RuntimeError:
            return False
        self._invalidate_caches()
        return True

    def executor_state(self) -> str:
        """谁在执行任务：self 本进程；external 别的进程（本进程让路）；none 没有常驻调度在跑。"""
        if self.leader is not None:
            return "self"
        return "external" if self.thread is not None and self.thread.is_alive() else "none"

    def close(self):
        self.stopping.set()
        self.wake.set()
        if self.thread:
            self.thread.join()
        self._release_leader()

    def set_enabled(self, task, enabled):
        if task == "__automatic__" and enabled:
            self.scheduled = True
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE settings SET enabled=? WHERE task=?", (enabled, task))
            name = TASKS[task][0] if task in TASKS else "自动调度总开关"
            self._log(conn, task, "CONFIGURED", f"{name}已{'开启' if enabled else '关闭'}")
            if not enabled:
                pending = conn.execute(
                    "SELECT run_id,task FROM runs WHERE (?='__automatic__' OR task=?) "
                    "AND trigger='scheduled' AND status='QUEUED'", (task, task),
                ).fetchall()
                for row in pending:
                    conn.execute("UPDATE runs SET status='CANCELLED',finished_at=?,result=? WHERE run_id=?",
                                 (utc_now(), json.dumps({"message": "定时任务已停用"}, ensure_ascii=False), row["run_id"]))
                    self._log(conn, row["task"], "CANCELLED", f"{TASKS[row['task']][0]}：定时任务已停用", row["run_id"])
                self._advance_chains(conn)  # 被取消的排队任务可能正是某条任务链在等的那一步
        self.wake.set()

    def submit(self, task, slot=None):
        return self.submit_with_status(task, slot)[0]

    def submit_with_status(self, task, slot=None, *, target_ticker=None):
        if task not in TASKS:
            raise ValueError("未知任务")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            run_id, status = self._enqueue(conn, task, slot, target_ticker=target_ticker)
        if status == "QUEUED":  # 槽位已登记（返回 None）时不唤醒，否则调度循环会不停空转
            self.wake.set()
        return run_id, status

    def _enqueue(self, conn, task, slot=None, note="", *, target_ticker=None):
        if target_ticker:
            prefix = f"manual:{target_ticker}:"
            active = conn.execute(
                "SELECT run_id,status FROM runs WHERE task=? AND status IN ('QUEUED','RUNNING') "
                "AND (slot=? OR substr(slot,1,?)=?) ORDER BY rowid LIMIT 1",
                (task, target_ticker, len(prefix), prefix),
            ).fetchone()
            if active:
                return active["run_id"], active["status"]
        elif slot:
            enabled = conn.execute("SELECT min(enabled) FROM settings WHERE task IN (?, '__automatic__')", (task,)).fetchone()[0]
            existing = conn.execute("SELECT 1 FROM runs WHERE task=? AND slot=?", (task, slot)).fetchone()
            if existing or not enabled:
                return None, None
        else:
            active = conn.execute("SELECT run_id,status FROM runs WHERE task=? AND status IN ('QUEUED','RUNNING') "
                                  "ORDER BY rowid LIMIT 1", (task,)).fetchone()
            if active:
                return active["run_id"], active["status"]
        run_id = uuid.uuid4().hex
        trigger = "scheduled" if slot else "manual"
        if target_ticker:
            slot = f"{prefix}{run_id}"
        conn.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,NULL,NULL,NULL)", (
            run_id, task, slot, trigger, "QUEUED", utc_now(),
        ))
        self._log(conn, task, "QUEUED", f"{TASKS[task][0]}：{'定时' if trigger == 'scheduled' else '手动'}排队{note}", run_id)
        return run_id, "QUEUED"

    def _db_state_sig(self) -> Tuple[int, int]:
        try:
            db_ns = self.path.stat().st_mtime_ns
        except OSError:
            db_ns = 0
        try:
            wal_ns = self.path.with_name(self.path.name + "-wal").stat().st_mtime_ns
        except OSError:
            wal_ns = 0
        return (db_ns ^ wal_ns, self._archive_version)

    def _invalidate_caches(self, *, archive_changed: bool = False) -> None:
        if archive_changed:
            self._archive_version += 1
            self._archives_cache = None
            self._recon_cache.clear()
        self._snapshot_cache = None

    def _prune_oversized_run_results(self) -> None:
        """一次性瘦身历史 runs 表中冗余嵌入全量数组的超大 JSON，压缩 /api/terminal/tasks 载荷."""
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT run_id, task, result FROM runs "
                    "WHERE task != 'FINANCE_CALC' AND length(coalesce(result, '')) > 32768"
                ).fetchall()
        except sqlite3.Error:
            return
        if not rows:
            return
        updates = []
        for r in rows:
            try:
                res = json.loads(r["result"])
                if not isinstance(res, dict):
                    continue
                if isinstance(res.get("items"), list) and len(res["items"]) > 30:
                    res["items_total_count"] = len(res["items"])
                    res["items"] = res["items"][:30]
                if isinstance(res.get("unmapped_symbols"), list) and len(res["unmapped_symbols"]) > 30:
                    res["unmapped_count"] = len(res["unmapped_symbols"])
                    res["unmapped_symbols"] = res["unmapped_symbols"][:30]
                if isinstance(res.get("trend_inputs"), dict) and len(res["trend_inputs"]) > 20:
                    ti = res["trend_inputs"]
                    res["trend_inputs_count"] = len(ti)
                    res["trend_inputs"] = {k: ti[k] for k in list(ti.keys())[:20]}
                updates.append((json.dumps(res, ensure_ascii=False), r["run_id"]))
            except Exception:
                continue
        if updates:
            try:
                with self._connect() as conn:
                    conn.executemany("UPDATE runs SET result=? WHERE run_id=?", updates)
            except sqlite3.Error:
                pass

    def snapshot(self):
        sig = self._db_state_sig()
        now_m = time.monotonic()
        if self._snapshot_cache and self._snapshot_cache[0] == sig[0] and (now_m - self._snapshot_cache[1]) < 2.0:
            return self._snapshot_cache[2]
        with self._connect() as conn:
            settings = {row["task"]: bool(row["enabled"]) for row in conn.execute("SELECT * FROM settings")}
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY (status IN ('QUEUED','RUNNING')) DESC, "
                "created_at DESC, rowid DESC LIMIT 40"
            ).fetchall()
            chains = self._chain_views(conn)
        runs = [dict(row, result=json.loads(row["result"]) if row["result"] else None) for row in rows]
        snap = {
            "scheduled": self.scheduled and bool(settings["__automatic__"]) and self.thread is not None and self.thread.is_alive(),
            "automatic_enabled": self.scheduled and bool(settings["__automatic__"]),
            "automatic_available": self.scheduled,
            "executor": self.executor_state(),
            "groups": [{"id": g.id, "label": g.label, "hint": g.hint} for g in TASK_REGISTRY.groups],
            "tasks": [dict(task.public(), enabled=settings.get(task.id, True)) for task in TASK_REGISTRY.tasks],
            "chains": chains,
            "runs": runs,
        }
        self._snapshot_cache = (sig[0], now_m, snap)
        return snap

    def news(self):
        """展示已归档标题与时间，结合事件雷达提炼结果提供商业影响与实体标注。"""
        items = []
        radar_db = project_path("data/ledger/event_radar.sqlite3")
        radar_map = RadarDatabaseManager(str(radar_db)).get_events_map_by_title()

        for item, records in self._archived_records("OFFICIAL_NEWS"):
            source = next(iter(item.get("artifacts", [])), {}).get("origin_url", "")
            origin = load_news_source_registry().resolve(source)  # 发布方名称与来源类别以来源登记表为准
            for record in records:
                t = record.get("title")
                if t:
                    clean_t = re.sub(r"\s+", " ", t).strip()
                    distilled = radar_map.get(clean_t) or radar_map.get(clean_t.lower()) or radar_map.get(t) or {}
                    ent = distilled.get("involved_entities")
                    parsed_ent = []
                    if ent:
                        try:
                            parsed_ent = json.loads(ent) if isinstance(ent, str) else ent
                        except Exception:
                            parsed_ent = [x.strip() for x in str(ent).split(",") if x.strip()]
                    items.append({
                        "title": clean_t,
                        "published_at": record.get("pubDate") or record.get("published") or record.get("updated"),
                        "source": source,
                        "source_publisher": origin.publisher,
                        "source_kind_zh": origin.kind.label,
                        "verification_status": distilled.get("verification_status") or "Pending_Verification",
                        "severity": distilled.get("severity_level") or "P3",
                        "category": distilled.get("category"),
                        "category_zh": EVENT_CATEGORY_ZH.get(distilled.get("category") or "", ""),
                        "involved_entities": parsed_ent,
                        "micro_physical_impact": distilled.get("micro_physical_impact"),
                        "is_distilled": bool(distilled),
                    })
        return items

    def _enqueue_due(self, now_utc):
        """按给定时刻补登到期任务与跨时段补偿任务（已登记的槽位自动跳过）。"""
        done = self._close_days_done()
        for task, slot in (*due_slots(now_utc), *catchup_daily_slots(now_utc)):
            if task in done and slot.split("@", 1)[0] in done[task]:
                continue  # 收盘后流水线该交易日已成功，不再每个整点空跑
            if task in self.handlers:
                self.submit(task, slot)

    def _close_days_done(self):
        """收盘后流水线已成功的交易日（槽位为“交易日@当地整点”）：{任务: {交易日}}。"""
        done = {"US_CLOSE": set(), "JP_CLOSE": set()}
        with self._connect() as conn:
            for row in conn.execute("SELECT task, slot FROM runs WHERE task IN ('US_CLOSE','JP_CLOSE') AND status='SUCCESS'"):
                done[row["task"]].add(str(row["slot"] or "").split("@", 1)[0])
        return done

    def _tick(self, pool, active, *, enqueue_due=True):
        """一轮调度：先补登到期任务，再在空闲工位（最多 3 个）上启动排队任务。active 原地更新。"""
        for task in [t for t, f in active.items() if f is not None and f.done()]:
            del active[task]
        if enqueue_due and self.scheduled:
            self._enqueue_due(datetime.now(timezone.utc))
        launched = []
        with self._connect() as conn:
            queued = conn.execute("SELECT * FROM runs WHERE status='QUEUED' ORDER BY rowid").fetchall()
            for run in queued:
                if len(active) >= 3 or self.stopping.is_set():
                    break
                if run["task"] in active:
                    continue
                claimed = conn.execute(
                    "UPDATE runs SET status='RUNNING', started_at=? WHERE run_id=? AND status='QUEUED'",
                    (utc_now(), run["run_id"]),
                )
                if not claimed.rowcount:
                    continue
                self._log(conn, run["task"], "RUNNING", f"{TASKS[run['task']][0]}：开始执行", run["run_id"])
                launched.append(dict(run))
                active[run["task"]] = None
        for run in launched:
            self._notify(run["run_id"], run["task"], "RUNNING", {})
            active[run["task"]] = pool.submit(self._run, run)
        self._beat()

    def _beat(self, *, force=False):
        """心跳：每轮调度记录一次（60 秒节流），供健康页判断调度是否仍在工作。"""
        now = time.monotonic()
        if not force and now - self._last_beat < HEARTBEAT_INTERVAL_SECONDS:
            return
        self._last_beat = now
        with self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO heartbeat VALUES (?,?,?)", (self._mode, utc_now(), os.getpid()))

    def recent_failures(self, hours=24, now_utc=None):
        """最近若干小时内失败或受阻的运行（新的在前），供定时任务状态查询显示。"""
        since = ((now_utc or datetime.now(timezone.utc)) - timedelta(hours=hours)).isoformat(timespec="seconds")
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT task, slot, status, finished_at, result FROM runs WHERE status IN "
                f"({','.join('?' * len(FAILED_RUN_STATUSES))}) AND finished_at >= ? ORDER BY finished_at DESC",
                (*FAILED_RUN_STATUSES, since),
            ).fetchall()
        return [{"task": r["task"], "slot": r["slot"], "status": r["status"], "finished_at": r["finished_at"],
                 "message": (json.loads(r["result"]) if r["result"] else {}).get("message", "")} for r in rows]

    def heartbeat_status(self, now_utc=None):
        """最近一次调度心跳（常驻服务或系统定时任务中较新者）与是否超时。"""
        now_utc = now_utc or datetime.now(timezone.utc)
        with self._connect() as conn:
            row = conn.execute("SELECT mode, beat_at, pid FROM heartbeat ORDER BY beat_at DESC LIMIT 1").fetchone()
        if row is None:
            return {"last_beat_at": None, "mode": None, "age_minutes": None, "stale": True}
        age = (now_utc - datetime.fromisoformat(row["beat_at"])).total_seconds() / 60.0
        return {
            "last_beat_at": row["beat_at"],
            "mode": row["mode"],
            "age_minutes": round(age, 1),
            "stale": age > HEARTBEAT_STALE_MINUTES,
        }

    def _dispatch(self):
        active = {}
        watched = None  # 让路期间上次看到的队列状态，用来发现对方进程的进展
        try:
            with ThreadPoolExecutor(max_workers=3, thread_name_prefix="terminal-job") as pool:
                while not self.stopping.is_set():
                    self.wake.clear()
                    try:
                        if self._try_lead():
                            self._tick(pool, active)
                        else:
                            watched = self._follow(watched)
                    except Exception:
                        logging.getLogger(__name__).exception("调度器轮询捕获异常，保留调度线程并等待下一周期")
                    self.wake.wait(5)
        except BaseException:
            # 线程若因未捕获异常退出，定时任务会静默停止：必须落盘留痕
            logging.getLogger(__name__).critical("调度线程异常退出，定时任务停止，直至服务重启", exc_info=True)
            raise

    def _follow(self, watched):
        """让路期间：别的进程在执行任务，本进程只把运行状态的变化转告页面（供页面刷新），不启动任何任务。"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT run_id, task, status, result FROM runs ORDER BY rowid DESC LIMIT 40"
            ).fetchall()
        current = {row["run_id"]: row["status"] for row in rows}
        if watched is not None:
            for row in rows:
                if watched.get(row["run_id"]) != row["status"]:
                    self._invalidate_caches(archive_changed=row["status"] not in ("QUEUED", "RUNNING"))
                    self._notify(row["run_id"], row["task"], row["status"], json.loads(row["result"]) if row["result"] else {})
        return current

    def run_cycle(self, max_seconds=CYCLE_MAX_SECONDS):
        """一次性模式（系统定时任务调用）：补登当前到期与补偿任务，执行到队列清空后返回摘要。

        与常驻调度共用执行器锁：网页服务正在运行时由服务负责，本次直接跳过。
        只在开始时按当时时刻补登一次，避免跨整点时不断追加新任务；超时后不再启动新任务，
        已在运行的任务跑完再返回，未启动的留在队列由下一次运行接续。
        """
        try:
            self._acquire_leader()
        except RuntimeError:
            return {"status": "SKIPPED", "message": "终端服务正在运行，由其调度器负责本轮任务", "runs": []}
        self._mode = "cycle"
        started_at = utc_now()
        deadline = time.monotonic() + max_seconds
        active = {}
        try:
            self._beat(force=True)
            if self.scheduled:
                self._enqueue_due(datetime.now(timezone.utc))
            with ThreadPoolExecutor(max_workers=3, thread_name_prefix="terminal-job") as pool:
                while True:
                    self.wake.clear()
                    if time.monotonic() > deadline:
                        self.stopping.set()
                    self._tick(pool, active, enqueue_due=False)
                    running = [f for f in active.values() if f is not None and not f.done()]
                    with self._connect() as conn:
                        queued = conn.execute("SELECT count(*) FROM runs WHERE status='QUEUED'").fetchone()[0]
                    if not running and (not queued or self.stopping.is_set()):
                        break
                    self.wake.wait(5)
            self._beat(force=True)
        finally:
            self._release_leader()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT task, slot, status, result FROM runs WHERE coalesce(started_at, created_at) >= ? ORDER BY rowid",
                (started_at,),
            ).fetchall()
        runs = [{"task": r["task"], "slot": r["slot"], "status": r["status"],
                 "message": (json.loads(r["result"]) if r["result"] else {}).get("message", "")} for r in rows]
        return summarize_cycle(runs)

    def _run(self, run):
        try:
            status, result = self.handlers[run["task"]](run)
        except Exception as exc:
            status, result = "FAILED", {"message": str(exc)}
        with self._connect() as conn:
            if run["task"] in ("US_DAILY", "JP_DAILY") and "session_date" in result:
                market = run["task"][:2]
                if result["next_market_cursor"]:
                    conn.execute("INSERT OR REPLACE INTO market_cursor VALUES (?,?)",
                                 (market, result["next_market_cursor"]))
                existing_sums = {
                    r["symbol"]: r["result"]
                    for r in conn.execute("SELECT symbol, result FROM market_archive WHERE market=?", (market,)).fetchall()
                }
                to_write = []
                for item in result["items"]:
                    if item["status"] != "collected" or not item.get("record_count", 0):
                        continue
                    prev_raw = existing_sums.get(item["id"])
                    if not item.get("summary") and prev_raw:
                        try:
                            prev_obj = json.loads(prev_raw)
                            if prev_obj.get("summary") and prev_obj.get("result_sha256") == item.get("result_sha256"):
                                continue  # _execute_market_daily 已持久化带 summary 的完整记录，避免覆盖清除摘要
                        except ValueError:
                            pass
                    to_write.append((market, item["id"], json.dumps(item, ensure_ascii=False)))
                if to_write:
                    conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", to_write)
                    self._invalidate_caches(archive_changed=True)
            stored_result = result
            if isinstance(result, dict) and run["task"] != "FINANCE_CALC":
                stored_result = dict(result)
                if isinstance(stored_result.get("items"), list) and len(stored_result["items"]) > 30:
                    stored_result["items_total_count"] = len(stored_result["items"])
                    stored_result["items"] = stored_result["items"][:30]
                if isinstance(stored_result.get("unmapped_symbols"), list) and len(stored_result["unmapped_symbols"]) > 30:
                    stored_result["unmapped_count"] = len(stored_result["unmapped_symbols"])
                    stored_result["unmapped_symbols"] = stored_result["unmapped_symbols"][:30]
            conn.execute("UPDATE runs SET status=?, finished_at=?, result=? WHERE run_id=?",
                         (status, utc_now(), json.dumps(stored_result, ensure_ascii=False), run["run_id"]))
            self._log(conn, run["task"], status, f"{TASKS[run['task']][0]}：{result.get('message', status)}", run["run_id"])
            self._advance_chains(conn)  # 这项任务若是某条任务链当前阶段的最后一步，下一阶段随即排队
            self._invalidate_caches()
        self._notify(run["run_id"], run["task"], status, stored_result)
        self.wake.set()

    def _collect_jobs(self, run_id, jobs, sources, *, stop_on_limit=False):
        with self._connect() as conn:
            saved = {row["job_id"]: json.loads(row["result"]) for row in conn.execute(
                "SELECT job_id, result FROM checkpoints WHERE run_id=?", (run_id,),
            )}
        results = []
        with closing(Archive()) as archive:
            for job in jobs:
                result = saved.get(job["id"])
                if result:
                    # 重启后先核对已归档结果与原始响应摘要。
                    references = [(result["result_path"], result["result_sha256"])]
                    references.extend((item["source_path"], item["sha256"]) for item in result["artifacts"])
                    try:
                        reusable = all(sha256(project_path(path).read_bytes()).hexdigest() == digest
                                       for path, digest in references)
                    except (OSError, ValueError):
                        reusable = False
                    if not reusable:
                        raise ValueError(f"{job['id']} 的断点归档摘要不匹配")
                else:
                    result, = run_plan(
                        {"schema_version": "1.0.0", "jobs": [job]}, archive, sources, refresh=True,
                    )
                    if result["status"] == "collected" and result.get("record_count", 0):
                        with self._connect() as conn:
                            conn.execute("INSERT INTO checkpoints VALUES (?,?,?)",
                                         (run_id, job["id"], json.dumps(result, ensure_ascii=False)))
                results.append(result)
                with self._connect() as conn:
                    task_row = conn.execute("SELECT task FROM runs WHERE run_id=?", (run_id,)).fetchone()
                    if task_row:
                        outcome = ("恢复归档" if saved.get(job["id"]) else {
                            "collected": "已归档", "quota_exhausted": "额度用尽",
                            "rate_limited": "受上游限流", "browser_required": "来源不可自动调用",
                        }.get(result["status"], "来源未完成"))
                        message = (f"{job['id']} · {outcome}"
                                   f" · {result.get('record_count', 0)} 条 · "
                                   f"{result.get('message') or result.get('result_path') or ''}")
                        self._log(conn, task_row["task"], "SUCCESS" if result["status"] == "collected" else "BLOCKED",
                                  message, run_id)
                if stop_on_limit and result["status"] in {"quota_exhausted", "rate_limited", "browser_required"}:
                    break
        return results

    def _execute(self, run):
        task = run["task"]
        if task == "QUOTE_COLLECT":
            return self._execute_quote_collect(run)
        if task == "FULL_UNIVERSE_COLLECT":
            return self._execute_full_universe_collect(run)
        if task in ("US_CLOSE", "JP_CLOSE"):
            return self._execute_market_close(run)
        if task == "LOCAL_AUDIT":
            status, result = self.audit()
            archives = self.market_archives()
            for market, name in (("US", "美股"), ("JP", "日股")):
                count = sum(row["market"] == market for row in archives)
                self._record_item(run, "SUCCESS", f"{name}日线归档目录核对：{count} 个标的")
            result = {**result, "daily_archive_coverage": archives,
                      "message": f"{result['message']}；日线归档目录纳入 {len(archives)} 个标的"}
            return status, result
        if task == "STOCK_SCREENING":
            return self._execute_stock_screening(run)
        if task == "OFFICIAL_NEWS":
            return self._execute_official_news(run)
        if task == "INDICATOR_UPDATE":
            return self._execute_indicator_update(run)
        if task == "FINANCE_CALC":
            return self._execute_finance_calc(run)
        if task == "STOCK_DOSSIER_COLLECT":
            return self._execute_stock_dossier_collect(run)
        if task == "INCREMENTAL_COLLECT":
            return self._execute_incremental_collect(run)
        if task in ("US_BRIEFING", "JP_BRIEFING"):
            # 手动补跑：日报输入缺失时按当日快照生成（与收盘后流水线同一入口）
            from financial_reporting.watersource_terminal_service import WatersourceTerminalService
            from scripts.daily_briefing_input import publish_daily_briefing

            market = task[:2]
            day = run["slot"] or ExchangeCalendarEngine.resolve_target_trading_day(market).isoformat()
            try:
                result = publish_daily_briefing(market, day, svc=WatersourceTerminalService(), data_dir=PROJECT_ROOT / "data")
            except (OSError, ValueError, RuntimeError) as error:
                return "BLOCKED", {"message": str(error), "report_date": day}
            return result["status"], {**result, "report_date": day,
                                       "message": f"{market} {day} 日报推荐 {len(result['cards'])} 只、入账 {result['ledger_entries']} 条"}
        return self._execute_market_daily(run)

