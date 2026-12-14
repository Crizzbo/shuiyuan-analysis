# -*- coding: utf-8 -*-
"""事件雷达重复新闻（2026-12-14）：同一篇文章一次带文章链接、一次带 feed 地址入库，正文摘要不同所以指纹不同。
同一来源、同一发布时间、规范化标题相同的按同一条处理：采集时跳过、读取时只留一条、清理脚本可删除。
全部在临时目录里，不读写 data/。
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.events_and_verification import event_radar_collector as collector_mod  # noqa: E402
from finance_tools.events_and_verification._radar_storage_managers import (  # noqa: E402
    NetworkHealthWatchdog,
    RadarDatabaseManager,
    RadarProgressManager,
)
from financial_core.engines.event_radar.event_dedupe import is_article_url, split_duplicate_rows  # noqa: E402
from financial_core.engines.event_radar_engine import RawNewsItem, StructuredEventSummary  # noqa: E402
from scripts import dedupe_event_radar  # noqa: E402

FEED = "https://blogs.example.com/feed/"
PUB = "Mon, 09 Nov 2026 08:00:53 +0000"
TITLE = "NVIDIA Announces New Planned Investments in Korean Startups"


def _row(event_id, url, collected_at, title=TITLE, **extra):
    row = {"event_id": event_id, "title": title, "published_at": PUB, "source_name": FEED, "url": url,
           "collected_at": collected_at, "evidence_path": None, "evidence_sha256": None, "verified_at": None,
           "verification_status": "Corroborated_Report"}
    row.update(extra)
    return row


class DedupeRules(unittest.TestCase):
    def test_prefers_article_url_then_evidence(self):
        feed_first = _row("A", FEED, "2026-11-14T17:00:00+00:00")
        article = _row("B", "https://blogs.example.com/blog/korean-startups/", "2026-11-15T03:49:00+00:00",
                       title="  nvidia announces new planned investments in  korean startups ")
        other = _row("C", FEED, "2026-11-14T17:00:00+00:00", title="Another post")
        kept, dropped = split_duplicate_rows([feed_first, article, other])
        self.assertEqual([r["event_id"] for r in kept], ["B", "C"])
        self.assertEqual([r["event_id"] for r in dropped], ["A"])
        feed_first["evidence_path"] = "data/evidence/x.pdf"
        kept, _ = split_duplicate_rows([feed_first, article])
        self.assertEqual([r["event_id"] for r in kept], ["A"])

    def test_different_source_or_time_is_not_duplicate(self):
        a = _row("A", FEED, "1")
        b = _row("B", FEED, "2", source_name="https://other.example.com/rss.xml")
        c = _row("C", FEED, "3", published_at="Mon, 09 Nov 2026 09:00:00 +0000")
        kept, dropped = split_duplicate_rows([a, b, c])
        self.assertEqual(len(kept), 3)
        self.assertEqual(dropped, [])

    def test_feed_url_detection(self):
        self.assertFalse(is_article_url(FEED, FEED))
        self.assertFalse(is_article_url("https://feeds.a.dj.com/rss/RSSMarketsMain.xml"))
        self.assertFalse(is_article_url(""))
        self.assertTrue(is_article_url("https://www.wsj.com/articles/x-ad31dcc4?mod=rss_markets_main"))


class _TempDb(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="radar-dedupe-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.db_path = self.tmp / "radar.sqlite3"
        self.db = RadarDatabaseManager(db_path=str(self.db_path))

    def _insert(self, event_id, url, content, collected_at):
        item = RawNewsItem(id=event_id, title=TITLE, content=content, source=FEED, published_at=PUB, url=url)
        summary = StructuredEventSummary(
            event_id=event_id, timestamp=PUB, category="Other_Macro_Event", involved_entities=["NVDA"],
            micro_physical_impact="x", estimated_duration="短期", affected_business_segments=["x"],
            severity_level="P2", requires_deep_analysis=False, raw_title=TITLE, source_name=FEED)
        self.db.insert_event(summary, item, collected_at=collected_at)

    def _ids(self):
        with sqlite3.connect(self.db_path) as conn:
            return sorted(r[0] for r in conn.execute("SELECT event_id FROM radar_events"))


class CollectorSkipsTitleTimeDuplicate(_TempDb):
    def _collector(self):
        cfg = self.tmp / "cfg.json"
        cfg.write_text(json.dumps({"progress_management": {"checkpoint_file": str(self.tmp / "ckpt.json"),
                                                            "database_file": str(self.db_path)}}), encoding="utf-8")

        class Online(NetworkHealthWatchdog):
            def check_connectivity(self):
                return True, "mock", 1.0

        return collector_mod.EventRadarCollector(
            config_path=str(cfg), watchdog=Online(),
            progress_manager=RadarProgressManager(checkpoint_path=str(self.tmp / "ckpt.json")),
            database_manager=self.db)

    def test_second_copy_with_feed_url_is_skipped(self):
        self._insert("EVT_A", "https://blogs.example.com/blog/korean-startups/", "Article body.", "2026-11-14T17:00:00+00:00")
        col = self._collector()
        with mock.patch.object(col.engine, "pre_filter", wraps=col.engine.pre_filter) as pre:
            col.run_collection_cycle([{"id": "2", "title": TITLE, "content": "A different feed summary.",
                                       "source": FEED, "published_at": PUB, "url": FEED}])
        pre.assert_not_called()
        self.assertEqual(self._ids(), ["EVT_A"])

    def test_switch_off_keeps_old_behaviour(self):
        self._insert("EVT_A", "https://blogs.example.com/blog/korean-startups/", "Article body.", "2026-11-14T17:00:00+00:00")
        col = self._collector()
        with mock.patch.object(collector_mod, "data_hygiene_flag", lambda key, default=True: False), \
                mock.patch.object(col.engine, "pre_filter", return_value=(False, [], None)) as pre:
            col.run_collection_cycle([{"id": "2", "title": TITLE, "content": "A different feed summary.",
                                       "source": FEED, "published_at": PUB, "url": FEED}])
        pre.assert_called_once()


class CleanupScript(_TempDb):
    def test_dry_run_changes_nothing_and_apply_deletes_feed_copy(self):
        self._insert("EVT_FEED", FEED, "Feed summary.", "2026-11-14T17:00:00+00:00")
        self._insert("EVT_ARTICLE", "https://blogs.example.com/blog/korean-startups/", "Article body.", "2026-11-15T03:00:00+00:00")
        self.assertEqual(dedupe_event_radar.main(["--db", str(self.db_path)]), 0)
        self.assertEqual(self._ids(), ["EVT_ARTICLE", "EVT_FEED"])
        self.assertEqual(dedupe_event_radar.main(["--db", str(self.db_path), "--apply"]), 0)
        self.assertEqual(self._ids(), ["EVT_ARTICLE"])

    def test_verified_feed_copy_is_kept_and_gets_article_url(self):
        self._insert("EVT_FEED", FEED, "Feed summary.", "2026-11-14T17:00:00+00:00")
        self._insert("EVT_ARTICLE", "https://blogs.example.com/blog/korean-startups/", "Article body.", "2026-11-15T03:00:00+00:00")
        self.db.confirm_event_verification("EVT_FEED", "data/evidence/x.pdf", "ab" * 32, "2026-11-16T00:00:00+00:00")
        dedupe_event_radar.main(["--db", str(self.db_path), "--apply"])
        self.assertEqual(self._ids(), ["EVT_FEED"])
        with sqlite3.connect(self.db_path) as conn:
            url, ev = conn.execute("SELECT url, evidence_path FROM radar_events").fetchone()
        self.assertEqual(url, "https://blogs.example.com/blog/korean-startups/")
        self.assertEqual(ev, "data/evidence/x.pdf")


class ReadPathDropsDuplicates(unittest.TestCase):
    """事件接口读取路径：入库里的重复只显示一条（读项目自带的事件库，只读）。"""

    def test_events_api_has_no_title_time_duplicates(self):
        from financial_core.engines.event_radar.event_dedupe import title_time_key
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        svc = WatersourceTerminalService(ROOT)
        if not (svc.data_dir / "ledger" / "event_radar.sqlite3").exists():
            self.skipTest("没有事件库")
        events = svc._read_radar_events_and_cycles(limit=10**9)["events"]
        keys = [title_time_key(e["title"], e["published_at"], e["source_name"]) for e in events]
        keys = [k for k in keys if k is not None]
        self.assertEqual(len(keys), len(set(keys)))


if __name__ == "__main__":
    unittest.main()
