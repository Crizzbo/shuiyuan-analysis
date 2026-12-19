"""行情采集器：失败如实记为失败，报价时间只用真实成交时间（审查发现 2、3 与断点读坏的情形）.

审查实测：断网或被限流时上游只被调用 2 次、没有重试，汇总却是“分片 2/2 成功”，错误写成“Google Sheets 返回”，
断点把这个分块标为完成；CSV 导入不读成交时间列，把 18 天前的价格盖上“昨日收盘”；断点文件读坏时进度静默清零，
分块文件读坏时换成另一批股票。全部用替身与项目内临时目录，不访问网络、不碰正式行情目录。
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.governance_and_pipeline import _concurrent_sheets_stream_mixin as stream_module  # noqa: E402
from finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector import (  # noqa: E402
    ConcurrentSheetsQuoteCollector,
)
from finance_tools.governance_and_pipeline.company_names import display_name  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

UNIVERSE = {t: {"ticker": t, "company_name": t, "market": "US", "currency": "USD", "price": None}
            for t in ("NVDA", "AAPL", "MSFT", "AMZN")}
FETCH = "data_ingestion.providers.fetch_yahoo_spark_batch"


class CollectorCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = project_temp(self, "collector-honest-")
        self.config = self.dir / "config.json"
        self.config.write_text(json.dumps({"enabled": False}), encoding="utf-8")
        self.collector = ConcurrentSheetsQuoteCollector(data_root=self.dir / "data", max_workers=2, delay_range=(0, 0),
                                                        config_path=self.config)
        self.collector.verifier = MagicMock()
        sleep = patch("time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def shards(self):
        return self.collector.create_shards(universe=UNIVERSE, chunk_size=2, by_category=False)


class TestUpstreamFailure(CollectorCase):
    def test_rate_limit_fails_the_shards_after_retries(self) -> None:
        calls = []

        def rate_limited(symbols, **_kw):
            calls.append(symbols)
            raise RuntimeError("HTTP 429 限流")

        with patch(FETCH, rate_limited):
            result = self.collector.collect_all(shards=self.shards())
        self.assertEqual((result.successful_shards, result.failed_shards), (0, 2))
        self.assertEqual(len(calls), 6)  # 每个分片重试 3 次
        self.assertTrue(all("429" in e for e in result.errors))
        self.collector.verifier.archive_verified_quote.assert_not_called()

    def test_failed_chunk_is_not_marked_complete(self) -> None:
        with patch.object(self.collector, "load_chunk_universe", return_value=UNIVERSE), \
             patch(FETCH, side_effect=RuntimeError("断网")):
            self.collector.collect_chunk(chunk_num=1, chunk_size=2)
        status = self.collector.get_stream_chunk_status()
        self.assertEqual((status["completed_chunks"], status["next_chunk_to_process"]), ([], 1))
        self.assertEqual(status["chunk_records"]["chunk_001"]["failed_shards"], 2)
        self.assertFalse(status["chunk_records"]["chunk_001"]["completed"])

    def test_full_market_run_counts_failed_batches(self) -> None:
        # 全市场按钮走的路径：collect_all 把分片失败写在结果里而不抛出，以前照样记成功、登记完成
        with patch.object(self.collector, "create_full_universe_shards", return_value=self.shards()), \
             patch(FETCH, side_effect=RuntimeError("HTTP 429 限流")):
            report = self.collector.stream_collect_full_universe(chunk_delay=0)
        self.assertEqual((report["successful_shards"], report["failed_shards"]), (0, 2))
        self.assertEqual(self.collector.get_stream_chunk_status()["completed_shards"], [])

    def test_missing_symbol_is_not_blamed_on_the_sheet(self) -> None:
        quote = {"latest_price": 150.0, "previous_close": 149.0, "change": 1.0, "change_percent": 0.67,
                 "last_date": "2026-12-18"}
        with patch(FETCH, return_value={"NVDA": quote, "MSFT": quote, "AMZN": quote}):
            result = self.collector.collect_all(shards=self.shards())
        self.assertEqual((result.successful_tickers, result.failed_tickers), (3, 1))
        self.assertEqual(result.errors, ["标的 AAPL 没有拿到报价（NO_PUBLIC_QUOTE），未填充"])
        stamps = {c.kwargs["quote_timestamp_iso"] for c in self.collector.verifier.archive_verified_quote.call_args_list}
        self.assertEqual(stamps, {"2026-12-18T21:00:00Z"})  # 该交易日的真实收盘时刻

    def test_price_without_trade_time_is_refused(self) -> None:
        item = {"ticker": "NVDA", "price": 150.0, "currency": "USD", "company_name": "NVIDIA", "market": "US"}
        with patch.object(self.collector, "fetch_shard_with_retry", return_value={"items": [item]}):
            result = self.collector.collect_all(shards=self.shards()[:1])
        self.assertEqual((result.successful_tickers, result.failed_tickers), (0, 1))
        self.assertIn("标的 NVDA 缺少成交时间，拒收", result.errors)
        self.collector.verifier.archive_verified_quote.assert_not_called()


class TestSheetPath(CollectorCase):
    def setUp(self) -> None:
        super().setUp()
        self.shard = self.shards()[0]
        self.config.write_text(json.dumps({"enabled": True, "live_shards": {self.shard.shard_id: "SHEET"}}),
                               encoding="utf-8")

    def test_sheet_failure_reason_is_kept(self) -> None:
        broken = subprocess.CompletedProcess([], 1, stdout="", stderr="gsheets: 未登录")
        with patch("subprocess.run", return_value=broken), patch(FETCH, return_value={}):
            result = self.collector.collect_all(shards=[self.shard])
        self.assertIn(f"分片 {self.shard.shard_id} 表格读取失败，已改用公开批量接口：RuntimeError: gsheets: 未登录",
                      result.errors)

    def test_row_without_trade_time_is_not_stamped_with_a_guessed_session(self) -> None:
        rows = [["代码", "名称", "价格"] + [""] * 9,
                ["NASDAQ:NVDA", "旧名", "150.5", "1", "0.5", "100", "", "", "#N/A", "#N/A", "USD", ""],
                ["NASDAQ:AAPL", "旧名", "200", "1", "0.5", "100", "", "", "#N/A", "#N/A", "USD", "2026-12-18 16:00:00 EST"]]
        ok = subprocess.CompletedProcess([], 0, stdout=json.dumps(rows), stderr="")
        with patch("subprocess.run", return_value=ok), patch(FETCH, return_value={}):
            items = {i["ticker"]: i for i in self.collector._fetch_from_host_mcp(self.shard)["items"]}
        self.assertEqual(items["NVDA"]["na_reason"], "MISSING_TRADETIME(空)")
        self.assertEqual(items["AAPL"]["tradetime"], "2026-12-18T21:00:00Z")
        self.assertEqual((items["AAPL"]["high52"], items["AAPL"]["low52"]), (None, None))  # 不再按现价编高低点


class TestCsvImport(CollectorCase):
    def test_uses_the_trade_time_column_and_refuses_rows_without_it(self) -> None:
        csv_file = self.dir / "export.csv"
        csv_file.write_text(
            "代码,名称,价格,,,,,,,,币种,成交时间\n"
            "NASDAQ:NVDA,旧表名字,150.5,,,,,,,,USD,2026-12-01 16:00:00 EST\n"
            "NASDAQ:AAPL,旧表名字,200,,,,,,,,USD,\n",
            encoding="utf-8",
        )
        result = self.collector.import_csv_export(csv_file)
        self.assertEqual(result["imported_count"], 1)
        self.assertEqual(result["errors"], ["第 3 行标的 AAPL 缺少可解析的成交时间（L 列：空），拒收"])
        call = self.collector.verifier.archive_verified_quote.call_args
        self.assertEqual(call.kwargs["quote_timestamp_iso"], "2026-12-01T21:00:00Z")  # 不再盖成“昨日收盘”
        self.assertEqual(call.kwargs["company_name"], display_name("NVDA", "US"))


class TestUnreadableState(CollectorCase):
    def test_broken_checkpoint_stops_instead_of_resetting(self) -> None:
        self.collector.get_stream_checkpoint_path().write_text("{坏了", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "断点文件 stream_chunk_checkpoint.json 读不出来"):
            self.collector.get_stream_chunk_status()

    def test_broken_chunk_file_is_not_replaced_by_another_list(self) -> None:
        chunks = self.dir / "data" / "universe" / "chunks"
        chunks.mkdir(parents=True)
        (chunks / "chunk_001.json").write_text("[坏了", encoding="utf-8")
        with patch.object(stream_module, "PROJECT_ROOT", self.dir), \
             self.assertRaisesRegex(ValueError, "分块文件 chunk_001.json 读不出来"):
            self.collector.load_chunk_universe(1)


if __name__ == "__main__":
    unittest.main()
