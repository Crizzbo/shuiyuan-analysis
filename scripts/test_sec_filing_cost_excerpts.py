# -*- coding: utf-8 -*-
"""年报利润表页面摘录补营业成本的回归（SEC 汇总数据只有分段成本、没有合计数的公司，如通用电气、开利）.

- 只在本年营业成本取不到时用摘录，分段成本相加；摘录里的总营收须与营业收入一致，上一年也按同一份摘录；
- 总营收对不上、公司不同或开关关闭时不用，仍记为营业成本未披露；
- 项目里的摘录文件：每个数都能在所引的页面原文行里找到，来源都是 SEC 官方年报页面。
合成财报只在内存里，摘录写到临时目录，不读写 data/（最后一组只读已提交的摘录文件）。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import sec_xbrl_tags as tags  # noqa: E402
from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from scripts.test_sec_debt_composition import _companyfacts  # noqa: E402

REPO_EXCERPTS = ROOT / "data" / "browser-search" / "sec-cost-of-revenue-reviewed-20261214.json"


def _obs(role, value, end):
    return {"role": role, "unit": "USD", "period_type": "annual", "period_start": f"{end[:4]}-01-01",
            "period_end": end, "value": str(value)}


class TestFilingCostExcerpts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.counter = 0

    def _excerpt_file(self, cik="0000000001", revenue=1000.0, prior_revenue=900.0):
        self.counter += 1
        path = Path(self.tmp.name) / f"excerpt{self.counter}.json"
        observations = [_obs("revenue_check", revenue, "2025-12-31"), _obs("cost_of_revenue_part", 250.0, "2025-12-31"),
                        _obs("cost_of_revenue_part", 150.0, "2025-12-31"),
                        _obs("revenue_check", prior_revenue, "2024-12-31"), _obs("cost_of_revenue_part", 380.0, "2024-12-31")]
        path.write_text(json.dumps({"sources": [{"cik": cik, "observations": observations}]}), encoding="utf-8")
        return str(path)

    def _extract(self, files, enabled=True, drop_cost=True):
        params = load_valuation_params()
        fin = dict(params["financial_basis"], cost_of_revenue_from_filing_excerpts=enabled,
                   cost_of_revenue_filing_excerpt_files=[files])
        raw = _companyfacts()
        if drop_cost:  # 只剩分段成本的公司：汇总数据里没有任何年度营业成本合计
            raw["facts"]["us-gaap"].pop("CostOfRevenue")
        with patch("financial_core.engines.sec_edgar_collector.load_valuation_params",
                   return_value=dict(params, financial_basis=fin)):
            return OfficialSecEdgarCollector.extract_aligned_financial_facts(raw, ticker="TEST")

    def test_excerpt_parts_fill_missing_cost(self):
        facts = self._extract(self._excerpt_file())
        self.assertEqual(facts.cost_of_revenue, 400.0)
        self.assertEqual(facts.gross_profit, 600.0)
        self.assertEqual(facts.cost_of_revenue_basis, tags.COGS_BASIS_FILING_STATEMENT_EXCERPT)
        self.assertEqual(facts.gross_profit_prior, 520.0)  # 上一年同按摘录：900 − 380

    def test_revenue_mismatch_is_not_used(self):
        facts = self._extract(self._excerpt_file(revenue=1100.0))
        self.assertEqual(facts.cost_of_revenue, 0.0)
        self.assertIsNone(facts.cost_of_revenue_basis)

    def test_other_company_is_not_used(self):
        facts = self._extract(self._excerpt_file(cik="0000000002"))
        self.assertEqual(facts.cost_of_revenue, 0.0)

    def test_switch_off_keeps_undisclosed(self):
        facts = self._extract(self._excerpt_file(), enabled=False)
        self.assertEqual(facts.cost_of_revenue, 0.0)
        self.assertIsNone(facts.cost_of_revenue_basis)

    def test_reported_cost_wins_over_excerpt(self):
        facts = self._extract(self._excerpt_file(), drop_cost=False)
        self.assertEqual(facts.cost_of_revenue, 400.0)
        self.assertIsNone(facts.cost_of_revenue_basis)

    def test_prior_year_without_excerpt_is_left_empty(self):
        path = Path(self._excerpt_file())
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["sources"][0]["observations"] = [o for o in doc["sources"][0]["observations"] if o["period_end"] != "2024-12-31"]
        path.write_text(json.dumps(doc), encoding="utf-8")
        facts = self._extract(str(path))
        self.assertEqual(facts.cost_of_revenue, 400.0)
        self.assertIsNone(facts.gross_profit_prior)


class TestHistoryRowsUseSameCostRule(unittest.TestCase):
    """公司页“近几年走势”与同行对比表的营业成本：与估值同一规则."""

    def _history(self, raw, files=()):
        from financial_core.engines.sec_history_extractor import extract_multi_year_history
        params = load_valuation_params()
        fin = dict(params["financial_basis"], cost_of_revenue_filing_excerpt_files=list(files))
        with patch("financial_core.engines.sec_history_extractor.load_valuation_params",
                   return_value=dict(params, financial_basis=fin)):
            return {r["fiscal_year"]: r["gross_margin_pct"] for r in extract_multi_year_history(OfficialSecEdgarCollector, raw)}

    def test_single_quarter_cost_is_not_a_full_year(self):
        # GE 2024 年年报只附带第四季营业成本：往年走势曾把它当全年，毛利率算成 82%
        raw = _companyfacts()
        raw["facts"]["us-gaap"]["CostOfRevenue"]["units"]["USD"] = [
            {"start": "2024-10-01", "end": "2024-12-31", "val": 100.0, "form": "10-K", "fy": 2024, "fp": "FY",
             "filed": "2025-02-20", "accn": "A24"}]
        rows = self._history(raw)
        self.assertIsNone(rows[2024])

    def test_excerpt_fills_history_rows(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "excerpt.json"
        observations = [_obs("revenue_check", 1000.0, "2025-12-31"), _obs("cost_of_revenue_part", 400.0, "2025-12-31")]
        path.write_text(json.dumps({"sources": [{"cik": "1", "observations": observations}]}), encoding="utf-8")
        raw = _companyfacts()
        raw["facts"]["us-gaap"].pop("CostOfRevenue")
        rows = self._history(raw, [str(path)])
        self.assertEqual(rows[2025], 60.0)
        self.assertIsNone(rows[2024])  # 摘录没有 2024 年


class TestRepoExcerptFile(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(REPO_EXCERPTS.read_text(encoding="utf-8"))

    def test_config_points_at_committed_file(self):
        files = load_valuation_params()["financial_basis"]["cost_of_revenue_filing_excerpt_files"]
        self.assertIn(REPO_EXCERPTS.relative_to(ROOT).as_posix(), files)

    def test_every_value_appears_in_cited_page_line(self):
        for src in self.doc["sources"]:
            self.assertTrue(src["source_url"].startswith("https://www.sec.gov/Archives/edgar/data/"), src["ticker"])
            self.assertTrue(src["locator"])
            for ob in src["observations"]:
                self.assertEqual(int(ob["value"]), int(ob["raw_value"].replace(",", "")) * 1_000_000)
                cited = " ".join(src["excerpts"][i] for i in ob["excerpt_indices"])
                self.assertIn(ob["raw_value"], cited, (src["ticker"], ob["component"]))

    def test_cost_totals(self):
        totals = {}
        for src in self.doc["sources"]:
            for ob in src["observations"]:
                if ob["role"] == "cost_of_revenue_part":
                    key = (src["ticker"], ob["period_end"])
                    totals[key] = totals.get(key, 0) + int(ob["value"])
        self.assertEqual(totals[("GE", "2025-12-31")], 28_968_000_000)
        self.assertEqual(totals[("GE", "2024-12-31")], 24_308_000_000)
        self.assertEqual(totals[("CARR", "2025-12-31")], 16_123_000_000)
        self.assertEqual(totals[("CARR", "2024-12-31")], 16_505_000_000)
        self.assertEqual(totals[("RTX", "2025-12-31")], 70_814_000_000)
        self.assertEqual(totals[("GD", "2025-12-31")], 44_599_000_000)
        self.assertEqual(totals[("NOC", "2025-12-31")], 33_641_000_000)
        self.assertEqual(totals[("HII", "2025-12-31")], 10_899_000_000)
        self.assertEqual(totals[("TXT", "2026-01-03")], 12_104_000_000)  # 52/53 周财年，截止 2026 年 1 月 3 日
        # OXY 没有单一营业成本行，按前三项合计（不含折旧）：作业费 + 运输集输 + 外购商品
        self.assertEqual(totals[("OXY", "2025-12-31")], (4_681 + 1_660 + 176) * 1_000_000)
        self.assertEqual(totals[("OXY", "2024-12-31")], (4_738 + 1_608 + 431) * 1_000_000)


if __name__ == "__main__":
    unittest.main()
