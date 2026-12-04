"""全盘收盘汇总回归：采集时段与定稿门槛、汇总文件读写、报价读取合并、完备度统计、东证新式代码。

全部离线：数据接入管道与收盘定稿探测均用替身；文件写入项目 .cache 临时目录，不读写 data/。
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector import ConcurrentSheetsQuoteCollector  # noqa: E402
from finance_tools.governance_and_pipeline.data_readiness_tracker import DataReadinessTracker  # noqa: E402
from finance_tools.governance_and_pipeline.market_close_store import (  # noqa: E402
    close_quotes,
    load_latest_market_close,
)
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway  # noqa: E402
from scripts.collect_market_close import SessionOpenError, collect_market_close  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

JP_CLOSE = datetime(2026, 12, 4, 6, 30, tzinfo=timezone.utc)  # 东证 15:30
AFTER_JP_CLOSE = datetime(2026, 12, 4, 7, 11, tzinfo=timezone.utc)
PAIRS = [("8035", "8035.T"), ("130A", "130A.T"), ("1301", "1301.T"), ("9999", "9999.T")]


class _Archive:
    def close(self):
        pass


class TestCollectMarketClose(unittest.TestCase):
    def setUp(self):
        self.tmp = project_temp(self, "market-close-")
        self.data_dir = self.tmp / "data"
        rows = [
            {"symbol": "8035.T", "latest_price": 8536.0, "previous_close": 9170.0, "last_date": "2026-12-04"},
            {"symbol": "130A.T", "latest_price": 812.0, "previous_close": 800.0, "last_date": "2026-12-04"},
            {"symbol": "1301.T", "latest_price": 4500.0, "previous_close": 4490.0, "last_date": "2026-12-03"},  # 当日无成交
        ]
        result = self.tmp / "spark.json"
        result.write_text(json.dumps({"records": rows}), encoding="utf-8")
        self.result_path = result.relative_to(ROOT).as_posix()
        self.plans = []

    def _runner(self, statuses=("collected",)):
        def run(plan, archive, sources, refresh=False):
            self.plans.append(plan)
            return [{"status": statuses[min(i, len(statuses) - 1)], "result_path": self.result_path}
                    for i, _ in enumerate(plan["jobs"])]
        return run

    def _collect(self, now=AFTER_JP_CLOSE, probe_time=JP_CLOSE, statuses=("collected",)):
        return collect_market_close(
            "JP", data_dir=self.data_dir, now=now, pairs=PAIRS, names={"8035": "東京エレクトロン"},
            plan_runner=self._runner(statuses), sources={}, archive_factory=_Archive,
            close_probe=lambda _sym: {"time": probe_time.timestamp(), "price": 3474.0},
        )

    def test_only_closes_dated_on_the_trading_day_are_recorded(self):
        payload, path = self._collect()
        self.assertEqual(payload["trading_date"], "2026-12-04")
        self.assertEqual(payload["close_time_utc"], "2026-12-04T06:30:00Z")
        self.assertEqual(set(payload["closes"]), {"8035", "130A"})
        self.assertEqual(payload["closes"]["8035"], {"close": 8536.0, "previous_close": 9170.0, "name": "東京エレクトロン"})
        self.assertEqual(payload["not_on_trading_date"], {"1301": "2026-12-03"})
        self.assertEqual(payload["failed"], ["9999"])
        params = self.plans[0]["jobs"][0]["params"]
        self.assertEqual((params["range"], params["as_of"]), ("5d", "2026-12-04"))  # 缓存按交易日区分
        self.assertTrue(path.is_file() and path.parent.name == "2026-12-04")

    def test_refuses_during_session_and_before_close_is_published(self):
        with self.assertRaises(SessionOpenError):
            self._collect(now=datetime(2026, 12, 4, 3, 0, tzinfo=timezone.utc))  # 东证午休
        with self.assertRaises(SessionOpenError):
            self._collect(probe_time=datetime(2026, 12, 4, 6, 20, tzinfo=timezone.utc))  # 数据源仍停在收盘前
        self.assertFalse((self.data_dir / "market_close").exists())

    def test_rate_limit_stops_and_marks_rest_unanswered(self):
        payload, _ = self._collect(statuses=("rate_limited",))
        self.assertEqual(payload["stop_reason"], "rate_limited")
        self.assertEqual(payload["closes"], {})
        self.assertEqual(len(payload["failed"]), len(PAIRS))


class TestMarketCloseReading(unittest.TestCase):
    def setUp(self):
        self.tmp = project_temp(self, "market-close-read-")
        self.data_dir = self.tmp / "data"
        self.raw = self.data_dir / "google-finance" / "raw"
        self.raw.mkdir(parents=True)
        payload = {"records": [{"symbol": "8035.T", "latest_price": 8536.0, "previous_close": 9170.0, "last_date": "2026-12-04"}]}
        (self.tmp / "spark.json").write_text(json.dumps(payload), encoding="utf-8")
        rel = (self.tmp / "spark.json").relative_to(ROOT).as_posix()
        collect_market_close(
            "JP", data_dir=self.data_dir, now=AFTER_JP_CLOSE, pairs=[("8035", "8035.T")], names={},
            plan_runner=lambda plan, *a, **k: [{"status": "collected", "result_path": rel} for _ in plan["jobs"]],
            sources={}, archive_factory=_Archive, close_probe=lambda _s: {"time": JP_CLOSE.timestamp()},
        )

    def test_future_file_ignored_and_quotes_carry_market(self):
        self.assertIsNone(load_latest_market_close(self.data_dir, "JP", datetime(2026, 12, 4, 6, 0, tzinfo=timezone.utc)))
        payload = load_latest_market_close(self.data_dir, "JP", datetime(2099, 1, 1, tzinfo=timezone.utc))
        ticker, quote = next(close_quotes(payload))
        self.assertEqual((ticker, quote["market"], quote["current_price"], quote["currency"]), ("8035", "JP", 8536.0, "JPY"))
        self.assertEqual(quote["timestamp_iso"], "2026-12-04T06:30:00Z")

    def test_quote_reader_prefers_newer_close_summary_over_older_single_quote(self):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        # 15:40 采到的未定稿价（逐只报价，采集时间早于汇总文件）
        (self.raw / "20261204T064022_100Z_8035_market_quote.json").write_text(json.dumps({
            "source": "google_sheets_concurrent_collector", "quotes": {"8035": {
                "ticker": "8035", "current_price": 8476.0, "previous_close": 9170.0, "currency": "JPY",
                "timestamp_iso": "2026-12-04T06:40:22Z", "session_type": "after_hours"}}}), encoding="utf-8")
        quotes, _ = WatersourceTerminalService(project_root=self.tmp, auto_seed_board=False)._read_latest_raw_quotes()
        self.assertEqual(quotes["8035"]["raw_price"], 8536.0)
        self.assertEqual(quotes["8035"]["source"], "market_close_summary")
        self.assertEqual(quotes["8035"]["market"], "JP")

    def test_readiness_counts_close_summary(self):
        snap = DataReadinessTracker(self.raw).inspect_latest_readiness(now=AFTER_JP_CLOSE)
        self.assertEqual(snap.markets["JP"]["completed"], ["8035"])
        self.assertIn("market_close", snap.banner_text)


class TestCloseSettlingAndCodes(unittest.TestCase):
    def test_close_not_stamped_until_source_has_settled(self):
        early = datetime(2026, 12, 4, 6, 40, 22, tzinfo=timezone.utc)
        self.assertEqual(ConcurrentSheetsQuoteCollector.daily_bar_quote_time("JP", "2026-12-04", early), "2026-12-04T06:40:22Z")
        self.assertEqual(ConcurrentSheetsQuoteCollector.daily_bar_quote_time("JP", "2026-12-04", AFTER_JP_CLOSE), "2026-12-04T06:30:00Z")

    def test_tse_alphanumeric_codes_are_japanese(self):
        self.assertEqual([QuoteFreshnessGateway.market_of_ticker(t) for t in ("130A", "285A", "8035", "NVDA", "BRK.B")],
                         ["JP", "JP", "JP", "US", "US"])


if __name__ == "__main__":
    unittest.main()
