# -*- coding: utf-8 -*-
"""估值输入的三处修正（2026-12-14）：
1. 年报缺的数不再记成 0：没有资本开支科目时自由现金流记未披露（先找补充科目）；
   没有有息负债科目却有不少利息费用时有息负债记未披露，利息很少才按没有负债计；
2. 可随时变现的短期投资与现金一起抵减有息负债（金融业不抵减；现金科目已含短期投资时不重复加）；
3. 企业自由现金流折现加回税后利息，避免利息与净负债各扣一次。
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
from financial_core.engines.company_facts_normalizer import build_normalized_company_facts  # noqa: E402
from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector  # noqa: E402
from financial_core.engines.sec_history_extractor import extract_multi_year_history  # noqa: E402
from financial_core.engines.valuation_corridor_builder import execute_corridor_valuation  # noqa: E402

END, START, FILED = "2025-12-31", "2025-01-01", "2026-02-20"


def _flow(val):
    return {"units": {"USD": [{"start": START, "end": END, "val": val, "form": "10-K", "fy": 2025, "fp": "FY",
                               "filed": FILED, "accn": "K25"}]}}


def _instant(val):
    return {"units": {"USD": [{"end": END, "val": val, "form": "10-K", "fy": 2025, "fp": "FY", "filed": FILED, "accn": "K25"}]}}


def _companyfacts(**extra):
    gaap = {
        "Revenues": _flow(1000.0), "CostOfRevenue": _flow(400.0), "OperatingIncomeLoss": _flow(200.0),
        "NetIncomeLoss": _flow(150.0), "NetCashProvidedByUsedInOperatingActivities": _flow(260.0),
        "Assets": _instant(20000.0), "Liabilities": _instant(12000.0), "StockholdersEquity": _instant(8000.0),
        "CashAndCashEquivalentsAtCarryingValue": _instant(300.0),
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [
            {"start": START, "end": END, "val": 100.0, "form": "10-K", "filed": FILED}]}},
    }
    gaap.update({k: v for k, v in extra.items() if v is not None})
    for k in [k for k, v in extra.items() if v is None]:
        gaap.pop(k, None)
    return {"cik": 1, "entityName": "TEST CO", "facts": {"us-gaap": gaap}}


def _extract(**extra):
    facts = OfficialSecEdgarCollector.extract_aligned_financial_facts(_companyfacts(**extra), ticker="TEST")
    return facts, OfficialSecEdgarCollector.convert_to_dossier_patch(facts)["raw_financials_table"]


class MissingIsNotZero(unittest.TestCase):
    def test_no_capex_tag_leaves_free_cash_flow_unknown(self):
        facts, table = _extract(LongTermDebt=_instant(500.0))
        self.assertIsNone(facts.capex)
        self.assertIsNone(facts.free_cash_flow)
        self.assertIsNone(table["free_cash_flow"])
        history = extract_multi_year_history(OfficialSecEdgarCollector, _companyfacts(LongTermDebt=_instant(500.0)))
        self.assertIsNone(history[-1]["free_cash_flow"])

    def test_main_capex_tag(self):
        facts, table = _extract(PaymentsToAcquirePropertyPlantAndEquipment=_flow(60.0), LongTermDebt=_instant(500.0))
        self.assertEqual((facts.capex, facts.free_cash_flow, facts.capex_basis), (60.0, 200.0, None))
        self.assertNotIn("capex_basis", table)

    def test_fallback_capex_tags_are_summed_and_named(self):
        # 礼来只列“其他固定资产购建”；油气公司把油气资产与其他固定资产分两行列示
        facts, table = _extract(PaymentsToAcquireOtherPropertyPlantAndEquipment=_flow(70.0), LongTermDebt=_instant(500.0))
        self.assertEqual((facts.capex, facts.free_cash_flow), (70.0, 190.0))
        self.assertEqual(table["capex_basis"], "PaymentsToAcquireOtherPropertyPlantAndEquipment")
        facts, _ = _extract(PaymentsToAcquireOilAndGasPropertyAndEquipment=_flow(-61.0),
                            PaymentsToAcquireOtherPropertyPlantAndEquipment=_flow(4.0), LongTermDebt=_instant(500.0))
        self.assertEqual(facts.capex, 65.0)
        history = extract_multi_year_history(OfficialSecEdgarCollector, _companyfacts(
            PaymentsToAcquireOtherPropertyPlantAndEquipment=_flow(70.0), LongTermDebt=_instant(500.0)))
        self.assertEqual(history[-1]["free_cash_flow"], 190.0)

    def test_segment_additions_used_only_as_last_resort(self):
        # 现金流量表资本开支用自定义科目的公司（如 VLO、ED）：用分部披露的长期资产增加额，并注明科目
        facts, table = _extract(SegmentExpenditureAdditionToLongLivedAssets=_flow(80.0), LongTermDebt=_instant(500.0))
        self.assertEqual((facts.capex, facts.free_cash_flow), (80.0, 180.0))
        self.assertEqual(table["capex_basis"], tags.CAPEX_SEGMENT_ADDITIONS_TAG)
        history = extract_multi_year_history(OfficialSecEdgarCollector, _companyfacts(
            SegmentExpenditureAdditionToLongLivedAssets=_flow(80.0), LongTermDebt=_instant(500.0)))
        self.assertEqual(history[-1]["free_cash_flow"], 180.0)
        # 现金流量表有主科目时不用分部数
        facts, _ = _extract(PaymentsToAcquirePropertyPlantAndEquipment=_flow(60.0),
                            SegmentExpenditureAdditionToLongLivedAssets=_flow(80.0), LongTermDebt=_instant(500.0))
        self.assertEqual((facts.capex, facts.capex_basis), (60.0, None))
        # 机器设备购置是现金流量表上的单项科目，排在分部数前面
        facts, _ = _extract(PaymentsToAcquireMachineryAndEquipment=_flow(40.0),
                            SegmentExpenditureAdditionToLongLivedAssets=_flow(80.0), LongTermDebt=_instant(500.0))
        self.assertEqual((facts.capex, facts.capex_basis), (40.0, "PaymentsToAcquireMachineryAndEquipment"))

    def test_segment_additions_switch_off_keeps_old_behaviour(self):
        value_of = lambda group: 80.0 if group == (tags.CAPEX_SEGMENT_ADDITIONS_TAG,) else None
        self.assertEqual(tags.fallback_capex(value_of), (None, None))
        self.assertEqual(tags.fallback_capex(value_of, use_segment_additions=True), (80.0, tags.CAPEX_SEGMENT_ADDITIONS_TAG))

    def test_debt_with_interest_but_no_debt_tag_is_unknown(self):
        # 利息 400，远超总资产的 0.2%（40）：有债务只是没列出来
        facts, table = _extract(PaymentsToAcquirePropertyPlantAndEquipment=_flow(60.0), InterestExpense=_flow(400.0))
        self.assertIsNone(facts.total_debt)
        self.assertEqual(facts.total_debt_basis, tags.DEBT_BASIS_NOT_REPORTED)
        self.assertIsNone(table["total_debt"])

    def test_no_debt_tag_and_little_interest_means_no_debt(self):
        facts, _ = _extract(PaymentsToAcquirePropertyPlantAndEquipment=_flow(60.0), InterestExpense=_flow(3.0))
        self.assertEqual((facts.total_debt, facts.total_debt_basis), (0.0, tags.DEBT_BASIS_NONE_EVIDENT))
        facts, _ = _extract(PaymentsToAcquirePropertyPlantAndEquipment=_flow(60.0))
        self.assertEqual((facts.total_debt, facts.total_debt_basis), (0.0, tags.DEBT_BASIS_NONE_EVIDENT))

    def test_interest_expense_nonoperating_tag_is_read(self):
        facts, _ = _extract(PaymentsToAcquirePropertyPlantAndEquipment=_flow(60.0), InterestExpenseNonoperating=_flow(45.0),
                            LongTermDebt=_instant(900.0))
        self.assertEqual(facts.interest_expense, 45.0)


class ShortTermInvestmentsOffsetDebt(unittest.TestCase):
    def test_marketable_securities_are_extracted(self):
        facts, table = _extract(PaymentsToAcquirePropertyPlantAndEquipment=_flow(60.0), LongTermDebt=_instant(500.0),
                                MarketableSecuritiesCurrent=_instant(150.0))
        self.assertEqual(facts.short_term_investments, 150.0)
        self.assertEqual(table["short_term_investments"], 150.0)

    def test_not_added_twice_when_cash_already_includes_them(self):
        facts, _ = _extract(PaymentsToAcquirePropertyPlantAndEquipment=_flow(60.0), LongTermDebt=_instant(500.0),
                            CashAndCashEquivalentsAtCarryingValue=None, CashAndShortTermInvestments=_instant(450.0),
                            ShortTermInvestments=_instant(150.0))
        self.assertEqual(facts.cash_and_equivalents, 450.0)
        self.assertIsNone(facts.short_term_investments)

    def _normalized(self, financial: bool):
        _, table = _extract(PaymentsToAcquirePropertyPlantAndEquipment=_flow(60.0), LongTermDebt=_instant(500.0),
                            MarketableSecuritiesCurrent=_instant(150.0))
        return build_normalized_company_facts(ticker="TEST", market="US", display_currency="USD", raw_table=table,
                                              dossier=None, is_financial_industry=financial)

    def test_net_debt_subtracts_cash_and_short_term_investments(self):
        nf = self._normalized(False)
        self.assertEqual((nf.cash, nf.short_term_investments, nf.total_debt), (300.0, 150.0, 500.0))
        self.assertEqual(nf.net_debt, 50.0)

    def test_banks_and_insurers_do_not_offset_investments(self):
        nf = self._normalized(True)
        self.assertIsNone(nf.short_term_investments)
        self.assertEqual(nf.net_debt, 200.0)


class FirmCashFlowAddsBackInterest(unittest.TestCase):
    def _run(self, after_tax_interest: float, cons_cash_flow=None):
        seen = []

        def calc(method, params):
            seen.append(params["cash_flow"])
            return {"result": {"value_per_share": params["cash_flow"] / params["shares"], "enterprise_value": params["cash_flow"]}}

        scenarios = {
            "base_discount_rate": 0.08, "cons_discount_rate": 0.08, "opt_discount_rate": 0.08,
            "base_terminal_growth": 0.02, "cons_terminal_growth": 0.02, "opt_terminal_growth": 0.02,
            "base_growth_rates": [0.05] * 5, "cons_growth_rates": [0.02] * 5, "opt_growth_rates": [0.08] * 5,
            "growth_basis": "OFFICIAL_BASE_RATES", "normalized_discount_rate": None, "normalized_terminal_discount_rate": None,
            "base_terminal_discount_rate": 0.08, "cons_terminal_discount_rate": 0.08, "opt_terminal_discount_rate": 0.08,
            "cons_cash_flow": cons_cash_flow, "cyclical_current_weight_in_base": 0.5 if cons_cash_flow else 1.0,
        }
        execute_corridor_valuation(calc, use_residual_income=False, cur_price=0.0, currency_symbol="$", shares=10.0,
                                   equity=1000.0, net_inc=100.0, fcf=100.0, net_debt=300.0, ke_val_dec=0.09,
                                   long_run_ke_dec=0.09, adj_discount_rate=None, scenarios=scenarios,
                                   after_tax_interest=after_tax_interest)
        return seen

    def test_every_scenario_starts_from_cash_flow_before_interest(self):
        self.assertEqual(self._run(0.0), [100.0, 100.0, 100.0])
        self.assertEqual(self._run(16.0), [116.0, 116.0, 116.0])

    def test_cyclical_mid_cycle_flow_also_adds_back(self):
        base, cons, opt = self._run(16.0, cons_cash_flow=60.0)
        self.assertEqual((cons, opt), (76.0, 116.0))
        self.assertEqual(base, 96.0)


if __name__ == "__main__":
    unittest.main()
