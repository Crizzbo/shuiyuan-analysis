"""按时点读取行情的回归：晚于“当前时间”的数据一律不读。

1. 行情批次文件名时间晚于当前时间（时钟回拨、按历史时点回看）时，不作为最新报价；
2. 日线归档回退报价只取“最近一个已收盘交易日”及以前的K线，未收盘的当日K线不当收盘价用。
全部在项目 .cache 临时目录内用合成数据运行，不读写 data/。
"""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.test_support.fixtures import project_temp  # noqa: E402
from scripts.test_support.frozen_clock import frozen_market_clock  # noqa: E402

# 美股 2026-11-30（周一）开盘前：最近一个已收盘交易日是 2026-11-27（周五）
PREMARKET = "2026-11-30T12:59:06Z"


def _quote_file(raw_dir: Path, stamp: str, price: float) -> None:
    payload = {
        "acquired_at": "2026-11-27T21:00:00Z",
        "source": "test",
        "quotes": {"ZZQ": {
            "ticker": "ZZQ", "current_price": price, "currency": "USD",
            "timestamp_iso": "2026-11-27T21:00:00Z", "session_type": "previous_close_baseline",
        }},
    }
    (raw_dir / f"{stamp}_000000Z_ZZQ_market_quote.json").write_text(json.dumps(payload), encoding="utf-8")


class TestAsOfReading(unittest.TestCase):
    def test_quote_batches_stamped_after_now_are_ignored(self):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        root = project_temp(self, "as-of-")
        raw_dir = root / "data" / "google-finance" / "raw"
        raw_dir.mkdir(parents=True)
        _quote_file(raw_dir, "20261130T124906", 146.91)
        _quote_file(raw_dir, "20261204T033853", 999.0)  # 相对固定时钟属于“未来”批次
        with frozen_market_clock(PREMARKET):
            svc = WatersourceTerminalService(project_root=root, auto_seed_board=False)
            quotes, _ = svc._read_latest_raw_quotes()
        self.assertEqual(quotes["ZZQ"]["price"], 146.91)

    def test_archive_fallback_uses_last_completed_session_bar(self):
        from financial_reporting.terminal_mixins._common import resolve_verified_archive_quote_fallback

        bars = [{"date": d, "close": c} for d, c in (("2026-11-25", 10.0), ("2026-11-27", 11.0), ("2026-11-30", 99.0))]
        svc = MagicMock()
        svc._load_single_ticker_ohlcv.return_value = ("daily_archive", bars)
        with frozen_market_clock(PREMARKET):
            quote = resolve_verified_archive_quote_fallback(svc, "ZZQ", "US", "USD", {"OTHER": {}})
        self.assertEqual(quote["price"], 11.0)  # 11-30 尚未开盘，该日K线不可用
        self.assertTrue(quote["timestamp_iso"].startswith("2026-11-27"))


if __name__ == "__main__":
    unittest.main()
