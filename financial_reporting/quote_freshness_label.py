# -*- coding: utf-8 -*-
"""行情时效标签：按 config/quote_freshness_labels.json 把行情状态与时间换算成页面显示的中文标签。

页面只显示这里生成的标签；不认识的状态显示“时效未知”，不默认成“前收盘基准”。
时间按该市场当地时间换算（美股美东、日股东京），日期即该笔行情所属的交易日。
没有行情可言的状态（配置 with_date: false，如“暂无行情”）不附日期，免得读者以为那天有数据。
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
LABELS_PATH = ROOT / "config" / "quote_freshness_labels.json"


def load_freshness_labels(path: Path = LABELS_PATH) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _market_local(timestamp: Optional[str], market: str, labels: Dict[str, Any]) -> Optional[datetime]:
    """ISO 时间换算成市场当地时间；不带时区的按原样取用，无法解析返回 None。"""
    if not timestamp:
        return None
    try:
        parsed = datetime.fromisoformat(str(timestamp).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    zone = labels["market_timezones"].get(market)
    if parsed.tzinfo is None or zone is None:
        return parsed
    return parsed.astimezone(ZoneInfo(zone["tz"]))


def freshness_label(data_status: Optional[str], timestamp: Optional[str], market: str,
                    labels: Dict[str, Any]) -> Dict[str, Any]:
    """返回 {status, label_zh, tone, as_of_date, text_zh}；text_zh 为页面直接显示的整句。"""
    known = data_status in labels["statuses"]
    rule = labels["statuses"][data_status] if known else labels["unknown"]
    local = _market_local(timestamp, str(market or "").upper(), labels) if rule.get("with_date", True) else None
    as_of_date = local.date().isoformat() if local else None
    if local and rule.get("with_time"):
        zone = labels["market_timezones"].get(str(market or "").upper(), {})
        text = f"{rule['label_zh']} · {local:%Y-%m-%d %H:%M} {zone.get('label_zh', '')}".rstrip()
    elif as_of_date:
        text = f"{rule['label_zh']} · {as_of_date}"
    else:
        text = rule["label_zh"]
    return {"status": data_status if known else "UNKNOWN", "label_zh": rule["label_zh"], "tone": rule["tone"],
            "as_of_date": as_of_date, "text_zh": text}
