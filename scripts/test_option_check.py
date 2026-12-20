# -*- coding: utf-8 -*-
"""核算一张期权合约：条款校验、从权利金反推波动（美式二叉树、欧式解析式）、盈亏平衡、到期前的验证点、情景赚亏、
股息口径（按季折算、与财年口径核对、拆股换算）与股息读取。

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
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scripts.test_stock_analysis_trunk as trunk  # noqa: E402  只借用事实包样板，不把它的用例引进来
import scripts.test_value_convergence as conv  # noqa: E402
from financial_core.stock_analysis import (  # noqa: E402
    DividendFact, FactState, OptionCheckError, OptionContract, QuoteFact, check_option, load_rules, parse_rules,
)
from financial_core.stock_analysis.models import finish_beyond_chance, solve_increasing  # noqa: E402
from financial_core.engines.american_option_tree_engine import AmericanOptionTreeEngine  # noqa: E402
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

    def test_european_uses_the_formula_without_a_tree(self):
        args = (100.0, 110.0, 0.5, 0.04, 0.01, 0.3)
        formula = AmericanOptionTreeEngine.price_european_black_scholes(*args, True)
        with mock.patch.object(AmericanOptionTreeEngine, "price_crr_tree", side_effect=AssertionError("欧式不该建树")):
            self.assertEqual(option_price(True, 100.0, 110.0, 0.5, 0.04, 0.01, 0.3, False, 100), formula)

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
        # 应已发布的第三季报照样列出；今后的只列到期前的
        self.assertEqual([(d["date"], d["status"]) for d in r["report_dates"]], [("2026-11-18", "overdue"), ("2027-02-24", "upcoming")])
        self.assertEqual(r["dates_note"], "")
        self.assertEqual(r["breakeven"]["note"], "股价要高于它才赚")
        self.assertEqual(r["doubts_title"], "估值可信度低，情景赚亏先当参考")
        self.assertEqual([(s["label"], s["payoff"]) for s in r["scenarios"]],
                         [("股价不变（现价）", -5.0), ("保守情景价", -5.0), ("中性情景价", 5.0), ("乐观情景价", 45.0)])
        self.assertEqual(r["scenarios"][-1]["multiple"], 9.0)
        self.assertEqual(len(r["chances"]), 2 + len(load_rules().convergence["paces"]))
        self.assertTrue(all(c["implied"] is not None and c["historical"] is not None for c in r["chances"]))
        self.assertTrue(all(c["implied_text"].endswith("%") for c in r["chances"]))
        self.assertIn("盈亏平衡价 $115.00，股价要涨 15.0%", r["summary"])
        self.assertIn("到期前有 1 次财报（年报约 2027-02-24）", r["summary"])
        self.assertTrue(any("前收盘基准 · 2026-12-11" in n for n in r["notes"]))
        self.assertTrue(any("第三季报约在 2026-11-18" in d for d in r["doubts"]))

    def test_touch_rows_per_pace(self):
        """到期前碰到中性情景价：按回到合理价的几种快慢各一行；拉得越快，机会越大。"""
        r = check()
        paces = load_rules().convergence["paces"]
        rows = r["chances"][2:]
        self.assertEqual([row["label"] for row in rows],
                         [f"到期前碰到中性情景价 $120.00（{p['label']}：{p['assumption']}）" for p in paces])
        for column in ("implied", "historical"):
            values = [row[column] for row in rows]
            self.assertEqual(values, sorted(values, reverse=True))
        self.assertTrue(any(n.startswith("“到期前碰到中性情景价”按回到合理价的几种快慢各算一行：乐观、悲观") for n in r["notes"]))

    def test_no_report_before_expiry_and_recent_date(self):
        short = check(expiry="2027-01-12")
        self.assertEqual(short["dates_note"], "到期前没有财报；到期后第一次是年报，约 2027-02-24")
        self.assertIn("到期前没有财报，下一次是年报", short["summary"])
        # 推算日刚过、可能已发布的不算到期前的验证点
        rows = conv.LAST_YEAR.items + (conv.ReportFiling("2025-12-10", "10-Q", "Q4"),)
        recent = check(reports=conv.ReportsFact(FactState.AVAILABLE, rows, "测试财报底账"))
        self.assertIn(("2026-12-09", "recent"), [(d["date"], d["status"]) for d in recent["report_dates"]])
        self.assertIn("到期前有 1 次财报（年报约 2027-02-24）", recent["summary"])
        self.assertIn("推算约在 2026-12-09，可能已发布", recent["summary"])

    def test_put_side(self):
        r = check(kind="put", strike=95.0, premium=4.0)
        self.assertEqual(r["breakeven"]["price"], 91.0)
        self.assertEqual(r["breakeven"]["note"], "股价要低于它才赚")
        self.assertIn("股价要跌 9.0%", r["summary"])
        self.assertTrue(r["chances"][0]["label"].startswith("到期时股价低于盈亏平衡价"))
        self.assertEqual(r["scenarios"][1]["payoff"], 11.0)  # 保守情景价 80：95 − 80 − 4

    def test_premium_below_intrinsic_still_reports_the_rest(self):
        r = check(strike=80.0, premium=10.0)  # 立即行权就值 20
        self.assertIsNone(r["volatility"]["implied"])
        self.assertIn("权利金低于立即行权的价值 $20.00", r["volatility"]["implied_note"])
        self.assertIsNone(r["chances"][0]["implied"])
        self.assertIsNone(r["chances"][0]["implied_text"])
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
        paying = check(dividend=DividendFact(FactState.AVAILABLE, quarter_per_share=0.75, quarter_end="2026-09-30"))
        self.assertTrue(any("最近一季（截至 2026-09-30）每股 0.75 的 4 倍折算，年股息率约 3.00%" in n for n in paying["notes"]))
        # 分红会压低认购的理论价：同样的权利金，反推出的波动更高
        self.assertGreater(paying["volatility"]["implied"], check()["volatility"]["implied"])
        stale = check(dividend=DividendFact(FactState.AVAILABLE, quarter_per_share=0.75, quarter_end="2024-12-31"))
        self.assertTrue(any("按已停止分红计算" in n for n in stale["notes"]))
        self.assertTrue(any("按不分红计算" in n for n in check()["notes"]))
        yearly = check(dividend=DividendFact(FactState.AVAILABLE, year_per_share=2.0, year_end="2025-12-31"))
        self.assertTrue(any("截至 2025-12-31 的财年每股 2（没有季度记录）" in n for n in yearly["notes"]))

    def test_year_figure_far_from_quarter_is_shown_not_hidden(self):
        # 拆股后季度已是新口径（0.42 的 4 倍），财年还是拆股前的 9.6：照常按季折算，另把财年口径写出来
        r = check(dividend=DividendFact(FactState.AVAILABLE, quarter_per_share=0.42, quarter_end="2026-09-30",
                                        year_per_share=9.6, year_end="2025-12-31"))
        self.assertTrue(any("年股息率约 1.68%" in n for n in r["notes"]))
        self.assertTrue(any("财年报的每股股息是 9.6（按它算年股息率约 9.60%）" in n for n in r["notes"]))
        close = check(dividend=DividendFact(FactState.AVAILABLE, quarter_per_share=0.53, quarter_end="2026-09-30",
                                            year_per_share=2.04, year_end="2025-12-31"))
        self.assertFalse(any("财年报的每股股息是" in n for n in close["notes"]))

    def test_absurd_dividend_yield_is_refused(self):
        with self.assertRaisesRegex(OptionCheckError, "高得不正常"):
            check(spot=1.0, dividend=DividendFact(FactState.AVAILABLE, quarter_per_share=0.75, quarter_end="2026-09-30"))

    def test_european_outside_us(self):
        identity = replace(trunk.make_pack().identity, market="JP", currency="JPY")
        r = check(identity=identity)
        self.assertTrue(r["model"].startswith("欧式"))
        self.assertIn("¥115.00", r["summary"])

    def test_deep_in_the_money_european_put_below_exercise_value_is_fair(self):
        # 欧式不能提前行权：利率为正时，深度价内认沽的合理价本来就低于立即行权的价值（150 − 100 = 50）
        identity = replace(trunk.make_pack().identity, market="JP", currency="JPY")
        expiry, years = "2028-11-12", 700 / 365
        premium = option_price(False, 100.0, 150.0, years, 0.04, 0.0, 0.2, False, RULES.option_check["tree_steps"])
        self.assertLess(premium, 50.0)
        r = check(kind="put", strike=150.0, expiry=expiry, premium=premium, identity=identity)
        self.assertEqual(r["volatility"]["implied_note"], "")
        self.assertAlmostEqual(r["volatility"]["implied"], 0.2, places=3)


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
        for key, value in (("tree_steps", 5000), ("volatility_bounds", [5.0, 0.01]), ("max_days", 0),
                           ("dividend_mismatch_ratio", 1.0), ("dividend_yield_max", 1.5)):
            broken = copy.deepcopy(raw)
            broken["option_check"][key] = value
            with self.assertRaises(ValueError):
                parse_rules(broken)

    def _dividend_facts(self, prefix: str):
        root = project_temp(self, prefix)
        (root / "universe").mkdir(parents=True)
        (root / "official_filings" / "sec").mkdir(parents=True)
        (root / "universe" / "sec_company_tickers.json").write_text(
            json.dumps({"0": {"cik_str": 7, "ticker": "DIVI", "title": "DIVI CORP"}}), encoding="utf-8")
        q = {"form": "10-Q", "fp": "Q2"}
        declared = [{"start": "2024-01-01", "end": "2024-12-31", "val": 1.8, "form": "10-K", "filed": "2025-02-10", "fp": "FY"},
                    {"start": "2026-04-01", "end": "2026-06-30", "val": 1.0, "filed": "2026-08-01", **q},
                    {"start": "2026-04-01", "end": "2026-06-30", "val": 0.5, "filed": "2026-11-01", **q},   # 新财报改写的往期口径
                    {"start": "2026-07-01", "end": "2026-09-30", "val": 0.55, "filed": "2026-11-01", **q},
                    {"start": "2026-01-01", "end": "2026-09-30", "val": 1.6, "filed": "2026-11-01", **q}]   # 年初至今，不算季度
        paid = [{"start": "2025-01-01", "end": "2025-12-31", "val": 2.0, "form": "10-K", "filed": "2026-02-10", "fp": "FY"},
                {"start": "2025-01-01", "end": "2025-12-31", "val": 9.9, "form": "10-K/A", "filed": "2026-03-01", "fp": "FY"},
                {"start": "2026-07-01", "end": "2026-09-30", "val": 0.6, "filed": "2026-11-01", **q}]    # 同期同次申报优先“宣派”
        facts = {"facts": {"us-gaap": {
            "CommonStockDividendsPerShareDeclared": {"units": {"USD/shares": declared}},
            "CommonStockDividendsPerShareCashPaid": {"units": {"USD/shares": paid}}}}}
        (root / "official_filings" / "sec" / "CIK0000000007.json").write_text(json.dumps(facts), encoding="utf-8")
        return fact_pack_builder._filing_facts(root, "DIVI")

    def test_reads_latest_quarter_and_year_dividend(self):
        with mock.patch.object(fact_pack_builder, "registered_us_split_terms", return_value=None):
            reports, dividend = self._dividend_facts("dividend-")
        self.assertEqual((dividend.state, dividend.quarter_per_share, dividend.quarter_end), (FactState.AVAILABLE, 0.55, "2026-09-30"))
        self.assertEqual((dividend.year_per_share, dividend.year_end, dividend.split_note), (2.0, "2025-12-31", ""))
        self.assertEqual([r.form for r in reports.items], ["10-K", "10-K", "10-Q", "10-Q"])  # 两次季报申报各算一次

    def test_registered_split_after_a_filing_is_converted(self):
        # 2026-10-15 起 2 拆 1：之前申报的财年数字换成拆股后口径，之后申报的季度数字本来就是新口径
        with mock.patch.object(fact_pack_builder, "registered_us_split_terms", return_value=(2.0, "2026-10-15", 1e12)):
            _, dividend = self._dividend_facts("dividend-split-")
        self.assertEqual(dividend.quarter_per_share, 0.55)
        self.assertTrue(math.isclose(dividend.year_per_share, 1.0))
        self.assertIn("2026-10-15 起 2 拆 1", dividend.split_note)


if __name__ == "__main__":
    unittest.main()
