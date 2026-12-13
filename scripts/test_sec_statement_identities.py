# -*- coding: utf-8 -*-
"""财报摘录的恒等式回归：只用恒等式得出科目，不用比例估算。

- 公司只列示毛利、不单列营业成本：营业成本 = 营业收入 − 毛利，本期与上一期都按同一天的数得出；
- 没有经营现金流：自由现金流标为未披露，不拿营业利润折算。
全部使用内存里的合成财报，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import sec_xbrl_tags as tags  # noqa: E402
from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector  # noqa: E402
from scripts.test_sec_debt_composition import _companyfacts  # noqa: E402


def _extract(change):
    raw = _companyfacts()
    change(raw["facts"]["us-gaap"])
    facts = OfficialSecEdgarCollector.extract_aligned_financial_facts(raw, ticker="TEST")
    return facts, OfficialSecEdgarCollector.convert_to_dossier_patch(facts)["raw_financials_table"]


class TestStatementIdentities(unittest.TestCase):
    def test_cost_of_revenue_from_reported_gross_profit(self):
        def only_gross_profit(gaap):
            cost = gaap.pop("CostOfRevenue")["units"]["USD"]
            revenue = {row["end"]: row["val"] for row in gaap["Revenues"]["units"]["USD"] if row["form"] == "10-K"}
            gaap["GrossProfit"] = {"units": {"USD": [{**row, "val": revenue[row["end"]] - row["val"]}
                                                     for row in cost if row["form"] == "10-K"]}}

        facts, table = _extract(only_gross_profit)
        self.assertEqual((facts.cost_of_revenue, facts.gross_profit), (400.0, 600.0))
        self.assertEqual(facts.cost_of_revenue_basis, tags.COGS_BASIS_FROM_GROSS_PROFIT)
        self.assertEqual(facts.gross_profit_prior, 520.0)  # 上一期：900 − 380
        self.assertEqual((table["cost_of_revenue"], table["gross_profit"]), (400.0, 600.0))

    def test_gross_profit_outside_revenue_is_not_used(self):
        def bad_gross_profit(gaap):
            gaap.pop("CostOfRevenue")
            gaap["GrossProfit"] = {"units": {"USD": [
                {"start": "2025-01-01", "end": "2025-12-31", "val": 1200.0, "form": "10-K", "fy": 2025, "fp": "FY", "filed": "2026-02-20", "accn": "A25"}]}}

        facts, table = _extract(bad_gross_profit)
        self.assertEqual(facts.cost_of_revenue, 0.0)
        self.assertIsNone(table["cost_of_revenue"])
        self.assertIsNone(table["gross_profit"])

    def test_free_cash_flow_is_not_estimated_without_operating_cash_flow(self):
        facts, table = _extract(lambda gaap: gaap.pop("NetCashProvidedByUsedInOperatingActivities"))
        self.assertEqual(facts.operating_cash_flow, 0.0)
        self.assertIsNone(table["free_cash_flow"])
        _, complete = _extract(lambda gaap: None)
        self.assertEqual(complete["free_cash_flow"], 200.0)  # 260 − 60


if __name__ == "__main__":
    unittest.main()
