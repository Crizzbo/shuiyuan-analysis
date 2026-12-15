# -*- coding: utf-8 -*-
"""收盘汇总等只追加存档（2026-12-14）：写入先写临时文件再改名；读到写了一半的文件时记日志跳过、用前一份，不抛错。
全部在临时目录里，不读写 data/。
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.governance_and_pipeline import append_only_store as store  # noqa: E402
from finance_tools.governance_and_pipeline.market_close_store import load_latest_market_close  # noqa: E402
from scripts.market_close_pipeline import complete_close_file  # noqa: E402

NOW = datetime(2099, 1, 1, tzinfo=timezone.utc)


def _payload(generated_at: str, price: float) -> dict:
    return {"schema": "market_close.v1", "market": "JP", "trading_date": "2026-12-04",
            "close_time_utc": "2026-12-04T06:30:00+00:00", "generated_at": generated_at,
            "requested": 1, "collected": 1, "not_on_trading_date": {}, "failed": [], "stop_reason": None,
            "source_results": [], "closes": {"8035": {"close": price, "previous_close": price - 1}}}


class AtomicAppendOnlyWrite(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="close-io-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.root = self.tmp / "data" / "market_close"

    def test_write_leaves_no_temp_file_and_uses_replace(self):
        with mock.patch.object(store.os, "replace", wraps=store.os.replace) as rep:
            path = store.write_append_only(self.root, "2026-12-04", "JP", _payload("2026-12-04T07:00:00+00:00", 100.0))
        self.assertEqual(rep.call_count, 1)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["closes"]["8035"]["close"], 100.0)
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

    def test_failed_write_leaves_no_partial_file(self):
        with mock.patch.object(store.os, "replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.write_append_only(self.root, "2026-12-04", "JP", _payload("2026-12-04T07:00:00+00:00", 100.0))
        self.assertEqual(list((self.root / "2026-12-04").iterdir()), [])

    def test_truncated_latest_is_skipped_on_read_and_on_dedupe(self):
        good = store.write_append_only(self.root, "2026-12-04", "JP", _payload("2026-12-04T07:00:00+00:00", 100.0))
        bad = good.parent / "JP__20261204T080000_000000Z.json"
        bad.write_text('{"schema": "market_close.v1", "closes": {"8035": {"clo', encoding="utf-8")
        with self.assertLogs("finance_tools.governance_and_pipeline.append_only_store", level="WARNING"):
            payload = load_latest_market_close(self.tmp / "data", "JP", NOW)
        self.assertIsNotNone(payload)
        self.assertEqual(payload["closes"]["8035"]["close"], 100.0)
        self.assertTrue(payload["close_file"].endswith(good.name))
        # 最新一份读不出时，同内容的新写入不报错，另写一份
        with self.assertLogs("finance_tools.governance_and_pipeline.append_only_store", level="WARNING"):
            again = store.write_append_only(self.root, "2026-12-04", "JP", _payload("2026-12-04T09:00:00+00:00", 100.0))
        self.assertNotEqual(again, bad)
        # 收盘流水线把读不出的最新文件当作不完整
        bad.rename(bad.with_name("JP__20261204T100000_000000Z.json"))
        with self.assertLogs("finance_tools.governance_and_pipeline.append_only_store", level="WARNING"):
            self.assertIsNone(complete_close_file(self.tmp / "data", "JP", "2026-12-04"))

    def test_only_corrupt_files_returns_none(self):
        day = self.root / "2026-12-04"
        day.mkdir(parents=True)
        (day / "JP__20261204T080000_000000Z.json").write_text("", encoding="utf-8")
        (day / "JP__20261204T090000_000000Z.json").write_text("[1, 2]", encoding="utf-8")
        (day / "JP__20261204T100000_000000Z.json").write_text('{"market": "JP"}', encoding="utf-8")
        with self.assertLogs(level="WARNING"):
            self.assertIsNone(load_latest_market_close(self.tmp / "data", "JP", NOW))


if __name__ == "__main__":
    unittest.main()
