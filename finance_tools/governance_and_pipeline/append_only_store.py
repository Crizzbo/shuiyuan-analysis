"""按交易日只追加写入的 JSON 存档（分析快照、市场校准、全盘收盘汇总共用）。

存放：<root>/<交易日>/<名称>__<生成时间>.json；同日最新一份内容相同则不重复写，任何已有文件都不覆盖。
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional


def content_hash(payload: Dict[str, Any]) -> str:
    """内容摘要：不含生成时间与摘要字段本身，内容相同即摘要相同。"""
    body = {k: v for k, v in payload.items() if k not in ("generated_at", "content_sha256")}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def write_append_only(root: Path, day: str, name: str, payload: Dict[str, Any], *, indent: Optional[int] = 2) -> Path:
    """只追加写入；同日最新一份内容相同则返回已有文件，文件名冲突时拒绝覆盖。"""
    payload["content_sha256"] = content_hash(payload)
    day_dir = Path(root) / day
    day_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(day_dir.glob(f"{name}__*.json"))
    if existing:
        last = json.loads(existing[-1].read_text(encoding="utf-8"))
        if last.get("content_sha256") == payload["content_sha256"]:
            return existing[-1]
    stamp = datetime.fromisoformat(payload["generated_at"]).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    path = day_dir / f"{name}__{stamp}.json"
    if path.exists():
        raise FileExistsError(f"文件已存在，拒绝覆盖：{path.name}")
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=indent), encoding="utf-8")
    return path
