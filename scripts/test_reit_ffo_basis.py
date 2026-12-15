# -*- coding: utf-8 -*-
"""房地产信托运营现金流（FFO）口径（2026-12-14.14）：
1. FFO 扣出售房产收益、加回房产减值（美国房地产信托协会口径），开关 reit.ffo_excludes_property_gains；
2. 年报能取到出售收益与减值科目，最近四个季度合计时不按营收折算；
3. 可选：基准倍数按股权成本减增速（reit.multiple_from_cost_of_equity，默认关，待用户定）。
全部使用内存里的合成数据，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import sec_xbrl_tags as tags  # noqa: E402
from financial_core.engines.reit_and_relative_valuation import compute_reit_ffo_valuation  # noqa: E402
from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector  # noqa: E402
from scripts.test_valuation_input_fixes import _companyfacts, _flow, _instant  # noqa: E402

BASE = dict(net_income=500.0, depreciation=300.0, operating_cash_flow=700.0, shares=100.0, cur_price=60.0,
            risk_free_rate=0.042, net_debt=3000.0, assets=10000.0, market_equity=6000.0, raw_rev_cagr=0.04,
            currency_symbol="$")


class FfoExcludesPropertyGains(unittest.TestCase):
    def test_gain_deducted_and_impairment_added(self):
        old = compute_reit_ffo_valuation(**BASE)
        new = compute_reit_ffo_valuation(**BASE, sale_gain=200.0, impairment=50.0)
        self.assertAlmostEqual(old["ffo"], 800.0)
        self.assertAlmostEqual(new["ffo"], 650.0)
        self.assertEqual(new["ffo_basis"], "NAREIT_FFO")
        self.assertIn("扣出售房产收益", new["diagnostic"])
        self.assertLess(new["fair_val"], old["fair_val"])

    def test_loss_on_sale_is_added_back(self):
        res = compute_reit_ffo_valuation(**BASE, sale_gain=-40.0)
        self.assertAlmostEqual(res["ffo"], 840.0)
        self.assertIn("加回出售房产亏损", res["diagnostic"])

    def test_none_keeps_old_basis(self):
        res = compute_reit_ffo_valuation(**BASE, sale_gain=None, impairment=None)
        self.assertEqual(res["ffo_basis"], "NET_INCOME_PLUS_DA")

    def test_collector_reads_gain_and_impairment(self):
        cf = _companyfacts(PaymentsToAcquirePropertyPlantAndEquipment=_flow(60.0), LongTermDebt=_instant(500.0),
                           GainLossOnSaleOfProperties=_flow(25.0), ImpairmentOfRealEstate=_flow(-7.0))
        facts = OfficialSecEdgarCollector.extract_aligned_financial_facts(cf, ticker="TEST")
        table = OfficialSecEdgarCollector.convert_to_dossier_patch(facts)["raw_financials_table"]
        self.assertEqual((table["real_estate_sale_gain"], table["real_estate_impairment"]), (25.0, 7.0))
        # 第一个有数的科目优先
        self.assertEqual(tags.REAL_ESTATE_SALE_GAIN_TAGS[0], "GainsLossesOnSalesOfInvestmentRealEstate")


class MultipleFromCostOfEquity(unittest.TestCase):
    def test_multiple_uses_cost_of_equity_minus_capped_growth(self):
        res = compute_reit_ffo_valuation(**BASE, cost_of_equity=0.085, growth_cap=0.025)
        # 增速 4% × 0.55 = 2.2%，低于 2.5% 上限：基准资本化率 8.5% − 2.2% = 6.3%
        self.assertAlmostEqual(res["base_discount_rate"], 0.063, places=4)
        capped = compute_reit_ffo_valuation(**dict(BASE, raw_rev_cagr=0.10), cost_of_equity=0.085, growth_cap=0.025)
        self.assertAlmostEqual(capped["base_discount_rate"], 0.06, places=4)

    def test_defaults_in_params(self):
        params = json.loads((ROOT / "config" / "valuation_params.json").read_text(encoding="utf-8"))
        reit = params["reit"]
        self.assertTrue(reit["ffo_excludes_property_gains"])
        self.assertTrue(reit["allow_missing_capex"])
        # 2026-12-14.32 起打开，并按上市同类市价封顶
        self.assertTrue(reit["multiple_from_cost_of_equity"])
        self.assertTrue(reit["market_multiple_caps"]["enabled"])


class TestMarketMultipleCaps(unittest.TestCase):
    """三档倍数不超过 Nareit 公布的上市同类市价/FFO（下四分位、中位数、最高）."""

    def setUp(self):
        self.caps = json.loads((ROOT / "config" / "valuation_params.json").read_text(encoding="utf-8"))["reit"]["market_multiple_caps"]
        self.ev = json.loads((ROOT / self.caps["evidence_file"]).read_text(encoding="utf-8"))

    def test_caps_match_evidence_quantiles(self):
        import statistics
        v = sorted(c["price_to_ffo_2026e"] for c in self.ev["companies"])
        q = statistics.quantiles(v, n=4, method="inclusive")
        self.assertAlmostEqual(self.caps["conservative"], round(q[0], 2), places=2)
        self.assertAlmostEqual(self.caps["base"], round(q[1], 2), places=2)
        self.assertAlmostEqual(self.caps["optimistic"], round(max(v), 2), places=2)
        for c in self.ev["companies"]:
            self.assertLess(abs(c["price_usd"] / c["ffo_per_share_2026e"] / c["price_to_ffo_2026e"] - 1), 0.005, c["ticker"])
        self.assertIn("reit.com", self.ev["source"]["source_url"])

    def test_caps_bind_and_are_noted(self):
        res = compute_reit_ffo_valuation(**BASE, cost_of_equity=0.06, growth_cap=0.025, multiple_caps=self.caps)
        fps = res["ffo_per_share"]
        self.assertLessEqual(res["fair_val"], round(fps * self.caps["base"], 2) + 0.01)
        self.assertLessEqual(res["target_val"], round(fps * self.caps["optimistic"], 2) + 0.01)
        self.assertAlmostEqual(res["base_discount_rate"], 1.0 / self.caps["base"], places=4)
        self.assertTrue(res["multiple_caps_applied"])
        self.assertIn("封顶", res["diagnostic"])

    def test_no_caps_leaves_multiples(self):
        res = compute_reit_ffo_valuation(**BASE, cost_of_equity=0.06, growth_cap=0.025)
        self.assertFalse(res["multiple_caps_applied"])
        self.assertNotIn("封顶", res["diagnostic"])

    def test_low_multiples_are_not_raised(self):
        res = compute_reit_ffo_valuation(**BASE, cost_of_equity=0.20, growth_cap=0.025, multiple_caps=self.caps)
        self.assertFalse(res["multiple_caps_applied"])


if __name__ == "__main__":
    unittest.main()
