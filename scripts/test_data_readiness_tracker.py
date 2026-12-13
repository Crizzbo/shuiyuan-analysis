#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""数据拉取就绪追踪器单元测试 (Unit Tests for DataReadinessTracker)."""

from datetime import datetime, timezone
import json
import tempfile
import unittest
from pathlib import Path

from finance_tools.data_readiness_tracker import (
    DataReadinessSnapshot,
    DataReadinessTracker,
    get_data_readiness_banner,
)


class TestDataReadinessTracker(unittest.TestCase):
    """测试数据拉取完备度与时效追踪器."""

    def test_inspect_real_data_readiness(self):
        """独立验证批次排序与资产分类，避免随生产归档滚动失效。"""
        tickers = ("SPY", "QQQ", "^VIX", "NVDA", "TSM", "AAPL", "7203.T")
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmpdir:
            path = Path(tmpdir)
            for ticker in tickers:
                (path / f"20261107T124149_123Z_{ticker}_market_quote.json").write_text(
                    json.dumps({"source": "verified_market_quote_ingestion", "quotes": {ticker: {
                        "ticker": ticker, "current_price": 100, "is_valid": True,
                        "timestamp_iso": "2026-11-07T12:41:49Z",
                    }}}), encoding="utf-8"
                )
            (path / "20990101T000000_123Z_FAKE_market_quote.json").write_text("broken", encoding="utf-8")
            # 固定在采样当刻判定，避免随真实时间推移把这批样本判为落后
            snapshot = DataReadinessTracker(path).inspect_latest_readiness(now=datetime(2026, 11, 7, 13, 0, tzinfo=timezone.utc))

        self.assertIsInstance(snapshot, DataReadinessSnapshot)
        self.assertEqual(snapshot.latest_date_str, "2026-11-07")
        self.assertIn("2026-11-07", snapshot.latest_timestamp_utc)
        self.assertEqual(snapshot.total_completed_count, len(tickers))

        # 验证宏观资产分类
        self.assertIn("SPY", snapshot.macro_indices_completed)
        self.assertIn("QQQ", snapshot.macro_indices_completed)
        self.assertIn("^VIX", snapshot.macro_indices_completed)

        # 验证核心个股分类
        self.assertIn("NVDA", snapshot.equities_completed)
        self.assertIn("TSM", snapshot.equities_completed)
        self.assertIn("AAPL", snapshot.equities_completed)
        self.assertIn("7203.T", snapshot.equities_completed)

        # 验证横幅文本生成
        self.assertIn("最新数据拉取完成度与时效底账前置提醒", snapshot.banner_text)
        self.assertIn("2026-11-07", snapshot.banner_text)

    def test_snapshot_to_dict(self):
        """测试快照结构序列化为字典契约."""
        tracker = DataReadinessTracker()
        snapshot = tracker.inspect_latest_readiness()
        data = snapshot.to_dict()

        self.assertIsInstance(data, dict)
        self.assertEqual(data["latest_date"], snapshot.latest_date_str)
        self.assertIn("macro_indices", data)
        self.assertIn("equities", data)
        self.assertIn("total_completed", data)
        self.assertIn("banner_text", data)

    def test_empty_directory_handling(self):
        """测试空目录或不存在目录时的安全降级处理."""
        with tempfile.TemporaryDirectory() as tmpdir:
            empty_tracker = DataReadinessTracker(raw_dir=Path(tmpdir))
            snapshot = empty_tracker.inspect_latest_readiness()
            self.assertEqual(snapshot.total_completed_count, 0)
            self.assertIn("暂无行情数据", snapshot.banner_text)

    def test_get_data_readiness_banner_helper(self):
        """测试全局便捷调用函数."""
        banner = get_data_readiness_banner()
        self.assertIsInstance(banner, str)
        self.assertTrue(banner)


def _write_quote(directory: Path, batch: str, ticker: str, observed_iso: str) -> None:
    (directory / f"{batch}_123Z_{ticker}_market_quote.json").write_text(
        json.dumps({"source": "google_sheets_concurrent_collector", "quotes": {ticker: {
            "ticker": ticker, "current_price": 100, "is_valid": True, "timestamp_iso": observed_iso,
        }}}),
        encoding="utf-8",
    )


US_FRIDAY_CLOSE = "2026-11-27T21:00:00Z"
US_THURSDAY_CLOSE = "2026-11-26T21:00:00Z"
JP_MONDAY_CLOSE = "2026-11-30T06:30:00Z"
# 周一 13:00 UTC：东京已收盘（当日），纽约尚未开盘（最新为上周五收盘）
MONDAY_AFTER_TOKYO_CLOSE = datetime(2026, 11, 30, 13, 0, 26, tzinfo=timezone.utc)


class TestPerMarketReadiness(unittest.TestCase):
    """美股、日股收盘时间不同，必须按市场各自判断最新交易日，不能混在一起取最晚日期。"""

    def _snapshot(self, quotes, now=MONDAY_AFTER_TOKYO_CLOSE):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmpdir:
            path = Path(tmpdir)
            for ticker, observed in quotes:
                _write_quote(path, "20261130T125026", ticker, observed)
            return DataReadinessTracker(path).inspect_latest_readiness(now=now)

    def test_us_previous_close_not_dropped_after_tokyo_close(self):
        snap = self._snapshot([
            ("NVDA", US_FRIDAY_CLOSE), ("AAPL", US_FRIDAY_CLOSE),
            ("7203", JP_MONDAY_CLOSE), ("^N225", JP_MONDAY_CLOSE),
        ])
        self.assertEqual(snap.total_completed_count, 4)
        self.assertEqual(sorted(snap.equities_completed), ["7203", "AAPL", "NVDA"])
        self.assertEqual(snap.latest_date_str, "2026-11-30")

        us, jp = snap.markets["US"], snap.markets["JP"]
        self.assertEqual((us["latest_date"], us["expected_trading_date"], us["is_current"]), ("2026-11-27", "2026-11-27", True))
        self.assertEqual(us["completed"], ["AAPL", "NVDA"])
        self.assertEqual((jp["latest_date"], jp["expected_trading_date"], jp["is_current"]), ("2026-11-30", "2026-11-30", True))
        self.assertEqual(jp["completed"], ["7203", "^N225"])

        self.assertIn("美股", snap.banner_text)
        self.assertIn("2026-11-27", snap.banner_text)
        self.assertIn("前收盘", snap.banner_text)
        self.assertIn("日股", snap.banner_text)

    def test_ticker_behind_its_market_is_listed_as_pending(self):
        snap = self._snapshot([("NVDA", US_FRIDAY_CLOSE), ("TSLA", US_THURSDAY_CLOSE), ("7203", JP_MONDAY_CLOSE)])
        self.assertEqual(snap.markets["US"]["completed"], ["NVDA"])
        self.assertEqual(snap.markets["US"]["lagging"], ["TSLA"])
        self.assertNotIn("TSLA", snap.equities_completed)
        self.assertEqual(snap.total_completed_count, 2)
        self.assertIn("待补数", snap.banner_text)
        self.assertIn("TSLA", snap.banner_text)

    def test_fx_pairs_grouped_apart_from_us_stock_session(self):
        # 外汇对的报价时间可能落在周日（抓取时间），不能抢占美股“最新日期”把周五收盘的美股全判为落后
        snap = self._snapshot([
            ("NVDA", US_FRIDAY_CLOSE), ("AAPL", US_FRIDAY_CLOSE),
            ("EURUSD", "2026-11-29T09:42:53Z"), ("USDJPY", JP_MONDAY_CLOSE), ("7203", JP_MONDAY_CLOSE),
        ])
        self.assertEqual(list(snap.markets), ["US", "JP", "FX"])
        self.assertEqual(snap.markets["US"]["latest_date"], "2026-11-27")
        self.assertEqual(snap.markets["US"]["completed"], ["AAPL", "NVDA"])
        self.assertEqual(snap.markets["US"]["lagging"], [])
        self.assertEqual(snap.markets["JP"]["completed"], ["7203"])
        fx = snap.markets["FX"]
        self.assertEqual((fx["latest_date"], fx["completed"], fx["lagging"]), ("2026-11-30", ["USDJPY"], ["EURUSD"]))
        self.assertEqual(fx["expected_trading_date"], "2026-11-30")  # 取美股、日股应有交易日中较晚者
        self.assertIn("外汇", snap.banner_text)

    def test_round_the_clock_index_does_not_mark_closed_us_stocks_as_lagging(self):
        # 12-04 05:35 UTC（纽约开盘前）：美元指数带当日盘中时间，美股停在 12-03 收盘——后者已是最新，不是待补数
        snap = self._snapshot(
            [("NVDA", "2026-12-03T21:00:00Z"), ("AAPL", "2026-12-03T21:00:00Z"), ("TSLA", "2026-12-02T21:00:00Z"),
             ("DXY", "2026-12-04T05:35:39Z")],
            now=datetime(2026, 12, 4, 5, 40, tzinfo=timezone.utc),
        )
        us = snap.markets["US"]
        self.assertEqual((us["latest_date"], us["expected_trading_date"], us["is_current"]), ("2026-12-03", "2026-12-03", True))
        self.assertEqual((us["completed"], us["lagging"]), (["AAPL", "NVDA"], ["TSLA"]))
        self.assertEqual(snap.markets["FX"]["completed"], ["DXY"])

    def test_market_behind_expected_session_is_flagged(self):
        # 12-01 22:00 UTC：美股 12-01 已收盘进入盘后，本地美股仍停在 11-27
        snap = self._snapshot([("NVDA", US_FRIDAY_CLOSE)], now=datetime(2026, 12, 1, 22, 0, tzinfo=timezone.utc))
        us = snap.markets["US"]
        self.assertEqual(us["expected_trading_date"], "2026-12-01")
        self.assertFalse(us["is_current"])
        self.assertIn("落后", snap.banner_text)


if __name__ == "__main__":
    unittest.main()
