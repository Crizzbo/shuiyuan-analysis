#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""分批离线补数调度器单元测试 (test_batch_replenish_universe_quotes.py)."""

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.governance_and_pipeline.company_names import load_company_names
from scripts.batch_replenish_universe_quotes import (
    BASKET_DEFINITIONS,
    REPLENISHMENT_UNIVERSE,
    BatchUniverseReplenisher,
)


class TestBatchUniverseReplenisher(unittest.TestCase):
    """测试离线分批补数调度器核心逻辑."""

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="test_replenish_"))
        self.data_dir = self.temp_dir / "data"
        self.replenisher = BatchUniverseReplenisher(data_root=self.data_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_universe_definitions_integrity(self):
        """测试资产池与篮子定义的完整性与格式规范."""
        self.assertGreaterEqual(len(REPLENISHMENT_UNIVERSE), 50)
        names = load_company_names()
        for ticker, meta in REPLENISHMENT_UNIVERSE.items():
            self.assertNotIn("name_zh", meta)  # 名称只在名称表登记
            self.assertIn(ticker, names)
            self.assertIn("category", meta)
            self.assertIn("market", meta)
            self.assertIn(meta["market"], ("US", "JP"))
            self.assertIn("currency", meta)
            if meta["category"] == "macro_sentiment" and len(ticker) == 6 and ticker.isalpha():
                # 汇率对按报价货币登记（USDCAD 为加元、EURUSD 为美元），只用于外币财报换算
                self.assertEqual(meta["currency"], ticker[3:], ticker)
            else:
                self.assertIn(meta["currency"], ("USD", "JPY"))
            # 名单不登记价格：写死参考价曾被演练写进正式行情目录（2026-11-21/22），已删除
            self.assertNotIn("price", meta)
            self.assertNotIn("prev_close", meta)

        for b_name, b_meta in BASKET_DEFINITIONS.items():
            self.assertIn("title", b_meta)
            self.assertIn("description", b_meta)
            self.assertIn("category_key", b_meta)

    def test_get_status_overview_empty(self):
        """测试在空目录下的状态概览."""
        status = self.replenisher.get_status_overview()
        self.assertEqual(status["total_local_archives"], 0)
        self.assertIn("basket_breakdown", status)
        self.assertEqual(status["basket_breakdown"]["all_priority"]["covered_count"], 0)

    def assertNothingWritten(self):
        self.assertEqual(list(self.replenisher.raw_dir.iterdir()), [])
        self.assertEqual(list(self.replenisher.manifest_dir.iterdir()), [])

    def test_replenish_custom_tickers(self):
        """演练只返回分批计划：不取数、不写行情、不写收据."""
        from unittest.mock import patch

        targets = ["SCHD", "TLT", "ARM"]
        with patch("data_ingestion.providers.fetch_yahoo_spark_batch", side_effect=AssertionError("演练不得取数")):
            res = self.replenisher.replenish(tickers=targets, batch_size=2, dry_run=True)
        self.assertEqual(res["status"], "DRY_RUN_PLAN")
        self.assertEqual(res["total_requested"], 3)
        self.assertEqual(res["batches"], [["SCHD", "TLT"], ["ARM"]])
        self.assertNothingWritten()

    def test_replenish_basket_core_etfs(self):
        """按资产篮子演练：计划覆盖篮内全部标的，仍不落盘."""
        res = self.replenisher.replenish(basket_name="gold_metals", dry_run=True)
        self.assertEqual(res["status"], "DRY_RUN_PLAN")
        self.assertEqual(res["total_requested"], 8)
        self.assertEqual(sum(len(b) for b in res["batches"]), 8)
        self.assertNothingWritten()

    def test_live_mode_never_writes_fake_100_fallback(self):
        """实采模式下缺失标的必须如实失败，严禁写入 $100 / ¥1000 静态假数据."""
        from unittest.mock import patch

        fake_live = {
            "NVDA": {"symbol": "NVDA", "latest_price": 149.30, "previous_close": 155.38, "change": -6.08, "change_percent": -3.91},
        }
        with patch("data_ingestion.providers.fetch_yahoo_spark_batch", return_value=fake_live):
            res = self.replenisher.replenish(tickers=["NVDA", "FAKEUNLISTED"], batch_size=10, dry_run=False)
        self.assertEqual(res["success_count"], 1)
        self.assertEqual(res["failed_count"], 1)
        self.assertEqual(res["failures"][0]["ticker"], "FAKEUNLISTED")
        raw_files = list(self.replenisher.raw_dir.glob("*_market_quote.json"))
        self.assertEqual(len(raw_files), 1)
        saved = json.loads(raw_files[0].read_text(encoding="utf-8"))
        self.assertAlmostEqual(saved["quotes"]["NVDA"]["current_price"], 149.30)
        self.assertAlmostEqual(saved["quotes"]["NVDA"]["previous_close"], 155.38)


if __name__ == "__main__":
    unittest.main()
