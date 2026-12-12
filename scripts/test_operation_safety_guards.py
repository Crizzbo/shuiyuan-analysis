# -*- coding: utf-8 -*-
"""操作安全回归（docs/44 调查报告的三项功能修复）：
- 不带名单调用指定行情采集一律拒绝，不再变成全市场采集；“ALL”按普通股票代码处理；
- 只读打开预测账本不改动账本文件，旧结构的账本照常能读、能验签，第一次记账时才补齐结构；
- 终端服务只接受发往本机地址（或启动时明确允许的主机名）的请求，写操作另须同源。
只用项目内临时目录与内存数据，不读写 data/，不访问网络。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402


class TestBatchCollectNeedsExplicitTickers(unittest.TestCase):
    """指定行情采集必须带名单；全市场采集只有专用入口。"""

    def setUp(self) -> None:
        root = project_temp(self, "collect-guard-")
        (root / "data" / "google-finance" / "raw").mkdir(parents=True)
        self.svc = WatersourceTerminalService(project_root=root, auto_seed_board=False)

    def test_empty_list_is_refused(self) -> None:
        with patch.object(self.svc, "stream_collect_full_universe_quotes") as full_market:
            for tickers in ([], "", "  ,\n ", None, ["", "  "]):
                status, body = self.svc.batch_collect_stock_quotes(tickers)
                self.assertEqual(status, 400, tickers)
                self.assertFalse(body["ok"])
                self.assertEqual(body["error"]["code"], "MISSING_TICKERS")
            full_market.assert_not_called()

    def test_all_is_an_ordinary_ticker(self) -> None:
        with (
            patch.object(self.svc, "stream_collect_full_universe_quotes") as full_market,
            patch("data_ingestion.providers.fetch_yahoo_spark_batch", return_value={}),
            patch("finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector."
                  "ConcurrentSheetsQuoteCollector.collect_all", return_value=[]),
        ):
            status, body = self.svc.batch_collect_stock_quotes("ALL")
        full_market.assert_not_called()
        self.assertEqual(status, 200)
        self.assertEqual([item["ticker"] for item in body["data"]["items"]], ["ALL"])

    def test_source_failures_are_logged_not_swallowed(self) -> None:
        with (
            patch("data_ingestion.providers.fetch_yahoo_spark_batch", side_effect=RuntimeError("备用源不可用")),
            patch("finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector."
                  "ConcurrentSheetsQuoteCollector.collect_all", side_effect=RuntimeError("表格不可用")),
        ):
            status, _ = self.svc.batch_collect_stock_quotes(["NVDA"])
        self.assertEqual(status, 200)
        warnings = [log["message"] for log in self.svc._logs if log["level"] == "WARN"]
        self.assertTrue(any("表格不可用" in m for m in warnings), warnings)
        self.assertTrue(any("备用源不可用" in m for m in warnings), warnings)


if __name__ == "__main__":
    unittest.main()
