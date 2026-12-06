# -*- coding: utf-8 -*-
"""行业对比口径回归（估值参数 2026-12-06.5）：
- 营业成本未披露时显示“未披露，无法对比”，不再算成 0% 毛利率；旧底账“成本缺失、毛利记 0”按未披露读取；
- 只申报“营业成本（不含折旧摊销）”的公司（CAVA、NEM、IONQ）改用该科目并注明口径；
- 周期行业毛利只列数、不判断定价权或成本挤压；矿山库存天数不按积压判断；
- 毛利未披露不阻断估值（毛利只用于展示毛利率）。
只用内存数据，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.company_facts_normalizer import build_normalized_company_facts  # noqa: E402
from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector  # noqa: E402
from financial_core.engines.sec_xbrl_tags import COGS_BASIS_EXCL_DA  # noqa: E402
from financial_core.engines.valuation_corridor_builder import compute_profitability_ratios  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from financial_reporting.terminal_mixins._common import build_industry_peers_and_benchmark  # noqa: E402


def _row(val, end="2025-12-31", start="2025-01-01", form="10-K"):
    return {"val": val, "end": end, "start": start, "form": form, "fy": 2025, "fp": "FY", "filed": "2026-02-20",
            "accn": "0000000000-26-000001"}


def _companyfacts(cost_tag):
    usd = lambda v, flow=True: {"units": {"USD": [_row(v) if flow else {**_row(v), "start": None}]}}  # noqa: E731
    gaap = {
        "Assets": usd(1000.0, False), "Liabilities": usd(400.0, False), "StockholdersEquity": usd(600.0, False),
        "Revenues": usd(500.0), "OperatingIncomeLoss": usd(80.0), "NetIncomeLoss": usd(60.0),
        "NetCashProvidedByUsedInOperatingActivities": usd(90.0), "PaymentsToAcquirePropertyPlantAndEquipment": usd(30.0),
    }
    if cost_tag:
        gaap[cost_tag] = usd(300.0)
    return {"cik": 1, "entityName": "TEST CO", "facts": {"us-gaap": gaap}}


class TestCollectorCostBasis(unittest.TestCase):
    def table(self, cost_tag):
        facts = OfficialSecEdgarCollector.extract_aligned_financial_facts(_companyfacts(cost_tag), ticker="TEST")
        return OfficialSecEdgarCollector.convert_to_dossier_patch(facts)["raw_financials_table"]

    def test_standard_and_excluding_da_and_missing(self):
        std = self.table("CostOfRevenue")
        self.assertEqual((std["cost_of_revenue"], std["gross_profit"], std["cost_of_revenue_basis"]), (300.0, 200.0, None))
        excl = self.table("CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization")
        self.assertEqual((excl["cost_of_revenue"], excl["gross_profit"]), (300.0, 200.0))
        self.assertEqual(excl["cost_of_revenue_basis"], COGS_BASIS_EXCL_DA)
        missing = self.table(None)
        self.assertIsNone(missing["cost_of_revenue"])
        self.assertIsNone(missing["gross_profit"])  # 不再记成 0


class TestLegacyZeroGrossProfit(unittest.TestCase):
    def test_zero_gross_profit_without_cost_reads_as_undisclosed(self):
        base = {"revenue": 500.0, "total_assets": 1000.0, "total_liabilities": 400.0, "stockholders_equity": 600.0}
        legacy = build_normalized_company_facts(ticker="OLD", market="US", display_currency="USD", dossier=None,
                                                raw_table={**base, "cost_of_revenue": None, "gross_profit": 0.0})
        self.assertIsNone(legacy.gross_profit)
        self.assertIsNone(legacy.normalized_table["gross_profit"])
        real = build_normalized_company_facts(ticker="OK", market="US", display_currency="USD", dossier=None,
                                              raw_table={**base, "cost_of_revenue": 300.0, "gross_profit": 200.0})
        self.assertEqual(real.gross_profit, 200.0)


def _industry(industry_id, gm=(25.0, 50.0), dio=(55.0, 95.0)):
    return SimpleNamespace(industry_id=industry_id, representative_tickers=(),
                           economic_structure={"typical_gross_margin_range_pct": list(gm)},
                           financial_guardrails={"dio_healthy_days": dio[0], "dio_warning_days": dio[1]})


class _Svc:
    data_dir = ROOT / ".cache"


def bench(industry, rev, cogs, dio, basis=None):
    return build_industry_peers_and_benchmark(_Svc(), "TEST", "US", industry, rev, cogs, dio, cost_basis=basis)[1]


class TestBenchmark(unittest.TestCase):
    def test_undisclosed_cost(self):
        out = bench(_industry("software", (70.0, 85.0), (0.0, 0.0)), 500.0, None, None)
        self.assertEqual(out["gross_margin_status"], "UNDISCLOSED")
        self.assertIsNone(out["actual_gross_margin_pct"])
        self.assertIn("未披露", out["gross_margin_verdict"])

    def test_cyclical_and_mine_inventory(self):
        out = bench(_industry("mining"), 100.0, 28.0, 186.0)
        self.assertEqual((out["gross_margin_status"], out["dio_status"]), ("CYCLICAL", "PROCESS_INVENTORY"))
        self.assertNotIn("定价溢价", out["gross_margin_verdict"])
        self.assertNotIn("积压预警", out["dio_verdict"])
        oil = bench(_industry("oil_gas", dio=(30.0, 60.0)), 100.0, 90.0, 80.0)
        self.assertEqual((oil["gross_margin_status"], oil["dio_status"]), ("CYCLICAL", "WARNING"))  # 非矿山照常判断库存

    def test_regular_verdicts_and_basis_note(self):
        low = bench(_industry("semiconductors", (45.0, 65.0), (95.0, 160.0)), 100.0, 60.0, 170.0)
        self.assertEqual((low["gross_margin_status"], low["dio_status"]), ("BELOW", "WARNING"))
        self.assertEqual((low["industry_gross_margin_range_pct"], low["industry_dio_warning_days"]), ([45.0, 65.0], 160.0))
        excl = bench(_industry("restaurants", (15.0, 35.0), (10.0, 20.0)), 100.0, 75.0, 3.0, COGS_BASIS_EXCL_DA)
        self.assertEqual(excl["gross_margin_status"], "WITHIN")
        self.assertIn("不含折旧摊销", excl["gross_margin_verdict"])


class TestValuationRatios(unittest.TestCase):
    def test_missing_gross_profit_only_skips_margin(self):
        calls = []

        def calc(_name, payload):
            calls.append(payload["operation"])
            return {"result": {"value": payload["numerator"] / payload["denominator"]}}

        ratios = compute_profitability_ratios(calc, rev=500.0, gross_prof=None, op_inc=80.0, net_inc=60.0,
                                              assets=1000.0, equity=600.0, fcf=50.0)
        self.assertNotIn("gross_margin_pct", ratios)
        self.assertIn("operating_margin_pct", ratios)


class TestConfig(unittest.TestCase):
    def test_params(self):
        params = load_valuation_params()
        self.assertGreaterEqual(params["version"], "2026-12-06.5")
        self.assertEqual(params["cyclical"]["process_inventory_industries"], ["mining", "metals_mining"])


if __name__ == "__main__":
    unittest.main()
