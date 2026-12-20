# -*- coding: utf-8 -*-
"""把 SEC 最新公司名单里新上市、改了代码的公司补进本地名册；不发请求，只读浏览器存下来的名单。

用法：python scripts/merge_sec_company_list.py data/browser-search/sec-company-list-20261217.json [--apply]
不加 --apply 只列出会补哪些。

规则：
- 每家公司（CIK）只看它在 SEC 名单里排最前的主代码，且已在主要交易所挂牌；权证、优先股、票据、场外代码、
  还没有交易所的申报公司都不补；
- 只增不删：改了代码的公司，旧代码保留（历史行情与研究都挂在旧代码上），新代码排在旧代码之前，成为主代码；
- 名册的先后就是公司规模名次，新代码的位置取 SEC 名单里前后邻居在本地的中间位置。
名单文件附带本次补进公司的官方行业代码，只登记到它们的主代码上，原有代码的行业不受影响
（行业登记底账不入库，没有时跳过）。
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import median
import sys
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_ingestion.core import project_path  # noqa: E402

COMPANY_LIST = "data/universe/sec_company_tickers.json"
INDUSTRY_LEDGER = "data/universe/sec_sic_registry.json"
MAIN_EXCHANGES = frozenset({"Nasdaq", "NYSE", "CBOE", "TXSE"})
NEIGHBOURS = 6  # 定位时前后各看几家
KIND_ZH = {"NEW": "新公司", "RENAMED": "改了代码", "NEW_MAIN_CODE": "换了主代码，旧代码仍在 SEC 名单"}


def merge_new_companies(local: List[Dict[str, Any]], sec: List[List[Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """返回（合并后的名册, 新增清单）。sec 每行为 [CIK, 名称, 代码, 交易所]，顺序即 SEC 的规模顺序。"""
    place = {row["ticker"]: i for i, row in enumerate(local)}
    first_place: Dict[int, int] = {}
    for i, row in enumerate(local):
        first_place.setdefault(row["cik_str"], i)
    sec_codes = {row[2] for row in sec}
    still_listed = {row["cik_str"] for row in local if row["ticker"] in sec_codes}

    added, seen = [], set()
    for n, (cik, name, code, exchange) in enumerate(sec):
        if cik in seen:
            continue
        seen.add(cik)
        if code in place or exchange not in MAIN_EXCHANGES:
            continue
        before = [place[r[2]] for r in sec[:n][::-1] if r[2] in place][:NEIGHBOURS]
        after = [place[r[2]] for r in sec[n + 1:] if r[2] in place][:NEIGHBOURS]
        spot = int(median(before + after)) if before or after else len(local)
        old = first_place.get(cik)
        kind = "NEW" if old is None else "NEW_MAIN_CODE" if cik in still_listed else "RENAMED"
        added.append({"cik_str": cik, "ticker": code, "title": name, "kind": kind,
                      "old_code": None if old is None else local[old]["ticker"],
                      "spot": spot if old is None else min(spot, old)})

    merged: List[Dict[str, Any]] = []
    queue = sorted(added, key=lambda a: a["spot"])  # 同一位置按 SEC 的先后
    for i, row in enumerate(local + [None]):
        while queue and queue[0]["spot"] <= i:
            merged.append({k: queue[0][k] for k in ("cik_str", "ticker", "title")})
            queue.pop(0)
        if row is not None:
            merged.append(row)
    return merged, added


def fill_industry_ledger(ledger: Dict[str, Any], sec: List[List[Any]], details: Dict[str, Dict[str, Any]]) -> int:
    """把名单附带的官方行业代码登记到各公司的主代码；已登记的不动。"""
    records, count, seen = ledger["records"], 0, set()
    for cik, _name, code, _exchange in sec:
        info = details.get(str(cik))
        if cik in seen or not info:
            continue
        seen.add(cik)
        if info["sic"] and code not in records:
            records[code] = {"cik": str(cik).zfill(10), **info}
            count += 1
    ledger["count"] = len(records)
    return count


def _replace(path: Path, text: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(text.encode("utf-8"))
    tmp.replace(path)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="把 SEC 最新名单里的新公司补进本地名册")
    parser.add_argument("source", help="项目内的名单文件（相对路径）")
    parser.add_argument("--apply", action="store_true", help="写入名册；不加只预览")
    args = parser.parse_args(argv)

    source = json.loads(project_path(args.source).read_text(encoding="utf-8"))
    list_path = project_path(COMPANY_LIST)
    local = list(json.loads(list_path.read_text(encoding="utf-8")).values())
    merged, added = merge_new_companies(local, source["data"])
    for a in added:
        print(f"{KIND_ZH[a['kind']]}\t{a['ticker']}\t{a['title']}\t{a['old_code'] or ''}\t第 {a['spot'] + 1} 位")
    counts = Counter(KIND_ZH[a["kind"]] for a in added)
    print(f"名册 {len(local)} → {len(merged)}：" + ("，".join(f"{k} {v}" for k, v in counts.items()) or "没有要补的"))

    ledger_path = project_path(INDUSTRY_LEDGER)
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.is_file() else None
    filled = fill_industry_ledger(ledger, source["data"], source["details"]) if ledger else 0
    print(f"行业登记新增 {filled} 条" if ledger else "本地没有行业登记底账，跳过")
    if args.apply and added:
        _replace(list_path, json.dumps({str(i): r for i, r in enumerate(merged)}, ensure_ascii=False, separators=(",", ":")))
    if args.apply and filled:
        ledger["updated_at"] = datetime.now(timezone.utc).isoformat()
        _replace(ledger_path, json.dumps(ledger, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
