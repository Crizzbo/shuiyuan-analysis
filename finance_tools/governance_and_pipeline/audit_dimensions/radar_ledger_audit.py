# -*- coding: utf-8 -*-
"""合规审计维度 5 & 6: 突发事件雷达 (RADAR) 与决策防篡改存证账本 (LEDGER)."""

from __future__ import annotations

import sqlite3
import time
from typing import Any, List, Mapping, Optional, Sequence, Tuple

from .common import (
    AuditRuleResult,
    DataAnomalyItem,
    DimensionAuditSummary,
    _parse_ts_utc,
    _utc_now_iso,
    summarize_dimension,
)


class AuditRadarLedgerMixin:
    """事件雷达熔断质量与密码学决策存证验签检查."""

    def audit_radar(
        self,
        events: Sequence[Mapping[str, Any]],
        latest_cycle_at: Optional[str],
    ) -> Tuple[DimensionAuditSummary, List[DataAnomalyItem]]:
        """检查消息库对外提供的消息：来源是否已登记、当作事实使用的是否附有原文出处、整理是否及时。

        每条消息的来源类别与核实状态由消息来源登记表判定（与事件页同一份结果），这里只统计，不另行判定。
        """
        anomalies: List[DataAnomalyItem] = []
        rems = self._get_remediations()
        total = len(events)

        unregistered = [e for e in events if e.get("verification_status") == "Unregistered_Source"]
        rumors = sum(1 for e in events if e.get("verification_status") == "Unverified_Rumor")
        facts = [e for e in events if e.get("counts_as_fact")]
        facts_without_origin = [e for e in facts if not e.get("url")]
        without_subject = [e for e in events if not e.get("involved_entities")]

        cycle_age_hours: Optional[float] = None
        stamp, _ = _parse_ts_utc(latest_cycle_at)
        if stamp is not None:
            cycle_age_hours = max(0.0, (time.time() - stamp.timestamp()) / 3600.0)
        cycle_stale = cycle_age_hours is None or cycle_age_hours > 24.0
        if cycle_age_hours is None:
            lag = "没有整理记录"
        elif cycle_age_hours >= 48.0:
            lag = f"距今 {cycle_age_hours / 24.0:.0f} 天"
        else:
            lag = f"距今 {cycle_age_hours:.1f} 小时"

        if unregistered:
            publishers = sorted({str(e.get("source_publisher") or e.get("source_name") or "") for e in unregistered})
            anom_id = "RADAR-UNREGISTERED"
            anomalies.append(DataAnomalyItem(
                item_id=anom_id, dimension="RADAR", ticker=f"{len(unregistered)} 条消息", market="GLOBAL",
                issue_type="INCOMPLETE", severity="INFO", title=f"{len(unregistered)} 条消息的来源未登记",
                description=f"这些消息不当作事实使用。涉及的发布方：{'、'.join(publishers[:8])}；要采用请先在消息来源登记表登记",
                current_value=f"{len(unregistered)} / {total}", expected_standard="来源在登记表内",
                detected_at=_utc_now_iso(), remediation_action="MARK_VERIFIED", status=self._rem_status(rems, anom_id),
            ))
        if total and cycle_stale:
            anom_id = "RADAR-CYCLE-STALE"
            anomalies.append(DataAnomalyItem(
                item_id=anom_id, dimension="RADAR", ticker="消息库", market="GLOBAL", issue_type="STALE",
                severity="WARNING", title="消息超过一天没有采集与整理",
                description=f"最近一次整理在 {str(latest_cycle_at or '')[:19] or '未知时间'}（{lag}），请在采集中心执行消息采集",
                current_value=lag, expected_standard="最近一次整理在一天以内", detected_at=_utc_now_iso(),
                remediation_action="RECOLLECT", status=self._rem_status(rems, anom_id),
            ))

        def rule(rule_id: str, name: str, description: str, standard: str, checked: int, issues: int, details: str) -> AuditRuleResult:
            return AuditRuleResult(
                rule_id=rule_id, name_zh=name, dimension="RADAR", description=description, standard=standard,
                status="PASS" if issues == 0 else "WARNING", checked_count=checked,
                passed_count=max(0, checked - issues), issue_count=issues,
                pass_rate_pct=round(max(0, checked - issues) / max(checked, 1) * 100, 2), details=details,
            )

        cycle_text = lag if cycle_age_hours is None else f"最近一次整理{lag}"
        rules = [
            rule("R-E01", "消息来源已登记", "消息的来源应在消息来源登记表内；未登记来源的消息只展示，不当作事实使用",
                 "来源在登记表内", total, len(unregistered),
                 f"{total} 条消息里 {len(unregistered)} 条来源未登记；另有 {rumors} 条待核实传闻，同样不当作事实使用"),
            rule("R-E02", "当作事实使用的消息附有原文出处", "官方原文一类的消息应带有原文地址", "有原文地址",
                 len(facts), len(facts_without_origin),
                 f"{len(facts)} 条当作事实使用的消息里 {len(facts_without_origin)} 条缺原文地址"),
            rule("R-E03", "消息整理及时且识别了涉及的主体", "消息应在一天内整理过，并识别出涉及的公司或机构",
                 "一天内整理过，且都有涉及的主体", total, len(without_subject) + (1 if total and cycle_stale else 0),
                 f"{cycle_text}；{len(without_subject)} 条消息没有识别出涉及的主体"),
        ]
        summary = summarize_dimension(
            "RADAR", "消息与公告", rules, total_records=total,
            incomplete_count=len(facts_without_origin) + len(without_subject),
            warning_count=len(unregistered) + (1 if total and cycle_stale else 0),
        )
        return summary, anomalies

    def _audit_radar_from_store(self) -> Tuple[DimensionAuditSummary, List[DataAnomalyItem]]:
        """已停用（2026-12-13）：旧实现直接读消息库里入库时写下的状态。

        它把一切不是传闻的消息都算作“已证实”，并在没有做任何核对的情况下报告“传闻已全部隔离”，
        与按消息来源登记表判定的结果对不上。现由 audit_radar 检查对外提供的消息；本函数不再被调用。
        """
        rules: List[AuditRuleResult] = []
        anomalies: List[DataAnomalyItem] = []
        rems = self._get_remediations()

        db_path = self.data_dir / "ledger" / "event_radar.sqlite3"
        total_events = 0
        unverified_quarantined = 0
        confirmed_count = 0
        missing_entities_count = 0
        missing_source_count = 0
        cycle_age_hours = 999.0
        latest_cycle_ts = "无运行记录"
        db_err: Optional[str] = None

        if db_path.is_file():
            try:
                conn = sqlite3.connect(str(db_path))
                conn.row_factory = sqlite3.Row
                c = conn.cursor()
                total_events = int(c.execute("SELECT COUNT(*) FROM radar_events").fetchone()[0])
                rows = c.execute("SELECT * FROM radar_events ORDER BY collected_at DESC, published_at DESC LIMIT 300").fetchall()

                for r in rows:
                    v_status = str(r["verification_status"] or "")
                    entities = str(r["involved_entities"] or "")
                    url_str = str(r["url"] or "")
                    ev_path = str(r["evidence_path"] or "")

                    if "Unverified" in v_status:
                        unverified_quarantined += 1
                    else:
                        confirmed_count += 1
                        if not url_str and not ev_path:
                            missing_source_count += 1

                    if not entities or entities in ("[]", "None", ""):
                        missing_entities_count += 1

                cyc = c.execute("SELECT cycle_timestamp FROM collection_cycles ORDER BY rowid DESC LIMIT 1").fetchone()
                if cyc and cyc["cycle_timestamp"]:
                    latest_cycle_ts = str(cyc["cycle_timestamp"])
                    dt_cyc, _ = _parse_ts_utc(latest_cycle_ts)
                    if dt_cyc:
                        cycle_age_hours = max(0.0, (time.time() - dt_cyc.timestamp()) / 3600.0)
                conn.close()
            except sqlite3.Error as exc:
                db_err = str(exc)
        else:
            db_err = f"数据库文件不存在: {db_path.name}"

        if db_err:
            anom_id = "RADAR-DB-ERR"
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="RADAR",
                    ticker="EVENT_RADAR",
                    market="GLOBAL",
                    issue_type="CORRUPT",
                    severity="ERROR",
                    title="事件雷达 SQLite 库读取异常",
                    description=f"查询 radar_events 失败: {db_err}",
                    current_value="SQL_ERROR",
                    expected_standard="radar_events & collection_cycles 完整可读",
                    detected_at=_utc_now_iso(),
                    remediation_action="RECOLLECT",
                    status=self._rem_status(rems, anom_id),
                )
            )

        if cycle_age_hours > 24.0:
            anom_id = "RADAR-CYCLE-STALE"
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="RADAR",
                    ticker="RSS_RADAR",
                    market="GLOBAL",
                    issue_type="STALE",
                    severity="WARNING",
                    title="事件雷达提炼周期滞后 (>24h)",
                    description=f"最新提炼周期停留于 {latest_cycle_ts[:19]}（已滞后 {cycle_age_hours:.1f} 小时），请触发 OFFICIAL_NEWS 将当日 RSS 资讯提炼入库",
                    current_value=f"{cycle_age_hours:.1f}h lag",
                    expected_standard="Radar Cycle Age <= 24h",
                    detected_at=_utc_now_iso(),
                    remediation_action="RECOLLECT",
                    status=self._rem_status(rems, anom_id),
                )
            )

        r1 = AuditRuleResult(
            rule_id="R-E01",
            name_zh="未核实传闻风控隔离熔断生效核验",
            dimension="RADAR",
            description="未经监管披露或法定公报证实的市场传闻必须 100% 标记隔离，严禁流入估值与交易决策",
            standard="Unverified Rumors 100% Quarantined",
            status="PASS" if not db_err else "FAIL",
            checked_count=total_events,
            passed_count=total_events if not db_err else 0,
            issue_count=0 if not db_err else 1,
            pass_rate_pct=100.0 if not db_err else 0.0,
            details=f"核验 {total_events} 条雷达事件，其中 {unverified_quarantined} 条未证实传闻已 100% 熔断隔离",
        )
        r2 = AuditRuleResult(
            rule_id="R-E02",
            name_zh="官方监管与权威信源出处溯源",
            dimension="RADAR",
            description="已证实事件必须具备 SEC、东证 TDnet、央行或官方公告原始链接/存证路径",
            standard="Official Source Traceable >= 95%",
            status="PASS" if (not db_err and missing_source_count == 0) else "WARNING",
            checked_count=confirmed_count,
            passed_count=max(0, confirmed_count - missing_source_count),
            issue_count=missing_source_count,
            pass_rate_pct=round((max(0, confirmed_count - missing_source_count) / max(confirmed_count, 1)) * 100, 2) if confirmed_count else 0.0,
            details=f"已核查 {confirmed_count} 条已证实事件，缺信源链接 {missing_source_count} 条",
        )
        r3 = AuditRuleResult(
            rule_id="R-E03",
            name_zh="事件雷达提炼周期鲜度与实体抽取完整度",
            dimension="RADAR",
            description="校验 OFFICIAL_NEWS -> EventRadarCollector 联动提炼是否在 24h 内持续运行且正确挂钩波及实体",
            standard="Cycle <= 24h & Entity Extraction >= 90%",
            status="PASS" if (not db_err and cycle_age_hours <= 24.0 and missing_entities_count == 0) else "WARNING",
            checked_count=max(total_events, 1),
            passed_count=max(0, total_events - missing_entities_count),
            issue_count=missing_entities_count + (1 if cycle_age_hours > 24.0 else 0),
            pass_rate_pct=round((max(0, total_events - missing_entities_count) / max(total_events, 1)) * 100, 2) if total_events else 0.0,
            details=f"最新提炼: {latest_cycle_ts[:19]} ({cycle_age_hours:.1f}h 前)，缺实体事件 {missing_entities_count}/{total_events}",
        )
        rules.extend([r1, r2, r3])

        passed_rules = sum(r.status == "PASS" for r in rules)
        health = max(0.0, min(100.0, (passed_rules / len(rules)) * 100.0 - (20.0 if db_err else 0.0)))

        summary = DimensionAuditSummary(
            dimension="RADAR",
            name_zh="权威突发事件与舆情雷达",
            health_score=round(health, 1),
            status="ANOMALOUS" if db_err else ("HEALTHY" if health >= 85 else "WARNING"),
            total_records=total_events,
            rule_count=len(rules),
            passed_rules=passed_rules,
            corrupt_count=1 if db_err else 0,
            incomplete_count=missing_entities_count + missing_source_count,
            warning_count=1 if cycle_age_hours > 24.0 else 0,
            rules=rules,
        )
        return summary, anomalies

    def audit_ledger(self) -> Tuple[DimensionAuditSummary, List[DataAnomalyItem]]:
        rules: List[AuditRuleResult] = []
        anomalies: List[DataAnomalyItem] = []
        rems = self._get_remediations()

        db_path = self.data_dir / "ledger" / "predictions_ledger.sqlite3"
        valid = False
        err: Optional[str] = None
        total_predictions = 0

        if db_path.is_file():
            try:
                from financial_core.engines.prediction_ledger import PredictionLedger
                ledger = PredictionLedger(db_path=db_path)
                valid, err = ledger.verify_integrity()
                stats = ledger.get_stats()
                total_predictions = int(stats.get("total_predictions", 0) or 0)
            except Exception as exc:
                err = str(exc)
        else:
            err = f"账本文件不存在: {db_path.name}"

        if not valid:
            anom_id = "LEDGER-HASH-BREAK"
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="LEDGER",
                    ticker="GLOBAL_LEDGER",
                    market="ALL",
                    issue_type="CORRUPT",
                    severity="ERROR",
                    title="投研决策不可篡改链条验签失败",
                    description=f"账本 SHA-256 递归验签未通过: {err}",
                    current_value="HASH_CHAIN_BROKEN",
                    expected_standard="SHA-256 Parent-Child Intact Chain",
                    detected_at=_utc_now_iso(),
                    remediation_action="RECOLLECT",
                    status=self._rem_status(rems, anom_id),
                )
            )

        # 账本只做一种核对：逐笔重算哈希并核对前后相连。原先另有两条规则（时间顺序、价格未被改动）
        # 用的是同一个结果，其中时间顺序并没有被检查过，现合并为一条。
        rules.append(AuditRuleResult(
            rule_id="R-L01",
            name_zh="决策账本逐笔验签",
            dimension="LEDGER",
            description="逐笔重算每条记录的哈希并核对与前一条相连；任何一条记录的内容（含目标价与底价）被改动都会验签失败",
            standard="全部记录验签通过",
            status="PASS" if valid else "FAIL",
            checked_count=total_predictions,
            passed_count=total_predictions if valid else 0,
            issue_count=0 if valid else 1,
            pass_rate_pct=100.0 if valid else 0.0,
            details=f"{total_predictions:,} 笔记录逐笔验签通过" if valid else f"验签失败: {err}",
        ))
        summary = summarize_dimension(
            "LEDGER", "研判决策账本", rules, total_records=total_predictions, corrupt_count=0 if valid else 1,
        )
        return summary, anomalies
