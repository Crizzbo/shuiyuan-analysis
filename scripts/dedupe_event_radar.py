# -*- coding: utf-8 -*-
"""清理事件雷达数据库里的重复新闻（同一来源、同一发布时间、规范化标题相同）。

默认只列出将删除的记录，不改数据库；加 --apply 才删除。每组保留一条：
有核验凭据的优先，其次有文章链接的（另一条只有 feed 地址），再其次先采到的。
保留的那条只有 feed 地址、被删的那条有文章链接时，把文章链接补到保留的那条上。
识别规则见 financial_core/engines/event_radar/event_dedupe.py。

用法：
    python scripts/dedupe_event_radar.py                 # 只看
    python scripts/dedupe_event_radar.py --apply         # 删除
    python scripts/dedupe_event_radar.py --db 路径.sqlite3
"""

from __future__ import annotations

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.event_radar.event_dedupe import (  # noqa: E402
    is_article_url,
    split_duplicate_rows,
    title_time_key,
)

DEFAULT_DB = ROOT / "data" / "ledger" / "event_radar.sqlite3"


def plan_dedupe(conn: sqlite3.Connection) -> List[Tuple[Dict[str, Any], List[Dict[str, Any]], str]]:
    """[(保留的行, 要删的行, 保留行要补上的文章链接或空串)]。"""
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT * FROM radar_events")]
    kept, dropped = split_duplicate_rows(rows)
    by_key: Dict[Any, Dict[str, Any]] = {}
    for row in kept:
        key = title_time_key(row.get("title"), row.get("published_at"), row.get("source_name"))
        if key is not None:
            by_key[key] = row
    groups: Dict[str, Tuple[Dict[str, Any], List[Dict[str, Any]]]] = {}
    for row in dropped:
        keep = by_key[title_time_key(row.get("title"), row.get("published_at"), row.get("source_name"))]
        groups.setdefault(keep["event_id"], (keep, []))[1].append(row)
    plan = []
    for keep, drops in groups.values():
        new_url = ""
        if not is_article_url(keep.get("url"), keep.get("source_name")):
            new_url = next((str(d["url"]).strip() for d in drops if is_article_url(d.get("url"), d.get("source_name"))), "")
        plan.append((keep, drops, new_url))
    return plan


def apply_plan(conn: sqlite3.Connection, plan) -> int:
    deleted = 0
    with conn:
        for keep, drops, new_url in plan:
            if new_url:
                conn.execute("UPDATE radar_events SET url = ? WHERE event_id = ?", (new_url, keep["event_id"]))
            for row in drops:
                deleted += conn.execute("DELETE FROM radar_events WHERE event_id = ?", (row["event_id"],)).rowcount
    return deleted


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="清理事件雷达数据库里的重复新闻（默认只列出，不删除）")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="事件雷达数据库路径")
    parser.add_argument("--apply", action="store_true", help="真的删除重复记录")
    args = parser.parse_args(argv)
    if not args.db.is_file():
        print(f"数据库不存在：{args.db}")
        return 1
    with closing(sqlite3.connect(args.db)) as conn:
        plan = plan_dedupe(conn)
        total = sum(len(drops) for _, drops, _ in plan)
        for keep, drops, new_url in plan:
            print(f"保留 {keep['event_id']}  {keep.get('published_at')}  {keep.get('title')}")
            for row in drops:
                print(f"  删除 {row['event_id']}  链接 {row.get('url') or '（无）'}")
            if new_url:
                print(f"  补链接 {new_url}")
        if not args.apply:
            print(f"共 {len(plan)} 组、{total} 条重复；未改动数据库，加 --apply 删除")
            return 0
        deleted = apply_plan(conn, plan)
        print(f"已删除 {deleted} 条重复记录（{len(plan)} 组）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
