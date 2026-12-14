# -*- coding: utf-8 -*-
"""设置页消息条数按去重后计；采集中心行情卡的达标率按最新行情实算，不再写死 100%。"""

from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.terminal_mixins import _pipeline_audit_mixin as audit_mod  # noqa: E402
from financial_reporting.terminal_mixins.event_mixin import TerminalEventMixin  # noqa: E402


def _make_db(path: Path) -> None:
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE radar_events (event_id TEXT, raw_hash TEXT, title TEXT, published_at TEXT, source_name TEXT,"
            " url TEXT, collected_at TEXT, verification_status TEXT, credibility_tier TEXT, evidence_sha256 TEXT)"
        )
        rows = [
            ("e1", "h1", "Fed holds rates", "2026-12-01T10:00:00Z", "Reuters", "https://r.com/a", "1", "Confirmed_Fact", "Official", "x"),
            ("e2", "h2", "Fed  holds rates", "2026-12-01T10:00:00Z", "Reuters", "https://r.com/feed", "2", "Confirmed_Fact", "Official", None),
            ("e3", "h3", "Chip demand rises", "2026-12-02T10:00:00Z", "Nikkei", "https://n.com/b", "3", "Unverified_Rumor", "Media", None),
            ("e4", "h4", "Excluded item", "2026-12-03T10:00:00Z", "Nikkei", "https://n.com/c", "4", "Confirmed_Fact", "Media", None),
        ]
        conn.executemany("INSERT INTO radar_events VALUES (?,?,?,?,?,?,?,?,?,?)", rows)


class RadarEventStatsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "event_radar.sqlite3"
        _make_db(self.db)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_dedupes_and_skips_excluded(self) -> None:
        stats = audit_mod.radar_event_stats(self.db, {"e4": "h4"})
        self.assertEqual(stats["total_events"], 2)
        self.assertEqual(stats["confirmed_facts"], 1)
        self.assertEqual(stats["quarantined_rumors"], 1)
        self.assertEqual(stats["official_certificates"], 1)
        self.assertEqual(stats["quarantine_rate_pct"], 50.0)

    def test_switch_off_counts_raw_rows(self) -> None:
        with mock.patch.object(audit_mod, "data_hygiene_flag", return_value=False):
            stats = audit_mod.radar_event_stats(self.db, {})
        self.assertEqual(stats["total_events"], 4)

    def test_missing_db(self) -> None:
        stats = audit_mod.radar_event_stats(Path(self.tmp.name) / "none.sqlite3", {})
        self.assertEqual(stats["total_events"], 0)


class QuoteValidRateTest(unittest.TestCase):
    def _stub(self, quotes):
        class Stub(TerminalEventMixin):
            def _read_latest_raw_quotes(self_inner):
                return quotes, None
        return Stub.__new__(Stub)

    def test_rate_from_latest_quotes(self) -> None:
        stub = self._stub({"A": {"is_valid": True}, "B": {"is_valid": False}, "C": {"is_valid": True}, "D": {}})
        self.assertEqual(stub._quote_valid_rate_pct(), 50.0)

    def test_no_quotes_is_unknown(self) -> None:
        self.assertIsNone(self._stub({})._quote_valid_rate_pct())


if __name__ == "__main__":
    unittest.main()
