# -*- coding: utf-8 -*-
"""核算一张期权合约：条款校验、从权利金反推波动、盈亏平衡、到期前的验证点、情景赚亏、股息读取。

全部用手工构造的事实包与临时目录，不读真实行情、不联网。
"""

from __future__ import annotations

import copy
import json
import math
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scripts.test_stock_analysis_trunk as trunk  # noqa: E402  只借用事实包样板，不把它的用例引进来
import scripts.test_value_convergence as conv  # noqa: E402
from financial_core.stock_analysis import (  # noqa: E402
    DividendFact, FactState, OptionCheckError, OptionContract, QuoteFact, check_option, load_rules, parse_rules,
)
from financial_core.stock_analysis.models import finish_beyond_chance, solve_increasing  # noqa: E402
from financial_core.stock_analysis.option_check import option_price  # noqa: E402
from financial_core.stock_analysis.rules import RULES_PATH  # noqa: E402
from financial_reporting.stock_analysis import fact_pack_builder, parse_option_contract  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

RULES = load_rules()
TODAY_PLUS_90 = "2027-03-13"  # 事实包样板的今天是 2026-12-13


def pack(**changes):
    """现价 100，三种情景 80 / 120 / 160，利率 4%，来回震荡的日线（年化约 32%），去年的申报记录。"""
    return trunk.make_pack(**{"bars": conv.swinging_bars(), "reports": conv.LAST_YEAR, **changes})


def check(kind="call", strike=110.0, expiry=TODAY_PLUS_90, premium=5.0, spot=None, **changes):
    return check_option(pack(**changes), OptionContract(kind, strike, expiry, premium, spot), RULES)


class MathTests(unittest.TestCase):
    def test_finish_chance_is_half_at_the_money_and_complementary(self):
        self.assertAlmostEqual(finish_beyond_chance(100.0, 100.0, 0.3, 90, True), 0.5)
        above = finish_beyond_chance(100.0, 120.0, 0.3, 90, True)
        self.assertAlmostEqual(above + finish_beyond_chance(100.0, 120.0, 0.3, 90, False), 1.0)
        self.assertLess(above, finish_beyond_chance(100.0, 120.0, 0.3, 365, True))

    def test_solve_increasing(self):
        self.assertAlmostEqual(solve_increasing(lambda x: x ** 3, 27.0, 0.0, 10.0, 1e-6), 3.0, places=5)

    def test_implied_volatility_round_trip(self):
        # 用已知波动算出权利金，再从权利金反推，应回到同一个波动（美式认沽含提前行权）
        for kind, strike in (("call", 110.0), ("put", 95.0)):
            premium = option_price(kind == "call", 100.0, strike, 90 / 365, 0.04, 0.0, 0.45, True, RULES.option_check["tree_steps"])
            result = check(kind=kind, strike=strike, premium=premium)
            self.assertAlmostEqual(result["volatility"]["implied"], 0.45, places=3)


class ContractCheckTests(unittest.TestCase):
    def test_call_breakeven_checkpoints_and_scenarios(self):
        r = check()
        self.assertEqual(r["breakeven"]["price"], 115.0)
        self.assertAlmostEqual(r["breakeven"]["move"], 0.15)
        self.assertEqual(r["contract"]["days"], 90)
        self.assertEqual(r["intrinsic"], 0.0)
        self.assertEqual([c["date"] for c in r["checkpoints"]], ["2027-02-24"])  # 只列到期前的
        self.assertEqual(r["next_after_expiry"]["date"], "2027-05-19")
        self.assertEqual([(s["label"], s["payoff"]) for s in r["scenarios"]],
                         [("股价不变（现价）", -5.0), ("保守情景价", -5.0), ("中性情景价", 5.0), ("乐观情景价", 45.0)])
        self.assertEqual(r["scenarios"][-1]["multiple"], 9.0)
        self.assertEqual(len(r["chances"]), 3)
        self.assertTrue(all(c["implied"] is not None and c["historical"] is not None for c in r["chances"]))
        self.assertIn("盈亏平衡价 $115.00，股价要涨 15.0%", r["summary"])
        self.assertIn("到期前有 1 次财报（年报约 2027-02-24）", r["summary"])
        self.assertTrue(any("前收盘基准 · 2026-12-11" in n for n in r["notes"]))
        self.assertTrue(any("第三季报约在 2026-11-18" in d for d in r["doubts"]))

    def test_put_side(self):
        r = check(kind="put", strike=95.0, premium=4.0)
        self.assertEqual(r["breakeven"]["price"], 91.0)
        self.assertIn("股价要跌 9.0%", r["summary"])
        self.assertTrue(r["chances"][0]["label"].startswith("到期时股价低于盈亏平衡价"))
        self.assertEqual(r["scenarios"][1]["payoff"], 11.0)  # 保守情景价 80：95 − 80 − 4

    def test_premium_below_intrinsic_still_reports_the_rest(self):
        r = check(strike=80.0, premium=10.0)  # 立即行权就值 20
        self.assertIsNone(r["volatility"]["implied"])
        self.assertIn("权利金低于立即行权的价值 $20.00", r["volatility"]["implied_note"])
        self.assertIsNone(r["chances"][0]["implied"])
        self.assertIsNotNone(r["chances"][0]["historical"])
        self.assertIn("现价已越过盈亏平衡价", r["summary"])
        self.assertIn("（按过去一年的波动）", r["summary"])

    def test_user_given_spot_replaces_the_quote(self):
        r = check(spot=104.0)
        self.assertEqual(r["spot"], {"price": 104.0, "label": "你填写的股价", "user_given": True})
        self.assertFalse(any("前收盘基准" in n for n in r["notes"]))

    def test_without_valuation_or_quote(self):
        no_val = check(valuation=replace(trunk.make_pack().valuation, state=FactState.MISSING))
        self.assertEqual([s["label"] for s in no_val["scenarios"]], ["股价不变（现价）"])
        self.assertEqual(len(no_val["chances"]), 2)
        with self.assertRaisesRegex(OptionCheckError, "请填写看到权利金时的股价"):
            check(quote=QuoteFact(FactState.MISSING))
        self.assertEqual(check(quote=QuoteFact(FactState.MISSING), spot=100.0)["spot"]["price"], 100.0)

    def test_expiry_window(self):
        with self.assertRaisesRegex(OptionCheckError, "到期日要在 2026-12-13 之后"):
            check(expiry="2026-12-13")
        with self.assertRaises(OptionCheckError):
            check(expiry="2030-12-31")

    def test_dividend_yield_and_staleness(self):
        paying = check(dividend=DividendFact(FactState.AVAILABLE, 3.0, "2026-09-30", "测试财报底账"))
        self.assertTrue(any("年股息率约 3.00%" in n for n in paying["notes"]))
        # 分红会压低认购的理论价：同样的权利金，反推出的波动更高
        self.assertGreater(paying["volatility"]["implied"], check()["volatility"]["implied"])
        stale = check(dividend=DividendFact(FactState.AVAILABLE, 3.0, "2024-12-31", "测试财报底账"))
        self.assertTrue(any("按已停止分红计算" in n for n in stale["notes"]))
        self.assertTrue(any("按不分红计算" in n for n in check()["notes"]))

    def test_european_outside_us(self):
        identity = replace(trunk.make_pack().identity, market="JP", currency="JPY")
        r = check(identity=identity)
        self.assertTrue(r["model"].startswith("欧式"))
        self.assertIn("¥115.00", r["summary"])


class BoundaryTests(unittest.TestCase):
    def test_parse_contract(self):
        got = parse_option_contract({"kind": "CALL", "strike": "1,250", "expiry": "2027-03-19", "premium": "12.5", "spot": ""})
        self.assertEqual(got, OptionContract("call", 1250.0, "2027-03-19", 12.5, None))
        for query, message in (({"kind": "x"}, "认购或认沽"),
                               ({"kind": "call", "strike": "abc"}, "行权价要填数字"),
                               ({"kind": "call", "strike": "-5"}, "行权价要大于 0"),
                               ({"kind": "call", "strike": "100", "premium": "nan"}, "每股权利金要大于 0"),
                               ({"kind": "call", "strike": "100", "premium": "3", "expiry": "3/19"}, "到期日格式"),
                               ({"kind": "put", "strike": "100", "premium": "100", "expiry": "2027-03-19"}, "低于行权价")):
            with self.assertRaisesRegex(OptionCheckError, message):
                parse_option_contract(query)

    def test_rules_reject_bad_settings(self):
        raw = json.loads(RULES_PATH.read_text(encoding="utf-8"))
        for key, value in (("tree_steps", 5000), ("volatility_bounds", [5.0, 0.01]), ("max_days", 0)):
            broken = copy.deepcopy(raw)
            broken["option_check"][key] = value
            with self.assertRaises(ValueError):
                parse_rules(broken)

    def test_reads_latest_annual_dividend(self):
        root = project_temp(self, "dividend-")
        (root / "universe").mkdir(parents=True)
        (root / "official_filings" / "sec").mkdir(parents=True)
        (root / "universe" / "sec_company_tickers.json").write_text(
            json.dumps({"0": {"cik_str": 7, "ticker": "DIVI", "title": "DIVI CORP"}}), encoding="utf-8")
        declared = [{"start": "2024-01-01", "end": "2024-12-31", "val": 1.8, "form": "10-K", "filed": "2025-02-10", "fp": "FY"},
                    {"start": "2025-10-01", "end": "2025-12-31", "val": 0.5, "form": "10-K", "filed": "2026-02-10", "fp": "FY"}]
        paid = [{"start": "2025-01-01", "end": "2025-12-31", "val": 2.0, "form": "10-K", "filed": "2026-02-10", "fp": "FY"},
                {"start": "2025-01-01", "end": "2025-12-31", "val": 9.9, "form": "10-K/A", "filed": "2026-03-01", "fp": "FY"}]
        facts = {"facts": {"us-gaap": {
            "CommonStockDividendsPerShareDeclared": {"units": {"USD/shares": declared}},
            "CommonStockDividendsPerShareCashPaid": {"units": {"USD/shares": paid}}}}}
        (root / "official_filings" / "sec" / "CIK0000000007.json").write_text(json.dumps(facts), encoding="utf-8")
        reports, dividend = fact_pack_builder._filing_facts(root, "DIVI")
        self.assertEqual((dividend.state, dividend.per_share, dividend.period_end), (FactState.AVAILABLE, 2.0, "2025-12-31"))
        self.assertEqual([r.form for r in reports.items], ["10-K", "10-K"])
        self.assertTrue(math.isclose(dividend.per_share, 2.0))


if __name__ == "__main__":
    unittest.main()
