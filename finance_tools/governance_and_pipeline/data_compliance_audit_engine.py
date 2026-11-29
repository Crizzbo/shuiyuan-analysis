# -*- coding: utf-8 -*-
"""全系统多维度投研数据合规与质检验证引擎 (DataComplianceAuditEngine).

遵循金融工程四层单向依赖与严谨反虚假数据铁律：
1. 位于 `finance_tools/governance_and_pipeline/` 层，仅依赖底层 `financial_core` 及本地真实底账。
2. 具体六大维度质检逻辑已拆分为独立子模块（`audit_dimensions/`）：
   - `QUOTES`: 实时行情与收盘快照
   - `OHLCV`: 历史日线与 K 线时序
   - `FILINGS`: 官方权威财报底稿
   - `MACRO`: 宏观基准与利率走廊
   - `RADAR`: 权威突发事件与舆情雷达
   - `LEDGER`: 历史投研决策防篡改存证
"""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
from typing import Any, Dict, Optional

from .audit_dimensions import (
    AuditFilingsMacroMixin,
    AuditOhlcvMixin,
    AuditQuotesMixin,
    AuditRadarLedgerMixin,
    AuditRuleResult,
    DataAnomalyItem,
    DimensionAuditSummary,
    FullComplianceAuditReport,
    _QUOTE_NAME_RE,
    _parse_ts_utc,
    _utc_now_iso,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

__all__ = [
    "AuditRuleResult",
    "DataAnomalyItem",
    "DataComplianceAuditEngine",
    "DimensionAuditSummary",
    "FullComplianceAuditReport",
    "PROJECT_ROOT",
    "_QUOTE_NAME_RE",
    "_parse_ts_utc",
    "_utc_now_iso",
]


class DataComplianceAuditEngine(
    AuditQuotesMixin,
    AuditOhlcvMixin,
    AuditFilingsMacroMixin,
    AuditRadarLedgerMixin,
):
    """全盘多维度数据质量与合规性审计引擎."""

    TIER0_CORE = ["NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "8035", "6857", "SPY", "QQQ"]

    def __init__(self, project_root: Optional[Path] = None):
        self.root = project_root or PROJECT_ROOT
        self.data_dir = self.root / "data"
        self.cache_dir = self.root / ".cache" / "terminal"
        self.remediation_file = self.cache_dir / "audit_remediations.json"
        self._ensure_cache_dir()

    def _ensure_cache_dir(self) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        if not self.remediation_file.exists():
            self.remediation_file.write_text(json.dumps({}, ensure_ascii=False, indent=2), encoding="utf-8")

    def _get_remediations(self) -> Dict[str, Any]:
        try:
            if self.remediation_file.exists():
                return json.loads(self.remediation_file.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {}

    def _save_remediations(self, data: Dict[str, Any]) -> None:
        try:
            self.remediation_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _rem_status(self, rems: Dict[str, Any], item_id: str, default: str = "PENDING") -> str:
        return str((rems.get(item_id) or {}).get("status") or default)

    def record_remediation(self, item_id: str, action: str, note: str = "") -> bool:
        """记录或撤回人工处置状态 (持久化存储)."""
        rems = self._get_remediations()
        act_up = str(action or "").strip().upper()
        if act_up in ("RESET", "REOPEN", "PENDING"):
            if item_id in rems:
                del rems[item_id]
                self._save_remediations(rems)
            return True
        rems[item_id] = {
            "action": act_up,
            "status": "VERIFIED" if act_up == "MARK_VERIFIED" else "IGNORED" if act_up == "IGNORE" else "RESOLVED",
            "updated_at": _utc_now_iso(),
            "note": note,
        }
        self._save_remediations(rems)
        return True

    def run_full_audit(self) -> FullComplianceAuditReport:
        """执行 6 大数据维度的全盘深度合规与质检审计."""
        q_sum, q_anom = self.audit_quotes()
        o_sum, o_anom = self.audit_ohlcv()
        f_sum, f_anom = self.audit_filings()
        m_sum, m_anom = self.audit_macro()
        r_sum, r_anom = self.audit_radar()
        l_sum, l_anom = self.audit_ledger()

        dims = {
            "QUOTES": q_sum,
            "OHLCV": o_sum,
            "FILINGS": f_sum,
            "MACRO": m_sum,
            "RADAR": r_sum,
            "LEDGER": l_sum,
        }
        all_anomalies = q_anom + o_anom + f_anom + m_anom + r_anom + l_anom

        sev_rank = {"ERROR": 0, "WARNING": 1, "INFO": 2}
        all_anomalies.sort(key=lambda a: (sev_rank.get(a.severity, 3), a.detected_at))

        total_records = sum(d.total_records for d in dims.values())
        total_corrupt = sum(d.corrupt_count for d in dims.values())
        total_incomplete = sum(d.incomplete_count for d in dims.values())

        health_scores = [d.health_score for d in dims.values()]
        avg_health = sum(health_scores) / len(health_scores) if health_scores else 100.0

        overall_status = (
            "PERFECT" if total_corrupt == 0 and total_incomplete == 0 and avg_health >= 98
            else "HEALTHY" if total_corrupt == 0 and avg_health >= 85
            else "WARNING" if total_corrupt <= 2 and avg_health >= 65
            else "ANOMALOUS"
        )

        return FullComplianceAuditReport(
            audited_at=_utc_now_iso(),
            overall_health_score=round(avg_health, 1),
            overall_status=overall_status,
            total_records_checked=total_records,
            total_anomalies_count=len(all_anomalies),
            total_corrupt_count=total_corrupt,
            total_incomplete_count=total_incomplete,
            dimensions=dims,
            anomalies=all_anomalies[:100],
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self.run_full_audit())
