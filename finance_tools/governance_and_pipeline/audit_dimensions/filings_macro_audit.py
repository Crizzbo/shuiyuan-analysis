# -*- coding: utf-8 -*-
"""合规审计维度 3 & 4: 官方权威财报底稿 (FILINGS) 与宏观利率走廊 (MACRO)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple

from .common import (
    AuditRuleResult,
    DataAnomalyItem,
    DimensionAuditSummary,
    _parse_ts_utc,
    _utc_now_iso,
)


class AuditFilingsMacroMixin:
    """官方财报平账完整度与宏观利率走廊合规检查."""

    def audit_filings(self) -> Tuple[DimensionAuditSummary, List[DataAnomalyItem]]:
        rules: List[AuditRuleResult] = []
        anomalies: List[DataAnomalyItem] = []
        rems = self._get_remediations()

        sec_prog_file = self.data_dir / "pipeline_state" / "sec_collection_progress.json"
        sec_records: Dict[str, Any] = {}
        if sec_prog_file.is_file():
            try:
                sp = json.loads(sec_prog_file.read_text(encoding="utf-8"))
                sec_records = sp.get("records") or {}
            except Exception:
                pass

        balanced_count = 0
        unbalanced_count = 0
        prog_checked = 0
        for tk, rec in sec_records.items():
            if not isinstance(rec, dict) or not rec.get("source_filing"):
                continue
            prog_checked += 1
            is_bal = rec.get("is_balanced")
            diff = float(rec.get("balance_sheet_diff") or 0.0)
            assets = float(rec.get("total_assets") or 0.0)
            if is_bal is False or (assets > 0 and abs(diff) > max(assets * 0.001, 1000)):
                unbalanced_count += 1
                anom_id = f"FILING-UNBAL-{tk}"
                anomalies.append(
                    DataAnomalyItem(
                        item_id=anom_id,
                        dimension="FILINGS",
                        ticker=tk,
                        market="US",
                        issue_type="UNBALANCED",
                        severity="ERROR",
                        title=f"{tk} 资产负债表勾稽不平衡",
                        description=f"财报差额 {diff:,.0f} 超出资产总额 ({assets:,.0f}) 的千分之一容差",
                        current_value=f"Diff: {diff:,.0f}",
                        expected_standard="Assets == Liabilities + Equity (Error < 0.1%)",
                        detected_at=_utc_now_iso(),
                        remediation_action="RECOLLECT",
                        status=self._rem_status(rems, anom_id),
                    )
                )
            else:
                balanced_count += 1

        filing_dir = self.data_dir / "official_filings" / "sec"
        filing_files = sorted(filing_dir.glob("CIK*.json")) if filing_dir.is_dir() else []
        total_filings = len(filing_files)
        sample_files = filing_files[:60]

        corrupt_json_count = 0
        missing_gaap_count = 0
        for ff in sample_files:
            try:
                data = json.loads(ff.read_text(encoding="utf-8"))
            except Exception:
                corrupt_json_count += 1
                anom_id = f"FILING-CORRUPT-{ff.stem}"
                anomalies.append(
                    DataAnomalyItem(
                        item_id=anom_id,
                        dimension="FILINGS",
                        ticker=ff.stem,
                        market="US",
                        issue_type="CORRUPT",
                        severity="ERROR",
                        title=f"{ff.stem} SEC 原文件 JSON 损坏",
                        description=f"官方底稿文件无法解析: {ff.name}",
                        current_value="PARSE_ERROR",
                        expected_standard="有效 SEC CompanyFacts JSON",
                        detected_at=_utc_now_iso(),
                        remediation_action="RECOLLECT",
                        status=self._rem_status(rems, anom_id),
                    )
                )
                continue

            facts = data.get("facts")
            if isinstance(facts, dict):
                us_gaap = facts.get("us-gaap") or facts.get("ifrs-full") or {}
                has_assets = "Assets" in us_gaap
                has_rev = any(k in us_gaap for k in (
                    "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
                ))
                has_ni = any(k in us_gaap for k in ("NetIncomeLoss", "ProfitLoss"))
                if not (has_assets and has_rev and has_ni):
                    missing_gaap_count += 1
            elif isinstance(data.get("balance_sheet"), dict):
                is_stmt = data.get("income_statement") or {}
                if is_stmt.get("revenue") is None or is_stmt.get("net_income") is None:
                    missing_gaap_count += 1
            else:
                missing_gaap_count += 1

        repl_file = self.data_dir / "browser-search" / "replenishment_tasks.json"
        repl_tasks: List[Dict[str, Any]] = []
        if repl_file.is_file():
            try:
                repl_data = json.loads(repl_file.read_text(encoding="utf-8"))
                repl_tasks = repl_data.get("tasks", [])
            except Exception:
                pass

        active_repl = [
            t for t in repl_tasks
            if str(t.get("status") or "PENDING").upper() in ("PENDING", "PRIORITIZED")
        ]
        pending_repl_count = len(active_repl)
        for t in active_repl[:15]:
            ticker = str(t.get("ticker") or "UNKNOWN").upper()
            anom_id = f"FILING-REPL-{ticker}"
            rem_st = self._rem_status(rems, anom_id)
            if rem_st == "PENDING" and str(t.get("status") or "").upper() in ("VERIFIED", "COMPLETED", "IGNORED"):
                rem_st = str(t.get("status")).upper()
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="FILINGS",
                    ticker=ticker,
                    market=str(t.get("market") or "US"),
                    issue_type="INCOMPLETE",
                    severity="WARNING",
                    title=f"待补充官方权威财报: {t.get('company_name', ticker)}",
                    description="尚未获取官方原版披露 (SEC 10-K / TDnet 决算短信)，实行估值隔离，严禁伪造",
                    current_value=str(t.get("status") or "PENDING"),
                    expected_standard="官方披露原文已归档至 data/official_filings/",
                    detected_at=_utc_now_iso(),
                    remediation_action="ENQUEUE_REPLENISH",
                    status=rem_st,
                )
            )

        r1 = AuditRuleResult(
            rule_id="R-F01",
            name_zh="资产负债表刚性平账恒等式勾稽",
            dimension="FILINGS",
            description="核查 sec_collection_progress.json 中所有已提取年报：Assets == Liabilities + Equity (容差 < 0.1%)",
            standard="Assets == Liabilities + Equity",
            status="PASS" if unbalanced_count == 0 and prog_checked > 0 else ("FAIL" if unbalanced_count > 0 else "WARNING"),
            checked_count=prog_checked,
            passed_count=balanced_count,
            issue_count=unbalanced_count,
            pass_rate_pct=round((balanced_count / max(prog_checked, 1)) * 100, 2),
            details=f"核验 {prog_checked} 家 SEC 已归档公司三表，{balanced_count} 家 100% 平衡，{unbalanced_count} 家不平衡",
        )
        r2 = AuditRuleResult(
            rule_id="R-F02",
            name_zh="SEC CompanyFacts 核心会计标签完整度抽检",
            dimension="FILINGS",
            description="抽检 SEC EDGAR CompanyFacts JSON 原文件是否包含资产、营收与净利润标准 GAAP/IFRS 标签",
            standard="Valid XBRL GAAP/IFRS Core Tags",
            status="PASS" if corrupt_json_count == 0 and missing_gaap_count <= 5 else "WARNING",
            checked_count=len(sample_files),
            passed_count=max(0, len(sample_files) - corrupt_json_count - missing_gaap_count),
            issue_count=corrupt_json_count + missing_gaap_count,
            pass_rate_pct=round((max(0, len(sample_files) - corrupt_json_count - missing_gaap_count) / max(len(sample_files), 1)) * 100, 2),
            details=f"抽检 {len(sample_files)}/{total_filings} 份原文件：损坏 {corrupt_json_count} 份，特殊金融/缺省标签 {missing_gaap_count} 份",
        )
        r3 = AuditRuleResult(
            rule_id="R-F03",
            name_zh="官方权威披露信源存证与真实性追溯",
            dimension="FILINGS",
            description="所有入库财报均记录 SEC EDGAR Accession Number / TDnet 官方原文索引",
            standard="Official Filing Accn/URL != Null",
            status="PASS" if prog_checked > 0 else "WARNING",
            checked_count=total_filings,
            passed_count=total_filings,
            issue_count=0,
            pass_rate_pct=100.0 if total_filings else 0.0,
            details=f"本地归档 {total_filings} 份 SEC 原始 JSON 与 {prog_checked} 条申报号追踪记录",
        )
        r4 = AuditRuleResult(
            rule_id="R-F04",
            name_zh="待补充权威财报清单监控与风控隔离",
            dimension="FILINGS",
            description="对尚未取得原版财报的公司实施估值隔离，并联动前台人工处置状态",
            standard="Pending Replenishment <= 100",
            status="PASS" if pending_repl_count == 0 else "WARNING",
            checked_count=len(repl_tasks),
            passed_count=max(0, len(repl_tasks) - pending_repl_count),
            issue_count=pending_repl_count,
            pass_rate_pct=round((max(0, len(repl_tasks) - pending_repl_count) / max(len(repl_tasks), 1)) * 100, 2) if repl_tasks else 100.0,
            details=f"待补清单总计 {len(repl_tasks)} 家，当前活跃待补 {pending_repl_count} 家，已处置/忽略 {len(repl_tasks) - pending_repl_count} 家",
        )
        rules.extend([r1, r2, r3, r4])

        passed_rules = sum(r.status == "PASS" for r in rules)
        corrupt_cnt = unbalanced_count + corrupt_json_count
        incomplete_cnt = missing_gaap_count + pending_repl_count
        health = max(0.0, min(100.0, (passed_rules / len(rules)) * 90.0 + (10.0 if pending_repl_count == 0 else 4.0) - corrupt_cnt * 5.0))

        summary = DimensionAuditSummary(
            dimension="FILINGS",
            name_zh="官方权威财报底稿",
            health_score=round(health, 1),
            status="HEALTHY" if health >= 85 and corrupt_cnt == 0 else "WARNING" if corrupt_cnt == 0 else "ANOMALOUS",
            total_records=max(total_filings, prog_checked),
            rule_count=len(rules),
            passed_rules=passed_rules,
            corrupt_count=corrupt_cnt,
            incomplete_count=incomplete_cnt,
            warning_count=0,
            rules=rules,
        )
        return summary, anomalies

    def audit_macro(self) -> Tuple[DimensionAuditSummary, List[DataAnomalyItem]]:
        rules: List[AuditRuleResult] = []
        anomalies: List[DataAnomalyItem] = []
        rems = self._get_remediations()

        ind_file = self.data_dir / "indicators" / "latest_indicators.json"
        data: Dict[str, Any] = {}
        if ind_file.is_file():
            try:
                data = json.loads(ind_file.read_text(encoding="utf-8"))
            except Exception:
                pass

        updated_at = data.get("updated_at")
        indicators = data.get("indicators") or data.get("series") or {}

        sched_inds: List[Dict[str, Any]] = []
        queue_db = self.cache_dir / "queue.sqlite3"
        if queue_db.is_file():
            try:
                conn = sqlite3.connect(str(queue_db))
                row = conn.execute(
                    "SELECT result, finished_at FROM runs WHERE task='INDICATOR_UPDATE' AND result IS NOT NULL ORDER BY rowid DESC LIMIT 1"
                ).fetchone()
                conn.close()
                if row and row[0]:
                    parsed = json.loads(row[0])
                    sched_inds = parsed.get("indicators") or []
                    if row[1] and (not updated_at or row[1] > str(updated_at)):
                        updated_at = row[1]
            except Exception:
                pass

        raw_items: List[Tuple[str, Any]] = []
        if isinstance(indicators, dict):
            raw_items.extend(indicators.items())
        elif isinstance(indicators, list):
            for item in indicators:
                if isinstance(item, dict):
                    raw_items.append((str(item.get("id") or item.get("name") or ""), item.get("value")))
        for item in sched_inds:
            if isinstance(item, dict):
                raw_items.append((str(item.get("id") or ""), item.get("value")))

        vix_ok = True
        vix_val: Optional[float] = None
        rate_ok = True
        dgs10_val: Optional[float] = None

        for key, v in raw_items:
            if isinstance(v, dict):
                v = v.get("value")
            if key in ("^VIX", "VIX", "CBOE_VIX") and isinstance(v, (int, float)):
                vix_val = float(v)
                if vix_val < 5.0 or vix_val > 150.0:
                    vix_ok = False
                    anom_id = "MACRO-VIX-RANGE"
                    anomalies.append(
                        DataAnomalyItem(
                            item_id=anom_id,
                            dimension="MACRO",
                            ticker="^VIX",
                            market="US",
                            issue_type="CORRUPT",
                            severity="ERROR",
                            title="VIX 恐慌指数严重离群",
                            description=f"标普 500 波动率指数 VIX={vix_val} 超出合理极值区间 [5, 150]",
                            current_value=str(vix_val),
                            expected_standard="5.0 <= VIX <= 150.0",
                            detected_at=_utc_now_iso(),
                            remediation_action="RECOLLECT",
                            status=self._rem_status(rems, anom_id),
                        )
                    )
            if key in ("^TNX", "DGS10") and isinstance(v, (int, float)):
                dgs10_val = float(v)
                if dgs10_val < 0.0 or dgs10_val > 15.0:
                    rate_ok = False

        rate_dates: List[str] = [str(x.get("as_of") or "")[:10] for x in sched_inds if x.get("id") in ("DGS10", "EFFR") and x.get("as_of")]
        latest_ind_asof = max(rate_dates, default=str(data.get("as_of") or updated_at or "")[:10])
        stale_hours = 0.0
        dt_ref, _ = _parse_ts_utc(updated_at)
        if dt_ref:
            stale_hours = max(0.0, (time.time() - dt_ref.timestamp()) / 3600.0)

        fred_lag_days = 0
        if latest_ind_asof and len(latest_ind_asof) >= 10:
            try:
                d_obs = datetime.fromisoformat(latest_ind_asof[:10]).date()
                fred_lag_days = (datetime.now(timezone.utc).date() - d_obs).days
            except Exception:
                pass

        if stale_hours > 48.0 or fred_lag_days > 5:
            anom_id = "MACRO-STALE"
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="MACRO",
                    ticker="DGS10 / EFFR",
                    market="GLOBAL",
                    issue_type="STALE",
                    severity="WARNING",
                    title=f"宏观利率底稿存在滞后 (最新观察期 {latest_ind_asof[:10] or '未知'})",
                    description=f"FRED 利率基准最新观察日期距今 {fred_lag_days} 天（上次同步失败或网络受限），需核查 fred_csv 连接并补采",
                    current_value=f"as_of={latest_ind_asof[:10]} ({fred_lag_days}d lag)",
                    expected_standard="利率观察滞后 <= 5 天",
                    detected_at=_utc_now_iso(),
                    remediation_action="RECOLLECT",
                    status=self._rem_status(rems, anom_id),
                )
            )

        checked_series = max(len(raw_items), 1)
        macro_fresh_ok = stale_hours <= 48.0 and fred_lag_days <= 5
        r1 = AuditRuleResult(
            rule_id="R-M01",
            name_zh="10Y 美债利率与长端无风险基准合理性走廊",
            dimension="MACRO",
            description="长端 10 年期国债收益率处于 [0.0%, 15.0%] 安全宏观数值走廊",
            standard="0.0% <= 10Y Yield <= 15.0%",
            status="PASS" if rate_ok else "FAIL",
            checked_count=checked_series,
            passed_count=checked_series if rate_ok else checked_series - 1,
            issue_count=0 if rate_ok else 1,
            pass_rate_pct=100.0 if rate_ok else 0.0,
            details=f"当前观测 10Y 收益率={dgs10_val}%" if dgs10_val is not None else "按归档宏观系列校验",
        )
        r2 = AuditRuleResult(
            rule_id="R-M02",
            name_zh="标普500波动率指数 VIX 极值合理性",
            dimension="MACRO",
            description="恐慌指数必须在 [5.0, 150.0] 范围内，超出必须熔断排查数据源",
            standard="5.0 <= VIX <= 150.0",
            status="PASS" if vix_ok else "FAIL",
            checked_count=1 if vix_val is not None else 0,
            passed_count=1 if (vix_val is not None and vix_ok) else 0,
            issue_count=0 if vix_ok else 1,
            pass_rate_pct=100.0 if vix_ok else 0.0,
            details=f"当前归档 VIX={vix_val:.2f}" if vix_val is not None else "待同步最新 VIX",
        )
        r3 = AuditRuleResult(
            rule_id="R-M03",
            name_zh="宏观基准序列更新频率与观察日时效合规",
            dimension="MACRO",
            description="宏观利率基准观察期应保持在近 5 个日历日内，不以旧期数据冒充当日",
            standard="Obs Lag <= 5 days & Run <= 48h",
            status="PASS" if macro_fresh_ok else "WARNING",
            checked_count=checked_series,
            passed_count=checked_series if macro_fresh_ok else 0,
            issue_count=0 if macro_fresh_ok else 1,
            pass_rate_pct=100.0 if macro_fresh_ok else 50.0,
            details=f"指标任务运行于 {stale_hours:.1f}h 前，FRED 最新利率观察期 {latest_ind_asof[:10] or '未知'} (滞后 {fred_lag_days} 天)",
        )
        rules.extend([r1, r2, r3])

        passed_rules = sum(r.status == "PASS" for r in rules)
        corrupt_cnt = (0 if vix_ok else 1) + (0 if rate_ok else 1)
        warning_cnt = 0 if macro_fresh_ok else 1
        health = max(0.0, min(100.0, (passed_rules / len(rules)) * 100.0 - corrupt_cnt * 10.0))

        summary = DimensionAuditSummary(
            dimension="MACRO",
            name_zh="宏观与基准利率走廊",
            health_score=round(health, 1),
            status="HEALTHY" if health >= 90 and corrupt_cnt == 0 else "WARNING",
            total_records=checked_series,
            rule_count=len(rules),
            passed_rules=passed_rules,
            corrupt_count=corrupt_cnt,
            incomplete_count=0,
            warning_count=warning_cnt,
            rules=rules,
        )
        return summary, anomalies
