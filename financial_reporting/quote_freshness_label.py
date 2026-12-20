# -*- coding: utf-8 -*-
"""行情时效标签：按 config/quote_freshness_labels.json 把行情状态与时间换算成页面显示的中文标签。

页面只显示这里生成的标签；不认识的状态显示“时效未知”，不默认成“前收盘基准”。
行情状态本身也在这里得出（quote_data_status）：按报价所处的交易时段查同一份规则表。
时间按该市场当地时间换算（美股美东、日股东京），日期即该笔行情所属的交易日。
没有行情可言的状态（配置 with_date: false，如“暂无行情”）不附日期，免得读者以为那天有数据。
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, Optional

from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine

ROOT = Path(__file__).resolve().parents[1]
LABELS_PATH = ROOT / "config" / "quote_freshness_labels.json"


def load_freshness_labels(path: Path = LABELS_PATH) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def quote_data_status(is_valid: bool, session_status: Optional[str], labels: Dict[str, Any]) -> str:
    """把行情时效核验的结果换成页面用的行情状态。

    没有通过核验的是“行情已过期”；通过的按报价所处的交易时段查 session_statuses（盘前、盘中、午间休市、盘后、
    前收盘基准各不相同）。表里没有的时段返回 UNKNOWN，页面显示“时效未知”，不猜成盘中或前收盘。
    凡是要从核验结果得出行情状态的地方都调用这里，不各自写“不是前收盘就算盘中”之类的判断。
    """
    if not is_valid:
        return "STALE_BLOCKED"
    return labels["session_statuses"].get(str(session_status or ""), "UNKNOWN")


def _market_local(timestamp: Optional[str], market: str, labels: Dict[str, Any]) -> Optional[datetime]:
    """ISO 时间换算成市场当地时间；不带时区的按原样取用，无法解析返回 None。"""
    if not timestamp:
        return None
    try:
        parsed = datetime.fromisoformat(str(timestamp).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or not ExchangeCalendarEngine.has_market(market):
        return parsed
    return parsed.astimezone(ExchangeCalendarEngine.get_market_tz(market))


def freshness_label(data_status: Optional[str], timestamp: Optional[str], market: str,
                    labels: Dict[str, Any]) -> Dict[str, Any]:
    """返回 {status, label_zh, tone, as_of_date, text_zh}；text_zh 为页面直接显示的整句。"""
    known = data_status in labels["statuses"]
    rule = labels["statuses"][data_status] if known else labels["unknown"]
    local = _market_local(timestamp, str(market or "").upper(), labels) if rule.get("with_date", True) else None
    as_of_date = local.date().isoformat() if local else None
    if local and rule.get("with_time"):
        zone_zh = ExchangeCalendarEngine.market_hours(market)["timezone_zh"] if ExchangeCalendarEngine.has_market(market) else ""
        text = f"{rule['label_zh']} · {local:%Y-%m-%d %H:%M} {zone_zh}".rstrip()
    elif as_of_date:
        text = f"{rule['label_zh']} · {as_of_date}"
    else:
        text = rule["label_zh"]
    return {"status": data_status if known else "UNKNOWN", "label_zh": rule["label_zh"], "tone": rule["tone"],
            "as_of_date": as_of_date, "text_zh": text}
