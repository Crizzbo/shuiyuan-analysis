# -*- coding: utf-8 -*-
"""25 项模型参数解读回归：结论随数值变化、缺数显示“—”、含估算输入的模型不标已核验。

运行：python3 -m unittest scripts.test_model_interpretations
只用合成输入，不读 data/。
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting._model_interpretation_common import (  # noqa: E402
    load_interpretation_thresholds,
)
from financial_reporting.model_parameter_interpreter import (  # noqa: E402
    _INTERPRETATION_REGISTRY,
    get_model_interpretation,
)

ALLOWED_LEVELS = {"safe", "info", "warning", "critical"}


def _row(res, key):
    return next(p for p in res["parameter_interpretations"] if p["param_key"] == key)


def _all_text(res) -> str:
    parts = [res.get("executive_takeaway", ""), res.get("core_param_reflection", "")]
    for p in res.get("parameter_interpretations", []):
        parts.extend(str(v) for v in p.values())
    return "\n".join(parts)


def _synthetic_facts(**overrides):
    """一家虚构公司的核算事实（百万口径）；缺省时债务到期结构与实测波动率都缺失。"""
    facts = {
        "ticker": "TEST", "company_name": "Test Corp", "industry_id": "software", "currency_symbol": "$",
        "is_valid_ticker": True, "is_non_corporate": False, "has_real_price": True, "has_real_filings": True,
        "missing_reasons": [], "price": 50.0, "is_jp": False, "market": "US",
        "rf_rate": 0.04, "macro_erp": 0.05, "beta": 1.1, "beta_basis": "SHRUNK_TO_INDUSTRY",
        "realized_vol_pct": None, "tax_rate": 0.21, "tax_basis": "XBRL_EFFECTIVE",
        "terminal_growth": 0.025, "growth_rates": [0.10, 0.08, 0.06], "growth_basis": "XBRL_HISTORICAL_CAGR",
        "base_wacc": 0.09,
        "wacc_detail": {"value": 0.09, "cost_of_equity": 0.095, "after_tax_cost_of_debt": 0.04,
                        "equity_weight": 0.9, "debt_weight": 0.1, "tax_basis": "XBRL_EFFECTIVE",
                        "cost_of_debt_basis": "XBRL_INTEREST_IMPLIED"},
        "rev_m": 1000.0, "op_inc_m": 200.0, "net_inc_m": 150.0, "fcf_m": 120.0, "capex_m": 60.0,
        "assets_m": 2000.0, "equity_m": 1200.0, "liabilities_m": 800.0, "cash_m": 300.0, "debt_m": 400.0,
        "net_debt_m": 100.0, "shares_m": 100.0, "dep_m": 50.0, "market_cap_m": 5000.0,
        "st_debt_m": None, "lt_debt_m": None, "ca_m": 900.0, "ppe_m": 400.0,
        "wc_m": 500.0, "re_m": 700.0, "ohlcv_bars": [], "corridor_dcf_anchor": None,
    }
    facts.update(overrides)
    return facts


def _pending(model_id, name_zh, category, theory_origin, reason_text, missing_reasons, flag_key="requires_filing_data"):
    return {"model_id": model_id, "name_zh": name_zh, "category": category, "status": "REQUIRES_FILING_DATA",
            "details": {flag_key: True, "missing_reasons": list(missing_reasons)}}


def _non_corp(model_id, name_zh, category, theory_origin, reason_text="", ticker=""):
    return {"model_id": model_id, "name_zh": name_zh, "category": category, "status": "NOT_APPLICABLE_NON_CORPORATE",
            "details": {"status": "NOT_APPLICABLE_NON_CORPORATE"}}


class MertonInterpretationTest(unittest.TestCase):
    def test_low_distance_to_default_is_not_safe(self) -> None:
        res = get_model_interpretation("merton_default", {
            "distance_to_default": 0.40, "expected_default_freq": 0.3446,
            "credit_health_grade": "CRITICAL_DEFAULT_D", "implied_asset_value": 900.0, "implied_asset_vol": 0.55,
        }, ticker="WEAK")
        dd = _row(res, "distance_to_default")
        self.assertNotEqual(dd["status_level"], "safe")
        self.assertEqual(dd["status_level"], "critical")
        self.assertIn("0.40", dd["param_value"])
        self.assertEqual(_row(res, "expected_default_freq")["status_level"], "critical")
        text = _all_text(res)
        self.assertNotIn("几乎为零", text)
        self.assertNotIn("主权国家", text)
        self.assertIn("0.40", res["executive_takeaway"])

    def test_high_distance_to_default_is_safe(self) -> None:
        res = get_model_interpretation("merton_default", {
            "distance_to_default": 8.0, "expected_default_freq": 0.0, "implied_asset_value": 50000.0,
            "implied_asset_vol": 0.30, "default_point_debt": 2000.0,
        }, ticker="STRONG")
        self.assertEqual(_row(res, "distance_to_default")["status_level"], "safe")
        self.assertIn("8.00", res["executive_takeaway"])
        # 覆盖倍数按真实输入计算（50000 / 2000 = 25 倍），不出现示例公司的固定数字
        self.assertIn("25.0 倍", _row(res, "implied_asset_value")["decision_implication"])
        self.assertNotIn("450", _all_text(res))

    def test_watch_band(self) -> None:
        res = get_model_interpretation("merton_default", {"distance_to_default": 2.0}, ticker="MID")
        self.assertEqual(_row(res, "distance_to_default")["status_level"], "warning")


class AltmanInterpretationTest(unittest.TestCase):
    def test_distress_zone(self) -> None:
        res = get_model_interpretation("altman_z_score", {"z_score": 1.5}, ticker="WEAK")
        z = _row(res, "z_score")
        self.assertEqual(z["status_level"], "critical")
        self.assertIn("困境", res["executive_takeaway"])
        self.assertNotIn("安全区", res["executive_takeaway"])
        # 因子缺失时不出现示例公司的固定数字
        text = _all_text(res)
        for literal in ("40.91%", "56.36%", "52.73%", "180.0x", "180 倍", "冠绝全球"):
            self.assertNotIn(literal, text)
        self.assertEqual(_row(res, "x1_working_capital_ratio")["param_value"], "—")

    def test_grey_and_safe_zone_and_real_factors(self) -> None:
        grey = get_model_interpretation("altman_z_score", {"z_score": 2.5}, ticker="MID")
        self.assertEqual(_row(grey, "z_score")["status_level"], "warning")
        safe = get_model_interpretation("altman_z_score", {
            "z_score": 4.2, "x1_working_capital_ratio": 0.123, "x4_market_equity_to_debt": 3.5,
        }, ticker="OK")
        self.assertEqual(_row(safe, "z_score")["status_level"], "safe")
        self.assertEqual(_row(safe, "x1_working_capital_ratio")["param_value"], "12.30%")
        self.assertEqual(_row(safe, "x4_market_equity_to_debt")["param_value"], "3.50x")

    def test_non_manufacturing_thresholds(self) -> None:
        res = get_model_interpretation("altman_z_score", {"z_score": 1.5, "altman_variant": "non_manufacturing"}, ticker="SVC")
        self.assertEqual(_row(res, "z_score")["status_level"], "warning")


class MissingValueTest(unittest.TestCase):
    def test_missing_value_shows_dash_without_invented_number(self) -> None:
        res = get_model_interpretation("merton_default", {}, ticker="NODATA")
        dd = _row(res, "distance_to_default")
        self.assertEqual(dd["param_value"], "—")
        self.assertEqual(dd["status_level"], "info")
        text = _all_text(res)
        for literal in ("17.16", "4510", "0.0001%"):
            self.assertNotIn(literal, text)
        # 参考区间可以写分界，但结论与总结不能对缺失的读数下判断
        self.assertNotIn("安全", res["executive_takeaway"])
        self.assertEqual(dd["decision_implication"], "缺少该项数值，不作判断。")

    def test_missing_values_across_models(self) -> None:
        samples = {
            "garch_volatility": ("unconditional_vol", ("21.16", "20.79")),
            "kalman_filter": ("filtered_price", ("180.88", "187.59")),
            "portfolio_performance": ("sharpe", ("12.72", "18.5", "8.4")),
            "monte_carlo_var": ("median", ("58.71", "10.5")),
            "american_option_tree": ("delta", ("0.58", "15.87")),
        }
        for model_id, (key, literals) in samples.items():
            with self.subTest(model_id=model_id):
                res = get_model_interpretation(model_id, {}, ticker="NODATA")
                self.assertEqual(_row(res, key)["param_value"].strip(), "—")
                text = _all_text(res)
                for literal in literals:
                    self.assertNotIn(literal, text)

    def test_delta_missing_in_engine_output_is_not_invented(self) -> None:
        res = get_model_interpretation("american_option_tree", {
            "american_price": 6.39, "european_price": 6.39, "early_exercise_premium": 0.0,
            "early_exercise_premium_ratio_pct": 0.0,
        }, ticker="OPT")
        self.assertEqual(_row(res, "delta")["param_value"], "—")


class EstimatedInputsTest(unittest.TestCase):
    def test_model_with_estimated_inputs_is_not_verified(self) -> None:
        from finance_tools.governance_and_pipeline.service import calculate
        from financial_reporting._suite_models_valuation import compute_valuation_and_credit_models

        models, _, _, _ = compute_valuation_and_credit_models(_synthetic_facts(), calculate, _pending, _non_corp)
        by_id = {m["model_id"]: m for m in models}
        merton = by_id["merton_default"]
        # 缺债务到期结构与实测波动率：两项都按代理估算
        self.assertEqual(merton["status"], "CALCULATED_ESTIMATED")
        self.assertNotEqual(merton["status"], "CALCULATED_VERIFIED")
        self.assertTrue(any("30%/70%" in e for e in merton["estimated_inputs"]))
        self.assertTrue(any("贝塔" in e for e in merton["estimated_inputs"]))
        # 现金流序列为固定比例假设
        self.assertEqual(by_id["cashflow_irr"]["status"], "CALCULATED_ESTIMATED")
        # 全部输入为财报实数的模型保持已核验
        self.assertEqual(by_id["dupont_ratio"]["status"], "CALCULATED_VERIFIED")
        self.assertEqual(by_id["dupont_ratio"]["estimated_inputs"], [])
        self.assertEqual(by_id["altman_z_score"]["status"], "CALCULATED_VERIFIED")

        interp = get_model_interpretation("merton_default", merton["details"], ticker="TEST")
        self.assertIn("部分输入为估算", interp["executive_takeaway"])
        self.assertEqual(interp["parameter_interpretations"][-1]["param_key"], "estimated_inputs")

    def test_exact_inputs_stay_verified(self) -> None:
        from finance_tools.governance_and_pipeline.service import calculate
        from financial_reporting._suite_models_valuation import compute_valuation_and_credit_models

        facts = _synthetic_facts(realized_vol_pct=35.0, st_debt_m=100.0, lt_debt_m=300.0)
        models, _, _, _ = compute_valuation_and_credit_models(facts, calculate, _pending, _non_corp)
        merton = next(m for m in models if m["model_id"] == "merton_default")
        self.assertEqual(merton["status"], "CALCULATED_VERIFIED")
        self.assertEqual(merton["estimated_inputs"], [])

    def test_altman_proxy_inputs_are_estimated(self) -> None:
        from finance_tools.governance_and_pipeline.service import calculate
        from financial_reporting._suite_models_valuation import compute_valuation_and_credit_models

        models, _, _, _ = compute_valuation_and_credit_models(_synthetic_facts(wc_m=None), calculate, _pending, _non_corp)
        altman = next(m for m in models if m["model_id"] == "altman_z_score")
        self.assertEqual(altman["status"], "CALCULATED_ESTIMATED")
        self.assertIn("x1_working_capital_ratio", altman["details"])


class RegistryRobustnessTest(unittest.TestCase):
    def test_every_interpreter_runs_on_empty_details(self) -> None:
        for model_id in _INTERPRETATION_REGISTRY:
            with self.subTest(model_id=model_id):
                res = get_model_interpretation(model_id, {}, ticker="EMPTY")
                self.assertIsInstance(res.get("executive_takeaway"), str)
                for p in res["parameter_interpretations"]:
                    self.assertIn(p["status_level"], ALLOWED_LEVELS)
                    # 空输入时不能出现“安全 / 正常”的结论
                    self.assertNotEqual(p["status_level"], "safe", (model_id, p["param_key"]))

    def test_every_interpreter_runs_with_facts_only(self) -> None:
        facts = _synthetic_facts()
        for model_id in _INTERPRETATION_REGISTRY:
            with self.subTest(model_id=model_id):
                res = get_model_interpretation(model_id, {}, ticker="TEST", facts=facts)
                for p in res["parameter_interpretations"]:
                    self.assertIn(p["status_level"], ALLOWED_LEVELS)

    def test_no_example_company_claims_in_sources(self) -> None:
        banned = ["主权国家", "冠绝全球", "极度安全分位", "180 倍", "几乎为零", "40.91%", "$3,000B", "450 倍"]
        for name in ("_model_interpreters_quant.py", "_model_interpreters_valuation.py"):
            src = (ROOT / "financial_reporting" / name).read_text(encoding="utf-8")
            for phrase in banned:
                self.assertNotIn(phrase, src, (name, phrase))
            # 不再用 d.get("key", 数字) 的形式补默认值
            self.assertIsNone(re.search(r"\.get\(\"[a-z_0-9]+\",\s*-?[0-9]", src), name)

    def test_thresholds_file_is_valid(self) -> None:
        data = load_interpretation_thresholds()
        self.assertTrue(data["version"])
        self.assertEqual(data["merton_default"]["distance_to_default"]["safe_above"], 3.0)
        self.assertEqual(data["altman_z_score"]["manufacturing"]["distress_below"], 1.81)


if __name__ == "__main__":
    unittest.main()
