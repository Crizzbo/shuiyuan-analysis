# -*- coding: utf-8 -*-
"""单只报价的行情出处能被日报入账核验读到。

2026-12-07 至 12-15 美股日报多日没有记入预测账本：报价合并时，逐只报价的出处只存了文件名，
收盘汇总存的是项目内相对路径；入账核验另写了一份可信来源名单，也没有收录逐只报价的采集来源。
这里从行情目录读到记账走一遍完整链路，两处任何一处再分叉都会不过。
全部离线：行情文件与账本写入项目 .cache 临时目录，不读写 data/。
"""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.prediction_ledger import PredictionLedger  # noqa: E402
from financial_core.engines.retrospective_review_engine import HistoricalPredictionSnapshot  # noqa: E402
from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from finance_tools.governance_and_pipeline.data_readiness_tracker import VALID_QUOTE_SOURCES  # noqa: E402
from scripts.cloud_daily_pipeline import _verify_card  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

CLOSE_TS = "2026-12-04T21:00:00Z"
CHECKED_AT = "2026-12-05T08:00:00+00:00"


class TestQuoteSourcePath(unittest.TestCase):
    def setUp(self):
        self.root = project_temp(self, "quote-source-")
        self.raw = self.root / "data" / "google-finance" / "raw"
        self.raw.mkdir(parents=True)

    def _write_quote(self, ticker, price, source, stamp="20261204T221010"):
        path = self.raw / f"{stamp}_000001Z_{ticker}_market_quote.json"
        path.write_text(json.dumps({"source": source, "quotes": {ticker: {
            "ticker": ticker, "current_price": price, "currency": "USD", "market": "US", "is_valid": True,
            "timestamp_iso": CLOSE_TS, "session_type": "previous_close_baseline"}}}), encoding="utf-8")
        return path

    def _source_file(self, ticker):
        service = WatersourceTerminalService(project_root=self.root, auto_seed_board=False)
        quotes, _ = service._read_latest_raw_quotes()
        return quotes[ticker]["source_file"]

    def _verify(self, ticker, price, source_file):
        card = {"ticker": ticker, "quote_source_path": source_file, "current_price": f"${price} [{CLOSE_TS} 收盘基准]"}
        with patch("data_ingestion.core.ROOT", self.root):
            return _verify_card(card, "US", CHECKED_AT)

    def test_single_quote_reaches_the_ledger(self):
        path = self._write_quote("NVDA", 119.22, "google_sheets_concurrent_collector")
        source_file = self._source_file("NVDA")
        self.assertEqual(source_file, path.relative_to(self.root).as_posix())  # 项目内相对路径，不是光一个文件名
        self.assertEqual(self._verify("NVDA", 119.22, source_file), 119.22)
        ledger = PredictionLedger(db_path=self.root / "ledger.sqlite3", evidence_root=self.root)
        ledger.record_prediction(HistoricalPredictionSnapshot(
            prediction_id="PRED-20261204-US-NVDA", prediction_date="2026-12-04", market="US", ticker="NVDA",
            company_name="英伟达", baseline_price=119.22, rating="HOLD", safe_entry_trigger=90.0,
            pessimistic_floor=70.0, pessimistic_event="a", neutral_fair_value=120.0, optimistic_target=160.0,
            optimistic_event="b", tactical_action="分批", baseline_source=source_file))
        self.assertEqual(ledger.get_prediction("PRED-20261204-US-NVDA").baseline_source, source_file)
        self.assertTrue(ledger.verify_integrity().is_valid)

    def test_every_source_counted_as_ready_is_accepted_as_evidence(self):
        for index, source in enumerate(sorted(VALID_QUOTE_SOURCES)):
            with self.subTest(source=source):
                path = self._write_quote("NVDA", 119.22, source, stamp=f"20261204T22101{index}")
                self.assertEqual(self._verify("NVDA", 119.22, path.relative_to(self.root).as_posix()), 119.22)

    def test_unlisted_source_is_still_rejected(self):
        path = self._write_quote("NVDA", 119.22, "handwritten_demo")
        with self.assertRaisesRegex(ValueError, "缺少匹配的已归档行情"):
            self._verify("NVDA", 119.22, path.relative_to(self.root).as_posix())


if __name__ == "__main__":
    unittest.main()
