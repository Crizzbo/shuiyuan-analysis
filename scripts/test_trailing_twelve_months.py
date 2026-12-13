# -*- coding: utf-8 -*-
"""估值用“最近四个季度”回归（估值参数 2026-12-06.1）：
- 流量科目 = 年报全年 + 本财年至今 − 上年同期，三个数同一科目；资产负债表、现金、股本取最新季报；
- 没有季报、季报未归档、季报不平账、营收科目与年报不一致、必需科目缺失时沿用年报并写明原因；
- 季报未拆的费用细项按营收比例折算；现金只用年报同一科目；
- 季报股本与同一份季报封面流通股相差超过 2 倍（申报单位错误，WAT 2026 年季报）时改用封面流通股；
- 股东自由现金流先扣股权激励、再判断是否向净利润收敛，股权激励只扣一次；日报按口径写“最近四个季度 / 最近财年”。
只用内存构造的 SEC 底账与项目配置，不读写 data/。
"""

from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.sec_trailing_twelve_months import BASIS_TTM, build_trailing_twelve_months  # noqa: E402
from financial_core.engines.valuation_corridor_builder import calibrate_owner_fcf  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from scripts.daily_briefing_input import basis_label  # noqa: E402

RULES = load_valuation_params()["financial_basis"]
FY_START, FY_END = "2025-01-01", "2025-12-31"
PRIOR_YTD_END, YTD_START, Q_END = "2025-06-30", "2026-01-01", "2026-06-30"


def _flow(annual, prior_ytd, ytd, q_single=None):
    rows = [
        {"start": FY_START, "end": FY_END, "val": annual, "form": "10-K", "fy": 2025, "fp": "FY", "filed": "2026-02-20", "accn": "K1"},
        {"start": FY_START, "end": PRIOR_YTD_END, "val": prior_ytd, "form": "10-Q", "fy": 2025, "fp": "Q2", "filed": "2025-08-01", "accn": "Q0"},
        {"start": YTD_START, "end": Q_END, "val": ytd, "form": "10-Q", "fy": 2026, "fp": "Q2", "filed": "2026-08-01", "accn": "Q2"},
    ]
    if q_single is not None:
        rows.append({"start": "2026-04-01", "end": Q_END, "val": q_single, "form": "10-Q", "fy": 2026, "fp": "Q2", "filed": "2026-08-01", "accn": "Q2"})
    return rows


def _instant(at_annual, at_quarter, form_q="10-Q"):
    return [
        {"end": FY_END, "val": at_annual, "form": "10-K", "filed": "2026-02-20", "accn": "K1"},
        {"end": Q_END, "val": at_quarter, "form": form_q, "filed": "2026-08-01", "accn": "Q2"},
    ]


def _usd(rows):
    return {"units": {"USD": rows}}


def _companyfacts():
    gaap = {
        "Revenues": _usd(_flow(1000.0, 450.0, 600.0)),
        "CostOfRevenue": _usd(_flow(400.0, 180.0, 230.0)),
        "OperatingIncomeLoss": _usd(_flow(200.0, 90.0, 150.0)),
        "NetIncomeLoss": _usd(_flow(150.0, 70.0, 110.0)),
        "NetCashProvidedByUsedInOperatingActivities": _usd(_flow(260.0, 120.0, 170.0)),
        "PaymentsToAcquirePropertyPlantAndEquipment": _usd(_flow(60.0, 25.0, 45.0)),
        "Assets": _usd(_instant(2000.0, 2400.0)),
        "Liabilities": _usd(_instant(800.0, 900.0)),
        "StockholdersEquity": _usd(_instant(1200.0, 1500.0)),
        "CashAndCashEquivalentsAtCarryingValue": _usd(_instant(300.0, 420.0)),
        "LongTermDebt": _usd(_instant(500.0, 550.0)),
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [
            {"start": FY_START, "end": FY_END, "val": 100.0, "form": "10-K", "filed": "2026-02-20"},
            {"start": YTD_START, "end": Q_END, "val": 99.0, "form": "10-Q", "filed": "2026-08-01"},
            {"start": "2026-04-01", "end": Q_END, "val": 98.0, "form": "10-Q", "filed": "2026-08-01"},
        ]}},
    }
    return {"cik": 1, "entityName": "TEST", "facts": {"us-gaap": gaap}}


ANNUAL = {
    "period": FY_END, "source": "SEC EDGAR 10-K (accn: K1)", "provenance": "SEC_EDGAR_COMPANYFACTS", "currency": "USD",
    "total_assets": 2000.0, "total_liabilities": 800.0, "stockholders_equity": 1200.0,
    "revenue": 1000.0, "cost_of_revenue": 400.0, "gross_profit": 600.0, "operating_income": 200.0, "operating_income_basis": "REPORTED",
    "net_income": 150.0, "operating_cash_flow": 260.0, "capex": 60.0, "free_cash_flow": 200.0,
    "cash": 300.0, "total_debt": 500.0, "shares": 100.0, "depreciation": 50.0, "revenue_prior": 900.0, "revenue_cagr_3y": 0.1,
}


class TestTrailingTwelveMonths(unittest.TestCase):
    def test_flows_balance_and_shares(self):
        table, note = build_trailing_twelve_months(_companyfacts(), dict(ANNUAL), RULES)
        self.assertIsNotNone(table, note)
        self.assertEqual(table["financial_basis"], BASIS_TTM)
        self.assertEqual(table["period"], Q_END)
        self.assertEqual(table["annual_period"], FY_END)
        self.assertEqual(table["revenue"], 1000.0 + 600.0 - 450.0)
        self.assertEqual(table["operating_income"], 200.0 + 150.0 - 90.0)
        self.assertEqual(table["net_income"], 150.0 + 110.0 - 70.0)
        self.assertEqual(table["capex"], 60.0 + 45.0 - 25.0)
        self.assertEqual(table["free_cash_flow"], (260.0 + 170.0 - 120.0) - (60.0 + 45.0 - 25.0))
        self.assertEqual(table["gross_profit"], table["revenue"] - (400.0 + 230.0 - 180.0))
        self.assertEqual((table["total_assets"], table["total_liabilities"], table["stockholders_equity"]), (2400.0, 900.0, 1500.0))
        self.assertEqual((table["cash"], table["total_debt"]), (420.0, 550.0))
        self.assertEqual(table["shares"], 98.0)  # 单季稀释股本优先
        self.assertIn("10-Q (accn: Q2)", table["source"])
        self.assertIn("10-K (accn: K1)", table["source"])
        # 年报口径的增速与上年对比科目不改
        self.assertEqual((table["revenue_prior"], table["revenue_cagr_3y"]), (900.0, 0.1))
        # 季报未拆的折旧摊销按营收比例折算年报数
        self.assertAlmostEqual(table["depreciation"], 50.0 * 1150.0 / 1000.0)
        self.assertIn("按营收比例折算", note)

    def test_falls_back_with_reason(self):
        cases = []
        no_quarter = _companyfacts()
        for item in no_quarter["facts"]["us-gaap"].values():
            for rows in item["units"].values():
                rows[:] = [r for r in rows if r["form"] != "10-Q"]
        cases.append((no_quarter, ANNUAL, "没有季报"))
        stale = copy.deepcopy(no_quarter)
        stale["facts"]["us-gaap"]["Assets"]["units"]["USD"].append({"end": "2025-06-30", "val": 1800.0, "form": "10-Q", "filed": "2025-08-01"})
        cases.append((stale, ANNUAL, "暂无季报"))
        unbalanced = _companyfacts()
        unbalanced["facts"]["us-gaap"]["Liabilities"]["units"]["USD"][1]["val"] = 1200.0
        cases.append((unbalanced, ANNUAL, "不平账"))
        cases.append((_companyfacts(), {**ANNUAL, "revenue": 1300.0}, "口径不一致"))
        no_capex = _companyfacts()
        del no_capex["facts"]["us-gaap"]["PaymentsToAcquirePropertyPlantAndEquipment"]
        cases.append((no_capex, ANNUAL, "capex"))
        for facts, annual, expected in cases:
            table, note = build_trailing_twelve_months(facts, dict(annual), RULES)
            self.assertIsNone(table)
            self.assertIn(expected, note)
            self.assertIn("沿用年报", note)

    def test_cash_only_from_same_line_as_annual(self):
        facts = _companyfacts()
        gaap = facts["facts"]["us-gaap"]
        # 季报只披露“现金及受限现金”，年报现金来自“现金及等价物”：口径不同，保留年报现金
        gaap["CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"] = _usd(_instant(310.0, 999.0))
        gaap["CashAndCashEquivalentsAtCarryingValue"]["units"]["USD"].pop()
        table, note = build_trailing_twelve_months(facts, dict(ANNUAL), RULES)
        self.assertEqual(table["cash"], 300.0)
        self.assertIn("季报现金无同口径科目", note)

    def test_share_unit_error_uses_cover_count(self):
        def with_cover(single_quarter):
            facts = _companyfacts()
            rows = facts["facts"]["us-gaap"]["WeightedAverageNumberOfDilutedSharesOutstanding"]["units"]["shares"]
            rows[-1]["val"] = single_quarter
            facts["facts"]["dei"] = {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
                {"end": "2026-07-25", "val": 97.5, "form": "10-Q", "filed": "2026-08-01", "accn": "Q2"},
                {"end": "2026-02-10", "val": 50.0, "form": "10-K", "filed": "2026-02-20", "accn": "K1"}]}}}
            return build_trailing_twelve_months(facts, dict(ANNUAL), RULES)
        table, note = with_cover(98.0)  # 相符：用季报稀释股本
        self.assertEqual(table["shares"], 98.0)
        self.assertNotIn("封面流通股", note)
        table, note = with_cover(98_000.0)  # 单位错 1000 倍：改用同一份季报封面数（不取年报封面）
        self.assertEqual(table["shares"], 97.5)
        self.assertIn("疑似申报单位错误", note)

    def test_operating_income_derived_when_annual_derived(self):
        facts = _companyfacts()
        gaap = facts["facts"]["us-gaap"]
        del gaap["OperatingIncomeLoss"]
        gaap["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"] = _usd(_flow(180.0, 80.0, 130.0))
        gaap["InterestExpense"] = _usd(_flow(20.0, 10.0, 12.0))
        table, _ = build_trailing_twelve_months(facts, {**ANNUAL, "operating_income_basis": "PRETAX_PLUS_INTEREST"}, RULES)
        self.assertEqual(table["operating_income"], (180.0 + 130.0 - 80.0) + (20.0 + 12.0 - 10.0))


class TestOwnerCashFlow(unittest.TestCase):
    def test_stock_compensation_counted_once(self):
        # 先扣股权激励（1600 − 1240 = 360），仍超过净利润 3.5 倍才向净利润收敛（max(45×1.25, 45×2) = 90），收敛后不再扣
        diag = []
        fcf, _, sbc_flag = calibrate_owner_fcf(
            fcf=1_600.0, net_inc=45.0, adj_cash_flow=None, depreciation=50.0, capex=400.0,
            intangible_capex=None, sbc=1_240.0, currency_symbol="$", diagnostics=diag,
        )
        self.assertTrue(sbc_flag)
        self.assertEqual(fcf, 90.0)
        self.assertTrue(any("稳态现金转化" in d for d in diag))
        # 扣完股权激励后不再远超净利润：不收敛（DOCU 类：1198 − 606 = 592，净利润 330）
        fcf2, _, flag2 = calibrate_owner_fcf(
            fcf=1_198.0, net_inc=330.0, adj_cash_flow=None, depreciation=123.0, capex=125.0,
            intangible_capex=None, sbc=606.0, currency_symbol="$", diagnostics=[],
        )
        self.assertTrue(flag2)
        self.assertEqual(fcf2, 592.0)


class TestBriefingLabel(unittest.TestCase):
    def test_label_follows_basis(self):
        self.assertEqual(basis_label({"financial_basis_label": "最近四个季度（截至 2026-06-30）"}), "最近四个季度（截至 2026-06-30）")
        self.assertEqual(basis_label({}), "最近财年")


class TestConfig(unittest.TestCase):
    def test_financial_basis_section(self):
        params = load_valuation_params()
        self.assertGreaterEqual(params["version"], "2026-12-06.1")
        self.assertTrue(RULES["use_trailing_twelve_months"])
        self.assertLess(RULES["min_days_after_annual"], RULES["max_days_after_annual"])


if __name__ == "__main__":
    unittest.main()
