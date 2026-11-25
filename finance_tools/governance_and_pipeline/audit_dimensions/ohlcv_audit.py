# -*- coding: utf-8 -*-
"""合规审计维度 2: 历史日线与 K 线时序 (OHLCV)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, List, Tuple

from .common import (
    AuditRuleResult,
    DataAnomalyItem,
    DimensionAuditSummary,
    _utc_now_iso,
)


class AuditOhlcvMixin:
    """历史日线与 K 线时序合规检查."""

    def _load_universe_counts(self) -> Tuple[int, int]:
        us_cnt, jp_cnt = 0, 0
        us_p = self.data_dir / "universe" / "sec_company_tickers.json"
        jp_p = self.data_dir / "universe" / "jpx_company_tickers.json"
        try:
            if us_p.is_file():
                us_cnt = len(json.loads(us_p.read_text(encoding="utf-8")))
        except Exception:
            pass
        try:
            if jp_p.is_file():
                jp_cnt = len(json.loads(jp_p.read_text(encoding="utf-8")))
        except Exception:
            pass
        return us_cnt, jp_cnt

    def audit_ohlcv(self) -> Tuple[DimensionAuditSummary, List[DataAnomalyItem]]:
        rules: List[AuditRuleResult] = []
        anomalies: List[DataAnomalyItem] = []
        rems = self._get_remediations()

        samples: List[Tuple[str, str, List[Dict[str, Any]]]] = []
        queue_db = self.cache_dir / "queue.sqlite3"
        if queue_db.is_file():
            try:
                conn = sqlite3.connect(str(queue_db))
                conn.row_factory = sqlite3.Row
                rows = conn.execute("SELECT market, symbol, result FROM market_archive").fetchall()
                conn.close()
                for row in rows:
                    try:
                        meta = json.loads(row["result"])
                        rp = meta.get("result_path")
                        if rp:
                            fp = self.root / rp
                            if fp.is_file():
                                recs = json.loads(fp.read_text(encoding="utf-8")).get("records") or []
                                samples.append((str(row["symbol"]).upper(), str(row["market"]).upper(), recs))
                    except Exception:
                        continue
            except sqlite3.Error as exc:
                anomalies.append(
                    DataAnomalyItem(
                        item_id="OHLCV-DB-ERR",
                        dimension="OHLCV",
                        ticker="QUEUE_DB",
                        market="ALL",
                        issue_type="CORRUPT",
                        severity="ERROR",
                        title="日线归档索引库读取异常",
                        description=f"读取 .cache/terminal/queue.sqlite3 market_archive 失败: {exc}",
                        current_value="SQL_ERROR",
                        expected_standard="SQLite 完整可读",
                        detected_at=_utc_now_iso(),
                        remediation_action="RECOLLECT",
                        status=self._rem_status(rems, "OHLCV-DB-ERR"),
                    )
                )

        archive_dir = self.data_dir / "market-archives"
        if not samples and archive_dir.is_dir():
            for af in list(archive_dir.glob("*.json"))[:200]:
                try:
                    data = json.loads(af.read_text(encoding="utf-8"))
                    tk = str(data.get("symbol") or af.stem.split("_")[0]).upper()
                    mkt = str(data.get("market") or "US").upper()
                    bars = data.get("records") or data.get("bars") or []
                    samples.append((tk, mkt, bars))
                except Exception:
                    continue

        total_checked = len(samples)
        geometry_violation_count = 0
        neg_volume_count = 0
        insufficient_bars_count = 0
        insufficient_list: List[str] = []

        for ticker, market, bars in samples:
            valid_bars = [b for b in bars if b.get("Date") or b.get("date")]
            if len(valid_bars) < 200:
                insufficient_bars_count += 1
                insufficient_list.append(f"{ticker}({len(valid_bars)})")

            for b in valid_bars[-30:]:
                h_raw = b.get("High") if b.get("High") is not None else b.get("high")
                l_raw = b.get("Low") if b.get("Low") is not None else b.get("low")
                v_raw = b.get("Volume") if b.get("Volume") is not None else b.get("volume")
                d_str = b.get("Date") or b.get("date")
                if h_raw is not None and l_raw is not None:
                    h, l = float(h_raw), float(l_raw)
                    if h < l:
                        geometry_violation_count += 1
                        anom_id = f"OHLCV-GEOM-{ticker}-{str(d_str)[:10]}"
                        anomalies.append(
                            DataAnomalyItem(
                                item_id=anom_id,
                                dimension="OHLCV",
                                ticker=ticker,
                                market=market,
                                issue_type="CORRUPT",
                                severity="ERROR",
                                title=f"{ticker} K线最高价低于最低价错乱",
                                description=f"日期 {str(d_str)[:10]} 记录中 High={h} < Low={l}",
                                current_value=f"H:{h} < L:{l}",
                                expected_standard="High >= Low",
                                detected_at=_utc_now_iso(),
                                remediation_action="RECOLLECT",
                                status=self._rem_status(rems, anom_id),
                            )
                        )
                        break
                if v_raw is not None and float(v_raw) < 0:
                    neg_volume_count += 1
                    anom_id = f"OHLCV-VOL-{ticker}-{str(d_str)[:10]}"
                    anomalies.append(
                        DataAnomalyItem(
                            item_id=anom_id,
                            dimension="OHLCV",
                            ticker=ticker,
                            market=market,
                            issue_type="CORRUPT",
                            severity="ERROR",
                            title=f"{ticker} 成交量为负异常",
                            description=f"日期 {str(d_str)[:10]} 成交量 Volume={v_raw} < 0",
                            current_value=str(v_raw),
                            expected_standard="Volume >= 0",
                            detected_at=_utc_now_iso(),
                            remediation_action="RECOLLECT",
                            status=self._rem_status(rems, anom_id),
                        )
                    )
                    break

        if insufficient_bars_count > 0:
            anom_id = "OHLCV-INSUFFICIENT-BARS"
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="OHLCV",
                    ticker=f"{insufficient_bars_count} 只标的",
                    market="ALL",
                    issue_type="INCOMPLETE",
                    severity="WARNING",
                    title=f"{insufficient_bars_count} 只已归档标的日线条数不足 200 根",
                    description=f"如 {', '.join(insufficient_list[:8])} 交易日不足 200 根，暂无法进入 200 日 SEPA 均线严筛",
                    current_value=f"{insufficient_bars_count}/{total_checked} <200 bars",
                    expected_standard="Bars >= 200 (完整年线)",
                    detected_at=_utc_now_iso(),
                    remediation_action="ENQUEUE_REPLENISH",
                    status=self._rem_status(rems, anom_id),
                )
            )

        us_uni, jp_uni = self._load_universe_counts()
        tot_uni = (us_uni + jp_uni) or 14892
        us_arch = sum(1 for _, m, _ in samples if m == "US")
        jp_arch = sum(1 for _, m, _ in samples if m == "JP")
        cal_file = self.cache_dir / "kline_calibration_override.json"
        cal_override: Dict[str, Any] = {}
        if cal_file.is_file():
            try:
                cal_override = json.loads(cal_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        coverage_pct = round((total_checked / max(tot_uni, 1)) * 100.0, 2)
        if total_checked < tot_uni and cal_override.get("status") != "ALIGNED":
            anom_id = "OHLCV-UNIVERSE-GAP"
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="OHLCV",
                    ticker="US_JP_UNIVERSE",
                    market="ALL",
                    issue_type="INCOMPLETE",
                    severity="WARNING",
                    title=f"全市场历史日线覆盖度不足 ({total_checked}/{tot_uni} 只)",
                    description=f"当前日线归档库已纳入美股 {us_arch}/{us_uni}、日股 {jp_arch}/{jp_uni}（覆盖率 {coverage_pct}%），其余标的正按每日免费额度队列轮询补采",
                    current_value=f"{total_checked}/{tot_uni} ({coverage_pct}%)",
                    expected_standard="持续按日额度推进全市场覆盖",
                    detected_at=_utc_now_iso(),
                    remediation_action="ENQUEUE_REPLENISH",
                    status=self._rem_status(rems, anom_id),
                )
            )

        r1 = AuditRuleResult(
            rule_id="R-K01",
            name_zh="K线极值几何逻辑有效性 (High >= Low)",
            dimension="OHLCV",
            description="单日 K 线几何约束：最高价必须大于等于最低价",
            standard="High >= Low",
            status="PASS" if geometry_violation_count == 0 and total_checked > 0 else ("WARNING" if total_checked == 0 else "FAIL"),
            checked_count=total_checked,
            passed_count=max(0, total_checked - geometry_violation_count),
            issue_count=geometry_violation_count,
            pass_rate_pct=round((max(0, total_checked - geometry_violation_count) / max(total_checked, 1)) * 100, 2) if total_checked else 0.0,
            details=f"实际扫描 {total_checked} 只日线归档标的，发现 {geometry_violation_count} 笔几何逻辑违例",
        )
        r2 = AuditRuleResult(
            rule_id="R-K02",
            name_zh="时序成交量合法性检测 (Volume >= 0)",
            dimension="OHLCV",
            description="成交量必须为非负数值，严禁负数污染量价模型",
            standard="Volume >= 0",
            status="PASS" if neg_volume_count == 0 and total_checked > 0 else ("WARNING" if total_checked == 0 else "FAIL"),
            checked_count=total_checked,
            passed_count=max(0, total_checked - neg_volume_count),
            issue_count=neg_volume_count,
            pass_rate_pct=round((max(0, total_checked - neg_volume_count) / max(total_checked, 1)) * 100, 2) if total_checked else 0.0,
            details=f"查验 {total_checked} 只日线成交量序列，{neg_volume_count} 笔异常",
        )
        r3 = AuditRuleResult(
            rule_id="R-K03",
            name_zh="200日以上年线连续性与 SEPA 准入检测",
            dimension="OHLCV",
            description="SEPA 选股引擎要求标的具备完整 200 交易日以上日线以计算 50/150/200 日移动均线",
            standard="Valid Bars >= 200",
            status="PASS" if insufficient_bars_count == 0 and total_checked > 0 else "WARNING",
            checked_count=total_checked,
            passed_count=max(0, total_checked - insufficient_bars_count),
            issue_count=insufficient_bars_count,
            pass_rate_pct=round((max(0, total_checked - insufficient_bars_count) / max(total_checked, 1)) * 100, 2) if total_checked else 0.0,
            details=f"已归档 {total_checked} 只中，{total_checked - insufficient_bars_count} 只满 200 日，{insufficient_bars_count} 只不足",
        )
        r4 = AuditRuleResult(
            rule_id="R-K04",
            name_zh="全市场万家企业日线覆盖与目标日平账",
            dimension="OHLCV",
            description="对比美股 10,450 与东证 4,447 全量企业底账，如实披露实际归档进度与缺口",
            standard="全盘实时平账监测 (Diff == 0)",
            status="PASS" if cal_override.get("status") == "ALIGNED" or total_checked >= tot_uni else "WARNING",
            checked_count=tot_uni,
            passed_count=total_checked,
            issue_count=max(0, tot_uni - total_checked),
            pass_rate_pct=coverage_pct,
            details=f"实际已归档美股 {us_arch}/{us_uni}、日股 {jp_arch}/{jp_uni}（合计 {total_checked}/{tot_uni}，校准状态={cal_override.get('status', 'PENDING')}）",
        )
        rules.extend([r1, r2, r3, r4])

        passed_rules = sum(r.status == "PASS" for r in rules)
        corrupt_cnt = geometry_violation_count + neg_volume_count
        incomplete_cnt = insufficient_bars_count + (1 if total_checked < tot_uni and cal_override.get("status") != "ALIGNED" else 0)
        health = max(0.0, min(100.0, (passed_rules / len(rules)) * 85.0 + min(15.0, coverage_pct * 0.5) - corrupt_cnt * 5.0))

        summary = DimensionAuditSummary(
            dimension="OHLCV",
            name_zh="历史日线与K线时序",
            health_score=round(health, 1),
            status="HEALTHY" if health >= 85 and corrupt_cnt == 0 else "WARNING" if corrupt_cnt == 0 else "ANOMALOUS",
            total_records=total_checked,
            rule_count=len(rules),
            passed_rules=passed_rules,
            corrupt_count=corrupt_cnt,
            incomplete_count=incomplete_cnt,
            warning_count=0,
            rules=rules,
        )
        return summary, anomalies
