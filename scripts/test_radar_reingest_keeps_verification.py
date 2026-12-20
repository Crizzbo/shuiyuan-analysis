# -*- coding: utf-8 -*-
"""事件重复入库不得清掉人工核验结果（2026-12-14）：此前 INSERT OR REPLACE 先删旧行再插入，
凭据路径、凭据摘要、核验时间与 Confirmed_Fact 状态全部丢失。全部在临时目录里，不读写 data/。
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.events_and_verification._radar_storage_managers import RadarDatabaseManager  # noqa: E402
from financial_core.engines.event_radar_engine import RawNewsItem, StructuredEventSummary  # noqa: E402

NOW = datetime(2026, 12, 14, 8, 0, tzinfo=timezone.utc).isoformat()


def _item(content="未经证实的快讯"):
    return RawNewsItem(id="r1", title="某芯片工厂停产", content=content, source="Flash", published_at=NOW,
                       url="https://example.com/a")


def _summary(event_id, impact="传闻停产"):
    return StructuredEventSummary(
        event_id=event_id, timestamp=NOW, category="Physical_Plant_Disruption", involved_entities=["TSMC"],
        micro_physical_impact=impact, estimated_duration="未知", affected_business_segments=["代工"],
        severity_level="P1", requires_deep_analysis=False, raw_title="某芯片工厂停产", source_name="Flash",
        credibility_tier="Tier4_Public_Flash_Social", credibility_score=0.45,
        verification_status="Unverified_Rumor", verification_note="待核实")


class ReingestKeepsVerification(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="radar-upsert-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.db = RadarDatabaseManager(db_path=str(self.tmp / "radar.sqlite3"))
        self.item = _item()
        self.event_id = f"EVT_{self.item.raw_hash[:12].upper()}"
        self.db.insert_event(_summary(self.event_id), self.item, collected_at=NOW)

    def _row(self):
        with sqlite3.connect(self.db.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM radar_events").fetchall()
        self.assertEqual(len(rows), 1)
        return dict(rows[0])

    def test_verified_event_survives_reingest(self):
        self.assertTrue(self.db.confirm_event_verification(self.event_id, "data/evidence/a.pdf", "ab" * 32, NOW))
        self.db.insert_event(_summary(self.event_id, impact="更新后的摘要"), _item(), collected_at="2026-12-14T09:00:00+00:00")
        row = self._row()
        self.assertEqual(row["evidence_path"], "data/evidence/a.pdf")
        self.assertEqual(row["evidence_sha256"], "ab" * 32)
        self.assertEqual(row["verified_at"], NOW)
        self.assertEqual(row["verification_status"], "Confirmed_Fact")
        self.assertEqual(row["credibility_tier"], "Tier1_Official_Regulatory")
        self.assertEqual(row["requires_deep_analysis"], 1)
        self.assertEqual(row["micro_physical_impact"], "更新后的摘要")  # 非核验字段照常更新
        self.assertEqual(row["collected_at"], "2026-12-14T09:00:00+00:00")

    def test_unverified_event_updates_all_fields(self):
        summary = _summary(self.event_id)
        summary.verification_status = "Corroborated_Report"
        summary.credibility_score = 0.8
        self.db.insert_event(summary, _item(), collected_at=NOW)
        row = self._row()
        self.assertEqual(row["verification_status"], "Corroborated_Report")
        self.assertAlmostEqual(row["credibility_score"], 0.8)
        self.assertIsNone(row["evidence_path"])

    def test_same_event_id_with_new_hash_does_not_raise_or_wipe(self):
        self.db.confirm_event_verification(self.event_id, "data/evidence/a.pdf", "cd" * 32, NOW)
        self.db.insert_event(_summary(self.event_id), _item(content="改写过的正文"), collected_at=NOW)
        row = self._row()
        self.assertEqual(row["evidence_sha256"], "cd" * 32)
        self.assertEqual(row["raw_hash"], self.item.raw_hash)


if __name__ == "__main__":
    unittest.main()
