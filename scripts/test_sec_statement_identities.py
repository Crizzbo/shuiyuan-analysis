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

    def test_cost_of_revenue_never_borrows_another_period(self):
        # 本财年没有全年营业成本，只有上一财年第四季（年报附带）：不借用，记为未披露（GE 2025 年报曾因此毛利率算成 85%）
        def only_prior_quarter_cost(gaap):
            gaap["CostOfRevenue"] = {"units": {"USD": [
                {"start": "2024-10-01", "end": "2024-12-31", "val": 110.0, "form": "10-K", "fy": 2025, "fp": "FY", "filed": "2026-02-20"}]}}

        facts, table = _extract(only_prior_quarter_cost)
        self.assertEqual(facts.revenue, 1000.0)
        self.assertEqual(facts.cost_of_revenue, 0.0)
        self.assertIsNone(table["gross_profit"])

        # 本财年营业成本科目停用、只有上一财年全年数：同样不借用
        def only_prior_year_cost(gaap):
            gaap["CostOfRevenue"]["units"]["USD"] = [r for r in gaap["CostOfRevenue"]["units"]["USD"] if r["end"] != "2025-12-31"]

        facts, _ = _extract(only_prior_year_cost)
        self.assertEqual(facts.cost_of_revenue, 0.0)

        # 营业收入与营业成本同一起止日（个别公司全年数起始日申报有误）时仍按同一期间取用
        def same_wrong_start(gaap):
            for tag in ("Revenues", "CostOfRevenue"):
                for r in gaap[tag]["units"]["USD"]:
                    if r["form"] == "10-K" and r["end"] == "2025-12-31":
                        r["start"] = "2025-10-04"

        facts, _ = _extract(same_wrong_start)
        self.assertEqual((facts.revenue, facts.cost_of_revenue), (1000.0, 400.0))

    def test_cost_of_revenue_old_rule_behind_switch(self):
        from unittest.mock import patch
        from financial_core.engines.valuation_params import load_valuation_params
        params = load_valuation_params()
        old = dict(params, financial_basis=dict(params["financial_basis"], cost_of_revenue_same_period_only=False))

        def only_prior_year_cost(gaap):
            gaap["CostOfRevenue"]["units"]["USD"] = [r for r in gaap["CostOfRevenue"]["units"]["USD"] if r["end"] != "2025-12-31"]

        with patch("financial_core.engines.sec_edgar_collector.load_valuation_params", return_value=old):
            facts, _ = _extract(only_prior_year_cost)
        self.assertEqual(facts.cost_of_revenue, 380.0)

    def test_cost_of_revenue_continues_under_same_line_operating_costs(self):
        # 本年不再报营业成本、改报“营业成本与费用”；往年两者同数（CCL、DOC 2025 年报）：接着用并注明口径
        def renamed(gaap, prior_same=True):
            cost = gaap["CostOfRevenue"]["units"]["USD"]
            annual = [r for r in cost if r["form"] == "10-K"]
            gaap["CostOfRevenue"]["units"]["USD"] = [r for r in cost if r["end"] != "2025-12-31"]
            gaap["OperatingCostsAndExpenses"] = {"units": {"USD": [
                {**r, "val": r["val"] if (prior_same or r["end"] == "2025-12-31") else r["val"] + 300.0} for r in annual]}}

        facts, _ = _extract(renamed)
        self.assertEqual(facts.cost_of_revenue, 400.0)
        self.assertEqual(facts.cost_of_revenue_basis, tags.COGS_BASIS_SAME_LINE_OPERATING_COSTS)

        # 往年两科目不同数（这个科目在该公司指全部经营费用）：不用，记为未披露
        facts, _ = _extract(lambda gaap: renamed(gaap, prior_same=False))
        self.assertEqual(facts.cost_of_revenue, 0.0)

    def test_lessor_revenue_adds_lease_income(self):
        # 没有总营收科目，只列少量客户合同收入和更大的租金收入（CPT 2025 年报）：营收按两者相加并注明口径
        def lessor(gaap):
            rows = gaap.pop("Revenues")["units"]["USD"]
            annual = [r for r in rows if r["form"] == "10-K"]
            gaap["RevenueFromContractWithCustomerExcludingAssessedTax"] = {"units": {"USD": [{**r, "val": 10.0} for r in annual]}}
            gaap["OperatingLeaseLeaseIncome"] = {"units": {"USD": [{**r, "val": r["val"] - 10.0} for r in annual]}}

        facts, table = _extract(lessor)
        self.assertEqual(facts.revenue, 1000.0)
        self.assertEqual(facts.revenue_basis, tags.REVENUE_BASIS_CONTRACT_PLUS_LEASE)
        self.assertEqual(table["revenue_basis"], tags.REVENUE_BASIS_CONTRACT_PLUS_LEASE)

        # 有总营收科目时不动；合同收入比租金收入大时也不动
        facts, _ = _extract(lambda gaap: gaap.update(OperatingLeaseLeaseIncome={"units": {"USD": [
            {"start": "2025-01-01", "end": "2025-12-31", "val": 5000.0, "form": "10-K", "fy": 2025, "fp": "FY", "filed": "2026-02-20"}]}}))
        self.assertEqual((facts.revenue, facts.revenue_basis), (1000.0, None))

        def contract_larger(gaap):
            lessor(gaap)
            gaap["OperatingLeaseLeaseIncome"]["units"]["USD"] = [{**r, "val": 5.0} for r in gaap["OperatingLeaseLeaseIncome"]["units"]["USD"]]

        facts, _ = _extract(contract_larger)
        self.assertEqual((facts.revenue, facts.revenue_basis), (10.0, None))

    def test_free_cash_flow_is_not_estimated_without_operating_cash_flow(self):
        facts, table = _extract(lambda gaap: gaap.pop("NetCashProvidedByUsedInOperatingActivities"))
        self.assertEqual(facts.operating_cash_flow, 0.0)
        self.assertIsNone(table["free_cash_flow"])
        _, complete = _extract(lambda gaap: None)
        self.assertEqual(complete["free_cash_flow"], 200.0)  # 260 − 60


if __name__ == "__main__":
    unittest.main()
