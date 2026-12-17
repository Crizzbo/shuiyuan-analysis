# -*- coding: utf-8 -*-
"""刚上市公司：招股书摘要只展示不估值；股票代码不再被当成行业名片段。"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.governance_and_pipeline.company_names import display_name  # noqa: E402
from finance_tools.governance_and_pipeline.financial_analysis_gateway import FinancialAnalysisGateway  # noqa: E402
from financial_reporting.prospectus_facts import load_prospectus_summary  # noqa: E402

ARCHIVE = PROJECT_ROOT / "data" / "browser-search" / "sec-prospectus-reviewed-20261217.json"


def _numbers(excerpt: str) -> list:
    """摘录一行里的数字：括号为负，破折号为 0。"""
    out = []
    for cell in excerpt.split("|")[1:]:
        cell = cell.strip()
        value = 0.0 if cell == "—" else float(re.sub(r"[^0-9.]", "", cell))
        out.append(-value if "(" in cell else value)
    return out


class ProspectusArchiveTests(unittest.TestCase):
    def setUp(self):
        doc = json.loads(ARCHIVE.read_text(encoding="utf-8"))
        self.lines = {s["locator"].split("，")[0]: {e.split(" | ")[0]: _numbers(e) for e in s["excerpts"] if " | " in e}
                      for s in doc["sources"]}
        self.rows = {r["key"]: r["values"] for r in doc["companies"]["ANT"]["rows"]}

    def test_displayed_figures_match_the_quoted_lines(self):
        income = self.lines["Summary Consolidated Financial and Other Data"]
        cash_flow = self.lines["合并现金流量表"]
        balance = self.lines["合并资产负债表"]
        self.assertEqual(self.rows["revenue"], income["Revenue"][1:])
        self.assertEqual(self.rows["compute"], income["Compute and infrastructure"][1:])
        self.assertEqual(self.rows["operating_income"], income["Operating loss"][1:])
        self.assertEqual(self.rows["net_income"], income["Net loss(2)"][1:])
        self.assertEqual(self.rows["operating_cash_flow"], cash_flow["Net cash provided by (used in) operating activities"][1:])
        capex = [-(a + b) for a, b in zip(cash_flow["Purchases of property and equipment"],
                                          cash_flow["Prepayments for leased assets and equipment"])]
        self.assertEqual(self.rows["capex"], capex[1:])
        cash = [a + b for a, b in zip(balance["Cash and cash equivalents"], balance["Short-term investments"])]
        self.assertEqual(self.rows["cash"], [cash[0], cash[1], None, cash[2]])

    def test_quoted_lines_add_up(self):
        income = self.lines["Summary Consolidated Financial and Other Data"]
        costs = [income[k] for k in ("Compute and infrastructure", "Personnel(1)", "Bartz settlement",
                                     "Sales, marketing, and partnerships", "Other operating and administrative")]
        for i, revenue in enumerate(income["Revenue"]):
            self.assertAlmostEqual(sum(c[i] for c in costs), income["Total operating expenses"][i], delta=1)
            self.assertAlmostEqual(revenue - income["Total operating expenses"][i], income["Operating loss"][i], delta=1)
        quarters = self.lines["单季利润表"]["Revenue"]
        self.assertEqual([sum(quarters[:3]), sum(quarters[:4]), sum(quarters[4:])],
                         [income["Revenue"][3], income["Revenue"][2], income["Revenue"][4]])

    def test_only_listed_companies_have_a_summary(self):
        self.assertIsNone(load_prospectus_summary(PROJECT_ROOT / "data", "NVDA"))
        summary = load_prospectus_summary(PROJECT_ROOT / "data", "ANT")
        self.assertIn("首份年报", summary["valuation_note_zh"])
        self.assertIn("利益关系", summary["disclosure_zh"])

    def test_registered_once_next_to_companies_of_similar_size(self):
        rows = list(json.loads((PROJECT_ROOT / "data/universe/sec_company_tickers.json").read_text(encoding="utf-8")).values())
        ranks = [i for i, r in enumerate(rows) if r["cik_str"] == 2130357]
        self.assertEqual([rows[i]["ticker"] for i in ranks], ["ANT"])
        self.assertLess(ranks[0], 20)
        self.assertEqual(display_name("ANT", "US"), "Anthropic")


class TickerIsNotAnIndustryNameTests(unittest.TestCase):
    def test_unclassified_code_stays_neutral(self):
        gw = FinancialAnalysisGateway.get_instance()
        # STAUR 是 restaurants 的一段，没有这家公司；原来会被归进餐饮
        self.assertEqual(gw.analyze_industry("STAUR").industry_id, "general_corporate")
        self.assertEqual(gw.analyze_industry("semiconductor").industry_id, "semiconductors")
        self.assertEqual(gw.analyze_industry("半导体").industry_id, "semiconductors")


if __name__ == "__main__":
    unittest.main()
