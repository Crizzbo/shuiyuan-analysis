# -*- coding: utf-8 -*-
"""采集中心与设置页的“数据类型盘点”不得写死或估算数字（2026-12-14）：
知识库模型数曾写死 25（目录实为 16）；设置页美股/日股初筛分块按总数 7:3 编造、宏观序列写死 10、
事件信源写死 15、P0/P1 触发数填的是已证实事实数、待补财报写死 0、决策账本缺数时填 1759/1750。
现在两页同一来源，取不到的记 None（页面显示“—”）。
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.terminal_mixins.event_mixin import TerminalEventMixin, ledger_inventory  # noqa: E402


class _Stub(TerminalEventMixin):
    def __init__(self, data_dir: Path, knowledge=None, macro_items=None):
        self.data_dir = data_dir
        self._knowledge = knowledge
        self._macro_items = macro_items

    def _build_knowledge_catalog_index(self):
        if self._knowledge is None:
            raise FileNotFoundError("no knowledge dir")
        return {"summary": self._knowledge}

    def _read_macro_archive_observations(self):
        if self._macro_items is None:
            raise OSError("no macro archive")
        return {"items": self._macro_items}


class SharedCounts(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="inventory-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_unknown_counts_are_none_not_estimates(self):
        shared = _Stub(self.tmp)._inventory_shared_counts({"total_events": 3, "severity_counts": {"P0": 1, "P1": 2}})
        self.assertEqual(shared["screening"], {"total_chunks": None, "us_chunks": None, "jp_chunks": None, "results": None})
        self.assertIsNone(shared["macro"]["total_series"])
        self.assertEqual(set(shared["knowledge"].values()), {None})
        self.assertEqual(shared["events"]["processed_hashes"], 3)
        self.assertEqual(shared["events"]["p0_p1_triggers"], 3)
        self.assertEqual(shared["pending_replenishment"], 0)

    def test_counts_come_from_real_sources(self):
        (self.tmp / "universe" / "chunks").mkdir(parents=True)
        for i in range(4):
            (self.tmp / "universe" / "chunks" / f"chunk_{i:03d}.json").write_text("{}", encoding="utf-8")
        (self.tmp / "screening").mkdir()
        (self.tmp / "screening" / "qualified_candidates.json").write_text(json.dumps(
            {"market_chunks_breakdown": {"US": 3, "JP": 1}, "total_qualified_count": 7}), encoding="utf-8")
        (self.tmp / "browser-search").mkdir()
        (self.tmp / "browser-search" / "replenishment_tasks.json").write_text(json.dumps({"tasks": [
            {"ticker": "AAPL", "status": "PENDING"}, {"ticker": "MSFT", "status": "DONE"},
            {"ticker": "ALL", "status": "PENDING"}]}), encoding="utf-8")
        knowledge = {"sectors_count": 11, "industries_count": 41, "business_models_count": 16, "metrics_count": 146}
        stub = _Stub(self.tmp, knowledge=knowledge, macro_items={"a": 1, "b": 2})
        shared = stub._inventory_shared_counts({"events": [], "severity_counts": {}})
        self.assertEqual(shared["screening"], {"total_chunks": 4, "us_chunks": 3, "jp_chunks": 1, "results": 7})
        self.assertEqual(shared["macro"]["total_series"], 2)
        self.assertEqual(shared["pending_replenishment"], 1)
        self.assertEqual(shared["knowledge"], {"sectors": 11, "industries": 41, "models": 16, "metrics": 146})
        _, sources = stub._collection_source_catalog()
        self.assertEqual(shared["events"]["channels"], len(sources))

    def test_ledger_unknown_is_none(self):
        self.assertEqual(set(ledger_inventory(None).values()), {None})
        self.assertEqual(ledger_inventory({"total_predictions": 5, "unique_tickers": 2, "status_distribution": {"ACTIVE": 4}}),
                         {"total": 5, "active": 4, "resolved": 0, "unique_tickers": 2})


class SettingsMatchesCollectionOverview(unittest.TestCase):
    """项目自带数据上：设置页与采集中心的盘点一致，知识库模型数等于知识库目录里的商业模式数（只读）。"""

    def test_inventories_agree(self):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        svc = WatersourceTerminalService(ROOT)
        overview = svc.get_collection_overview()
        settings = svc.get_settings()
        a = overview.get("data", overview)["data_type_inventory"]
        b = settings.get("data", settings)["data_type_inventory"]
        for key in ("screening", "macro", "events", "ledger", "knowledge"):
            self.assertEqual(a[key], b[key], key)
        self.assertEqual(a["filings"]["pending_replenishment"], b["filings"]["pending_replenishment"])
        catalog = svc._build_knowledge_catalog_index()["summary"]
        self.assertEqual(a["knowledge"]["models"], catalog["business_models_count"])


if __name__ == "__main__":
    unittest.main()
