# -*- coding: utf-8 -*-
"""复查第三轮（估值部分）回归：同一页面只有一个市场隐含增速；外币财报不当美元用。"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.governance_and_pipeline.service import calculate  # noqa: E402
from financial_core.engines import valuation_corridor_builder as vcb  # noqa: E402
from financial_core.engines import adr_fx_normalizer as adr  # noqa: E402
from financial_core.engines.company_facts_normalizer import detect_foreign_reporting_currency  # noqa: E402
from financial_reporting import valuation_anchor as va  # noqa: E402
from scripts.test_valuation_calibration_cycle import _corridor, _scenarios  # noqa: E402


def _valuation(price: float) -> dict:
    block = _corridor(_scenarios(industry_id="general", rev_cagr=0.10), price=price)
    return {"valuation_mode": "DCF", "valuation_corridor": block}


class SingleImpliedGrowthTest(unittest.TestCase):
    def test_model_card_reads_corridor_number(self):
        valuation = _valuation(30.0)
        corridor_pct = valuation["valuation_corridor"]["market_implied_growth"]["cash_flow_growth_5y_pct"]
        self.assertIsNotNone(corridor_pct)
        anchor = va.corridor_anchor(valuation, scale=1e6)
        res = va.implied_growth(30.0, anchor, 1000.0, 0.0)
        self.assertEqual(res["status"], "converged")
        self.assertAlmostEqual(res["implied_growth"] * 100, corridor_pct, places=6)
        self.assertEqual(res["source"], "valuation_corridor")

    def test_price_outside_range_keeps_direction(self):
        valuation = _valuation(5000.0)
        anchor = va.corridor_anchor(valuation, scale=1e6)
        res = va.implied_growth(5000.0, anchor, 1000.0, 0.0)
        self.assertEqual(res["status"], "outside_bounds")
        self.assertEqual(res["direction"], "above")
        self.assertIsNone(res["implied_growth"])

    def test_no_corridor_block_means_unavailable(self):
        valuation = _valuation(30.0)
        valuation["valuation_corridor"]["market_implied_growth"] = None
        anchor = va.corridor_anchor(valuation, scale=1e6)
        self.assertEqual(va.implied_growth(30.0, anchor, 1000.0, 0.0)["status"], "unavailable")

    def test_search_range_is_shared(self):
        self.assertIs(va.IMPLIED_GROWTH_BOUNDS, vcb.IMPLIED_GROWTH_BOUNDS)


class ForeignCurrencyFilingTest(unittest.TestCase):
    def _detect(self, form: str, ccy: str = "CAD"):
        with tempfile.TemporaryDirectory() as tmp:
            return detect_foreign_reporting_currency(
                data_dir=Path(tmp), clean_ticker="ENB", expected_currency="USD", source_filing=f"SEC EDGAR {form}",
                raw_table={"reporting_currency": ccy},
            )

    def test_10k_and_6k_in_cad_are_detected(self):
        self.assertEqual(self._detect("10-K"), "CAD")
        self.assertEqual(self._detect("6-K"), "CAD")
        self.assertEqual(self._detect("40-F"), "CAD")
        self.assertIsNone(self._detect("10-K", "USD"))

    def test_registry_lives_in_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = adr._load_adr_registry(Path(tmp))
        self.assertEqual(reg["ENB"]["reporting_currency"], "CAD")
        self.assertEqual(reg["ENB"]["ordinary_shares_per_adr"], 1)
        for meta in reg.values():
            self.assertIn(meta["fx_convention"], ("quote_per_usd", "usd_per_quote"))

    def _convert(self, quotes):
        with tempfile.TemporaryDirectory() as tmp:
            return adr.compute_adr_normalization_details(
                ticker="ENB", reporting_ccy="CAD", market_ccy="USD",
                raw_table={"revenue": 60e9, "cash": 1.38e9, "free_cash_flow": 6.9e9, "shares": 2.18e9},
                cur_price=42.0, quotes_map=quotes, data_dir=Path(tmp),
            )

    def test_cad_converted_with_usdcad_quote(self):
        res = self._convert({"USDCAD": {"price": 1.38, "is_valid": True}})
        self.assertIsNotNone(res)
        self.assertAlmostEqual(res["normalized_table"]["free_cash_flow"], 5e9, delta=1)
        self.assertEqual(res["normalized_table"]["currency"], "USD")

    def test_inverse_quote_is_accepted(self):
        res = self._convert({"CADUSD": {"price": 1 / 1.38, "is_valid": True}})
        self.assertAlmostEqual(res["normalized_table"]["free_cash_flow"], 5e9, delta=1)

    def test_no_fx_quote_means_no_conversion(self):
        self.assertIsNone(self._convert({}))


if __name__ == "__main__":
    unittest.main()
