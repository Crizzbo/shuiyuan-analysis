# -*- coding: utf-8 -*-
"""资产配置模型取日线的回归：对照标的读完整日线归档，不读只有 30 个收盘价的日线索引。

背景：2026-12-15 全流程更新后，英伟达、苹果、标普基金的日线都已是最新，模型仍报“日线不足，使用固定的经验协方差”。
原因是对照标的取自“日线索引”，而索引对日常归档只留最近 30 个收盘价（供走势线用），
30 个收盘价只能算出 29 个日收益率，达不到模型要求的 30 个共同交易日。
全部用内存里的样本数据，不读项目数据，不访问网络。
"""

from datetime import date, timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting._suite_models_quant import BL_MIN_COMMON_DAYS, black_litterman_daily_returns  # noqa: E402


def _bars(start: date, closes):
    return [{"date": (start + timedelta(days=i)).isoformat(), "close": c} for i, c in enumerate(closes)]


def _steady(n: int, first: float = 100.0, step: float = 0.5):
    return [first + step * i for i in range(n)]


class _Service:
    """只提供完整日线；一旦有人去读日线索引就报错。"""

    def __init__(self, full_bars):
        self.full_bars = full_bars
        self.asked = []

    def _load_single_ticker_ohlcv(self, ticker):
        self.asked.append(ticker)
        bars = self.full_bars.get(ticker)
        return ("daily_archive", bars) if bars else None

    def _load_ohlcv_archive_index(self):
        raise AssertionError("资产配置模型不应读日线索引：索引只留最近 30 个收盘价")


class TestAllocationModelReadsFullDailyBars(unittest.TestCase):
    START = date(2026, 9, 1)

    def test_peers_come_from_the_full_daily_archive(self):
        svc = _Service({"AAPL": _bars(self.START, _steady(61)), "SPY": _bars(self.START, _steady(61, 500.0))})
        own = _bars(self.START, _steady(61, 120.0))
        series = black_litterman_daily_returns(svc, ["NVDA", "AAPL", "SPY"], "NVDA", own)
        self.assertEqual(svc.asked, ["AAPL", "SPY"])  # 标的本身用已读入的日线，不再读一次
        common = set(series[0]).intersection(series[1], series[2])
        self.assertEqual(len(common), 60)
        self.assertGreaterEqual(len(common), BL_MIN_COMMON_DAYS)

    def test_thirty_closes_are_one_day_short(self):
        """30 个收盘价只有 29 个日收益率：这正是原先读日线索引时永远达不到门槛的原因。"""
        svc = _Service({"AAPL": _bars(self.START, _steady(30)), "SPY": _bars(self.START, _steady(30, 500.0))})
        series = black_litterman_daily_returns(svc, ["NVDA", "AAPL", "SPY"], "NVDA", _bars(self.START, _steady(30, 120.0)))
        common = set(series[0]).intersection(series[1], series[2])
        self.assertEqual(len(common), 29)
        self.assertLess(len(common), BL_MIN_COMMON_DAYS)

    def test_peer_without_overlapping_dates_gives_no_common_days(self):
        """对照标的的日线停在很久以前时没有共同交易日，模型据此改用经验协方差并写明。"""
        old = _bars(date(2024, 10, 1), _steady(61))
        svc = _Service({"AAPL": old, "SPY": _bars(self.START, _steady(61, 500.0))})
        series = black_litterman_daily_returns(svc, ["NVDA", "AAPL", "SPY"], "NVDA", _bars(self.START, _steady(61, 120.0)))
        self.assertEqual(set(series[0]).intersection(series[1], series[2]), set())

    def test_missing_peer_and_bad_prices_are_left_out(self):
        closes = _steady(10)
        closes[5] = closes[4] * 2.5  # 单日翻倍以上：视为数据异常
        closes[8] = 0.0  # 无效价格
        svc = _Service({"SPY": _bars(self.START, closes)})  # AAPL 没有日线
        series = black_litterman_daily_returns(svc, ["NVDA", "AAPL", "SPY"], "NVDA", _bars(self.START, _steady(10, 120.0)))
        self.assertEqual(series[1], {})
        bad_days = {(self.START + timedelta(days=i)).isoformat() for i in (5, 6, 8, 9)}
        self.assertEqual(bad_days & set(series[2]), set())
        self.assertEqual(len(series[2]), 5)

    def test_model_code_does_not_read_the_summary_index(self):
        source = (ROOT / "financial_reporting" / "_suite_models_quant.py").read_text(encoding="utf-8")
        self.assertNotIn("_load_ohlcv_archive_index()", source)


if __name__ == "__main__":
    unittest.main()
