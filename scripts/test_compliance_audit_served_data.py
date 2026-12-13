# -*- coding: utf-8 -*-
"""合规审计检查的是页面实际使用的数据：结论与各页面一致，没有样本的规则不算通过。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.governance_and_pipeline.audit_dimensions import AuditRuleResult, NOT_CHECKED, summarize_dimension
from finance_tools.governance_and_pipeline.data_compliance_audit_engine import DataComplianceAuditEngine, ServedSnapshot
from financial_reporting.watersource_terminal_service import WatersourceTerminalService
from scripts.test_support.fixtures import project_temp

OLD_CLOSE = "2026-12-11T21:00:00Z"   # 距今多少小时都无所谓：是否过期只看报价自带的判定


def _quote(status: str = "PREVIOUS_CLOSE", price: float = 100.0, stamp: str = OLD_CLOSE) -> dict:
    valid = status != "STALE_BLOCKED"
    return {"is_valid": valid, "data_status": status, "price": price if valid else None, "raw_price": price,
            "timestamp_iso": stamp}


def _rules(summary) -> dict:
    return {rule.rule_id: rule for rule in summary.rules}


def _event(status: str, fact: bool, url: str = "https://example.gov/doc", entities=("甲公司",)) -> dict:
    return {"verification_status": status, "counts_as_fact": fact, "url": url, "involved_entities": list(entities),
            "source_publisher": "某发布方"}


class TestQuotesAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = DataComplianceAuditEngine(project_temp(self, "audit-quotes-"))
        self.core = {ticker: _quote() for ticker in self.engine.TIER0_CORE}

    def test_last_session_close_is_not_reported_stale(self) -> None:
        # 旧实现按“超过 48 小时”判过期，周末会把周五的收盘价全部报成过期
        summary, anomalies = self.engine.audit_quotes(self.core)
        rules = _rules(summary)
        self.assertEqual([r.status for r in summary.rules], ["PASS"] * 4)
        self.assertEqual(rules["R-Q03"].checked_count, len(self.core))
        self.assertEqual(anomalies, [])
        self.assertEqual((summary.health_score, summary.status), (100.0, "HEALTHY"))

    def test_quotes_blocked_by_the_freshness_gate_are_reported(self) -> None:
        quotes = {**self.core, "AAA": _quote("STALE_BLOCKED"), "BBB": _quote("STALE_BLOCKED")}
        summary, anomalies = self.engine.audit_quotes(quotes)
        rule = _rules(summary)["R-Q03"]
        self.assertEqual((rule.status, rule.issue_count), ("WARNING", 2))
        stale = next(a for a in anomalies if a.item_id == "QUOTE-STALE-BATCH")
        self.assertEqual(sorted(stale.affected_tickers), ["AAA", "BBB"])

    def test_bad_price_future_time_and_missing_core_ticker(self) -> None:
        quotes = dict(self.core)
        missing = self.engine.TIER0_CORE[0]
        del quotes[missing]
        quotes["NEG"] = _quote(price=-1.0)
        quotes["FUT"] = _quote(stamp=(datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        summary, anomalies = self.engine.audit_quotes(quotes)
        rules = _rules(summary)
        self.assertEqual((rules["R-Q01"].status, rules["R-Q01"].issue_count), ("FAIL", 1))
        self.assertEqual((rules["R-Q02"].status, rules["R-Q02"].issue_count), ("FAIL", 1))
        self.assertEqual((rules["R-Q04"].status, rules["R-Q04"].issue_count), ("WARNING", 1))
        self.assertIn(f"QUOTE-MISSING-{missing}", {a.item_id for a in anomalies})
        self.assertEqual(summary.status, "ANOMALOUS")

    def test_no_quotes_means_not_checked(self) -> None:
        summary, _ = self.engine.audit_quotes({})
        rules = _rules(summary)
        for rule_id in ("R-Q01", "R-Q02", "R-Q03"):
            self.assertEqual(rules[rule_id].status, NOT_CHECKED)
            self.assertIsNone(rules[rule_id].pass_rate_pct)
        self.assertEqual(rules["R-Q04"].status, "WARNING")   # 重点标的名单仍然查了：全部缺报价


class TestMacroAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = DataComplianceAuditEngine(project_temp(self, "audit-macro-"))

    def test_volatility_rule_without_a_reading_is_not_a_pass(self) -> None:
        summary, _ = self.engine.audit_macro({})
        rule = _rules(summary)["R-M02"]
        self.assertEqual((rule.status, rule.checked_count), (NOT_CHECKED, 0))
        self.assertGreaterEqual(summary.unchecked_rules, 1)
        self.assertNotEqual(summary.status, "HEALTHY")

    def test_volatility_rule_uses_the_reading_the_pages_use(self) -> None:
        normal = _rules(self.engine.audit_macro({"^VIX": _quote(price=23.25)})[0])["R-M02"]
        self.assertEqual((normal.status, normal.checked_count), ("PASS", 1))
        self.assertIn("23.25", normal.details)
        absurd = _rules(self.engine.audit_macro({"^VIX": _quote(price=500.0)})[0])["R-M02"]
        self.assertEqual(absurd.status, "FAIL")


class TestRadarAndLedgerAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = DataComplianceAuditEngine(project_temp(self, "audit-radar-"))
        self.recent = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def test_counts_follow_the_source_registry_verdicts(self) -> None:
        events = [
            _event("Confirmed_Fact", True), _event("Confirmed_Fact", True, url=""),
            _event("Corroborated_Report", False), _event("Unregistered_Source", False),
            _event("Unverified_Rumor", False),
        ]
        summary, anomalies = self.engine.audit_radar(events, self.recent)
        rules = _rules(summary)
        self.assertEqual((rules["R-E01"].checked_count, rules["R-E01"].issue_count, rules["R-E01"].status), (5, 1, "WARNING"))
        self.assertIn("1 条待核实传闻", rules["R-E01"].details)
        # 只有当作事实使用的两条需要原文出处；媒体报道、未登记来源、传闻不计入
        self.assertEqual((rules["R-E02"].checked_count, rules["R-E02"].issue_count), (2, 1))
        self.assertEqual(rules["R-E03"].status, "PASS")
        self.assertIn("RADAR-UNREGISTERED", {a.item_id for a in anomalies})

    def test_stale_cycle_and_empty_store(self) -> None:
        old = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        summary, anomalies = self.engine.audit_radar([_event("Confirmed_Fact", True)], old)
        self.assertEqual(_rules(summary)["R-E03"].status, "WARNING")
        self.assertIn("RADAR-CYCLE-STALE", {a.item_id for a in anomalies})

        empty, anomalies = self.engine.audit_radar([], None)
        self.assertEqual([r.status for r in empty.rules], [NOT_CHECKED] * 3)
        self.assertEqual((empty.status, empty.health_score), (NOT_CHECKED, None))
        self.assertEqual(anomalies, [])

    def test_ledger_reports_one_check_as_one_rule(self) -> None:
        summary, anomalies = self.engine.audit_ledger()   # 临时目录里没有账本
        self.assertEqual([r.rule_id for r in summary.rules], ["R-L01"])
        self.assertEqual(summary.rules[0].status, "FAIL")
        self.assertEqual(summary.status, "ANOMALOUS")
        self.assertIn("LEDGER-HASH-BREAK", {a.item_id for a in anomalies})


class TestScoringRule(unittest.TestCase):
    @staticmethod
    def _rule(status: str, checked: int) -> AuditRuleResult:
        return AuditRuleResult(rule_id="X", name_zh="x", dimension="D", description="", standard="", status=status,
                               checked_count=checked, passed_count=checked, issue_count=0, pass_rate_pct=100.0)

    def test_unchecked_rules_neither_pass_nor_count(self) -> None:
        summary = summarize_dimension(
            "D", "某分类", [self._rule("PASS", 10), self._rule("WARNING", 10), self._rule("PASS", 0)], total_records=20)
        self.assertEqual(summary.health_score, 75.0)   # (1 + 0.5) / 2，未查验的那条不参与
        self.assertEqual((summary.passed_rules, summary.unchecked_rules, summary.status), (1, 1, "WARNING"))

    def test_nothing_checked_gives_no_score(self) -> None:
        summary = summarize_dimension("D", "某分类", [self._rule("PASS", 0)], total_records=0)
        self.assertEqual((summary.health_score, summary.status), (None, NOT_CHECKED))

    def test_overall_score_skips_unscored_categories(self) -> None:
        engine = DataComplianceAuditEngine(project_temp(self, "audit-overall-"))
        report = engine.run_full_audit(ServedSnapshot(quotes={}, events=[], latest_event_cycle_at=None))
        scored = [d.health_score for d in report.dimensions.values() if d.health_score is not None]
        self.assertIsNone(report.dimensions["RADAR"].health_score)
        self.assertEqual(report.overall_health_score, round(sum(scored) / len(scored), 1) if scored else None)
        self.assertNotEqual(report.overall_status, "HEALTHY")


class TestAuditAgreesWithThePages(unittest.TestCase):
    """用当前检出的真实数据：审计里的数量与各页面接口给出的数量相同。"""

    def test_counts_match_what_the_pages_serve(self) -> None:
        svc = WatersourceTerminalService(PROJECT_ROOT, auto_seed_board=False)
        report = svc.get_data_integrity_audit(force_refresh=True)["data"]
        quotes, _ = svc._read_latest_raw_quotes()
        events = svc.get_events(limit=1)["data"]

        quote_rules = {r["rule_id"]: r for r in report["dimensions"]["QUOTES"]["rules"]}
        self.assertEqual(quote_rules["R-Q01"]["checked_count"], len(quotes))
        self.assertEqual(quote_rules["R-Q03"]["issue_count"],
                         sum(1 for q in quotes.values() if not q.get("is_valid")))

        radar_rules = {r["rule_id"]: r for r in report["dimensions"]["RADAR"]["rules"]}
        self.assertEqual(radar_rules["R-E01"]["checked_count"], events["total_events"])
        self.assertEqual(radar_rules["R-E01"]["issue_count"],
                         events["verification_counts"].get("Unregistered_Source", 0))
        self.assertEqual(radar_rules["R-E02"]["checked_count"],
                         events["verification_counts"].get("Confirmed_Fact", 0))


if __name__ == "__main__":
    unittest.main()
