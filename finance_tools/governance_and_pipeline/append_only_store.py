"""按交易日只追加写入的 JSON 存档（分析快照、市场校准、全盘收盘汇总共用）。

存放：<root>/<交易日>/<名称>__<生成时间>.json；同日最新一份内容相同则不重复写，任何已有文件都不覆盖。
写入先写同目录临时文件再整体改名，读取方不会读到写了一半的文件。
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


def content_hash(payload: Dict[str, Any]) -> str:
    """内容摘要：不含生成时间与摘要字段本身，内容相同即摘要相同。"""
    body = {k: v for k, v in payload.items() if k not in ("generated_at", "content_sha256")}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def read_json_or_none(path: Path) -> Optional[Dict[str, Any]]:
    """读取一份 JSON 存档；读不出或不是 JSON 对象（如写了一半的旧文件）时记日志并返回 None，不抛错。"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        logger.warning("跳过无法解析的存档文件 %s：%s", path, exc)
        return None
    if not isinstance(data, dict):
        logger.warning("跳过内容不是 JSON 对象的存档文件 %s", path)
        return None
    return data


def write_json_atomic(path: Path, text: str) -> None:
    """先写同目录临时文件（以点开头、.tmp 结尾，不匹配存档文件名）再改名，避免留下写了一半的文件。"""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_append_only(root: Path, day: str, name: str, payload: Dict[str, Any], *, indent: Optional[int] = 2) -> Path:
    """只追加写入；同日最新一份内容相同则返回已有文件，文件名冲突时拒绝覆盖。"""
    payload["content_sha256"] = content_hash(payload)
    day_dir = Path(root) / day
    day_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(day_dir.glob(f"{name}__*.json"))
    if existing:
        last = read_json_or_none(existing[-1])
        if last is not None and last.get("content_sha256") == payload["content_sha256"]:
            return existing[-1]
    stamp = datetime.fromisoformat(payload["generated_at"]).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    path = day_dir / f"{name}__{stamp}.json"
    if path.exists():
        raise FileExistsError(f"文件已存在，拒绝覆盖：{path.name}")
    write_json_atomic(path, json.dumps(payload, ensure_ascii=False, indent=indent))
    return path
