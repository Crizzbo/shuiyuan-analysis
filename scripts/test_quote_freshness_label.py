# -*- coding: utf-8 -*-
"""行情时效标签回归（config/quote_freshness_labels.json 2026-12-06.1）：
- 日期按市场当地时间换算：美股 21:00 UTC 为美东 16:00 收盘，日股 06:30 UTC 为东京 15:30 收盘，均归 2026-12-04；
- 盘中标签带当地时间；行情过期标“行情已过期”，不再混称“前收盘基准”；
- 不认识的状态标“时效未知”，不默认成“前收盘基准”；没有时间只给标签。
只用内存数据，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.quote_freshness_label import freshness_label, load_freshness_labels  # noqa: E402

LABELS = load_freshness_labels()


class TestFreshnessLabel(unittest.TestCase):
    def test_previous_close_dates_by_market(self):
        us = freshness_label("PREVIOUS_CLOSE", "2026-12-04T21:00:00Z", "US", LABELS)
        self.assertEqual((us["as_of_date"], us["text_zh"], us["tone"]), ("2026-12-04", "前收盘基准 · 2026-12-04", "baseline"))
        jp = freshness_label("PREVIOUS_CLOSE", "2026-12-04T06:30:00Z", "JP", LABELS)
        self.assertEqual(jp["as_of_date"], "2026-12-04")
        late_us = freshness_label("PREVIOUS_CLOSE", "2026-12-05T01:30:00Z", "US", LABELS)
        self.assertEqual(late_us["as_of_date"], "2026-12-04")  # UTC 已跨日，美东仍是 12-04

    def test_live_carries_local_time(self):
        live = freshness_label("FRESH", "2026-12-07T15:31:00Z", "US", LABELS)
        self.assertEqual(live["text_zh"], "盘中 · 2026-12-07 10:31 美东时间")
        self.assertEqual(live["tone"], "live")

    def test_stale_and_unknown_are_not_called_previous_close(self):
        stale = freshness_label("STALE_BLOCKED", "2026-11-20T21:00:00Z", "US", LABELS)
        self.assertEqual(stale["text_zh"], "行情已过期 · 2026-11-20")
        unknown = freshness_label("SOMETHING_NEW", "2026-12-04T21:00:00Z", "US", LABELS)
        self.assertEqual((unknown["status"], unknown["label_zh"]), ("UNKNOWN", "时效未知"))
        for result in (stale, unknown):
            self.assertNotIn("前收盘", result["text_zh"])

    def test_missing_or_bad_timestamp(self):
        self.assertEqual(freshness_label("NO_QUOTE", None, "US", LABELS)["text_zh"], "暂无行情")
        self.assertEqual(freshness_label("PREVIOUS_CLOSE", "不是时间", "US", LABELS)["text_zh"], "前收盘基准")
        self.assertEqual(freshness_label("PREVIOUS_CLOSE", "2026-12-04T16:00:00", "US", LABELS)["as_of_date"], "2026-12-04")


class TestWatchlistUsesLabels(unittest.TestCase):
    def test_endpoint_wiring(self):
        src = (ROOT / "financial_reporting" / "terminal_mixins" / "_quotes_ohlcv_mixin.py").read_text(encoding="utf-8")
        self.assertIn('"freshness": freshness_label(data_status if cur_px is not None else "NO_QUOTE"', src)
        self.assertIn('"company_name": TICKER_ZH_FALLBACK.get(tk) or c_name', src)


if __name__ == "__main__":
    unittest.main()
