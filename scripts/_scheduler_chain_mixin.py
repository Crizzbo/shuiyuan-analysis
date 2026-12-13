# -*- coding: utf-8 -*-
"""任务链：把任务清单里的几项任务按阶段先后执行（定义见 config/scheduler_tasks.json 的 chains）。

任务链自己不执行任何采集或计算，只决定“哪几项任务什么时候排队”：
- 开始时登记全部步骤，只把第一阶段的任务排进队列；
- 某项任务结束（成功、失败、被取消都算结束）时，所在阶段若已全部结束，就把下一阶段排进队列；
- 最后一个阶段结束时记下整条链的结果：全部成功为“成功”，否则为“部分完成”。
每一步的状态、起止时间与说明都取自该任务自己的执行记录（runs 表），任务链不另存一份。
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List

from scripts._scheduler_config import TASK_REGISTRY, TASKS, utc_now

ACTIVE = ("QUEUED", "RUNNING")
CHAIN_NAMES = {chain.id: chain.name for chain in TASK_REGISTRY.chains}

CHAIN_SCHEMA = """
    CREATE TABLE IF NOT EXISTS chain_runs (
        chain_run_id TEXT PRIMARY KEY, chain TEXT NOT NULL, status TEXT NOT NULL,
        stage INTEGER NOT NULL, created_at TEXT NOT NULL, finished_at TEXT
    );
    CREATE TABLE IF NOT EXISTS chain_steps (
        chain_run_id TEXT NOT NULL, stage INTEGER NOT NULL, task TEXT NOT NULL, run_id TEXT,
        PRIMARY KEY(chain_run_id, task)
    );
"""


class _SchedulerChainMixin:
    def start_chain(self, chain_id: str) -> Dict[str, Any]:
        """开始一条任务链；同一条链还没结束时不重复开始，返回正在执行的那一次。"""
        chain = TASK_REGISTRY.chain(chain_id)
        if chain is None:
            raise ValueError("未知任务链")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            active = conn.execute(
                "SELECT chain_run_id FROM chain_runs WHERE chain=? AND finished_at IS NULL", (chain.id,),
            ).fetchone()
            if active:
                return {"chain_run_id": active["chain_run_id"], "chain": chain.id, "started": False}
            chain_run_id = uuid.uuid4().hex
            conn.execute("INSERT INTO chain_runs VALUES (?,?,'RUNNING',0,?,NULL)", (chain_run_id, chain.id, utc_now()))
            conn.executemany(
                "INSERT INTO chain_steps VALUES (?,?,?,NULL)",
                [(chain_run_id, index, task) for index, stage in enumerate(chain.stages) for task in stage.tasks],
            )
            steps = sum(len(stage.tasks) for stage in chain.stages)
            self._log(conn, chain.id, "SUBMITTED", f"{chain.name}：开始，共 {len(chain.stages)} 个阶段 {steps} 步", chain_run_id)
            self._enqueue_stage(conn, chain_run_id, chain.id, 0)
        self._invalidate_caches()
        self.wake.set()
        return {"chain_run_id": chain_run_id, "chain": chain.id, "started": True}

    def cancel_chain(self, chain_run_id: str) -> bool:
        """停止一条任务链：还在排队的步骤取消，后面的阶段不再开始；已经在执行的步骤会跑完。"""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT chain FROM chain_runs WHERE chain_run_id=? AND finished_at IS NULL", (chain_run_id,),
            ).fetchone()
            if row is None:
                return False
            name = CHAIN_NAMES.get(row["chain"], row["chain"])
            queued = conn.execute(
                "SELECT r.run_id, r.task FROM chain_steps s JOIN runs r ON r.run_id=s.run_id "
                "WHERE s.chain_run_id=? AND r.status='QUEUED' AND r.trigger='manual'", (chain_run_id,),
            ).fetchall()
            for run in queued:
                conn.execute("UPDATE runs SET status='CANCELLED', finished_at=?, result=? WHERE run_id=?",
                             (utc_now(), json.dumps({"message": f"{name}已停止"}, ensure_ascii=False), run["run_id"]))
                self._log(conn, run["task"], "CANCELLED", f"{TASKS[run['task']][0]}：{name}已停止，取消排队", run["run_id"])
            conn.execute("UPDATE chain_runs SET status='CANCELLED', finished_at=? WHERE chain_run_id=?", (utc_now(), chain_run_id))
            self._log(conn, row["chain"], "CANCELLED", f"{name}：已停止，取消 {len(queued)} 个排队中的步骤", chain_run_id)
        self._invalidate_caches()
        return True

    def _enqueue_stage(self, conn, chain_run_id: str, chain_id: str, stage: int) -> None:
        """把一个阶段的任务排进队列；某项任务已在排队或执行时沿用那一次，不重复排。"""
        note = f" · {CHAIN_NAMES.get(chain_id, chain_id)}"
        tasks = [row["task"] for row in conn.execute(
            "SELECT task FROM chain_steps WHERE chain_run_id=? AND stage=? ORDER BY rowid", (chain_run_id, stage),
        )]
        for task in tasks:
            if task not in TASKS:
                continue  # 开始之后任务清单改过：这一步留作未执行
            run_id, _status = self._enqueue(conn, task, note=note)
            conn.execute("UPDATE chain_steps SET run_id=? WHERE chain_run_id=? AND task=?", (run_id, chain_run_id, task))

    def _advance_chains(self, conn) -> None:
        """有任务结束或被取消后调用（与那次状态变更在同一事务里）：推进所在阶段已全部结束的任务链。"""
        for row in conn.execute("SELECT * FROM chain_runs WHERE finished_at IS NULL").fetchall():
            chain_run_id, stage = row["chain_run_id"], row["stage"]
            last_stage = conn.execute("SELECT max(stage) FROM chain_steps WHERE chain_run_id=?", (chain_run_id,)).fetchone()[0]
            while True:
                busy = conn.execute(
                    "SELECT count(*) FROM chain_steps s JOIN runs r ON r.run_id=s.run_id "
                    "WHERE s.chain_run_id=? AND s.stage=? AND r.status IN (?,?)", (chain_run_id, stage, *ACTIVE),
                ).fetchone()[0]
                if busy:
                    break
                if stage >= last_stage:
                    statuses = [r["status"] for r in conn.execute(
                        "SELECT r.status FROM chain_steps s LEFT JOIN runs r ON r.run_id=s.run_id WHERE s.chain_run_id=?",
                        (chain_run_id,),
                    )]
                    done = sum(status == "SUCCESS" for status in statuses)
                    status = "SUCCESS" if done == len(statuses) else "PARTIAL_SUCCESS"
                    conn.execute("UPDATE chain_runs SET status=?, finished_at=? WHERE chain_run_id=?", (status, utc_now(), chain_run_id))
                    name = CHAIN_NAMES.get(row["chain"], row["chain"])
                    self._log(conn, row["chain"], status, f"{name}：结束，{done}/{len(statuses)} 步成功", chain_run_id)
                    break
                stage += 1
                conn.execute("UPDATE chain_runs SET stage=? WHERE chain_run_id=?", (stage, chain_run_id))
                self._enqueue_stage(conn, chain_run_id, row["chain"], stage)

    def _chain_views(self, conn) -> List[Dict[str, Any]]:
        """给页面的任务链清单：定义取自任务清单，最近一次执行的每一步取自该任务的执行记录。"""
        views = []
        for chain in TASK_REGISTRY.chains:
            row = conn.execute(
                "SELECT * FROM chain_runs WHERE chain=? ORDER BY created_at DESC, rowid DESC LIMIT 1", (chain.id,),
            ).fetchone()
            latest = None
            if row is not None:
                idle = "WAITING" if row["finished_at"] is None else "SKIPPED"  # 还没轮到 / 链已结束而这一步没有执行
                steps = conn.execute(
                    "SELECT s.stage, s.task, s.run_id, r.status, r.started_at, r.finished_at, r.result "
                    "FROM chain_steps s LEFT JOIN runs r ON r.run_id=s.run_id WHERE s.chain_run_id=? ORDER BY s.rowid",
                    (row["chain_run_id"],),
                ).fetchall()
                latest = {
                    "chain_run_id": row["chain_run_id"], "status": row["status"], "stage": row["stage"],
                    "created_at": row["created_at"], "finished_at": row["finished_at"],
                    "steps": [{
                        "stage": step["stage"], "task": step["task"], "run_id": step["run_id"],
                        "status": step["status"] or idle, "started_at": step["started_at"], "finished_at": step["finished_at"],
                        "message": str((json.loads(step["result"]) if step["result"] else {}).get("message") or ""),
                    } for step in steps],
                }
            views.append({**chain.public(), "latest_run": latest})
        return views
