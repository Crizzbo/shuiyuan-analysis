# -*- coding: utf-8 -*-
"""合规审计维度 1: 市场行情与收盘快照 (QUOTES)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Mapping, Set, Tuple

from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from finance_tools.governance_and_pipeline.data_readiness_tracker import excluded_quote_stamps, is_excluded_quote

from .common import (
    AuditRuleResult,
    DataAnomalyItem,
    DimensionAuditSummary,
    _QUOTE_NAME_RE,
    _parse_ts_utc,
    _utc_now_iso,
    summarize_dimension,
)


class AuditQuotesMixin:
    """市场行情与收盘快照合规检查."""

    def audit_quotes(self, quotes: Mapping[str, Mapping[str, Any]]) -> Tuple[DimensionAuditSummary, List[DataAnomalyItem]]:
        """检查页面实际使用的最新报价：数值是否有效、时间是否超前、是否通过时效核验、重点标的是否齐全。

        时效以报价自带的判定为准（行情时效门禁按各市场交易日历给出），这里不另设小时数分界，
        周末与节假日因此不会把上一个交易日的收盘价判成过期。
        """
        anomalies: List[DataAnomalyItem] = []
        rems = self._get_remediations()
        now_ts = time.time()
        total = len(quotes)

        bad_price: List[str] = []
        future: List[str] = []
        blocked: List[str] = []
        baseline = 0
        for ticker, row in quotes.items():
            price = row.get("raw_price") if row.get("raw_price") is not None else row.get("price")
            if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
                bad_price.append(ticker)
            stamp, _ = _parse_ts_utc(row.get("timestamp_iso"))
            if stamp is not None and stamp.timestamp() > now_ts + 300:
                future.append(ticker)
            if not row.get("is_valid") or row.get("data_status") == "STALE_BLOCKED":
                blocked.append(ticker)
            elif row.get("data_status") == "PREVIOUS_CLOSE":
                baseline += 1

        def batch(anom_id: str, tickers: List[str], issue_type: str, severity: str, title: str, description: str,
                  expected: str) -> None:
            anomalies.append(DataAnomalyItem(
                item_id=anom_id, dimension="QUOTES", ticker=f"{len(tickers)} 只标的", market="ALL",
                issue_type=issue_type, severity=severity, title=title,
                description=f"{description}（如 {'、'.join(tickers[:8])}）",
                current_value=f"{len(tickers)} / {total}", expected_standard=expected, detected_at=_utc_now_iso(),
                remediation_action="RECOLLECT", status=self._rem_status(rems, anom_id), affected_tickers=tickers[:30],
            ))

        if bad_price:
            batch("QUOTE-PRICE-BATCH", bad_price, "CORRUPT", "ERROR", f"{len(bad_price)} 条报价的价格无效",
                  "价格不是大于零的有限数", "价格为大于零的有限数")
        if future:
            batch("QUOTE-FUTURE-BATCH", future, "CORRUPT", "ERROR", f"{len(future)} 条报价的时间晚于当前时间",
                  "报价时间超前于当前时间五分钟以上", "报价时间不晚于当前时间")
        if blocked:
            batch("QUOTE-STALE-BATCH", blocked, "STALE", "WARNING", f"{len(blocked)} 条报价没有通过时效核验",
                  "按所在市场的交易日历，这些报价不属于最近一个交易时段", "属于最近一个交易时段")

        usable = {t for t, row in quotes.items() if row.get("is_valid")}
        missing_core = [t for t in self.TIER0_CORE if t not in usable]
        for ticker in missing_core:
            anom_id = f"QUOTE-MISSING-{ticker}"
            anomalies.append(DataAnomalyItem(
                item_id=anom_id, dimension="QUOTES", ticker=ticker, market=QuoteFreshnessGateway.market_of_ticker(ticker),
                issue_type="INCOMPLETE", severity="WARNING", title=f"重点标的 {ticker} 没有可用报价",
                description=f"页面当前拿不到 {ticker} 的有效报价", current_value="没有报价",
                expected_standard="有通过时效核验的报价", detected_at=_utc_now_iso(),
                remediation_action="RECOLLECT", status=self._rem_status(rems, anom_id), affected_tickers=[ticker],
            ))

        def rule(rule_id: str, name: str, description: str, standard: str, issues: int, fail_status: str,
                 details: str, checked: int = total) -> AuditRuleResult:
            return AuditRuleResult(
                rule_id=rule_id, name_zh=name, dimension="QUOTES", description=description, standard=standard,
                status="PASS" if issues == 0 else fail_status, checked_count=checked,
                passed_count=max(0, checked - issues), issue_count=issues,
                pass_rate_pct=round(max(0, checked - issues) / max(checked, 1) * 100, 2), details=details,
            )

        core_total = len(self.TIER0_CORE)
        rules = [
            rule("R-Q01", "报价数值有效", "页面使用的每一条最新报价，价格都应是大于零的有限数",
                 "价格为大于零的有限数", len(bad_price), "FAIL",
                 f"检查页面使用的 {total:,} 条最新报价，{len(bad_price)} 条价格无效"),
            rule("R-Q02", "报价时间不超前", "报价时间不应晚于当前时间", "不晚于当前时间五分钟", len(future), "FAIL",
                 f"{total:,} 条报价里 {len(future)} 条时间超前"),
            rule("R-Q03", "报价通过时效核验", "按各市场交易日历，报价应属于最近一个交易时段",
                 "行情时效门禁判定为有效", len(blocked), "WARNING",
                 f"{total:,} 条报价里 {len(blocked)} 条没有通过时效核验；通过的报价中 {baseline:,} 条为前收盘基准"),
            rule("R-Q04", "重点标的有可用报价", "重点标的都应有通过时效核验的报价", "重点标的全部有报价",
                 len(missing_core), "WARNING",
                 f"{core_total} 只重点标的里 {core_total - len(missing_core)} 只有可用报价"
                 + (f"，缺 {'、'.join(missing_core)}" if missing_core else ""), checked=core_total),
        ]
        summary = summarize_dimension(
            "QUOTES", "最新行情", rules, total_records=total,
            corrupt_count=len(bad_price) + len(future), incomplete_count=len(missing_core), warning_count=len(blocked),
        )
        return summary, anomalies

    def _audit_quotes_from_raw_files(self) -> Tuple[DimensionAuditSummary, List[DataAnomalyItem]]:
        """已停用（2026-12-13）：旧实现自己扫描逐票行情文件并按小时数判断是否过期。

        它检查的不是页面使用的那份行情（页面的报价主要来自全市场收盘汇总），判定口径也与时效门禁不同，
        周末会把上一个交易日的收盘价报成过期。现由 audit_quotes 检查页面实际使用的报价；本函数不再被调用。
        """
        rules: List[AuditRuleResult] = []
        anomalies: List[DataAnomalyItem] = []
        rems = self._get_remediations()

        raw_dir = self.data_dir / "google-finance" / "raw"
        latest_by_ticker: Dict[str, Tuple[str, Path]] = {}
        unmatched_files: List[Path] = []

        excluded_stamps = excluded_quote_stamps()
        if raw_dir.is_dir():
            try:
                with os.scandir(raw_dir) as it:
                    for entry in it:
                        if not entry.is_file() or not entry.name.endswith(".json") or entry.name.startswith("."):
                            continue
                        if entry.name[:15] in excluded_stamps:
                            try:
                                p = Path(entry.path)
                                if is_excluded_quote(p, json.loads(p.read_text(encoding="utf-8"))):
                                    continue
                            except Exception:
                                continue
                        m = _QUOTE_NAME_RE.match(entry.name)
                        if not m:
                            unmatched_files.append(Path(entry.path))
                            continue
                        ts_prefix, tk_raw = m.group(1), m.group(2).upper()
                        prev = latest_by_ticker.get(tk_raw)
                        if prev is None or ts_prefix >= prev[0]:
                            latest_by_ticker[tk_raw] = (ts_prefix, Path(entry.path))
            except OSError:
                pass

        # 优先纳入 Tier-0 核心标的最新文件，再补足最新按时间戳排序的样本（最多 200 只避免阻塞）
        ordered_entries = sorted(latest_by_ticker.items(), key=lambda kv: kv[1][0], reverse=True)
        selected: List[Path] = []
        selected_set: Set[Path] = set()
        matched_paths: Set[Path] = {p for _, p in latest_by_ticker.values()}
        for core_tk in self.TIER0_CORE:
            if core_tk in latest_by_ticker:
                p = latest_by_ticker[core_tk][1]
                selected.append(p)
                selected_set.add(p)
        for _, (_, p) in ordered_entries:
            if len(selected) >= 200:
                break
            if p not in selected_set:
                selected.append(p)
                selected_set.add(p)
        for p in unmatched_files[:20]:
            if p not in selected_set:
                selected.append(p)
                selected_set.add(p)

        total_checked = len(selected)
        now_ts = time.time()

        invalid_price_count = 0
        future_ts_count = 0
        invalid_ts_format_count = 0
        stale_count = 0
        seen_tickers: Set[str] = set(latest_by_ticker.keys())

        invalid_ts_tickers: List[str] = []
        stale_tickers: List[str] = []

        for fpath in selected:
            try:
                data = json.loads(fpath.read_text(encoding="utf-8"))
            except Exception:
                invalid_price_count += 1
                anom_id = f"QUOTE-JSON-{fpath.stem[:16]}"
                anomalies.append(
                    DataAnomalyItem(
                        item_id=anom_id,
                        dimension="QUOTES",
                        ticker=fpath.stem.split("_")[-3] if len(fpath.stem.split("_")) >= 3 else "UNKNOWN",
                        market="US",
                        issue_type="CORRUPT",
                        severity="ERROR",
                        title="行情快照文件损坏",
                        description=f"行情快照 JSON 损坏无法反序列化: {fpath.name}",
                        current_value="PARSE_ERROR",
                        expected_standard="有效 JSON 格式",
                        detected_at=_utc_now_iso(),
                        remediation_action="RECOLLECT",
                        status=self._rem_status(rems, anom_id),
                    )
                )
                continue

            # 兼容 standard quotes 字典、legacy securities 列表及平铺字段（旧版打包文件跳过已有更新逐票快照的标的）
            is_legacy_pack = fpath not in matched_paths
            quotes_dict = data.get("quotes") if isinstance(data.get("quotes"), dict) else None
            rows_to_check: List[Tuple[str, Dict[str, Any]]] = []
            if quotes_dict:
                for k, v in quotes_dict.items():
                    if isinstance(v, dict):
                        tk = str(v.get("ticker") or k).upper()
                        if is_legacy_pack and tk in latest_by_ticker:
                            continue
                        rows_to_check.append((tk, v))
            elif isinstance(data.get("securities"), list):
                for sec in data["securities"]:
                    if isinstance(sec, dict):
                        tk = str(sec.get("ticker") or "").upper()
                        if tk and tk not in latest_by_ticker:
                            sec_copy = dict(sec)
                            sec_copy.setdefault("timestamp_iso", sec.get("timestamp_iso") or data.get("extracted_at"))
                            rows_to_check.append((tk, sec_copy))
            elif isinstance(data.get("cells"), dict):
                continue
            elif isinstance(data, dict):
                tk = str(data.get("ticker") or data.get("symbol") or "").upper()
                if not (is_legacy_pack and tk in latest_by_ticker):
                    rows_to_check.append((tk or "UNKNOWN", data))

            for ticker, row in rows_to_check:
                if ticker:
                    seen_tickers.add(ticker)
                market = "JP" if QuoteFreshnessGateway.market_of_ticker(ticker) == "JP" else str(row.get("market") or "US").upper()

                price = row.get("current_price")
                if price is None:
                    price = row.get("price")
                is_valid_price = not isinstance(price, bool) and isinstance(price, (int, float)) and price > 0 and math.isfinite(price)
                if not is_valid_price:
                    invalid_price_count += 1
                    anom_id = f"QUOTE-PRICE-{ticker}"
                    anomalies.append(
                        DataAnomalyItem(
                            item_id=anom_id,
                            dimension="QUOTES",
                            ticker=ticker or "UNKNOWN",
                            market=market,
                            issue_type="CORRUPT",
                            severity="ERROR",
                            title=f"{ticker} 行情价格异常",
                            description=f"提取到的股票价格为非法值: {price} ({fpath.name})，严禁入账",
                            current_value=str(price),
                            expected_standard="Price > 0.0 (正实数)",
                            detected_at=_utc_now_iso(),
                            remediation_action="RECOLLECT",
                            status=self._rem_status(rems, anom_id),
                        )
                    )

                ts_str = row.get("timestamp_iso") or data.get("timestamp_utc") or data.get("as_of") or data.get("acquired_at")
                dt_utc, _ = _parse_ts_utc(ts_str)
                if dt_utc is None or row.get("session_type") == "invalid_timestamp":
                    invalid_ts_format_count += 1
                    invalid_ts_tickers.append(ticker)
                else:
                    if dt_utc.timestamp() > now_ts + 300:
                        future_ts_count += 1
                        anom_id = f"QUOTE-FUTURE-{ticker}"
                        anomalies.append(
                            DataAnomalyItem(
                                item_id=anom_id,
                                dimension="QUOTES",
                                ticker=ticker,
                                market=market,
                                issue_type="CORRUPT",
                                severity="ERROR",
                                title=f"{ticker} 时间戳未来倒挂异常",
                                description=f"行情时间戳早于当前系统基准时间: {ts_str}",
                                current_value=str(ts_str),
                                expected_standard=f"Timestamp <= {_utc_now_iso()}",
                                detected_at=_utc_now_iso(),
                                remediation_action="RECOLLECT",
                                status=self._rem_status(rems, anom_id),
                            )
                        )
                    age_hours = (now_ts - dt_utc.timestamp()) / 3600.0
                    is_weekend = datetime.now(timezone.utc).weekday() in (5, 6)
                    stale_limit = 96.0 if (is_weekend or row.get("session_type") == "previous_close_baseline") else 48.0
                    if age_hours > stale_limit:
                        stale_count += 1
                        stale_tickers.append(ticker)

        if invalid_ts_format_count > 0:
            anom_id = "QUOTE-INVALID-TS-BATCH"
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="QUOTES",
                    ticker=f"{invalid_ts_format_count} 只标的",
                    market="ALL",
                    issue_type="CORRUPT",
                    severity="WARNING",
                    title=f"共 {invalid_ts_format_count} 只最新快照时间戳缺少时区标识 (invalid_timestamp)",
                    description=f"受检最新快照中有 {invalid_ts_format_count} 只时间戳缺乏明确时区后缀（如 {', '.join(invalid_ts_tickers[:8])}），触发门禁阻断，建议重跑 Google Sheets 同步刷新",
                    current_value=f"{invalid_ts_format_count}/{total_checked} invalid_timestamp",
                    expected_standard="Strict ISO-8601 UTC 或带 EDT/EST/JST 后缀",
                    detected_at=_utc_now_iso(),
                    remediation_action="RECOLLECT",
                    status=self._rem_status(rems, anom_id),
                    affected_tickers=invalid_ts_tickers[:30],
                )
            )

        if stale_count > 0:
            anom_id = "QUOTE-STALE-BATCH"
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="QUOTES",
                    ticker=f"{stale_count} 只标的",
                    market="ALL",
                    issue_type="STALE",
                    severity="WARNING",
                    title=f"共 {stale_count} 只行情快照超期停滞 (>48h)",
                    description=f"检测到 {stale_count} 只抽样快照滞后超过交易日窗口（如 {', '.join(stale_tickers[:8])}），已触发超期拦截，需同步最新 Google Sheets 行情",
                    current_value=f"{stale_count}/{total_checked} stale",
                    expected_standard="交易日最新快照及时同步",
                    detected_at=_utc_now_iso(),
                    remediation_action="RECOLLECT",
                    status=self._rem_status(rems, anom_id),
                    affected_tickers=stale_tickers[:30],
                )
            )

        missing_tier0 = [t for t in self.TIER0_CORE if t not in seen_tickers]
        for mt in missing_tier0:
            anom_id = f"QUOTE-MISSING-{mt}"
            anomalies.append(
                DataAnomalyItem(
                    item_id=anom_id,
                    dimension="QUOTES",
                    ticker=mt,
                    market=QuoteFreshnessGateway.market_of_ticker(mt),
                    issue_type="INCOMPLETE",
                    severity="WARNING",
                    title=f"核心旗舰标的 {mt} 暂无行情快照",
                    description=f"系统重要性标的 {mt} 在本地行情目录中未探测到已落盘快照",
                    current_value="MISSING",
                    expected_standard="已落盘并且时效有效",
                    detected_at=_utc_now_iso(),
                    remediation_action="RECOLLECT",
                    status=self._rem_status(rems, anom_id),
                    affected_tickers=[mt],
                )
            )

        total_catalog_tickers = len(latest_by_ticker)
        stale_or_bad_ts = invalid_ts_format_count + stale_count

        r1 = AuditRuleResult(
            rule_id="R-Q01",
            name_zh="行情报价数值真实性与非负检测",
            dimension="QUOTES",
            description="解析 quotes.current_price 与 price 字段，价格必须为大于 0 的有限浮点数",
            standard="Price > 0.0 (Finite Float)",
            status="PASS" if invalid_price_count == 0 else "FAIL",
            checked_count=total_checked,
            passed_count=max(0, total_checked - invalid_price_count),
            issue_count=invalid_price_count,
            pass_rate_pct=round((max(0, total_checked - invalid_price_count) / max(total_checked, 1)) * 100, 2),
            details=f"抽检最新 {total_checked} 只标的快照（全库已归档 {total_catalog_tickers} 只），发现 {invalid_price_count} 笔异常价格",
        )
        r2 = AuditRuleResult(
            rule_id="R-Q02",
            name_zh="时钟真实性与未来时间戳倒挂拦截",
            dimension="QUOTES",
            description="快照时间戳不得超前于当前物理时钟，严禁伪造未来行情",
            standard="Timestamp <= Now + 5m",
            status="PASS" if future_ts_count == 0 else "FAIL",
            checked_count=total_checked,
            passed_count=max(0, total_checked - future_ts_count),
            issue_count=future_ts_count,
            pass_rate_pct=round((max(0, total_checked - future_ts_count) / max(total_checked, 1)) * 100, 2),
            details=f"核验 {total_checked} 份快照，{future_ts_count} 笔未来时间倒挂",
        )
        r3 = AuditRuleResult(
            rule_id="R-Q03",
            name_zh="时间戳时区合规与交易时段新鲜度门禁",
            dimension="QUOTES",
            description="时间戳必须显式携带时区信息 (UTC/EST/EDT/JST) 且处于有效交易日更新窗口内",
            standard="Valid TZ & Fresh Session",
            status="PASS" if stale_or_bad_ts == 0 else "WARNING",
            checked_count=total_checked,
            passed_count=max(0, total_checked - stale_or_bad_ts),
            issue_count=stale_or_bad_ts,
            pass_rate_pct=round((max(0, total_checked - stale_or_bad_ts) / max(total_checked, 1)) * 100, 2),
            details=f"抽检 {total_checked} 只：时区缺失/非法 {invalid_ts_format_count} 只，超期滞后 {stale_count} 只",
        )
        r4 = AuditRuleResult(
            rule_id="R-Q04",
            name_zh="核心旗舰资产池行情覆盖度检查",
            dimension="QUOTES",
            description="美股七巨头、核心指数及东证芯片龙头必须 100% 具备已归档行情底账",
            standard="Tier-0 Coverage = 100%",
            status="PASS" if len(missing_tier0) == 0 else "WARNING",
            checked_count=len(self.TIER0_CORE),
            passed_count=len(self.TIER0_CORE) - len(missing_tier0),
            issue_count=len(missing_tier0),
            pass_rate_pct=round(((len(self.TIER0_CORE) - len(missing_tier0)) / len(self.TIER0_CORE)) * 100, 2),
            details=f"检查 {len(self.TIER0_CORE)} 只核心标的，已覆盖 {len(self.TIER0_CORE) - len(missing_tier0)} 只",
        )
        rules.extend([r1, r2, r3, r4])

        passed_rules = sum(r.status == "PASS" for r in rules)
        corrupt_cnt = invalid_price_count + future_ts_count
        incomplete_cnt = len(missing_tier0)
        warning_cnt = stale_or_bad_ts

        fresh_bonus = (max(0, total_checked - stale_or_bad_ts) / max(total_checked, 1)) * 25.0
        base_score = ((passed_rules / len(rules)) * 75.0) + fresh_bonus - corrupt_cnt * 3.0
        health = max(0.0, min(100.0, base_score))

        summary = DimensionAuditSummary(
            dimension="QUOTES",
            name_zh="市场行情与收盘快照",
            health_score=round(health, 1),
            status="HEALTHY" if health >= 90 and corrupt_cnt == 0 else "WARNING" if corrupt_cnt == 0 and health >= 40 else "ANOMALOUS",
            total_records=total_catalog_tickers,
            rule_count=len(rules),
            passed_rules=passed_rules,
            corrupt_count=corrupt_cnt,
            incomplete_count=incomplete_cnt,
            warning_count=warning_cnt,
            rules=rules,
        )
        return summary, anomalies
