# -*- coding: utf-8 -*-
"""同类分析回归（2026-12-14.1）：
- 同一份年报申报多个营业成本科目时取总额（卡特彼勒原来取到 4900 万的分项，毛利率 99.9%、库存周转 13 万天）；
- 同行一半按规模最接近选（SEC 名单的市值名次），不再取按字母排的行业代表名单前几个；
- 银行、保险、管理式医疗的主要成本不记在营业成本里，毛利率标“不适用”，不判断高低。
只用内存与临时目录，不读写 data/。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import sec_xbrl_tags as tags  # noqa: E402
from financial_reporting.terminal_mixins import _common  # noqa: E402
from financial_reporting.terminal_mixins._common import build_industry_peers_and_benchmark, sec_size_rank  # noqa: E402


def _flow(val, end="2025-12-31", start="2025-01-01", filed="2026-02-14"):
    return {"val": val, "end": end, "start": start, "form": "10-K", "fy": 2025, "fp": "FY", "filed": filed}


class TestCostTagOrder(unittest.TestCase):
    def test_total_cost_goes_first_when_same_filing(self) -> None:
        gaap = {"CostOfGoodsAndServicesSold": {"units": {"USD": [_flow(49e6)]}},
                "CostOfRevenue": {"units": {"USD": [_flow(44.752e9)]}}}
        order = tags.order_cost_tags_for_company(tags.COGS_TAGS, [gaap, {}])
        self.assertEqual(order[0], "CostOfRevenue")
        self.assertEqual(sorted(order), sorted(tags.COGS_TAGS))

    def test_unchanged_when_only_one_tag_is_current(self) -> None:
        gaap = {"CostOfGoodsAndServicesSold": {"units": {"USD": [_flow(80e9)]}},
                "CostOfRevenue": {"units": {"USD": [_flow(90e9, end="2016-12-31", start="2016-01-01", filed="2017-02-01")]}}}
        self.assertEqual(tags.order_cost_tags_for_company(tags.COGS_TAGS, [gaap]), tags.COGS_TAGS)

    def test_quarterly_rows_ignored(self) -> None:
        gaap = {"CostOfGoodsAndServicesSold": {"units": {"USD": [_flow(10e9)]}},
                "CostOfRevenue": {"units": {"USD": [_flow(99e9, start="2025-10-01")]}}}
        self.assertEqual(tags.order_cost_tags_for_company(tags.COGS_TAGS, [gaap]), tags.COGS_TAGS)

    def test_collector_uses_total(self) -> None:
        from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector as C
        gaap = {"CostOfGoodsAndServicesSold": {"units": {"USD": [_flow(49e6)]}},
                "CostOfRevenue": {"units": {"USD": [_flow(44.752e9)]}}}
        series = C._collect_annual_series(tags.order_cost_tags_for_company(C.COGS_TAGS, [gaap]), [gaap])
        self.assertEqual(series["2025-12-31"][0], 44.752e9)


def _industry(industry_id="food_beverage", band=(45.0, 90.0)):
    return SimpleNamespace(industry_id=industry_id, industry_name_zh="测试", representative_tickers=("ADM", "BG", "GIS", "HSY"),
                           economic_structure={"typical_gross_margin_range_pct": list(band)}, financial_guardrails={})


class _Svc:
    def __init__(self, data_dir: Path, universe):
        self.data_dir = data_dir
        self._universe = universe

    def _get_full_universe_index(self):
        return self._universe


def _universe_row(tk):
    return {"ticker": tk, "company_name": tk, "market": "US", "currency": "USD", "has_sec_filing": True,
            "rs_rank": None, "sepa_stage": "NONE"}


class TestPeerSelection(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "universe").mkdir()
        order = ["KO", "PEP", "MDLZ", "KDP", "ADM", "GIS", "HSY", "BG", "TINY"]
        rows = {str(i): {"cik_str": 1000 + i, "ticker": tk, "title": tk} for i, tk in enumerate(order)}
        rows["99"] = {"cik_str": 1001, "ticker": "PEP-PB", "title": "PEP preferred"}  # 同一家公司的另一个代码
        (d / "universe" / "sec_company_tickers.json").write_text(json.dumps(rows), encoding="utf-8")
        (d / "universe" / "sec_sic_registry.json").write_text(json.dumps({"records": {}}), encoding="utf-8")
        self.data_dir = d
        self.universe = [_universe_row(tk) for tk in ["ADM", "BG", "GIS", "HSY", "KDP", "KO", "MDLZ", "PEP", "TINY"]]

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _peers(self, ticker="KO", limit=4):
        with patch("financial_core.engines.industry_taxonomy_bridge.IndustryTaxonomyBridge.get_representative_tickers",
                   return_value=[r["ticker"] for r in self.universe]):
            return build_industry_peers_and_benchmark(_Svc(self.data_dir, self.universe), ticker, "US", _industry(),
                                                      100.0, 40.0, None, limit=limit)

    def test_size_rank_shares_company_rank(self) -> None:
        ranks = sec_size_rank(self.data_dir)
        self.assertEqual(ranks["KO"], 0)
        self.assertEqual(ranks["PEP-PB"], ranks["PEP"])

    def test_closest_size_first_not_alphabetical(self) -> None:
        peers, _ = self._peers()
        self.assertEqual([p["ticker"] for p in peers[:2]], ["PEP", "MDLZ"])
        self.assertNotIn("KO", [p["ticker"] for p in peers])

    def test_mid_size_target_takes_neighbours_on_both_sides(self) -> None:
        peers, _ = self._peers("ADM")
        self.assertEqual({p["ticker"] for p in peers[:2]}, {"KDP", "GIS"})

    def test_unranked_target_falls_back_to_representative_list(self) -> None:
        self.universe.append(_universe_row("NEWCO"))
        peers, _ = self._peers("NEWCO")
        self.assertEqual([p["ticker"] for p in peers[:2]], ["ADM", "BG"])


class TestGrossMarginNotApplicable(unittest.TestCase):
    class _NoUniverse:
        data_dir = ROOT / ".cache"

    def test_banks_insurance_managed_care(self) -> None:
        for industry, word in (("banks", "利息支出"), ("insurance", "赔付"), ("managed_care", "医疗赔付")):
            _, bench = build_industry_peers_and_benchmark(self._NoUniverse(), "TEST", "US", _industry(industry, (12.0, 22.0)),
                                                         447e9, 50e9, None)
            self.assertEqual(bench["gross_margin_status"], "NOT_APPLICABLE", industry)
            self.assertIn(word, bench["gross_margin_verdict"])
            self.assertIsNone(bench["actual_gross_margin_pct"])
            self.assertIsNone(bench["industry_gross_margin_range_pct"])

    def test_other_industries_still_judged(self) -> None:
        _, bench = build_industry_peers_and_benchmark(self._NoUniverse(), "TEST", "US", _industry("hardware", (15.0, 45.0)),
                                                     100.0, 60.0, None)
        self.assertEqual(bench["gross_margin_status"], "WITHIN")


if __name__ == "__main__":
    unittest.main()
