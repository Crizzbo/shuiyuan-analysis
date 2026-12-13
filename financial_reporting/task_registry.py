# -*- coding: utf-8 -*-
"""后台任务清单：config/scheduler_tasks.json 的唯一读取入口。

调度器（scripts 层）从这里得到任务名称、排程说明、是否自动、所属分组；
终端服务（本层）从这里把旧接口用过的别名换成正式任务。任务只在配置里定义一次，
代码里不再另写任务名单或别名对照表。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

REGISTRY_PATH = Path(__file__).resolve().parents[1] / "config" / "scheduler_tasks.json"
TRACKS = ("collection", "local")  # 联网采集 / 只用本地资料
_TEXT_FIELDS = ("id", "group", "name", "schedule", "track", "dimension", "dimension_name", "description", "serves_stock_analysis")
_FLAG_FIELDS = ("automatic", "in_start_batch", "needs_ticker")


@dataclass(frozen=True)
class TaskGroup:
    id: str
    label: str
    hint: str


@dataclass(frozen=True)
class TaskDef:
    id: str
    group: str
    name: str
    schedule: str          # 排程的中文说明；到期判定在调度器里
    automatic: bool        # 是否参与自动调度（可在页面上单独停用）
    track: str             # collection 联网采集 / local 只用本地资料
    in_start_batch: bool   # 是否属于“一键开始采集”这一批
    needs_ticker: bool     # 手动执行时是否必须指定股票代码
    dimension: str         # 完成后刷新哪类数据（config/terminal_refresh_domains.json 的键）
    dimension_name: str
    description: str
    serves_stock_analysis: str
    aliases: Tuple[str, ...]

    def public(self) -> Dict[str, Any]:
        """给页面的任务说明（不含运行状态）。"""
        return {
            "id": self.id, "group": self.group, "name": self.name, "schedule": self.schedule, "automatic": self.automatic,
            "track": self.track, "needs_ticker": self.needs_ticker, "dimension": self.dimension,
            "dimension_name": self.dimension_name, "description": self.description,
            "serves_stock_analysis": self.serves_stock_analysis,
        }


@dataclass(frozen=True)
class TaskRegistry:
    version: str
    groups: Tuple[TaskGroup, ...]
    tasks: Tuple[TaskDef, ...]
    by_name: Dict[str, str]  # 正式任务名与全部别名 → 正式任务名

    def resolve(self, name: str) -> Optional[str]:
        """把正式任务名或旧别名换成正式任务名；不认识的返回 None。"""
        return self.by_name.get(str(name or "").strip())

    def get(self, task_id: str) -> TaskDef:
        return next(task for task in self.tasks if task.id == task_id)


def parse_registry(raw: Dict[str, Any]) -> TaskRegistry:
    """把配置解析成任务清单；写错时直接报错，不带病运行。"""
    version = str(raw.get("version") or "")
    if not version:
        raise ValueError("任务清单缺少 version")
    groups = tuple(TaskGroup(str(g.get("id") or ""), str(g.get("label") or ""), str(g.get("hint") or "")) for g in raw.get("groups") or [])
    group_ids = [g.id for g in groups]
    if not groups or any(not g.id or not g.label for g in groups) or len(set(group_ids)) != len(group_ids):
        raise ValueError("任务清单的 groups 必须各有不重复的 id 与 label")
    tasks, by_name = [], {}
    for item in raw.get("tasks") or []:
        missing = [key for key in _TEXT_FIELDS if not isinstance(item.get(key), str) or not item[key]]
        if missing:
            raise ValueError(f"任务 {item.get('id') or '（未命名）'} 缺少：{'、'.join(missing)}")
        if any(not isinstance(item.get(key), bool) for key in _FLAG_FIELDS):
            raise ValueError(f"任务 {item['id']} 的 {'、'.join(_FLAG_FIELDS)} 必须是 true 或 false")
        if item["group"] not in group_ids or item["track"] not in TRACKS:
            raise ValueError(f"任务 {item['id']} 的分组或类别未登记")
        aliases = tuple(item.get("aliases") or ())
        for name in (item["id"], *aliases):
            if not isinstance(name, str) or not name or name in by_name:
                raise ValueError(f"任务名或别名重复、为空：{name!r}")
            by_name[name] = item["id"]
        tasks.append(TaskDef(aliases=aliases, **{key: item[key] for key in (*_TEXT_FIELDS, *_FLAG_FIELDS)}))
    if not tasks:
        raise ValueError("任务清单为空")
    return TaskRegistry(version=version, groups=groups, tasks=tuple(tasks), by_name=by_name)


@lru_cache(maxsize=1)
def load_task_registry() -> TaskRegistry:
    return parse_registry(json.loads(REGISTRY_PATH.read_text(encoding="utf-8")))
