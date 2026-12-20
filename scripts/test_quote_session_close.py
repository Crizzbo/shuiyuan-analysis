"""报价采集时段回归：收盘后、开盘前、盘中三种采集时刻，归档的“现价”都必须是常规时段价格。

背景：Yahoo 批量接口的 fulldayPrice 含盘前盘后成交（实测 NVDA 12-03 收盘 150.57，盘后 144.18），
此前被当作收盘价归档，且时间戳取“推断时段”而非价格真实所属时刻。
样本价格按 2026-12-04 实测返回结构构造；全部离线，不访问网络，归档写入项目 .cache 临时目录。
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_ingestion.providers import fetch_yahoo_spark_batch  # noqa: E402
from finance_tools.governance_and_pipeline import concurrent_sheets_quote_collector as csq  # noqa: E402
from finance_tools.governance_and_pipeline._concurrent_sheets_stream_mixin import SheetShard  # noqa: E402
from finance_tools.governance_and_pipeline.market_quote_verifier import MarketQuoteVerifier  # noqa: E402
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine  # noqa: E402
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway  # noqa: E402
from financial_reporting.quote_freshness_label import freshness_label, load_freshness_labels  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

NY = ZoneInfo("America/New_York")
TOKYO = ZoneInfo("Asia/Tokyo")


def _open_ts(day, zone, hour=9, minute=30):
    return int(datetime.fromisoformat(day).replace(hour=hour, minute=minute, tzinfo=zone).timestamp())


# 收盘后/开盘前：日线只到 12-03，fulldayPrice 为盘后价
NVDA_AFTER_CLOSE = {
    "timestamp": [_open_ts(d, NY) for d in ("2026-12-01", "2026-12-02", "2026-12-03")],
    "close": [156.67, 151.72, 150.57],
    "chartPreviousClose": 152.55,
    "fulldayPrice": 144.18,
}
# 盘中：12-04 日线即实时价，与 fulldayPrice 一致
NVDA_INTRADAY = {
    "timestamp": NVDA_AFTER_CLOSE["timestamp"] + [_open_ts("2026-12-04", NY)],
    "close": NVDA_AFTER_CLOSE["close"] + [147.10],
    "fulldayPrice": 147.10,
}
TOYOTA_INTRADAY = {
    "timestamp": [_open_ts(d, TOKYO, 9, 0) for d in ("2026-12-03", "2026-12-04")],
    "close": [3447.0, 3468.0],
    "fulldayPrice": 3468.0,
}


class _Resp:
    def __init__(self, body):
        self._b = json.dumps(body).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _frozen(now_utc):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return now_utc.astimezone(tz) if tz else now_utc.replace(tzinfo=None)

    return Frozen


class TestSparkParserKeepsRegularSession(unittest.TestCase):
    def test_extended_hours_price_is_not_the_close(self):
        with patch("urllib.request.urlopen", return_value=_Resp({"NVDA": NVDA_AFTER_CLOSE})):
            q = fetch_yahoo_spark_batch(["NVDA"], range_str="1mo")["NVDA"]
        self.assertEqual(q["latest_price"], 150.57)  # 12-03 常规收盘
        self.assertEqual(q["previous_close"], 151.72)  # 12-02 收盘
        self.assertEqual(q["last_date"], "2026-12-03")
        self.assertEqual(q["extended_hours_price"], 144.18)  # 盘后价单独保留
        self.assertAlmostEqual(q["change"], -1.15, places=4)

    def test_intraday_live_price_has_no_separate_extended_price(self):
        with patch("urllib.request.urlopen", return_value=_Resp({"7203.T": TOYOTA_INTRADAY})):
            q = fetch_yahoo_spark_batch(["7203.T"], range_str="1mo")["7203.T"]
        self.assertEqual((q["latest_price"], q["previous_close"], q["last_date"]), (3468.0, 3447.0, "2026-12-04"))
        self.assertIsNone(q["extended_hours_price"])


class TestCollectorStampsTheBarsOwnSession(unittest.TestCase):
    """采集时刻不同，价格与时间戳都应落在价格真实所属的交易时段。"""

    def setUp(self):
        self.tmp = project_temp(self, "quote-session-")
        self.collector = csq.ConcurrentSheetsQuoteCollector(data_root=self.tmp / "data", max_workers=1, delay_range=(0, 0))
        self.shard = SheetShard(shard_id="t", shard_title="t", sheet_name="t", tickers=[
            {"ticker": "NVDA", "market": "US", "currency": "USD"},
            {"ticker": "7203", "market": "JP", "currency": "JPY"},
        ])

    def _collect(self, now_utc, payload):
        with patch.object(csq, "datetime", _frozen(now_utc)), \
                patch("data_ingestion.providers.fetch_yahoo_spark_batch", return_value=payload):
            return {r["ticker"]: r for r in self.collector._fetch_via_yahoo_spark_batch(self.shard)}

    def test_after_close_and_before_open_archive_the_regular_close(self):
        from data_ingestion.providers import fetch_yahoo_spark_batch as real

        with patch("urllib.request.urlopen", return_value=_Resp({"NVDA": NVDA_AFTER_CLOSE})):
            parsed = real(["NVDA"], range_str="1mo")
        for label, now in (("收盘后", datetime(2026, 12, 4, 3, 38, tzinfo=timezone.utc)),
                           ("开盘前", datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc))):
            with self.subTest(label):
                rec = self._collect(now, parsed)["NVDA"]
                self.assertEqual(rec["price"], 150.57)
                self.assertEqual(rec["tradetime"], "2026-12-03T21:00:00Z")  # 12-03 16:00 纽约收盘
                self.assertEqual(rec["extended_hours_price"], 144.18)

    def test_intraday_uses_live_regular_price_at_collection_time(self):
        from data_ingestion.providers import fetch_yahoo_spark_batch as real

        with patch("urllib.request.urlopen", return_value=_Resp({"NVDA": NVDA_INTRADAY, "7203.T": TOYOTA_INTRADAY})):
            parsed = real(["NVDA", "7203.T"], range_str="1mo")
        us = self._collect(datetime(2026, 12, 4, 16, 0, tzinfo=timezone.utc), parsed)["NVDA"]
        self.assertEqual((us["price"], us["previous_close"], us["tradetime"]), (147.10, 150.57, "2026-12-04T16:00:00Z"))
        jp = self._collect(datetime(2026, 12, 4, 5, 20, tzinfo=timezone.utc), parsed)["7203"]
        self.assertEqual((jp["price"], jp["tradetime"]), (3468.0, "2026-12-04T05:20:00Z"))
        # 东证收盘后：时间戳回到 15:30 收盘时刻
        jp_late = self._collect(datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc), parsed)["7203"]
        self.assertEqual(jp_late["tradetime"], "2026-12-04T06:30:00Z")

    def test_archive_keeps_extended_price_apart_from_current_price(self):
        verifier = MarketQuoteVerifier(root_dir=self.tmp)
        out = verifier.archive_verified_quote(
            "NVDA", "NVIDIA", 150.57, "USD", quote_timestamp_iso="2026-12-03T21:00:00Z", market="US",
            time_slug="20261204T033853_000000Z", previous_close=151.72, extended_hours_price=144.18,
        )
        row = json.loads((self.tmp / out.source_file).read_text(encoding="utf-8"))["quotes"]["NVDA"]
        self.assertEqual(row["current_price"], 150.57)
        self.assertEqual(row["extended_hours_price"], 144.18)
        self.assertIn("非常规时段", row["extended_hours_note"])
        plain = verifier.archive_verified_quote("AAPL", "Apple", 346.85, "USD", quote_timestamp_iso="2026-12-03T21:00:00Z",
                                                market="US", time_slug="20261204T033853_000000Z")
        self.assertNotIn("extended_hours_price", json.loads((self.tmp / plain.source_file).read_text(encoding="utf-8"))["quotes"]["AAPL"])



class TestClosedMarketDoesNotLabelCloseAsIntraday(unittest.TestCase):
    """收盘后查看当天的收盘价：标为前收盘基准，不标盘中。

    背景：2026-12-15 东京时间 19:00 查看，东京电子 15:30 的收盘价仍显示“盘中”，而页头的交易时段写的是“闭市”。
    原因是判断“现在处在哪个时段”时，“已闭市”与报价状态“前收盘基准”共用一个值，
    收盘后的夜间被当成“没有进入新时段”，报价就按它自己的采样时刻标成了盘中。
    """

    @staticmethod
    def _status(market, quote_local, now_local):
        zone = TOKYO if market == "JP" else NY
        quote = datetime.fromisoformat(quote_local).replace(tzinfo=zone).astimezone(timezone.utc)
        now = datetime.fromisoformat(now_local).replace(tzinfo=zone).astimezone(timezone.utc)
        return QuoteFreshnessGateway.verify_quote(
            100.0, "$", quote.isoformat(), market, current_time_iso=now.isoformat(), max_staleness_hours=96.0,
        ).session_status

    def test_close_price_seen_at_night_is_previous_close(self):
        self.assertEqual(self._status("JP", "2026-12-15T15:30", "2026-12-15T19:00"), "previous_close_baseline")
        self.assertEqual(self._status("US", "2026-12-14T16:00", "2026-12-14T21:00"), "previous_close_baseline")
        # 盘后时段的报价，到了夜间同样只是基准
        self.assertEqual(self._status("JP", "2026-12-15T16:30", "2026-12-15T19:00"), "previous_close_baseline")
        self.assertEqual(self._status("US", "2026-12-14T17:30", "2026-12-14T22:00"), "previous_close_baseline")

    def test_page_label_for_the_reported_case(self):
        status = self._status("JP", "2026-12-15T15:30", "2026-12-15T19:00")
        data_status = "PREVIOUS_CLOSE" if status == "previous_close_baseline" else "FRESH"
        label = freshness_label(data_status, "2026-12-15T06:30:00Z", "JP", load_freshness_labels())
        self.assertEqual(label["text_zh"], "前收盘基准 · 2026-12-15")

    def test_quotes_inside_their_own_session_keep_their_session(self):
        for market, quote, now, expected in (
            ("JP", "2026-12-15T14:00", "2026-12-15T14:05", "regular_trading"),
            ("JP", "2026-12-15T10:00", "2026-12-15T13:00", "regular_trading"),  # 早盘报价，午盘仍在交易
            ("JP", "2026-12-15T15:30", "2026-12-15T15:30", "regular_trading"),  # 收盘那一刻
            ("US", "2026-12-14T11:00", "2026-12-14T11:02", "regular_trading"),
            ("US", "2026-12-14T06:10", "2026-12-14T06:20", "pre_market"),
            ("US", "2026-12-14T16:30", "2026-12-14T16:40", "after_hours"),
        ):
            with self.subTest(market=market, quote=quote, now=now):
                self.assertEqual(self._status(market, quote, now), expected)

    def test_never_intraday_once_the_calendar_says_the_session_is_over(self):
        """与页头交易时段用的交易所日历对照：日历说常规时段已结束，收盘价就不能再标盘中。"""
        for market, zone, day, close in (("JP", TOKYO, "2026-12-15", "15:30"), ("US", NY, "2026-12-14", "16:00")):
            close_minutes = int(close[:2]) * 60 + int(close[3:])
            for clock_minutes in range(close_minutes, 24 * 60, 30):  # 从收盘那一刻到当天 23:30 前后
                hour, minute = divmod(clock_minutes, 60)
                now_local = f"{day}T{hour:02d}:{minute:02d}"
                now_utc = datetime.fromisoformat(now_local).replace(tzinfo=zone).astimezone(timezone.utc)
                phase = ExchangeCalendarEngine.get_session_status(market, now_utc).session_phase
                status = self._status(market, f"{day}T{close}", now_local)
                with self.subTest(market=market, now=now_local, phase=phase):
                    if phase != "REGULAR_TRADING":
                        self.assertEqual(status, "previous_close_baseline")


if __name__ == "__main__":
    unittest.main()
