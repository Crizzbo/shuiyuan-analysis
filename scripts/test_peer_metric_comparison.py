"""同类对比：本公司与规模最接近的同行逐项比较，只标高低，不下结论（2026-12-14.2 起）。

- 五项指标取 config/industry_peer_exclusions.json 的 peer_metrics；对某行业无意义的项按 omit_by_industry 不列；
- 同行取前 max_peers 家有年报的，不足 min_peers 家时不比较；相差不超过 equal_tolerance_points 个百分点记作持平；
- 毛利率与固定的行业常态区间比较时，只写高于、处于或低于，并注明区间仅供参考。
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from financial_reporting.terminal_mixins import _common  # noqa: E402
from financial_reporting.terminal_mixins._common import (  # noqa: E402
    build_industry_peers_and_benchmark,
    build_peer_metric_comparison,
)

CONFIG = json.loads((ROOT / "config" / "industry_peer_exclusions.json").read_text(encoding="utf-8"))["peer_metrics"]


def _row(gm, om, fcf=10.0, roic=12.0, growth=5.0, year=2025):
    return {"fiscal_year": year, "gross_margin_pct": gm, "operating_margin_pct": om, "fcf_margin_pct": fcf,
            "roic_pct": roic, "revenue_yoy_pct": growth}


def _compare(data, ticker="OWN", industry="software", candidates=None, config=None):
    with patch.object(_common, "latest_annual_metrics", side_effect=lambda _d, tk: data.get(tk) or {}):
        return build_peer_metric_comparison(Path("."), ticker, industry, candidates or [k for k in data if k != ticker],
                                            config or CONFIG)


class TestConfig(unittest.TestCase):
    def test_five_metrics_and_limits(self) -> None:
        self.assertEqual([m["key"] for m in CONFIG["metrics"]],
                         ["gross_margin_pct", "operating_margin_pct", "fcf_margin_pct", "roic_pct", "revenue_yoy_pct"])
        self.assertEqual(CONFIG["max_peers"], 8)
        self.assertEqual(CONFIG["min_peers"], 3)
        self.assertIn("{n}", CONFIG["basis_zh"])


class TestPeerMetricComparison(unittest.TestCase):
    def test_median_and_positions(self) -> None:
        data = {"OWN": _row(70.0, 30.0, fcf=10.5), "A": _row(60.0, 20.0), "B": _row(80.0, 40.0), "C": _row(50.0, 35.0)}
        out = _compare(data)
        rows = {r["key"]: r for r in out["rows"]}
        self.assertEqual(rows["gross_margin_pct"]["peer_median"], 60.0)
        self.assertEqual(rows["gross_margin_pct"]["position"], "ABOVE")
        self.assertEqual(rows["operating_margin_pct"]["position"], "BELOW")
        self.assertEqual(rows["fcf_margin_pct"]["position"], "EQUAL")  # 差 0.5 个百分点，在 1 个点以内
        self.assertEqual(out["peer_tickers"], ["A", "B", "C"])
        self.assertIn("3 家", out["basis_zh"])
        self.assertEqual(out["company_fiscal_year"], 2025)

    def test_takes_closest_peers_in_order_up_to_max(self) -> None:
        data = {"OWN": _row(50.0, 10.0)}
        names = [f"P{i}" for i in range(12)]
        data.update({n: _row(40.0 + i, 10.0) for i, n in enumerate(names)})
        out = _compare(data, candidates=names)
        self.assertEqual(out["peer_tickers"], names[:8])

    def test_peers_without_filings_are_skipped(self) -> None:
        data = {"OWN": _row(50.0, 10.0), "A": _row(40.0, 10.0), "C": _row(41.0, 10.0), "D": _row(42.0, 10.0)}
        out = _compare(data, candidates=["A", "NOFILE", "C", "D"])
        self.assertEqual(out["peer_tickers"], ["A", "C", "D"])

    def test_too_few_peers_gives_nothing(self) -> None:
        self.assertIsNone(_compare({"OWN": _row(50.0, 10.0), "A": _row(40.0, 10.0), "B": _row(41.0, 10.0)}))
        self.assertIsNone(_compare({"A": _row(40.0, 10.0), "B": _row(41.0, 10.0), "C": _row(41.0, 10.0)}))

    def test_metric_with_too_few_values_is_not_compared(self) -> None:
        data = {"OWN": _row(50.0, 10.0), "A": _row(None, 10.0), "B": _row(None, 11.0), "C": _row(45.0, 12.0)}
        rows = {r["key"]: r for r in _compare(data)["rows"]}
        self.assertIsNone(rows["gross_margin_pct"]["peer_median"])
        self.assertIsNone(rows["gross_margin_pct"]["position"])
        self.assertEqual(rows["gross_margin_pct"]["peer_count"], 1)

    def test_metric_missing_everywhere_is_dropped(self) -> None:
        data = {"OWN": _row(50.0, None), "A": _row(40.0, None), "B": _row(41.0, None), "C": _row(42.0, None)}
        keys = [r["key"] for r in _compare(data)["rows"]]
        self.assertNotIn("operating_margin_pct", keys)

    def test_banks_and_managed_care_omit_metrics(self) -> None:
        data = {"OWN": _row(50.0, 10.0), "A": _row(40.0, 10.0), "B": _row(41.0, 10.0), "C": _row(42.0, 10.0)}
        bank_keys = [r["key"] for r in _compare(data, industry="banks")["rows"]]
        self.assertEqual(bank_keys, ["operating_margin_pct", "revenue_yoy_pct"])
        care_keys = [r["key"] for r in _compare(data, industry="managed_care")["rows"]]
        self.assertNotIn("gross_margin_pct", care_keys)
        self.assertIn("roic_pct", care_keys)


class TestStalePeersSkipped(unittest.TestCase):
    """同行最近年报比本公司早超过 max_fiscal_year_lag 年的不比（2026-12-14.6 起）。"""

    def test_config_lag(self) -> None:
        self.assertEqual(CONFIG["max_fiscal_year_lag"], 1)

    def test_old_peer_skipped_recent_kept(self) -> None:
        data = {"OWN": _row(70.0, 30.0, year=2025), "A": _row(60.0, 20.0, year=2024), "B": _row(80.0, 40.0),
                "OLD": _row(10.0, 1.0, year=2017), "C": _row(50.0, 35.0)}
        out = _compare(data)
        self.assertEqual(out["peer_tickers"], ["A", "B", "C"])

    def test_too_few_after_skip_gives_no_comparison(self) -> None:
        data = {"OWN": _row(70.0, 30.0, year=2025), "A": _row(60.0, 20.0), "B": _row(80.0, 40.0),
                "OLD": _row(10.0, 1.0, year=2019)}
        out = _compare(data)
        self.assertIsNone(out)

    def test_no_lag_setting_keeps_old_behaviour(self) -> None:
        cfg = {k: v for k, v in CONFIG.items() if k != "max_fiscal_year_lag"}
        data = {"OWN": _row(70.0, 30.0, year=2025), "A": _row(60.0, 20.0), "B": _row(80.0, 40.0),
                "OLD": _row(10.0, 1.0, year=2017)}
        out = _compare(data, config=cfg)
        self.assertEqual(out["peer_tickers"], ["A", "B", "OLD"])


class TestHoldingCompanyOverride(unittest.TestCase):
    def test_new_holding_company_points_to_annual_report_filer(self) -> None:
        import tempfile
        from financial_reporting.terminal_mixins._common import sec_ticker_cik
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "universe").mkdir()
            rows = {"0": {"cik_str": 2115436, "ticker": "XOM", "title": "ExxonMobil Holdings Corp"},
                    "1": {"cik_str": 93410, "ticker": "CVX", "title": "Chevron"}}
            (d / "universe" / "sec_company_tickers.json").write_text(json.dumps(rows), encoding="utf-8")
            ciks = sec_ticker_cik(d)
        self.assertEqual(ciks["XOM"], 34088)  # 新控股公司名下暂无年报，改用报送年报的主体
        self.assertEqual(ciks["CVX"], 93410)


class TestNeutralGrossMarginWording(unittest.TestCase):
    class _NoUniverse:
        data_dir = ROOT / ".cache"

    def _verdict(self, cogs):
        ind = SimpleNamespace(industry_id="hardware", industry_name_zh="测试", representative_tickers=(),
                              economic_structure={"typical_gross_margin_range_pct": [20.0, 40.0]}, financial_guardrails={})
        _, bench = build_industry_peers_and_benchmark(self._NoUniverse(), "TEST", "US", ind, 100.0, cogs, None)
        return bench

    def test_no_judgement_words(self) -> None:
        for cogs, status, word in ((50.0, "ABOVE", "高于"), (70.0, "WITHIN", "处于"), (90.0, "BELOW", "低于")):
            bench = self._verdict(cogs)
            self.assertEqual(bench["gross_margin_status"], status)
            self.assertIn(word, bench["gross_margin_verdict"])
            self.assertIn("仅供参考", bench["gross_margin_verdict"])
            for banned in ("警惕", "挤压", "定价溢价", "领先"):
                self.assertNotIn(banned, bench["gross_margin_verdict"])

    def test_benchmark_carries_peer_comparison_key(self) -> None:
        self.assertIn("peer_comparison", self._verdict(70.0))


if __name__ == "__main__":
    unittest.main()
