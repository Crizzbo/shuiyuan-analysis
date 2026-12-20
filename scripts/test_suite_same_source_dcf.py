# -*- coding: utf-8 -*-
"""综合分析页（25 项指标）的现金流模型与个股页估值同一套参数。

固定期限现金流折现、蒙特卡洛与相对估值的增长调整，都取个股页估值的增长路径、永续增速、折现率、
起点现金流与净负债；个股页没有现金流折现估值时，这两个现金流模型不另算一套公允价值。

运行：python3 -m unittest scripts.test_suite_same_source_dcf
只用合成输入，不读 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.valuation_anchor import (  # noqa: E402
    anchor_flat_growth,
    anchor_net_debt_m,
    corridor_anchor,
)


def _valuation(terminal_discount_pct=8.0):
    base = {
        "value_per_share": 40.0,
        "enterprise_value": 5_000_000_000.0,
        "equity_value": 4_000_000_000.0,
        "discount_rate_pct": 7.0,
        "terminal_growth_pct": 2.5,
        "growth_rates_pct": [10.0, 8.0, 6.0, 5.0, 4.0, 3.5, 3.0, 3.0, 2.5, 2.5],
        "forecast": [{"year": i + 1, "cash_flow": 220_000_000.0, "present_value": 200_000_000.0} for i in range(10)],
    }
    if terminal_discount_pct is not None:
        base["terminal_discount_rate_pct"] = terminal_discount_pct
    return {"valuation_mode": "DCF", "valuation_corridor": {"base_fair_value": base}}


def _facts(anchor):
    return {
        "ticker": "TEST", "company_name": "Test Corp", "industry_id": "software", "currency_symbol": "$",
        "is_valid_ticker": True, "is_non_corporate": False, "has_real_price": True, "has_real_filings": True,
        "missing_reasons": [], "price": 50.0, "is_jp": False, "market": "US",
        "rf_rate": 0.04, "macro_erp": 0.05, "beta": 1.1, "beta_basis": "SHRUNK_TO_INDUSTRY",
        "realized_vol_pct": 35.0, "tax_rate": 0.21, "tax_basis": "XBRL_EFFECTIVE",
        "terminal_growth": anchor["terminal_growth"] if anchor else 0.025,
        "growth_rates": anchor["growth_rates"] if anchor else [],
        "growth_basis": "OFFICIAL_BASE_RATES" if anchor else "NO_HISTORICAL_GROWTH",
        "base_wacc": anchor["discount_rate"] if anchor else 0.09,
        "wacc_detail": {"value": 0.09, "cost_of_equity": 0.095, "after_tax_cost_of_debt": 0.04,
                        "equity_weight": 0.9, "debt_weight": 0.1, "tax_basis": "XBRL_EFFECTIVE",
                        "cost_of_debt_basis": "XBRL_INTEREST_IMPLIED"},
        "rev_m": 1000.0, "op_inc_m": 200.0, "net_inc_m": 150.0, "fcf_m": 120.0, "capex_m": 60.0,
        "assets_m": 2000.0, "equity_m": 1200.0, "liabilities_m": 800.0, "cash_m": 300.0, "debt_m": 400.0,
        "net_debt_m": 100.0, "shares_m": 100.0, "dep_m": 50.0, "market_cap_m": 5000.0,
        "st_debt_m": 100.0, "lt_debt_m": 300.0, "ca_m": 900.0, "ppe_m": 400.0,
        "wc_m": 500.0, "re_m": 700.0, "ohlcv_bars": [], "corridor_dcf_anchor": anchor,
    }


def _pending(model_id, name_zh, category, theory_origin, reason_text, missing_reasons, flag_key="requires_filing_data"):
    return {"model_id": model_id, "name_zh": name_zh, "category": category, "status": "REQUIRES_FILING_DATA",
            "details": {flag_key: True, "reason": reason_text}}


def _non_corp(model_id, name_zh, category, theory_origin, reason_text="", ticker=""):
    return {"model_id": model_id, "status": "NOT_APPLICABLE_NON_CORPORATE", "details": {}}


def _run_valuation(facts):
    from finance_tools.governance_and_pipeline.service import calculate
    from financial_reporting._suite_models_valuation import compute_valuation_and_credit_models

    models, _, _, _ = compute_valuation_and_credit_models(facts, calculate, _pending, _non_corp)
    return {m["model_id"]: m for m in models}


def _run_quant(facts):
    from financial_reporting._suite_models_quant import compute_quant_and_timing_models

    models = compute_quant_and_timing_models(facts, [], [], [], None, _pending, _non_corp, lambda: "2026-12-01T00:00:00Z")
    return {m["model_id"]: m for m in models}


class AnchorHelpersTest(unittest.TestCase):
    def test_anchor_carries_terminal_discount_rate(self) -> None:
        anchor = corridor_anchor(_valuation(8.0), scale=1e6)
        self.assertAlmostEqual(anchor["discount_rate"], 0.07)
        self.assertAlmostEqual(anchor["terminal_discount_rate"], 0.08)
        # 估值结果没有单独的永续期折现率时，用显式期折现率
        self.assertAlmostEqual(corridor_anchor(_valuation(None), scale=1e6)["terminal_discount_rate"], 0.07)

    def test_flat_growth_is_compound_average_of_first_years(self) -> None:
        anchor = corridor_anchor(_valuation(), scale=1e6)
        expected = (1.10 * 1.08 * 1.06 * 1.05 * 1.04) ** (1 / 5) - 1
        self.assertAlmostEqual(anchor_flat_growth(anchor, 5), round(expected, 4))
        self.assertAlmostEqual(anchor_net_debt_m(anchor), 1000.0)


class SuiteUsesValuationPageTest(unittest.TestCase):
    def test_fixed_dcf_uses_anchor_inputs(self) -> None:
        from finance_tools.governance_and_pipeline.service import calculate

        anchor = corridor_anchor(_valuation(), scale=1e6)
        by_id = _run_valuation(_facts(anchor))
        expected = calculate("fixed_dcf", {
            "cash_flow": anchor["owner_fcf_m"], "growth_rate": anchor_flat_growth(anchor, 5),
            "discount_rate": anchor["terminal_discount_rate"], "terminal_growth": anchor["terminal_growth"],
            "cash": 0.0, "debt": anchor_net_debt_m(anchor), "shares": 100.0, "years": 5,
        })["result"]["value_per_share"]
        self.assertAlmostEqual(by_id["fixed_dcf"]["details"]["value_per_share"], expected, places=6)
        # 起点现金流不再用财报原始自由现金流（120）
        reported = calculate("fixed_dcf", {
            "cash_flow": 120.0, "growth_rate": anchor_flat_growth(anchor, 5),
            "discount_rate": anchor["terminal_discount_rate"], "terminal_growth": anchor["terminal_growth"],
            "cash": 0.0, "debt": anchor_net_debt_m(anchor), "shares": 100.0, "years": 5,
        })["result"]["value_per_share"]
        self.assertNotAlmostEqual(by_id["fixed_dcf"]["details"]["value_per_share"], reported, places=2)

    def test_no_valuation_page_dcf_means_no_separate_fair_value(self) -> None:
        by_id = _run_valuation(_facts(None))
        self.assertEqual(by_id["fixed_dcf"]["status"], "REQUIRES_FILING_DATA")
        self.assertIn("不另算一套", by_id["fixed_dcf"]["details"]["reason"])
        quant = _run_quant(_facts(None))
        self.assertEqual(quant["monte_carlo_var"]["status"], "REQUIRES_FILING_DATA")
        self.assertIn("不另算一套", quant["monte_carlo_var"]["details"]["reason"])

    def test_monte_carlo_runs_on_anchor(self) -> None:
        anchor = corridor_anchor(_valuation(), scale=1e6)
        quant = _run_quant(_facts(anchor))
        self.assertTrue(quant["monte_carlo_var"]["status"].startswith("CALCULATED"))
        self.assertGreater(quant["monte_carlo_var"]["details"]["median_value"], 0)

    def test_multiple_without_growth_has_no_growth_adjust(self) -> None:
        from financial_core.engines.valuation_params import load_valuation_params
        from financial_reporting._suite_models_valuation import industry_ev_ebitda_multiple

        rm = load_valuation_params()["relative_multiple"]
        base = rm["by_industry"].get("software", rm["default"])
        self.assertAlmostEqual(industry_ev_ebitda_multiple("software", None), round(base, 1))

    def test_no_ticker_hardcoded_growth_tiers(self) -> None:
        src = (ROOT / "financial_reporting" / "comprehensive_finance_suite.py").read_text(encoding="utf-8")
        self.assertNotIn('clean_ticker in ("NVDA"', src)
        self.assertNotIn('clean_ticker in ("AAPL"', src)


if __name__ == "__main__":
    unittest.main()
