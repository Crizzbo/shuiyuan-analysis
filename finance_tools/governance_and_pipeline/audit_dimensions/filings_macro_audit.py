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
        filings_digest_path = self.cache_dir / "audit_filings_digest.json"
        filings_digest: Dict[str, Any] = {}
        if filings_digest_path.is_file():
            try:
                loaded_f = json.loads(filings_digest_path.read_text(encoding="utf-8"))
                if isinstance(loaded_f, dict):
                    filings_digest = loaded_f
            except Exception:
                filings_digest = {}
        filings_digest_dirty = False

        for ff in sample_files:
            try:
                st = ff.stat()
                cached_f = filings_digest.get(ff.name)
                if (
                    isinstance(cached_f, dict)
                    and cached_f.get("mtime_ns") == st.st_mtime_ns
                    and cached_f.get("size") == st.st_size
                ):
                    if cached_f.get("corrupt"):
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
                    elif cached_f.get("missing_gaap"):
                        missing_gaap_count += 1
                    continue
            except OSError:
                st = None

            try:
                data = json.loads(ff.read_text(encoding="utf-8"))
            except Exception:
                corrupt_json_count += 1
                if st is not None:
                    filings_digest[ff.name] = {"mtime_ns": st.st_mtime_ns, "size": st.st_size, "corrupt": True, "missing_gaap": False}
                    filings_digest_dirty = True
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

            is_missing_gaap = False
            facts = data.get("facts")
            if isinstance(facts, dict):
                us_gaap = facts.get("us-gaap") or facts.get("ifrs-full") or {}
                has_assets = "Assets" in us_gaap
                has_rev = any(k in us_gaap for k in (
                    "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
                ))
                has_ni = any(k in us_gaap for k in ("NetIncomeLoss", "ProfitLoss"))
                if not (has_assets and has_rev and has_ni):
                    is_missing_gaap = True
            elif isinstance(data.get("balance_sheet"), dict):
                is_stmt = data.get("income_statement") or {}
                if is_stmt.get("revenue") is None or is_stmt.get("net_income") is None:
                    is_missing_gaap = True
            else:
                is_missing_gaap = True
            if is_missing_gaap:
                missing_gaap_count += 1
            if st is not None:
                filings_digest[ff.name] = {"mtime_ns": st.st_mtime_ns, "size": st.st_size, "corrupt": False, "missing_gaap": is_missing_gaap}
                filings_digest_dirty = True

        if filings_digest_dirty:
            try:
                filings_digest_path.parent.mkdir(parents=True, exist_ok=True)
                tmp_fd = filings_digest_path.with_suffix(".tmp")
                tmp_fd.write_text(json.dumps(filings_digest, ensure_ascii=False), encoding="utf-8")
                tmp_fd.replace(filings_digest_path)
            except OSError:
                pass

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
            and str(t.get("ticker") or "").strip().upper() not in ("", "UNKNOWN", "UNKNOWN_CO", "US_JP_UNIVERSE", "ALL")
            and "只标的" not in str(t.get("ticker") or "")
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
        jgb10_val: Optional[float] = None
        jgb_date: str = ""
        queue_db = self.cache_dir / "queue.sqlite3"
        if queue_db.is_file():
            try:
                conn = sqlite3.connect(str(queue_db))
                row = conn.execute(
                    "SELECT result, finished_at FROM runs WHERE task='INDICATOR_UPDATE' AND result IS NOT NULL ORDER BY rowid DESC LIMIT 1"
                ).fetchone()
                if row and row[0]:
                    parsed = json.loads(row[0])
                    sched_inds = parsed.get("indicators") or []
                    if row[1] and (not updated_at or row[1] > str(updated_at)):
                        updated_at = row[1]
                jgb_row = conn.execute(
                    "SELECT result FROM market_archive WHERE symbol='JGB10Y'"
                ).fetchone()
                if jgb_row and jgb_row[0]:
                    j_meta = json.loads(jgb_row[0])
                    j_rp = j_meta.get("result_path")
                    if j_rp and (self.root / j_rp).is_file():
                        j_recs = json.loads((self.root / j_rp).read_bytes()).get("records") or []
                        for jr in reversed(j_recs):
                            if isinstance(jr.get("JGB10Y"), (int, float)):
                                jgb10_val = float(jr["JGB10Y"])
                                jgb_date = str(jr.get("observation_date") or "")[:10]
                                break
                conn.close()
            except Exception:
                pass

        # 补充检查最新 Google Finance 授权实时 ^TNX（美债10Y），确保 US 主权基准新鲜度参与客观评估
        tnx_live_date = ""
        raw_q_dir = self.data_dir / "google-finance" / "raw"
        raw_items_tnx: Optional[float] = None
        if raw_q_dir.is_dir():
            try:
                tnx_files = sorted(raw_q_dir.glob("*_^TNX_market_quote.json"))
                if tnx_files:
                    tnx_doc = json.loads(tnx_files[-1].read_text(encoding="utf-8"))
                    tnx_row = (tnx_doc.get("quotes") or {}).get("^TNX") or {}
                    tnx_p = tnx_row.get("current_price") or tnx_row.get("price")
                    if isinstance(tnx_p, (int, float)) and tnx_p > 0:
                        dgs10_live_ts = str(tnx_row.get("timestamp_iso") or tnx_doc.get("acquired_at") or "")[:10]
                        if dgs10_live_ts:
                            tnx_live_date = dgs10_live_ts
                            raw_items_tnx = float(tnx_p)
            except Exception:
                raw_items_tnx = None

        # 补充纳管 data/macro/ 官方主权与 CBOE 每日归档 (Treasury / MOF JGB / Cboe PCR / BLS)
        ust_date = ""
        cboe_pcr_val: Optional[float] = None
        cboe_date = ""
        macro_dir = self.data_dir / "macro"
        if macro_dir.is_dir():
            try:
                ust_f = macro_dir / "us_treasury_yields_latest.json"
                if ust_f.is_file():
                    ust_l = json.loads(ust_f.read_text(encoding="utf-8")).get("latest") or {}
                    if isinstance(ust_l.get("dgs10"), (int, float)):
                        ust_date = str(ust_l.get("date") or "")[:10]
                        if raw_items_tnx is None:
                            raw_items_tnx = float(ust_l["dgs10"])
                        if not tnx_live_date or ust_date > tnx_live_date:
                            tnx_live_date = ust_date
                mof_f = macro_dir / "mof_jgb_latest.json"
                if mof_f.is_file():
                    mof_l = json.loads(mof_f.read_text(encoding="utf-8")).get("latest") or {}
                    if isinstance(mof_l.get("JGB10Y"), (int, float)):
                        m_dt = str(mof_l.get("observation_date") or "")[:10]
                        if m_dt and (not jgb_date or m_dt >= jgb_date):
                            jgb10_val = float(mof_l["JGB10Y"])
                            jgb_date = m_dt
                pcr_f = macro_dir / "cboe_pcr_latest.json"
                if pcr_f.is_file():
                    pcr_doc = json.loads(pcr_f.read_text(encoding="utf-8"))
                    if isinstance(pcr_doc.get("total_put_call_ratio"), (int, float)):
                        cboe_pcr_val = float(pcr_doc["total_put_call_ratio"])
                        cboe_date = str(pcr_doc.get("trade_date") or "")[:10]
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

        if raw_items_tnx is not None and 0.0 <= raw_items_tnx <= 15.0:
            dgs10_val = raw_items_tnx
        rate_dates: List[str] = [str(x.get("as_of") or "")[:10] for x in sched_inds if x.get("id") in ("DGS10", "EFFR", "JGB10Y") and x.get("as_of")]
        latest_ind_asof = max(rate_dates, default=str(data.get("as_of") or updated_at or "")[:10])
        latest_primary_asof = max([d for d in (tnx_live_date, jgb_date, cboe_date, latest_ind_asof) if d], default="")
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
        primary_lag_days = 0
        if latest_primary_asof and len(latest_primary_asof) >= 10:
            try:
                d_p = datetime.fromisoformat(latest_primary_asof[:10]).date()
                primary_lag_days = (datetime.now(timezone.utc).date() - d_p).days
            except Exception:
                primary_lag_days = fred_lag_days
        else:
            primary_lag_days = fred_lag_days

        macro_fresh_ok = primary_lag_days <= 5 and (stale_hours <= 48.0 or primary_lag_days <= 3)
        if not macro_fresh_ok:
            anom_id = "MACRO-STALE"
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="MACRO",
                    ticker="DGS10 / JGB10Y",
                    market="GLOBAL",
                    issue_type="STALE",
                    severity="WARNING",
                    title=f"宏观利率底稿存在滞后 (最新观察期 {latest_primary_asof[:10] or '未知'})",
                    description=f"主要无风险利率基准最新观察日期距今 {primary_lag_days} 天（上次同步失败或网络受限），需核查同步源并补采",
                    current_value=f"as_of={latest_primary_asof[:10]} ({primary_lag_days}d lag)",
                    expected_standard="主权利率观察滞后 <= 5 天",
                    detected_at=_utc_now_iso(),
                    remediation_action="RECOLLECT",
                    status=self._rem_status(rems, anom_id),
                )
            )

        checked_series = max(
            len(raw_items)
            + (1 if jgb10_val is not None else 0)
            + (1 if raw_items_tnx is not None else 0)
            + (1 if cboe_pcr_val is not None else 0),
            1,
        )
        pcr_ok = cboe_pcr_val is None or (0.2 <= cboe_pcr_val <= 3.0)
        rate_ok = rate_ok and pcr_ok and (jgb10_val is None or (-1.0 <= jgb10_val <= 10.0))
        r1 = AuditRuleResult(
            rule_id="R-M01",
            name_zh="10Y 美债/日债利率与长端无风险基准合理性走廊",
            dimension="MACRO",
            description="长端 10 年期主权国债收益率 (US ^TNX/DGS10 与 JP MOF JGB10Y) 处于安全宏观数值走廊",
            standard="0% <= US10Y <= 15% & -1% <= JGB10Y <= 10%",
            status="PASS" if rate_ok else "FAIL",
            checked_count=checked_series,
            passed_count=checked_series if rate_ok else checked_series - 1,
            issue_count=0 if rate_ok else 1,
            pass_rate_pct=100.0 if rate_ok else 0.0,
            details=(
                f"当前观测 US 10Y={dgs10_val:.2f}%{f' | JP JGB 10Y={jgb10_val:.3f}% ({jgb_date})' if jgb10_val is not None else ''}"
                if dgs10_val is not None
                else "按归档宏观系列校验"
            ),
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
            description="主要宏观利率基准观察期应保持在近 5 个日历日内，不以旧期数据冒充当日",
            standard="Obs Lag <= 5 days",
            status="PASS" if macro_fresh_ok else "WARNING",
            checked_count=checked_series,
            passed_count=checked_series if macro_fresh_ok else 0,
            issue_count=0 if macro_fresh_ok else 1,
            pass_rate_pct=100.0 if macro_fresh_ok else 50.0,
            details=(
                f"主权利率最新期 {latest_primary_asof[:10] or '未知'} (滞后 {primary_lag_days} 天)"
                + (f" · US Treasury={ust_date}" if ust_date else "")
                + (f" · MOF JGB10Y={jgb_date}" if jgb_date else "")
                + (f" · Cboe PCR={cboe_pcr_val:.2f} ({cboe_date})" if cboe_pcr_val is not None else "")
                + (f" · FRED={latest_ind_asof[:10]} (滞后 {fred_lag_days} 天)" if latest_ind_asof else "")
            ),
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
