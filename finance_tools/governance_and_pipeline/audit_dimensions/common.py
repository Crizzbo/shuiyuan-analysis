# -*- coding: utf-8 -*-
"""合规审计共享数据模型与时间解析边界工具."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Dict, List, Optional, Tuple

from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway

_QUOTE_NAME_RE = re.compile(r"^(\d{8}T\d{6})_\d+Z_(.+?)(?:_v\d+)?_market_quote\.json$")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_ts_utc(ts_str: Optional[str]) -> Tuple[Optional[datetime], Optional[str]]:
    """解析带时区或 ISO 时间戳，返回 (UTC datetime, error_message)."""
    if not ts_str or not str(ts_str).strip():
        return None, "时间戳为空"
    try:
        dt, _ = QuoteFreshnessGateway.parse_iso_or_tz_timestamp(str(ts_str))
        return dt, None
    except Exception as exc:
        return None, str(exc)


@dataclass
class AuditRuleResult:
    rule_id: str
    name_zh: str
    dimension: str
    description: str
    standard: str
    status: str  # PASS, WARNING, FAIL, INCOMPLETE
    checked_count: int
    passed_count: int
    issue_count: int
    pass_rate_pct: float
    details: str = ""


@dataclass
class DataAnomalyItem:
    item_id: str
    dimension: str  # QUOTES, OHLCV, FILINGS, MACRO, RADAR, LEDGER
    ticker: str
    market: str
    issue_type: str  # CORRUPT, INCOMPLETE, STALE, UNBALANCED, QUARANTINED
    severity: str  # ERROR, WARNING, INFO
    title: str
    description: str
    current_value: str
    expected_standard: str
    detected_at: str
    remediation_action: str  # ENQUEUE_REPLENISH, RECOLLECT, MARK_VERIFIED, IGNORE
    status: str = "PENDING"  # PENDING, VERIFIED, RESOLVED, IGNORED
    affected_tickers: List[str] = field(default_factory=list)


@dataclass
class DimensionAuditSummary:
    dimension: str
    name_zh: str
    health_score: float
    status: str
    total_records: int
    rule_count: int
    passed_rules: int
    corrupt_count: int
    incomplete_count: int
    warning_count: int
    rules: List[AuditRuleResult] = field(default_factory=list)


@dataclass
class FullComplianceAuditReport:
    audited_at: str
    overall_health_score: float
    overall_status: str
    total_records_checked: int
    total_anomalies_count: int
    total_corrupt_count: int
    total_incomplete_count: int
    dimensions: Dict[str, DimensionAuditSummary] = field(default_factory=dict)
    anomalies: List[DataAnomalyItem] = field(default_factory=list)
