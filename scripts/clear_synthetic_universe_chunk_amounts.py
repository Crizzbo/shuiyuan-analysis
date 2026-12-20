"""清空 data/universe/chunks/ 里按代码哈希推算出来的示例金额，只留代码、名称、市场与登记号.

这 100 个分块（10,000 条）由 scripts/generate_10k_universe_dossiers.py 的旧版生成，营收、现金、负债、
周转天数、估值、护城河与行业都是按代码哈希推出来的（设计书 44 数据-2）。分批采集只用到代码、名称与市场
（finance_tools/governance_and_pipeline/_concurrent_sheets_stream_mixin.load_chunk_universe），
所以清空其余内容不影响采集。行业是按名称关键词或哈希猜的（NVDA 被写成消费品零售），一并清掉。

可重复执行：已清过的分块原样保留。恢复旧内容用 git（本脚本之前的提交）。

用法：python scripts/clear_synthetic_universe_chunk_amounts.py [--dry-run]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
CHUNKS_DIR = ROOT / "data" / "universe" / "chunks"
CONTENT_STATUS = "IDENTITY_ONLY_SYNTHETIC_AMOUNTS_CLEARED"
NOTE = "旧版按代码哈希推算的营收、现金、负债、估值与行业已清空（2026-12-14），只留代码、名称、市场与登记号；财务数据以官方财报采集结果为准"

_REGISTRY_RE = re.compile(r"官方登记代码:\s*([^\s。，,]+)")


def clear_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    if entry.get("content_status") == CONTENT_STATUS:
        return entry
    ov = entry.get("overview") or {}
    registry = ""
    match = _REGISTRY_RE.search(str(ov.get("business_model") or ""))
    if match:
        registry = match.group(1)
    overview = {
        "ticker": ov.get("ticker"),
        "company_name": ov.get("company_name"),
        "market": ov.get("market"),
    }
    if registry:
        overview["registry_code"] = registry
    return {
        "file_name": entry.get("file_name"),
        "current_cloud_id": entry.get("current_cloud_id"),
        "overview": overview,
        "content_status": CONTENT_STATUS,
        "content_note": NOTE,
    }


def clear_chunk_file(path: Path, dry_run: bool = False) -> int:
    items: List[Dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    cleared = [clear_entry(e) for e in items]
    changed = sum(1 for a, b in zip(items, cleared) if a != b)
    if changed and not dry_run:
        path.write_text(json.dumps(cleared, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return changed


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--chunks-dir", default=str(CHUNKS_DIR))
    args = parser.parse_args(argv)
    total = 0
    files = sorted(Path(args.chunks_dir).glob("chunk_*.json"))
    for path in files:
        total += clear_chunk_file(path, dry_run=args.dry_run)
    print(f"分块 {len(files)} 个，清空条目 {total} 条{'（试运行，未写入）' if args.dry_run else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
