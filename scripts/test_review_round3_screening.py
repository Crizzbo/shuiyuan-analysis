# -*- coding: utf-8 -*-
"""复查第三轮（大盘与筛选部分）回归：涨跌家数只算当天有行情的股票；漏斗各层同一批股票；门槛与个股页一致。"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway  # noqa: E402
from financial_reporting import market_breadth_reading as mbr  # noqa: E402


def _bars(last_date: str, prev: float, last: float, n: int = 2):
    days = [f"2026-11-{d:02d}" for d in range(1, 31)]
    head = [{"date": days[i], "close": prev} for i in range(n - 1)]
    return head + [{"date": last_date, "close": last}]


class BreadthScopeTest(unittest.TestCase):
    def test_indices_rates_and_fx_are_not_counted(self):
        for code in ("^VIX", "^N225", "USDJPY", "USDCAD", "EURUSD", "JPY=X", "DGS10", "EFFR", "DXY", "DX-Y.NYB"):
            self.assertFalse(mbr.is_breadth_equity(code), code)
        for code in ("AAPL", "SPY", "7203", "BRK-B"):
            self.assertTrue(mbr.is_breadth_equity(code), code)

    def test_reference_date_is_majority_and_stale_excluded(self):
        last = {"AAA": "2026-12-01", "BBB": "2026-12-01", "CCC": "2026-11-20", "7203": "2026-12-02"}
        mkt = QuoteFreshnessGateway.market_of_ticker
        ref = mbr.latest_session_dates(last, mkt)
        self.assertEqual(ref["US"], "2026-12-01")
        self.assertTrue(mbr.is_current_bar("AAA", last["AAA"], ref, mkt))
        self.assertFalse(mbr.is_current_bar("CCC", last["CCC"], ref, mkt))
        self.assertFalse(mbr.is_current_bar("ZZZ", None, ref, mkt))


class MarketStatisticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService
        cls.svc = WatersourceTerminalService()

    def _stats(self, quotes, index, qualified=None):
        import financial_reporting.terminal_mixins._dashboard_stats_mixin as mod
        real_read = mod._safe_read_json

        def fake_read(path, default):
            if str(path).endswith("qualified_candidates.json"):
                return qualified if qualified is not None else default
            return real_read(path, default)

        self.svc._ohlcv_summary_flags = {}
        with mock.patch.object(self.svc, "_read_latest_raw_quotes", return_value=(quotes, None)), \
                mock.patch.object(self.svc, "_load_ohlcv_archive_index", return_value=index), \
                mock.patch.object(mod, "_safe_read_json", side_effect=fake_read):
            res = self.svc.get_market_statistics()
        return res.get("data", res)

    def test_breadth_counts_only_current_equities(self):
        quotes = {
            "AAA": {"is_valid": True, "price": 11, "change_percent": 1.5, "market": "US"},
            "^VIX": {"is_valid": True, "price": 20, "change_percent": 5.0, "market": "US"},
            "USDJPY": {"is_valid": True, "price": 150, "change_percent": -0.3, "market": "JP"},
        }
        index = {
            "AAA": ("daily_archive", _bars("2026-12-01", 10, 11)),
            "BBB": ("daily_archive", _bars("2026-12-01", 10, 9)),
            "CCC": ("daily_archive", _bars("2026-12-01", 10, 10.5)),
            "OLD": ("daily_archive", _bars("2026-10-15", 10, 12)),   # 停更的股票
            "^GSPC": ("daily_archive", _bars("2026-12-01", 10, 11)),
        }
        ad = self._stats(quotes, index)["advance_decline"]["us"]
        self.assertEqual(ad["advancers"], 2)   # AAA（行情）与 CCC（当天日线）
        self.assertEqual(ad["decliners"], 1)   # BBB
        self.assertEqual(ad["total"], 3)       # 不含 OLD、^VIX、^GSPC

    def test_no_sample_reports_zero_total(self):
        ad = self._stats({}, {})["advance_decline"]["us"]
        self.assertEqual(ad["total"], 0)
        self.assertIsNone(ad["ad_ratio"])

    def test_funnel_uses_one_screening_batch(self):
        qualified = {
            "updated_at": "2026-12-01T00:00:00Z",
            "scanned_universe_count": 900,
            "funnel": {"scanned": 900, "above_ma200": 300, "trend_template": 60,
                       "rs_threshold": 70, "rs_pass": 40, "pivot_ready": 5},
            "pivot_ready_candidates": [], "watchlist_candidates": [],
        }
        f = self._stats({}, {}, qualified)["sepa_funnel"]
        self.assertEqual((f["total_screened"], f["stage_1_base_building"], f["stage_2_trend_aligned"],
                          f["stage_3_near_high"], f["stage_4_vcp_candidates"]), (900, 300, 60, 40, 5))
        self.assertEqual(f["rs_threshold"], 70)

    def test_old_screening_file_has_no_stage1(self):
        qualified = {
            "updated_at": "2026-12-01T00:00:00Z", "scanned_universe_count": 500,
            "pivot_ready_candidates": [{"ticker": "P1", "rs_rank": 90}, {"ticker": "P2", "rs_rank": 50}],
            "watchlist_candidates": [{"ticker": "W1", "rs_rank": 75}, {"ticker": "W2", "rs_rank": 10}],
        }
        f = self._stats({}, {}, qualified)["sepa_funnel"]
        self.assertIsNone(f["stage_1_base_building"])
        self.assertEqual(f["stage_2_trend_aligned"], 4)
        self.assertEqual(f["stage_3_near_high"], 2)
        self.assertEqual(f["stage_4_vcp_candidates"], 1)


class ScreeningThresholdTest(unittest.TestCase):
    def test_screening_uses_stock_page_trend_thresholds(self):
        src = (PROJECT_ROOT / "scripts" / "_scheduler_screening_mixin.py").read_text(encoding="utf-8")
        self.assertIn("trend_cfg.pct_min_gain_from_52w_low", src)
        self.assertIn("trend_cfg.pct_max_pullback_from_52w_high", src)
        self.assertNotIn("low_52w * 1.25", src)
        self.assertNotIn("ma200 >= ma200_20d_ago * 0.998", src)
        self.assertIn("ma200_20d_ago is not None", src)


if __name__ == "__main__":
    unittest.main()
