# -*- coding: utf-8 -*-
"""合规审计共享数据模型与时间解析边界工具."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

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
    status: str  # PASS, WARNING, FAIL, NOT_CHECKED
    checked_count: int
    passed_count: int
    issue_count: int
    pass_rate_pct: Optional[float]  # 未查验时为空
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
    health_score: Optional[float]  # 没有任何规则查验过时为空
    status: str  # HEALTHY, WARNING, ANOMALOUS, NOT_CHECKED
    total_records: int
    rule_count: int
    passed_rules: int
    corrupt_count: int
    incomplete_count: int
    warning_count: int
    rules: List[AuditRuleResult] = field(default_factory=list)
    unchecked_rules: int = 0


@dataclass
class FullComplianceAuditReport:
    audited_at: str
    overall_health_score: Optional[float]
    overall_status: str
    total_records_checked: int
    total_anomalies_count: int
    total_corrupt_count: int
    total_incomplete_count: int
    dimensions: Dict[str, DimensionAuditSummary] = field(default_factory=dict)
    anomalies: List[DataAnomalyItem] = field(default_factory=list)


NOT_CHECKED = "NOT_CHECKED"
# 一条规则对所在分类得分的贡献：通过记满分，预警记一半，不通过不记分；未查验的规则不参与
RULE_CREDIT = {"PASS": 1.0, "WARNING": 0.5, "FAIL": 0.0}


@dataclass(frozen=True)
class ServedSnapshot:
    """页面实际使用的数据。

    审计检查的对象就是这一份：行情带着时效门禁的判定，消息带着来源登记表的判定。
    审计不另读一遍原始文件、不另设一套判定口径，结论因此与各页面看到的一致。
    """

    quotes: Mapping[str, Mapping[str, Any]]      # 代码 → 最新报价
    events: Sequence[Mapping[str, Any]]          # 消息库对外提供的全部消息
    latest_event_cycle_at: Optional[str] = None  # 最近一次消息整理的时间


def summarize_dimension(
    dimension: str,
    name_zh: str,
    rules: List[AuditRuleResult],
    *,
    total_records: int,
    corrupt_count: int = 0,
    incomplete_count: int = 0,
    warning_count: int = 0,
) -> DimensionAuditSummary:
    """各数据分类共用的汇总口径。

    没有样本的规则记为“未查验”，不算通过；分类得分只在查验过的规则之间计算。
    """
    for rule in rules:
        if rule.checked_count <= 0 and rule.status != "FAIL":
            rule.status, rule.passed_count, rule.pass_rate_pct = NOT_CHECKED, 0, None
    checked = [rule for rule in rules if rule.status != NOT_CHECKED]
    statuses = {rule.status for rule in checked}
    if not checked:
        status = NOT_CHECKED
    elif "FAIL" in statuses:
        status = "ANOMALOUS"
    elif "WARNING" in statuses or len(checked) < len(rules):
        status = "WARNING"
    else:
        status = "HEALTHY"
    return DimensionAuditSummary(
        dimension=dimension,
        name_zh=name_zh,
        health_score=round(100.0 * sum(RULE_CREDIT[r.status] for r in checked) / len(checked), 1) if checked else None,
        status=status,
        total_records=total_records,
        rule_count=len(rules),
        passed_rules=sum(rule.status == "PASS" for rule in rules),
        corrupt_count=corrupt_count,
        incomplete_count=incomplete_count,
        warning_count=warning_count,
        rules=rules,
        unchecked_rules=len(rules) - len(checked),
    )
