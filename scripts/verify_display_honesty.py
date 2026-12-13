# -*- coding: utf-8 -*-
"""页面用语检查门禁：夸大用语、直接拼数字、缺数据时代写结论、页面自带时效标签。

规则见 config/display_honesty_rules.json，底数见 config/display_honesty_baseline.json。
- 检查（默认）：任一文件任一类问题超过底数，或 zero_required 文件出现问题，即失败；
- --tighten：把底数下调到当前数量（只降不升；底数文件不存在时按当前数量建立）。
注释不计入。只读源码，不读写 data/。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from fnmatch import fnmatch
import re
import sys
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
RULES_PATH = ROOT / "config" / "display_honesty_rules.json"
BASELINE_PATH = ROOT / "config" / "display_honesty_baseline.json"
CJK = re.compile(r"[\u4e00-\u9fff]")

Counts = Dict[str, Dict[str, int]]


def strip_comments(text: str, suffix: str) -> str:
    """去掉注释，只留会显示或执行的代码。"""
    if suffix == ".py":
        return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))


def _matches(check: Dict, text: str) -> int:
    total = 0
    for pattern in check["patterns"]:
        for m in re.finditer(pattern, text):
            if check.get("require_cjk") and not CJK.search(m.group(0)):
                continue
            total += 1
    return total


def scan(root: Path, rules: Dict) -> Counts:
    """{相对路径: {检查项: 命中数}}，只记命中数大于 0 的。"""
    excluded = set(rules.get("exclude", []))
    counts: Counts = {}
    for name, check in rules["checks"].items():
        files = {p for glob in check["paths"] for p in root.glob(glob) if p.is_file()}
        for path in sorted(files):
            rel = path.relative_to(root).as_posix()
            if rel in excluded:
                continue
            hits = _matches(check, strip_comments(path.read_text(encoding="utf-8"), path.suffix))
            if hits:
                counts.setdefault(rel, {})[name] = hits
    return counts


def must_be_zero(rel: str, check: Dict, zero_required: List[str]) -> bool:
    """该文件在这项检查上是否必须为零：检查项带自己的名单（可写通配）时用它，否则用全局名单。"""
    own = check.get("zero_required")
    if own is None:
        return rel in zero_required
    return any(fnmatch(rel, pattern) for pattern in own)


def compare(current: Counts, baseline: Counts, zero_required: List[str],
            checks: Dict[str, Dict] | None = None) -> Tuple[List[str], List[str]]:
    """返回（违规说明，可下调说明）。"""
    violations, improvable = [], []
    checks = checks or {}
    for rel, found in sorted(current.items()):
        for name, hits in sorted(found.items()):
            zero = must_be_zero(rel, checks.get(name, {}), zero_required)
            allowed = 0 if zero else baseline.get(rel, {}).get(name, 0)
            if hits > allowed:
                violations.append(f"{rel} · {name}：{hits} 处，允许 {allowed} 处")
    for rel, checks in sorted(baseline.items()):
        for name, allowed in sorted(checks.items()):
            hits = current.get(rel, {}).get(name, 0)
            if hits < allowed:
                improvable.append(f"{rel} · {name}：底数 {allowed}，现 {hits}")
    return violations, improvable


def tightened(current: Counts, baseline: Counts, initial: bool) -> Counts:
    """底数只降不升；首次建立时取当前数量。"""
    source = current if initial else baseline
    out: Counts = {}
    for rel, checks in source.items():
        for name, allowed in checks.items():
            value = min(allowed, current.get(rel, {}).get(name, 0))
            if value:
                out.setdefault(rel, {})[name] = value
    return out


def load_json(path: Path) -> Dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="页面用语检查门禁")
    parser.add_argument("--tighten", action="store_true", help="把底数下调到当前数量（只降不升）")
    args = parser.parse_args(argv)

    rules = load_json(RULES_PATH)
    current = scan(ROOT, rules)
    initial = not BASELINE_PATH.exists()
    baseline = {} if initial else load_json(BASELINE_PATH)["counts"]

    if args.tighten:
        counts = tightened(current, baseline, initial)
        payload = {"rules_version": rules["version"],
                   "说明": "页面用语检查底数（scripts/verify_display_honesty.py --tighten 生成，只降不升，勿手改调高）。",
                   "counts": counts}
        BASELINE_PATH.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        print(f"底数已更新：{sum(sum(c.values()) for c in counts.values())} 处，{len(counts)} 个文件")
        return 0

    violations, improvable = compare(current, baseline, rules.get("zero_required", []), rules["checks"])
    total = {name: sum(c.get(name, 0) for c in current.values()) for name in rules["checks"]}
    print("页面用语检查：" + "，".join(f"{k} {v} 处" for k, v in total.items()))
    for line in improvable:
        print(f"  可下调底数 {line}")
    if violations:
        for line in violations:
            print(f"  [超出] {line}")
        return 1
    print("通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
