# -*- coding: utf-8 -*-
"""个股分析主干回归：事实包 → 读数 → 结论。

全部用手工构造的事实包，不读行情、不读财报文件、不联网。
覆盖：规则表与代码一一对应、行业阈值只出一个判断、缺数据不顶替、人工整理财报不进入正式模型、
行情过期不判断价位、基金类产品不套企业模型、结论归并。
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.stock_analysis import (  # noqa: E402
    BalanceSnapshot, Bar, BarsFact, EventItem, EventsFact, FactPack, FactState, Identity, IndustryRef, QuoteFact, RateFact, ReadingState,
    StatementGrade, StatementsFact, ValuationFact, Verdict, analyze, load_rules, parse_rules,
)
from financial_core.engines.forensics_and_trailing_exit_engine import (  # noqa: E402
    BENEISH_PARTS, ForensicsAndTrailingExitEngine, beneish_m_score,
)
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine  # noqa: E402
from financial_core.stock_analysis.models import realized_volatility  # noqa: E402
from financial_core.stock_analysis.readings import RUNNERS, check_registry  # noqa: E402
from financial_core.stock_analysis.rules import RULES_PATH  # noqa: E402
from financial_reporting.stock_analysis.fact_pack_builder import _latest_balance, _valuation  # noqa: E402
from financial_reporting.stock_analysis.service import to_payload  # noqa: E402

CURRENT = {
    "revenue": 1000.0, "cost_of_revenue": 400.0, "gross_profit": 600.0, "operating_income": 300.0, "net_income": 250.0,
    "operating_cash_flow": 280.0, "free_cash_flow": 220.0, "total_assets": 2000.0, "stockholders_equity": 1200.0,
    "cash": 300.0, "total_debt": 200.0, "short_term_debt": 50.0, "long_term_debt": 150.0, "inventory": 137.0,
    "diluted_shares": 100.0, "depreciation": 40.0, "accounts_receivable": 150.0, "current_assets": 900.0,
    "current_liabilities": 400.0, "ppe_net": 500.0, "sga_expense": 100.0,
}
PRIOR = {
    "revenue": 900.0, "gross_profit": 530.0, "total_assets": 1800.0, "accounts_receivable": 135.0, "depreciation": 36.0,
    "sga_expense": 92.0, "current_assets": 800.0, "current_liabilities": 360.0, "ppe_net": 450.0, "total_debt": 190.0,
}
SEMIS = IndustryRef(mapped=True, industry_id="semiconductors", name="半导体", sector_name="信息技术",
                    gross_margin_range=(0.45, 0.65), inventory_healthy_days=95.0, inventory_warning_days=160.0,
                    customer_concentration_redline=0.25, rd_capitalization_max=0.05)


def trading_days(count: int, last: str = "2026-12-11") -> List[str]:
    """截至 last（含）的最近 count 个美股交易日，旧的在前。"""
    days, d = [], date.fromisoformat(last)
    while len(days) < count:
        if ExchangeCalendarEngine.is_trading_day("US", d):
            days.append(d.isoformat())
        d -= timedelta(days=1)
    return days[::-1]


def make_bars(count: int, step: float) -> BarsFact:
    """构造一段单边行情：step 为正是一路上涨，为负是一路下跌。日期是截至 2026-12-11 的真实美股交易日。"""
    start = 100.0 if step > 0 else 100.0 + abs(step) * count
    bars = tuple(Bar(day, p, p * 1.01, p * 0.99, p, 1000.0)
                 for day, p in ((day, start + step * i) for i, day in enumerate(trading_days(count))))
    return BarsFact(state=FactState.AVAILABLE, bars=bars, as_of="2026-12-11", source="测试日线")


def make_pack(**changes) -> FactPack:
    pack = FactPack(
        identity=Identity("TEST", "US", "USD", "测试公司", "TEST CORP", "Growth_Equity", True, True),
        quote=QuoteFact(FactState.AVAILABLE, price=100.0, as_of="2026-12-11", label="前收盘基准 · 2026-12-11", source="测试行情"),
        bars=make_bars(260, 0.5),
        statements=StatementsFact(FactState.AVAILABLE, StatementGrade.OFFICIAL, "2026-01-25", "测试年报", True, CURRENT, PRIOR),
        events=EventsFact(FactState.MISSING),
        risk_free=RateFact(0.04, "2026-12-11", "测试利率"),
        valuation=ValuationFact(FactState.AVAILABLE, low=80.0, base=120.0, high=160.0, discount_rate=0.1,
                                terminal_growth=0.025, implied_growth=0.08, as_of="2026-12-11", source="测试估值",
                                basis="最近四个季度（截至 2026-07-26）", period_end="2026-07-26", price=100.0,
                                free_cash_flow=900.0, net_debt=-100.0, shares=100.0, enterprise_value=11900.0, equity_value=12000.0),
        industry=SEMIS,
        generated_at="2026-12-13T00:00:00+00:00",
    )
    return replace(pack, **changes)


def filing(day: str, *disclosures) -> EventItem:
    """这家公司自己提交的一份监管申报。"""
    return EventItem("EVT", "8-K - TEST CORP", day, "美国证监会申报系统", "监管披露", "重要关注", "官方原文", kind_id="regulatory_filing",
                     counts_as_fact=True, own_filing=True, filing_form="8-K", disclosures=tuple(disclosures))


def with_events(*items: EventItem) -> FactPack:
    return make_pack(events=EventsFact(FactState.AVAILABLE, total=len(items), items=tuple(items), as_of=items[0].published_date))


def by_id(pack: FactPack):
    return {r.id: r for r in analyze(pack).readings}


class TestStockAnalysisTrunk(unittest.TestCase):

    def test_rules_match_code_and_bad_rules_fail_loudly(self):
        rules = load_rules()
        check_registry(rules)
        self.assertEqual({r.id for r in rules.readings}, set(RUNNERS))
        raw = json.loads(RULES_PATH.read_text(encoding="utf-8"))

        dropped = copy.deepcopy(raw)
        dropped["readings"] = [r for r in dropped["readings"] if r["id"] != "net_cash"]
        with self.assertRaises(ValueError):
            check_registry(parse_rules(dropped))
        for breaker in (
            lambda d: d["readings"][0].update(unit="元"),
            lambda d: d["readings"][0].update(group="不存在的分组"),
            lambda d: d["readings"][0].update(statements="MAYBE"),
            lambda d: d["readings"].append(dict(d["readings"][0])),
            lambda d: d["thresholds"].pop("cash_conversion_good"),
            lambda d: d["labels"]["verdicts"].pop("ALERT"),
            lambda d: d["credit_grades"]["SPECULATIVE_BB"].update(verdict="BAD"),
            lambda d: d.pop("version"),
        ):
            broken = copy.deepcopy(raw)
            breaker(broken)
            with self.assertRaises(ValueError):
                parse_rules(broken)

    def test_inventory_days_has_one_verdict_from_industry_profile(self):
        # 137 / 400 × 365 = 125 天：慢于行业健康线 95 天，未到预警线 160 天
        reading = by_id(make_pack())["industry_inventory_days"]
        self.assertAlmostEqual(reading.value, 125.0, places=0)
        self.assertIs(reading.verdict, Verdict.WATCH)
        self.assertIn("95", reading.reference)
        self.assertIn("160", reading.reference)

        def with_inventory(amount):
            return make_pack(statements=replace(make_pack().statements, current={**CURRENT, "inventory": amount}))

        self.assertIs(by_id(with_inventory(90.0))["industry_inventory_days"].verdict, Verdict.GOOD)
        self.assertIs(by_id(with_inventory(200.0))["industry_inventory_days"].verdict, Verdict.ALERT)
        # 没有存货数字：写明缺存货，不推断成“轻资产”
        lacking = by_id(with_inventory(None))["industry_inventory_days"]
        self.assertIs(lacking.state, ReadingState.MISSING_INPUT)
        self.assertEqual(lacking.missing, ("存货",))
        # 行业档案没有设存货周转线的轻存货行业：不适用
        light = make_pack(industry=replace(SEMIS, inventory_warning_days=0.0))
        self.assertIs(by_id(light)["industry_inventory_days"].state, ReadingState.NOT_APPLICABLE)

    def test_unmapped_industry_gets_no_industry_thresholds(self):
        readings = by_id(make_pack(industry=IndustryRef(mapped=False)))
        for rid in ("industry_gross_margin", "industry_inventory_days", "industry_customer_concentration"):
            self.assertIs(readings[rid].state, ReadingState.NOT_APPLICABLE)
        self.assertIs(readings["operating_margin"].state, ReadingState.COMPUTED)

    def test_unverified_statements_never_reach_formal_models(self):
        manual = replace(make_pack().statements, grade=StatementGrade.UNVERIFIED, prior={})
        result = analyze(make_pack(statements=manual, valuation=ValuationFact(FactState.MISSING, blocked_reason="官方财报")))
        readings = {r.id: r for r in result.readings}
        for rid in ("earnings_quality", "default_distance", "fair_value_range", "implied_growth"):
            self.assertIs(readings[rid].state, ReadingState.MISSING_INPUT, rid)
            self.assertIn("官方财报", readings[rid].missing[0])
        margin = readings["industry_gross_margin"]
        self.assertIs(margin.state, ReadingState.COMPUTED)
        self.assertIn("未与官方原件核对", margin.caveat)
        self.assertIn("官方财报原件（现有为人工整理稿）", result.conclusion.to_collect)
        # 被同一个原因挡住的读数在结论里并成一句
        merged = [line for line in result.conclusion.unknowns if "报表操纵风险筛查" in line]
        self.assertEqual(len(merged), 1)
        self.assertIn("违约安全距离", merged[0])
        self.assertTrue(any("财报未核对" in line for line in result.conclusion.strengths))

    def test_missing_items_are_named_instead_of_zero_filled(self):
        prior = {k: v for k, v in PRIOR.items() if k != "accounts_receivable"}
        reading = by_id(make_pack(statements=replace(make_pack().statements, prior=prior)))["earnings_quality"]
        self.assertIs(reading.state, ReadingState.MISSING_INPUT)
        self.assertIn("上一期应收账款", reading.missing)
        self.assertIsNone(reading.value)
        complete = by_id(make_pack())["earnings_quality"]
        self.assertIs(complete.state, ReadingState.COMPUTED)
        self.assertEqual(len(complete.detail["parts"]), 8)

    def test_stale_or_missing_quote_withholds_price_position(self):
        fresh = by_id(make_pack())["fair_value_range"]
        self.assertIs(fresh.verdict, Verdict.NEUTRAL)
        self.assertIs(by_id(make_pack(quote=replace(make_pack().quote, price=70.0)))["fair_value_range"].verdict, Verdict.GOOD)
        self.assertIs(by_id(make_pack(quote=replace(make_pack().quote, price=170.0)))["fair_value_range"].verdict, Verdict.WATCH)

        stale = by_id(make_pack(quote=replace(make_pack().quote, state=FactState.STALE)))
        self.assertIs(stale["fair_value_range"].state, ReadingState.COMPUTED)
        self.assertIs(stale["fair_value_range"].verdict, Verdict.NONE)
        self.assertIn("不判断现价所处位置", stale["fair_value_range"].caveat)
        self.assertIn("行情已过期", stale["default_distance"].caveat)

        gone = analyze(make_pack(quote=QuoteFact(FactState.MISSING, label="暂无行情")))
        readings = {r.id: r for r in gone.readings}
        self.assertIn("股价", readings["default_distance"].missing)
        self.assertIn("行情", gone.conclusion.to_collect)

    def test_default_distance_needs_real_debt_split(self):
        no_split = {**CURRENT, "short_term_debt": None}
        reading = by_id(make_pack(statements=replace(make_pack().statements, current=no_split)))["default_distance"]
        self.assertIs(reading.state, ReadingState.MISSING_INPUT)
        self.assertIn("短期有息负债", reading.missing)
        debt_free = {**CURRENT, "short_term_debt": 0.0, "long_term_debt": 0.0}
        self.assertIs(by_id(make_pack(statements=replace(make_pack().statements, current=debt_free)))["default_distance"].state,
                      ReadingState.NOT_APPLICABLE)
        self.assertIn("10 年期国债收益率", by_id(make_pack(risk_free=RateFact()))["default_distance"].missing)
        self.assertIs(by_id(make_pack())["default_distance"].state, ReadingState.COMPUTED)

    def test_manipulation_screen_follows_the_published_model(self):
        # 系数与警戒线按贝尼什 1999 年原文，逐项手算核对
        self.assertEqual({key: weight for key, _, weight, _ in BENEISH_PARTS},
                         {"dsri": 0.920, "gmi": 0.528, "aqi": 0.404, "sgi": 0.892, "depi": 0.115,
                          "sgai": -0.172, "tata": 4.679, "lvgi": -0.327})
        reading = by_id(make_pack())["earnings_quality"]
        parts = {p["label"]: p["value"] for p in reading.detail["parts"]}
        self.assertAlmostEqual(parts["应收账款相对收入的变化"], 1.0)                      # (150/1000) ÷ (135/900)
        self.assertAlmostEqual(parts["毛利率的变化"], (530 / 900) / (600 / 1000))
        self.assertAlmostEqual(parts["资产质量的变化"], (1 - 1400 / 2000) / (1 - 1250 / 1800))
        self.assertAlmostEqual(parts["收入增长"], 1000 / 900)
        self.assertAlmostEqual(parts["折旧率的变化"], (36 / 486) / (40 / 540))
        self.assertAlmostEqual(parts["销售与管理费用率的变化"], (100 / 1000) / (92 / 900))
        self.assertAlmostEqual(parts["利润中没有现金支撑的部分"], (250 - 280) / 2000)
        self.assertAlmostEqual(parts["杠杆的变化"], (600 / 2000) / (550 / 1800))
        self.assertAlmostEqual(reading.value, -2.4585, places=3)
        self.assertIs(reading.verdict, Verdict.GOOD)

        # 收入翻倍、应收账款涨得更快：分数越过警戒线，并点名最大推手
        hot = {**CURRENT, "revenue": 1800.0, "cost_of_revenue": 720.0, "gross_profit": 1080.0, "accounts_receivable": 600.0}
        flagged = by_id(make_pack(statements=replace(make_pack().statements, current=hot)))["earnings_quality"]
        self.assertGreater(flagged.value, -1.78)
        self.assertIs(flagged.verdict, Verdict.WATCH)
        self.assertIn("应收账款相对收入的变化", flagged.verdict_text)

        # 分母不是正数的比率不硬算
        no_receivables = {**PRIOR, "accounts_receivable": 0.0}
        blocked = by_id(make_pack(statements=replace(make_pack().statements, prior=no_receivables)))["earnings_quality"]
        self.assertIs(blocked.state, ReadingState.MISSING_INPUT)
        self.assertEqual(blocked.missing, ("大于零的上一期应收账款占收入的比例",))
        self.assertIsNone(beneish_m_score({**CURRENT, "long_term_debt": 200.0, "total_assets": 0.0},
                                          {**PRIOR, "cost_of_revenue": 370.0, "long_term_debt": 190.0}).score)

    def test_legacy_entry_shares_the_one_formula(self):
        # 旧页面、25 项指标、批量初筛走的旧入口与主干是同一套系数与分项；算不出来时报错而不是给出截断后的数
        cur = {"revenue": 1000.0, "cost_of_revenue": 400.0, "accounts_receivable": 150.0, "current_assets": 900.0, "ppe_net": 500.0,
               "total_assets": 2000.0, "depreciation": 40.0, "sga_expense": 100.0, "long_term_debt": 200.0,
               "current_liabilities": 400.0, "net_income": 220.0, "operating_cash_flow": 200.0}
        prev = {"revenue": 900.0, "cost_of_revenue": 370.0, "accounts_receivable": 135.0, "current_assets": 800.0, "ppe_net": 450.0,
                "total_assets": 1800.0, "depreciation": 36.0, "sga_expense": 92.0, "long_term_debt": 190.0, "current_liabilities": 360.0}
        legacy_names = {"revenue": "sales", "cost_of_revenue": "cogs", "accounts_receivable": "receivables",
                        "sga_expense": "sga", "operating_cash_flow": "cfo"}
        kwargs = {f"{period}_{legacy_names.get(key, key)}": value
                  for period, items in (("curr", cur), ("prev", prev)) for key, value in items.items()}
        engine = ForensicsAndTrailingExitEngine()
        legacy = engine.compute_beneish_m_score(**kwargs, curr_securities=0.0, prev_securities=0.0)
        direct = beneish_m_score(cur, prev)
        self.assertAlmostEqual(legacy.m_score, direct.score, places=3)
        self.assertAlmostEqual(legacy.metrics.tata, direct.parts["tata"], places=3)
        self.assertEqual(legacy.is_manipulation_suspect, direct.score > ForensicsAndTrailingExitEngine.CRITICAL_M_THRESHOLD)
        with self.assertRaises(ValueError):
            engine.compute_beneish_m_score(**{**kwargs, "prev_receivables": 0.0}, curr_securities=0.0, prev_securities=0.0)

    def test_realized_volatility(self):
        self.assertIsNone(realized_volatility([100.0] * 10, 60, 252))
        self.assertAlmostEqual(realized_volatility([100.0] * 61, 60, 252), 0.0)
        swing = [100.0 * (1.01 if i % 2 else 1.0) for i in range(61)]   # 每天涨跌约 1%
        self.assertAlmostEqual(realized_volatility(swing, 60, 252), 0.1593, places=3)

    def test_net_cash_takes_the_extracted_total_and_states_its_basis(self):
        # 合计由财报摘录统一得出，读数照用；合计完整时不加口径说明
        plain = by_id(make_pack())["net_cash"]
        self.assertAlmostEqual(plain.value, 100.0)
        self.assertEqual([i.label for i in plain.inputs], ["现金", "有息负债"])
        self.assertIn("只计现金及现金等价物", plain.caveat)
        # 财报单列短期投资时与现金一起抵减有息负债，输入明细里列出
        with_sti = make_pack(statements=replace(make_pack().statements,
                                                current={**make_pack().statements.current, "short_term_investments": 50.0}))
        sti_reading = by_id(with_sti)["net_cash"]
        self.assertAlmostEqual(sti_reading.value, 150.0)
        self.assertEqual([i.label for i in sti_reading.inputs], ["现金", "有息负债", "短期投资"])
        self.assertNotIn("只计现金", sti_reading.caveat or "")
        self.assertNotIn("偏低", plain.caveat)
        # 摘录说明合计只来自单项债务工具：读数照登记的说明写进使用限制
        partial = by_id(make_pack(statements=replace(make_pack().statements, debt_basis="SINGLE_INSTRUMENT")))["net_cash"]
        self.assertAlmostEqual(partial.value, 100.0)
        self.assertIn(load_rules().labels["debt_basis_notes"]["SINGLE_INSTRUMENT"], partial.caveat)

    def test_bank_skips_readings_that_assume_an_ordinary_company(self):
        bank = IndustryRef(mapped=True, industry_id="banks", name="银行", sector_name="金融")
        readings = by_id(make_pack(industry=bank))
        skipped = {rule.id for rule in load_rules().readings if rule.skip_financial}
        self.assertEqual(skipped, {"cash_conversion", "earnings_quality", "net_cash", "default_distance"})
        for rid in skipped:
            self.assertIs(readings[rid].state, ReadingState.NOT_APPLICABLE, rid)
            self.assertEqual(readings[rid].explanation, load_rules().labels["financial_not_applicable"])
        # 其余读数照常计算；非金融行业不受影响
        self.assertIs(readings["operating_margin"].state, ReadingState.COMPUTED)
        self.assertIs(by_id(make_pack())["net_cash"].state, ReadingState.COMPUTED)

    def test_company_without_debt_has_no_default_question(self):
        no_debt = {**CURRENT, "total_debt": 0.0, "short_term_debt": None, "long_term_debt": None}
        pack = make_pack(statements=replace(make_pack().statements, current=no_debt, debt_basis="NOT_REPORTED"))
        readings = by_id(pack)
        self.assertIs(readings["default_distance"].state, ReadingState.NOT_APPLICABLE)
        self.assertIn(load_rules().labels["debt_basis_notes"]["NOT_REPORTED"], readings["net_cash"].caveat)

    def test_position_readings_use_the_latest_balance_sheet_without_mixing_dates(self):
        # 年报之后有季报：净现金与违约安全距离用季度末的数，并写明日期
        quarter = BalanceSnapshot("2026-07-26", "测试季报", {"cash": 250.0, "total_debt": 400.0, "short_term_debt": 100.0,
                                                          "long_term_debt": 300.0, "diluted_shares": 98.0})
        readings = by_id(make_pack(statements=replace(make_pack().statements, latest=quarter)))
        self.assertAlmostEqual(readings["net_cash"].value, -150.0)
        self.assertEqual({(i.label, i.as_of) for i in readings["net_cash"].inputs}, {("现金", "2026-07-26"), ("有息负债", "2026-07-26")})
        self.assertEqual(readings["net_cash"].as_of, "2026-07-26")
        dated = {i.label: i.as_of for i in readings["default_distance"].inputs}
        self.assertEqual((dated["短期有息负债"], dated["长期有息负债"], dated["稀释后股数"]), ("2026-07-26",) * 3)
        # 季报只取到现金、没取到有息负债：两项都退回年报，不拿季度末的现金去减年报的负债
        cash_only = BalanceSnapshot("2026-07-26", "测试季报", {"cash": 250.0})
        mixed = by_id(make_pack(statements=replace(make_pack().statements, latest=cash_only)))["net_cash"]
        self.assertAlmostEqual(mixed.value, 100.0)
        self.assertEqual({i.as_of for i in mixed.inputs}, {"2026-01-25"})
        # 季度末已无有息负债：违约安全距离不适用
        repaid = BalanceSnapshot("2026-07-26", "测试季报", {"cash": 250.0, "total_debt": 0.0}, "NOT_REPORTED")
        self.assertIs(by_id(make_pack(statements=replace(make_pack().statements, latest=repaid)))["default_distance"].state,
                      ReadingState.NOT_APPLICABLE)

    def test_valuation_readings_take_every_figure_from_the_one_valuation(self):
        readings = by_id(make_pack())
        fair = {i.label: (i.value, i.as_of) for i in readings["fair_value_range"].inputs}
        self.assertEqual(fair["净负债（负数为净现金）"], (-100.0, "2026-07-26"))
        self.assertEqual(fair["企业价值（中性情景）"][0] - fair["净负债（负数为净现金）"][0], fair["股权价值（中性情景）"][0])
        self.assertIn("最近四个季度", readings["fair_value_range"].explanation)
        noted = replace(make_pack().valuation, implied_growth_note="介于保守与中性情景之间")
        growth = by_id(make_pack(valuation=noted))["implied_growth"]
        self.assertAlmostEqual(growth.value, 0.08)
        self.assertEqual(growth.verdict_text, "介于保守与中性情景之间")
        self.assertEqual({i.label for i in growth.inputs} >= {"股价", "折现率", "净负债（负数为净现金）", "稀释后股数"}, True)
        # 估值模块没有解出隐含增速：照它给的原因写明，不另行反推
        unsolved = replace(make_pack().valuation, implied_growth=None, implied_growth_note="现价要求的增速超出测算范围")
        blocked = by_id(make_pack(valuation=unsolved))["implied_growth"]
        self.assertIs(blocked.state, ReadingState.MISSING_INPUT)
        self.assertEqual(blocked.missing, ("现价要求的增速超出测算范围",))

    def test_share_count_is_not_shown_as_money(self):
        units = {i.label: i.unit for i in by_id(make_pack())["default_distance"].inputs}
        self.assertEqual(units["稀释后股数"], "shares")
        self.assertEqual(units["短期有息负债"], "money")

    def test_trend_structure_from_bars_only(self):
        up = by_id(make_pack())["trend_structure"]
        self.assertEqual(up.value, 7.0)
        self.assertIs(up.verdict, Verdict.GOOD)
        labels = [c["label"] for c in up.detail["checks"]]
        self.assertIn("股价比一年最低点高出 30% 以上", labels)
        self.assertIn("股价比一年最高点低不超过 25%", labels)
        down = by_id(make_pack(bars=make_bars(260, -0.5)))["trend_structure"]
        self.assertIs(down.verdict, Verdict.ALERT)
        self.assertLess(down.value, 7.0)
        short = by_id(make_pack(bars=make_bars(100, 0.5)))["trend_structure"]
        self.assertIs(short.state, ReadingState.MISSING_INPUT)
        stale = by_id(make_pack(bars=replace(make_bars(260, 0.5), state=FactState.STALE)))["trend_structure"]
        self.assertIn("已过期", stale.caveat)
        none = analyze(make_pack(bars=BarsFact(FactState.MISSING)))
        self.assertIs({r.id: r for r in none.readings}["volatility"].state, ReadingState.MISSING_INPUT)
        self.assertIn("过去一年的日线", none.conclusion.to_collect)

    def test_only_own_regulatory_filings_drive_the_disclosure_reading(self):
        # 没有这家公司的申报：不下判断，并把缺口列入待补清单
        result = analyze(make_pack())
        reading = {r.id: r for r in result.readings}["recent_disclosures"]
        self.assertEqual((reading.state, reading.verdict), (ReadingState.MISSING_INPUT, Verdict.NONE))
        self.assertIn("近 90 天这家公司的申报记录", result.conclusion.to_collect)

        # 公司博客再多也不算申报；别家公司的申报、90 天以前的申报也不算
        blog = EventItem("B", "新品发布", "2026-12-10", "测试公司官方博客", "公司自家发布", "常规资讯", "公司自家发布",
                         kind_id="issuer_statement")
        other = replace(filing("2026-12-09", ("公司破产重组或司法接管", "alert")), own_filing=False)
        old = filing("2026-08-01", ("公司破产重组或司法接管", "alert"))
        self.assertEqual(by_id(with_events(blog, other, old))["recent_disclosures"].state, ReadingState.MISSING_INPUT)

        # 例行事项：中性；出现需关注、要立即核对的事项：各出一个判断，取最重的
        routine = filing("2026-12-01", ("季度经营业绩与财务状况披露 (财报发布)", "neutral"))
        calm = by_id(with_events(blog, routine))["recent_disclosures"]
        self.assertEqual((calm.value, calm.verdict, calm.as_of), (1.0, Verdict.NEUTRAL, "2026-12-01"))
        watch = filing("2026-11-20", ("独立审计师/会计师事务所聘任变更", "watch"))
        self.assertEqual(by_id(with_events(routine, watch))["recent_disclosures"].verdict, Verdict.WATCH)
        alert = filing("2026-11-10", ("前期财务报表重述不可信警示 (重大会计差错)", "alert"))
        result = analyze(with_events(routine, watch, alert))
        worst = {r.id: r for r in result.readings}["recent_disclosures"]
        self.assertEqual((worst.value, worst.verdict), (3.0, Verdict.ALERT))
        self.assertIn("前期财务报表重述不可信警示", worst.verdict_text)
        self.assertNotIn("聘任变更", worst.verdict_text)
        self.assertEqual(len(worst.detail["filings"]), 3)
        self.assertTrue(any(line.startswith("近期申报事项：") and "3 份" in line for line in result.conclusion.concerns))

    def test_fund_like_instrument_skips_company_models(self):
        fund = make_pack(identity=replace(make_pack().identity, asset_class="Broad_Or_Sector_ETF", is_company=False),
                         statements=StatementsFact(FactState.MISSING), industry=IndustryRef(mapped=False),
                         valuation=ValuationFact(FactState.MISSING))
        result = analyze(fund)
        readings = {r.id: r for r in result.readings}
        for rule in load_rules().readings:
            expected = ReadingState.NOT_APPLICABLE if rule.company_only else ReadingState.COMPUTED
            self.assertIs(readings[rule.id].state, expected, rule.id)
        self.assertNotIn("官方财报", result.conclusion.to_collect)

    def test_unknown_ticker_gets_no_readings(self):
        unknown = make_pack(identity=replace(make_pack().identity, known=False))
        result = analyze(unknown)
        self.assertTrue(all(r.state is ReadingState.NOT_APPLICABLE for r in result.readings))
        self.assertEqual(result.conclusion.to_collect, ())

    def test_payload_carries_labels_and_dates_for_the_page(self):
        rules = load_rules()
        payload = to_payload(analyze(make_pack(), rules), rules)
        self.assertEqual([f["id"] for f in payload["facts"]], ["quote", "bars", "statements", "events"])
        self.assertEqual(payload["facts"][0]["state_label"], "有")
        self.assertEqual(payload["facts"][3]["state_label"], "缺")
        self.assertEqual([g["id"] for g in payload["groups"]], [g["id"] for g in rules.groups])
        self.assertEqual(sum(len(g["readings"]) for g in payload["groups"]), len(rules.readings))
        first = payload["groups"][0]["readings"][0]
        self.assertEqual(first["state_label"], "已计算")
        self.assertIn(first["verdict_label"], rules.labels["verdicts"].values())
        self.assertEqual(first["as_of"], "2026-01-25")
        json.dumps(payload, ensure_ascii=False)  # 必须能直接序列化给页面

        manual = replace(make_pack().statements, grade=StatementGrade.UNVERIFIED)
        row = to_payload(analyze(make_pack(statements=manual), rules), rules)["facts"][2]
        self.assertEqual(row["state_label"], "未核对")
        self.assertIn("未与官方原件核对", row["text"])



class TestFactPackAdapters(unittest.TestCase):
    """取数适配：季度末时点数只收确实取到的科目；估值的每个数字都来自估值模块的同一份结果。"""

    def test_latest_balance_keeps_only_items_taken_at_quarter_end(self):
        nf = SimpleNamespace(adr_currency_blocked=None, period_end="2026-07-26", cash=250.0,
                             diluted_shares=98.0, total_debt=400.0, short_term_debt=100.0, long_term_debt=300.0,
                             normalized_table={"total_debt_basis": "CURRENT_PLUS_NONCURRENT"})
        partial = _latest_balance({"quarter_end_items": ["cash", "shares"]}, lambda table: nf)
        self.assertEqual((dict(partial.items), partial.debt_basis), ({"cash": 250.0, "diluted_shares": 98.0}, ""))
        full = _latest_balance({"quarter_end_items": ["cash", "total_debt", "shares"],
                                "quarter_source": "SEC EDGAR 10-Q (accn: 0001-26-000075) 季度末资产负债表"}, lambda table: nf)
        self.assertEqual(full.source, "美国证监会 10-Q 季报（文件编号 0001-26-000075） 季度末资产负债表")
        self.assertEqual(set(full.items), {"cash", "diluted_shares", "total_debt", "short_term_debt", "long_term_debt"})
        self.assertEqual((full.period_end, full.debt_basis), ("2026-07-26", "CURRENT_PLUS_NONCURRENT"))
        self.assertIsNone(_latest_balance(None, lambda table: nf))
        self.assertIsNone(_latest_balance({"quarter_end_items": []}, lambda table: nf))

    def test_valuation_fact_reads_one_result(self):
        scenario = lambda value: {"value_per_share": value}  # noqa: E731
        result = {
            "valuation_mode": "DCF", "quote_timestamp": "2026-12-11T21:00:00Z", "valuation_diagnostics": ["测试说明"],
            "underlying_facts": {"financial_basis_label": "最近四个季度（截至 2026-07-26）", "period_end": "2026-07-26",
                                 "free_cash_flow": 900.0, "net_debt": -100.0, "diluted_shares": 100.0},
            "valuation_corridor": {
                "conservative_floor": scenario(80.0), "optimistic_target": scenario(160.0), "current_price": 100.0,
                "base_fair_value": {**scenario(120.0), "equity_value": 12000.0, "enterprise_value": 11900.0, "discount_rate_pct": 10.0,
                                    "terminal_growth_pct": 2.5, "growth_rates_pct": [8.0], "forecast": [{"year": 1, "cash_flow": 972.0}]},
                "market_implied_growth": {"cash_flow_growth_5y_pct": 8.0, "solve_status": "SOLVED", "text": "测试"},
            },
        }
        svc = SimpleNamespace(resolve_display_valuation=lambda ticker, **kw: (result, None, {"kind": "SNAPSHOT"}))
        fact = _valuation(svc, "TEST", "US", {}, "2026-12-11T21:00:00Z")
        self.assertEqual((fact.low, fact.base, fact.high, fact.price), (80.0, 120.0, 160.0, 100.0))
        self.assertEqual((fact.net_debt, fact.shares, fact.enterprise_value, fact.equity_value), (-100.0, 100.0, 11900.0, 12000.0))
        self.assertAlmostEqual(fact.implied_growth, 0.08)
        self.assertEqual((fact.basis, fact.period_end, fact.source), ("最近四个季度（截至 2026-07-26）", "2026-07-26", "当日收盘后分析快照"))
        # 估值模块没有解出隐含增速：带回它的说明
        result["valuation_corridor"]["market_implied_growth"] = {"cash_flow_growth_5y_pct": None, "text": "现价要求的增速超出测算范围"}
        unsolved = _valuation(svc, "TEST", "US", {}, "2026-12-11T21:00:00Z")
        self.assertEqual((unsolved.implied_growth, unsolved.implied_growth_note), (None, "现价要求的增速超出测算范围"))
        # 没有可用估值：写明原因
        none = SimpleNamespace(resolve_display_valuation=lambda ticker, **kw: (None, "等待通过时效核验的行情，暂缓自动估值", {"kind": "LIVE"}))
        self.assertEqual(_valuation(none, "TEST", "US", {}, None).blocked_reason, "等待通过时效核验的行情，暂缓自动估值")


if __name__ == "__main__":
    unittest.main()
