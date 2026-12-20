# -*- coding: utf-8 -*-
"""个股分析的各项读数：行业方法与数学分析。

每项读数是一个函数，输入事实包，输出一条 Reading（数值、唯一判断、用到的输入）。
规则表里登记了哪些读数，这里就必须有同名函数，反之亦然（见 check_registry）。
共用准入（是否经营性公司、财报可信等级）由 pipeline 先行处理，函数内只管自己的输入是否齐全。
行业阈值只来自事实包里的行业档案；通用阈值只来自规则表。
"""

from __future__ import annotations

from datetime import date, timedelta
import math
from statistics import fmean
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from ..engines._sepa_contracts import SepaAdaptiveParams
from ..engines.forensics_and_trailing_exit_engine import BENEISH_PARTS, BENEISH_WARNING_LINE, beneish_m_score
from ..engines.merton_default_engine import MertonStructuralDefaultEngine
from .contracts import FactPack, FactState, InputUsed, Reading, ReadingState, ReportsFact, StatementGrade, Verdict
from .models import days_to_reach, realized_volatility, touch_chance
from .rules import ReadingRule, RuleBook

Runner = Callable[[FactPack, ReadingRule, RuleBook], Reading]
RUNNERS: Dict[str, Runner] = {}

UNVERIFIED_CAVEAT = "依据人工整理的财报，未与官方原件核对，仅供参考"
ITEM_UNITS = {"diluted_shares": "shares"}  # 其余财报科目都是金额
STALE_QUOTE_CAVEAT = "行情已过期，按过期价格计算"


def register(reading_id: str) -> Callable[[Runner], Runner]:
    def wrap(fn: Runner) -> Runner:
        RUNNERS[reading_id] = fn
        return fn
    return wrap


def check_registry(rules: RuleBook) -> None:
    """规则表与计算函数必须一一对应；对不上直接报错。"""
    configured, coded = {r.id for r in rules.readings}, set(RUNNERS)
    if configured != coded:
        raise ValueError(
            f"读数规则与计算函数不一致：规则表多出 {sorted(configured - coded)}，代码多出 {sorted(coded - configured)}"
        )


# ---------------------------------------------------------------- 结果构造

def percent(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


def _statement_caveat(pack: FactPack, rule: ReadingRule) -> str:
    return UNVERIFIED_CAVEAT if rule.statements != "NONE" and pack.statements.grade is StatementGrade.UNVERIFIED else ""


def computed(pack: FactPack, rule: ReadingRule, value: float, verdict: Verdict, verdict_text: str, *,
             explanation: str = "", reference: str = "", as_of: Optional[str] = None,
             inputs: Sequence[InputUsed] = (), caveats: Sequence[str] = (), detail: Optional[dict] = None) -> Reading:
    notes = [c for c in (*caveats, _statement_caveat(pack, rule)) if c]
    return Reading(
        id=rule.id, group=rule.group, label=rule.label, unit=rule.unit, state=ReadingState.COMPUTED,
        value=value, verdict=verdict, verdict_text=verdict_text, explanation=explanation, reference=reference,
        caveat="；".join(notes), as_of=as_of if as_of is not None else pack.statements.period_end,
        inputs=tuple(inputs), detail=detail or {},
    )


def missing(rule: ReadingRule, items: Sequence[str], *, reference: str = "", explanation: str = "") -> Reading:
    return Reading(id=rule.id, group=rule.group, label=rule.label, unit=rule.unit, state=ReadingState.MISSING_INPUT,
                   missing=tuple(items), reference=reference, explanation=explanation)


def not_applicable(rule: ReadingRule, reason: str) -> Reading:
    return Reading(id=rule.id, group=rule.group, label=rule.label, unit=rule.unit,
                   state=ReadingState.NOT_APPLICABLE, explanation=reason)


def _take(pack: FactPack, rules: RuleBook, keys: Sequence[str], prior: Sequence[str] = ()
          ) -> Tuple[Dict[str, float], Dict[str, float], List[str], List[InputUsed]]:
    """取财报科目：返回（本期值、上期值、缺的科目中文名、已取到的输入明细）。"""
    st = pack.statements
    cur: Dict[str, float] = {}
    prev: Dict[str, float] = {}
    lacking: List[str] = []
    used: List[InputUsed] = []
    for key in keys:
        value = st.current.get(key)
        if value is None:
            lacking.append(rules.statement_items[key])
        else:
            cur[key] = float(value)
            used.append(InputUsed(rules.statement_items[key], float(value), ITEM_UNITS.get(key, "money"), st.period_end, st.source))
    for key in prior:
        value = st.prior.get(key)
        if value is None:
            lacking.append(f"上一期{rules.statement_items[key]}")
        else:
            prev[key] = float(value)
            used.append(InputUsed(f"上一期{rules.statement_items[key]}", float(value), "money", None, st.source))
    return cur, prev, lacking, used


def _cost_of_revenue(values: Dict[str, Optional[float]]) -> Optional[float]:
    """营业成本：财报直接给出时用原值，否则用收入减毛利；两者都没有就是缺。"""
    cost = values.get("cost_of_revenue")
    if cost is not None:
        return float(cost)
    revenue, gross = values.get("revenue"), values.get("gross_profit")
    return float(revenue) - float(gross) if revenue is not None and gross is not None else None


# ---------------------------------------------------------------- 行业方法

@register("industry_gross_margin")
def industry_gross_margin(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    ind = pack.industry
    if not ind.mapped or ind.gross_margin_range is None:
        return not_applicable(rule, "这家公司还没有归入具体行业，没有可对照的行业毛利率区间")
    if ind.gross_margin_not_applicable_reason:
        return not_applicable(rule, f"本行业不比毛利率：{ind.gross_margin_not_applicable_reason}")
    low, high = ind.gross_margin_range
    reference = f"{ind.name}典型毛利率 {percent(low, 0)}～{percent(high, 0)}"
    cur, _, lacking, used = _take(pack, rules, ("revenue", "gross_profit"))
    if lacking or cur["revenue"] <= 0:
        return missing(rule, lacking or ["大于零的营业收入"], reference=reference)
    margin = cur["gross_profit"] / cur["revenue"]
    if margin > high:
        verdict, text = Verdict.GOOD, "高于行业典型区间"
    elif margin >= low:
        verdict, text = Verdict.NEUTRAL, "处于行业典型区间"
    else:
        verdict, text = Verdict.WATCH, "低于行业典型区间"
    return computed(pack, rule, margin, verdict, text, reference=reference, inputs=used,
                    explanation="毛利除以营业收入，对照行业档案里的典型区间")


@register("industry_inventory_days")
def industry_inventory_days(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    ind = pack.industry
    if not ind.mapped or ind.inventory_healthy_days is None or ind.inventory_warning_days is None:
        return not_applicable(rule, "这家公司还没有归入具体行业，没有可对照的行业存货周转线")
    if ind.inventory_warning_days <= 0:
        return not_applicable(rule, f"{ind.name}以轻存货业务为主，行业档案没有设存货周转线")
    healthy, warning = ind.inventory_healthy_days, ind.inventory_warning_days
    reference = f"{ind.name}健康线 {healthy:.0f} 天，预警线 {warning:.0f} 天"
    cur, _, lacking, used = _take(pack, rules, ("inventory",))
    cost = _cost_of_revenue(pack.statements.current)
    if cost is None:
        lacking.append(rules.statement_items["cost_of_revenue"])
    if lacking or cost is None or cost <= 0:
        return missing(rule, lacking or ["大于零的营业成本"], reference=reference)
    days = cur["inventory"] / cost * 365.0
    if days <= healthy:
        verdict, text = Verdict.GOOD, "周转快于行业健康线"
    elif days <= warning:
        verdict, text = Verdict.WATCH, "慢于行业健康线，未到预警线"
    else:
        verdict, text = Verdict.ALERT, "超过行业预警线，需防滞销与跌价"
    used.append(InputUsed(rules.statement_items["cost_of_revenue"], cost, "money", pack.statements.period_end, pack.statements.source))
    return computed(pack, rule, days, verdict, text, reference=reference, inputs=used,
                    explanation="存货除以营业成本再乘 365 天，对照行业档案里的健康线与预警线")


def _industry_redline(pack: FactPack, rule: ReadingRule, redline: Optional[float], need: str, what: str) -> Reading:
    """行业档案设了红线、但现有数据源没有这项披露的检查项：如实列为缺输入。"""
    ind = pack.industry
    if not ind.mapped or not redline or redline <= 0:
        return not_applicable(rule, "这家公司还没有归入具体行业，或行业档案没有设这条红线")
    return missing(rule, [need], reference=f"{ind.name}红线 {percent(redline, 0)}", explanation=what)


@register("industry_customer_concentration")
def industry_customer_concentration(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    return _industry_redline(pack, rule, pack.industry.customer_concentration_redline,
                             "第一大客户收入占比（年报附注）", "行业方法要求核对对单一大客户的依赖程度")


@register("industry_rd_capitalization")
def industry_rd_capitalization(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    return _industry_redline(pack, rule, pack.industry.rd_capitalization_max,
                             "研发支出资本化金额（年报附注）", "行业方法要求核对是否把研发费用挪进资产来抬高利润")


# ---------------------------------------------------------------- 经营与财务质量

@register("revenue_growth")
def revenue_growth(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    cur, prev, lacking, used = _take(pack, rules, ("revenue",), ("revenue",))
    if lacking or prev["revenue"] <= 0:
        return missing(rule, lacking or ["大于零的上一期营业收入"])
    growth = cur["revenue"] / prev["revenue"] - 1.0
    verdict, text = (Verdict.WATCH, "收入比上一期少") if growth < 0 else (Verdict.NEUTRAL, "收入比上一期多")
    return computed(pack, rule, growth, verdict, text, inputs=used, explanation="本期营业收入除以上一期再减一")


@register("operating_margin")
def operating_margin(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    cur, _, lacking, used = _take(pack, rules, ("revenue", "operating_income"))
    if lacking or cur["revenue"] <= 0:
        return missing(rule, lacking or ["大于零的营业收入"])
    margin = cur["operating_income"] / cur["revenue"]
    verdict, text = (Verdict.ALERT, "主营业务亏损") if margin < 0 else (Verdict.NONE, "")
    return computed(pack, rule, margin, verdict, text, inputs=used, explanation="营业利润除以营业收入")


@register("return_on_equity")
def return_on_equity(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    cur, _, lacking, used = _take(pack, rules, ("net_income", "stockholders_equity"))
    if lacking:
        return missing(rule, lacking)
    if cur["stockholders_equity"] <= 0:
        return not_applicable(rule, "股东权益不是正数，收益率没有意义")
    roe = cur["net_income"] / cur["stockholders_equity"]
    verdict, text = (Verdict.WATCH, "当期亏损") if roe < 0 else (Verdict.NONE, "")
    return computed(pack, rule, roe, verdict, text, inputs=used, explanation="净利润除以期末股东权益")


@register("cash_conversion")
def cash_conversion(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    cur, _, lacking, used = _take(pack, rules, ("free_cash_flow", "net_income"))
    if lacking:
        return missing(rule, lacking)
    if cur["net_income"] <= 0:
        return not_applicable(rule, "当期净利润不是正数，现金含量没有意义")
    ratio = cur["free_cash_flow"] / cur["net_income"]
    good, watch = rules.thresholds["cash_conversion_good"], rules.thresholds["cash_conversion_watch"]
    if ratio >= good:
        verdict, text = Verdict.GOOD, "利润基本都变成了现金"
    elif ratio >= watch:
        verdict, text = Verdict.NEUTRAL, "部分利润还没变成现金"
    else:
        verdict, text = Verdict.WATCH, "利润的现金含量偏低"
    return computed(pack, rule, ratio, verdict, text, inputs=used,
                    reference=f"高于 {percent(good, 0)} 为好，低于 {percent(watch, 0)} 需关注",
                    explanation="自由现金流除以净利润")


_BENEISH_CURRENT = ("revenue", "accounts_receivable", "current_assets", "ppe_net", "total_assets", "depreciation",
                    "sga_expense", "total_debt", "current_liabilities", "net_income", "operating_cash_flow")
_BENEISH_PRIOR = ("revenue", "accounts_receivable", "current_assets", "ppe_net", "total_assets", "depreciation",
                  "sga_expense", "total_debt", "current_liabilities")
@register("earnings_quality")
def earnings_quality(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    cur, prev, lacking, used = _take(pack, rules, _BENEISH_CURRENT, _BENEISH_PRIOR)
    cost_now, cost_before = _cost_of_revenue(pack.statements.current), _cost_of_revenue(pack.statements.prior)
    if cost_now is None:
        lacking.append(rules.statement_items["cost_of_revenue"])
    if cost_before is None:
        lacking.append(f"上一期{rules.statement_items['cost_of_revenue']}")
    if lacking or cost_now is None or cost_before is None:
        return missing(rule, lacking, explanation="这项筛查要用连续两期的十二个科目，任何一项缺失都不计算")
    # 杠杆分项按原文用“长期负债 + 流动负债”；财报摘录里两期可比的只有有息负债合计，两期都用它
    result = beneish_m_score({**cur, "cost_of_revenue": cost_now, "long_term_debt": cur["total_debt"]},
                             {**prev, "cost_of_revenue": cost_before, "long_term_debt": prev["total_debt"]})
    if result.score is None:
        return missing(rule, [f"大于零的{name}" for name in result.undefined],
                       explanation="分母不是正数的比率无法计算，这项筛查不出分数")
    reference = f"警戒线 {BENEISH_WARNING_LINE:.2f}，分数越低越安全"
    explanation = "用连续两期财报的八个比率合成一个分数（贝尼什模型），筛查虚增收入或利润的常见手法"
    if result.score <= BENEISH_WARNING_LINE:
        verdict, text = Verdict.GOOD, "未见操纵报表的迹象"
    else:
        verdict, text = Verdict.WATCH, f"分数高于警戒线，最大推手是“{result.largest_push()}”，需人工复核"
        explanation += "；收入高速增长的公司容易触发这项筛查，触发不等于造假"
    return computed(pack, rule, result.score, verdict, text, reference=reference, explanation=explanation, inputs=used,
                    detail={"parts": [{"label": name, "value": result.parts[key]} for key, name, _, _ in BENEISH_PARTS]})


# ---------------------------------------------------------------- 偿债与风险

def _position(pack: FactPack, rules: RuleBook, keys: Sequence[str]) -> Tuple[Dict[str, float], List[str], List[InputUsed], str]:
    """取资产负债表时点科目：返回（数值、缺的科目中文名、输入明细、有息负债合计的得出方式）。

    年报之后有更新的季报、且这几个科目在季度末都取到了，就用季度末的数；否则全部用年报的数。两个日期的数不混用。
    """
    st = pack.statements
    snap = st.latest
    if snap is not None and all(key in snap.items for key in keys):
        values = {key: snap.items[key] for key in keys}
        used = [InputUsed(rules.statement_items[key], values[key], ITEM_UNITS.get(key, "money"), snap.period_end, snap.source) for key in keys]
        return values, [], used, snap.debt_basis
    cur, _, lacking, used = _take(pack, rules, keys)
    return cur, lacking, used, st.debt_basis


@register("net_cash")
def net_cash(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    cur, lacking, used, debt_basis = _position(pack, rules, ("cash", "total_debt"))
    if lacking:
        return missing(rule, lacking)
    # 短期投资取自与现金同一期的报表（季末数齐全时用季末，否则用年报），取不到就只计现金并写明
    snap = pack.statements.latest
    same_period = snap.items if (snap is not None and all(k in snap.items for k in ("cash", "total_debt"))) else pack.statements.current
    sti = same_period.get("short_term_investments")
    liquid = cur["cash"]
    if sti is not None:
        liquid += float(sti)
        used.append(InputUsed(rules.statement_items["short_term_investments"], float(sti), "money", used[0].as_of, used[0].source))
    # 合计的口径在财报摘录处统一得出；合计可能不完整时，摘录会给出得出方式，这里照登记的说明写明
    caveats = ["" if sti is not None else "财报未单列短期投资，只计现金及现金等价物",
               rules.labels["debt_basis_notes"].get(debt_basis, "")]
    value = liquid - cur["total_debt"]
    verdict, text = (Verdict.GOOD, "账上现金多于有息负债") if value >= 0 else (Verdict.NEUTRAL, "有息负债多于账上现金")
    return computed(pack, rule, value, verdict, text, inputs=used, caveats=caveats, as_of=used[0].as_of,
                    explanation="现金及现金等价物加短期投资，减有息负债，取最近一期资产负债表")


@register("recent_disclosures")
def recent_disclosures(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    """近期申报事项：只看这家公司自己提交的监管申报，按披露事项登记的看法归类。"""
    days = int(rules.thresholds["disclosure_lookback_days"])
    today = date.fromisoformat(pack.generated_at[:10])
    own = [e for e in pack.events.items
           if e.own_filing and e.published_date and 0 <= (today - date.fromisoformat(e.published_date)).days <= days]
    if not own:
        return missing(rule, [f"近 {days} 天这家公司的申报记录"],
                       explanation="事件库收的是监管机构发布的最新申报流；没有收到这家公司的申报时不下判断")
    stances = rules.labels["disclosure_stances"]
    named = {stance: sorted({name for e in own for name, s in e.disclosures if s == stance}) for stance in ("alert", "watch")}
    if named["alert"]:
        verdict, text = Verdict.ALERT, f"申报里有{stances['alert']}的事项：{'、'.join(named['alert'])}"
    elif named["watch"]:
        verdict, text = Verdict.WATCH, f"申报里有{stances['watch']}的事项：{'、'.join(named['watch'])}"
    else:
        verdict, text = Verdict.NEUTRAL, f"近 {days} 天的申报都是{stances['neutral']}"
    filings = [{"date": e.published_date, "form": e.filing_form, "title": e.title, "url": e.url,
                "items": [{"name": name, "stance": s, "stance_label": stances[s]} for name, s in e.disclosures]} for e in own]
    return computed(pack, rule, float(len(own)), verdict, text,
                    explanation=f"统计近 {days} 天这家公司自己提交的监管申报，逐份看披露了哪些事项",
                    reference="每类披露事项的看法登记在消息来源登记表里；公司博客与媒体报道不计入",
                    as_of=own[0].published_date, detail={"filings": filings})


def _bars_caveat(pack: FactPack) -> str:
    return f"日线只到 {pack.bars.as_of}，已过期" if pack.bars.state is FactState.STALE else ""


def _volatility_of(pack: FactPack, rules: RuleBook) -> Optional[float]:
    window = int(rules.thresholds["volatility_window"])
    closes = [b.close for b in pack.bars.bars]
    return realized_volatility(closes, window, rules.thresholds["trading_days_per_year"])


@register("volatility")
def volatility(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    window = int(rules.thresholds["volatility_window"])
    vol = _volatility_of(pack, rules)
    if vol is None:
        return missing(rule, [f"至少 {window + 1} 个交易日的日线"])
    return computed(pack, rule, vol, Verdict.NONE, "", as_of=pack.bars.as_of, caveats=[_bars_caveat(pack)],
                    explanation=f"最近 {window} 个交易日每日涨跌幅的波动，折算成年化",
                    inputs=[InputUsed(f"最近 {window + 1} 个交易日收盘价", None, "price", pack.bars.as_of, pack.bars.source)])


@register("default_distance")
def default_distance(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    total_debt, no_total, _, _ = _position(pack, rules, ("total_debt",))
    if not no_total and total_debt["total_debt"] <= 0:
        return not_applicable(rule, "财报没有列示有息负债，不存在债务违约问题")
    cur, lacking, used, _ = _position(pack, rules, ("diluted_shares", "short_term_debt", "long_term_debt"))
    vol = _volatility_of(pack, rules)
    if pack.quote.state is FactState.MISSING or pack.quote.price is None:
        lacking.append("股价")
    if vol is None:
        lacking.append("足够的日线（用来测算股价波动）")
    if pack.risk_free.value is None:
        lacking.append("10 年期国债收益率")
    if lacking or vol is None or pack.quote.price is None or pack.risk_free.value is None:
        return missing(rule, lacking)
    if cur["short_term_debt"] + cur["long_term_debt"] <= 0:
        return not_applicable(rule, "公司没有有息负债，不存在债务违约问题")
    market_cap = pack.quote.price * cur["diluted_shares"]
    result = MertonStructuralDefaultEngine().evaluate_credit_default_risk(
        equity_market_cap=market_cap, short_term_debt=cur["short_term_debt"], long_term_debt=cur["long_term_debt"],
        equity_volatility_annual=vol, risk_free_rate=pack.risk_free.value,
    )
    grade = rules.credit_grades.get(result.credit_health_grade)
    if grade is None:
        raise ValueError(f"规则表 credit_grades 缺少引擎给出的等级 {result.credit_health_grade}")
    used += [
        InputUsed("股价", pack.quote.price, "price", pack.quote.as_of, pack.quote.source),
        InputUsed("年化波动率", vol, "pct", pack.bars.as_of, pack.bars.source),
        InputUsed("10 年期国债收益率", pack.risk_free.value, "pct", pack.risk_free.as_of, pack.risk_free.source),
    ]
    stale = STALE_QUOTE_CAVEAT if pack.quote.state is FactState.STALE else ""
    return computed(pack, rule, result.distance_to_default, Verdict[grade["verdict"]], grade["text"],
                    as_of=pack.quote.as_of, inputs=used, caveats=[stale, _bars_caveat(pack)],
                    reference="4 倍以上很安全，1.5 倍以下偏紧",
                    explanation="把股权看成对公司资产的看涨期权（默顿模型），衡量公司资产价值离“资不抵债”还有几倍波动的距离")


# ---------------------------------------------------------------- 价格与趋势

@register("trend_structure")
def trend_structure(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    need = int(rules.thresholds["bars_min_for_trend"])
    bars = pack.bars.bars
    if len(bars) < need:
        return missing(rule, [f"至少 {need} 个交易日的日线（现有 {len(bars)} 个）"])
    closes = [b.close for b in bars]
    price = closes[-1]
    ma50, ma150, ma200 = fmean(closes[-50:]), fmean(closes[-150:]), fmean(closes[-200:])
    ma200_before = fmean(closes[-220:-20])
    year = bars[-250:]
    high, low = max(b.high for b in year), min(b.low for b in year)
    params = SepaAdaptiveParams()  # 距高低点的幅度要求与全市场初筛同一套参数
    passed = {
        "price_above_long_averages": price > ma150 and price > ma200,
        "mid_above_long": ma150 > ma200,
        "long_average_rising": ma200 > ma200_before,
        "short_above_mid_and_long": ma50 > ma150 and ma50 > ma200,
        "price_above_short": price > ma50,
        "far_above_year_low": low > 0 and (price - low) / low >= params.pct_min_gain_from_52w_low,
        "near_year_high": high > 0 and (high - price) / high <= params.pct_max_pullback_from_52w_high,
    }
    if set(passed) != set(rules.trend_checks):
        raise ValueError("规则表 trend_checks 与趋势检查项不一致")
    count = sum(passed.values())
    if count == len(passed):
        verdict, text = Verdict.GOOD, "上升趋势结构完整"
    elif price < ma200 and ma50 < ma200:
        verdict, text = Verdict.ALERT, "下降趋势，股价与 50 日均线都在 200 日均线下方"
    elif price < ma50 and ma200 <= ma200_before:
        verdict, text = Verdict.WATCH, "走弱，跌破 50 日均线且长期均线不再上行"
    else:
        verdict, text = Verdict.NEUTRAL, "盘整，趋势条件只满足一部分"
    detail = {
        "checks": [{"label": rules.trend_checks[key].format(min_gain=percent(params.pct_min_gain_from_52w_low, 0),
                                                            max_pullback=percent(params.pct_max_pullback_from_52w_high, 0)),
                    "passed": ok} for key, ok in passed.items()],
        "total": len(passed), "price": price, "ma50": ma50, "ma150": ma150, "ma200": ma200,
        "year_high": high, "year_low": low, "below_high": (high - price) / high, "above_low": (price - low) / low,
    }
    return computed(pack, rule, float(count), verdict, text, as_of=pack.bars.as_of, detail=detail,
                    caveats=[_bars_caveat(pack), "不含全市场相对强弱排名，该项由全市场初筛给出"],
                    reference=f"共 {len(passed)} 项条件，全部满足才算上升趋势",
                    explanation="只用过去一年的日线：比较股价与 50、150、200 日均线的位置，以及离一年高低点的距离",
                    inputs=[InputUsed(f"{len(bars)} 个交易日日线", None, "price", pack.bars.as_of, pack.bars.source)])


# ---------------------------------------------------------------- 估值

def _valuation_inputs(val) -> List[InputUsed]:
    """估值用到的输入，全部来自估值模块的同一份结果：折现参数，以及从企业价值到每股价值这一步用的净负债与股数。"""
    basis = val.basis or val.source
    return [
        InputUsed("折现率", val.discount_rate, "pct", val.as_of, val.source),
        InputUsed("永续增长率", val.terminal_growth, "pct", val.as_of, val.source),
        InputUsed("起点自由现金流", val.free_cash_flow, "money", val.period_end, basis),
        InputUsed("净负债（负数为净现金）", val.net_debt, "money", val.period_end, basis),
        InputUsed("稀释后股数", val.shares, "shares", val.period_end, basis),
    ]


@register("fair_value_range")
def fair_value_range(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    val = pack.valuation
    if val.state is FactState.MISSING or None in (val.low, val.base, val.high):
        return missing(rule, [val.blocked_reason or "现金流折现估值结果"])
    detail = {"low": val.low, "base": val.base, "high": val.high, "price": pack.quote.price,
              "discount_rate": val.discount_rate, "terminal_growth": val.terminal_growth, "notes": list(val.notes)}
    inputs = _valuation_inputs(val) + [
        InputUsed("企业价值（中性情景）", val.enterprise_value, "money", val.as_of, val.source),
        InputUsed("股权价值（中性情景）", val.equity_value, "money", val.as_of, val.source),
    ]
    explanation = ("把未来自由现金流按折现率折回今天得到企业价值，减去净负债得到股权价值，再除以股数，"
                   "给出保守、中性、乐观三种情景的每股价值" + (f"；财报口径为{val.basis}" if val.basis else ""))
    if pack.quote.state is not FactState.AVAILABLE or pack.quote.price is None:
        return computed(pack, rule, val.base, Verdict.NONE, "", as_of=val.as_of, detail=detail, inputs=inputs,
                        explanation=explanation, caveats=["行情缺失或已过期，不判断现价所处位置"])
    price = pack.quote.price
    inputs.append(InputUsed("股价", price, "price", pack.quote.as_of, pack.quote.source))
    if price < val.low:
        verdict, text = Verdict.GOOD, "现价低于保守情景价值"
    elif price > val.high:
        verdict, text = Verdict.WATCH, "现价高于乐观情景价值"
    else:
        verdict, text = Verdict.NEUTRAL, f"现价在区间内，{'低于' if price < val.base else '不低于'}中性情景价值"
    return computed(pack, rule, val.base, verdict, text, as_of=val.as_of, detail=detail, inputs=inputs, explanation=explanation)


@register("implied_growth")
def implied_growth(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    val = pack.valuation
    if val.state is FactState.MISSING:
        return missing(rule, [val.blocked_reason or "可用的估值结果与有效股价"])
    if val.implied_growth is None:
        return missing(rule, [val.implied_growth_note or "能解出的隐含增速"],
                       explanation="隐含增速由估值模块按与合理价值区间相同的口径反推，这次没有解出")
    stale = STALE_QUOTE_CAVEAT if pack.quote.state is FactState.STALE else ""
    # 判断文字用估值模块自己的对照说明（现价要求的增速落在三种情景的哪一段），主干不另下判断
    return computed(pack, rule, val.implied_growth, Verdict.NONE, val.implied_growth_note, as_of=val.as_of, caveats=[stale],
                    explanation=f"按与合理价值区间相同的折现率 {percent(val.discount_rate)}、同一份净负债与股数反推："
                                "要撑住现价，未来 5 年自由现金流每年需要增长多少",
                    inputs=[InputUsed("股价", val.price, "price", val.as_of, val.source), *_valuation_inputs(val)])


# ---------------------------------------------------------------- 回到合理价要多久

def chance_text(chance: float) -> str:
    """机会的写法：四舍五入后是 0 的写“不到 1%”，不写成 0%（机会很小，但不是没有）。页面直接显示这段文字。"""
    return "不到 1%" if chance < 0.005 else percent(chance, 0)


def about_chance(chance: float) -> str:
    """句子里的机会：“约 30%”或“不到 1%”。"""
    return chance_text(chance) if chance < 0.005 else f"约 {chance_text(chance)}"


CHANCE_CAVEAT = ("碰到的机会只按过去一年的涨跌幅度计算，不含涨跌方向的判断；"
                 "系统还没有历史样本核对这些机会准不准，只作参考")
NO_SCHEDULE_NOTE = "本地的财报申报记录不足一年，推算不出下次财报日"


def days_text(days: int) -> str:
    return "今天" if days == 0 else f"{days} 天后"


def report_schedule(reports: ReportsFact, today: date, cfg: dict) -> List[dict]:
    """按去年同季的申报日推算下几期财报，按日期排好；每条带状态（status）与页面上的时间说法（when）：
    overdue  推算日已过宽限期、本地仍未收录——估值没反映这份财报；
    recent   推算日已过、还在宽限期内——可能已发布、本地尚未收录，不算今后的验证点；
    upcoming 今天及以后（估计）。

    每次申报日加 364 天（同一星期几）即下一年同季的大致日子；只看最近一次申报往前一年多的记录，
    推算日要比本地最近一次申报晚 report_new_after_days 天，才算还没收录的新一期。
    """
    if not reports.items:
        return []
    filed = [(date.fromisoformat(r.filed), r) for r in reports.items]
    latest = max(d for d, _ in filed)
    names = cfg["fiscal_periods"]
    expected: Dict[date, dict] = {}
    for day, r in filed:
        guess = day + timedelta(days=364)
        if (latest - day).days <= 400 and guess > latest + timedelta(days=int(cfg["report_new_after_days"])):
            expected[guess] = {"date": guess.isoformat(), "label": names.get(r.fiscal_period, r.form),
                               "basis": f"按去年 {r.filed} 的申报日推算"}
    grace = today - timedelta(days=int(cfg["report_overdue_grace_days"]))
    schedule = []
    for day in sorted(expected):
        days = (day - today).days
        if day < grace:
            status, when = "overdue", "应已发布，本地未收录"
        elif day < today:
            status, when = "recent", f"推算日已过 {-days} 天，可能已发布、本地尚未收录"
        else:
            status, when = "upcoming", f"估计 · {days_text(days)}"
        schedule.append({**expected[day], "status": status, "when": when})
    return schedule


def pace_wording(cfg: dict) -> Tuple[str, str, str]:
    """快慢的说明文字，名称都取自规则表：(有拉力的几种，如“乐观、悲观”；没有拉力的那种；使用限制)。"""
    pulled = "、".join(p["label"] for p in cfg["paces"] if p["half_life_days"])
    unpulled = next((p["label"] for p in cfg["paces"] if not p["half_life_days"]), "")
    return pulled, unpulled, (f"{pulled}的回归速度是假设，还没有历史样本核对" if pulled else "")


def pace_note(cfg: dict) -> str:
    pulled, unpulled, _ = pace_wording(cfg)
    note = f"{pulled}指差距收回的快慢，不指涨跌：股价高于估值时，回得快就是跌得快。" if pulled else ""
    return note + "每种快慢都叠加了同样的波动" + (f"，所以“{unpulled}”也有机会碰到" if unpulled else "")


def beyond_text(max_days: int) -> str:
    """超过上限时的写法：满一年按年写。"""
    return f"{round(max_days / 365)} 年内不到" if max_days >= 365 else f"{max_days} 天内不到"


def pace_rows(price: float, anchor: float, vol: float, today: date, cfg: dict) -> List[dict]:
    """回到中性情景价的快慢：每种快慢下，碰到的机会到各比例（如 50%、75%）的日子；超过上限写“N 年内不到”。

    天数取整到当天结束（向上取整），即“到这一天为止，机会已到这个比例”。
    """
    cap, rows = int(cfg["pace_max_days"]), []
    for pace in cfg["paces"]:
        points = []
        for chance in cfg["pace_chances"]:
            days = math.ceil(days_to_reach(price, anchor, vol, chance, pace["half_life_days"]))
            if days > cap:
                points.append({"chance": chance, "days": None, "date": None, "text": beyond_text(cap)})
            else:
                day = (today + timedelta(days=days)).isoformat()
                points.append({"chance": chance, "days": days, "date": day, "text": f"约 {day}（{days_text(days)}）"})
        rows.append({"label": pace["label"], "assumption": pace["assumption"], "points": points})
    return rows


def pace_sentence(rows: List[dict], target_label: str) -> str:
    """结论句里的快慢：碰到中性情景价的机会到第一个比例的日子，每种快慢一个。"""
    first = rows[0]["points"][0]["chance"]
    return f"碰到{target_label}的机会到 {percent(first, 0)}：" + "，".join(
        r["label"] + (f"约 {r['points'][0]['date']}" if r["points"][0]["date"] else f" {r['points'][0]['text']}") for r in rows)


def recent_report_parts(schedule: List[dict]) -> List[str]:
    """结论句里推算日刚过、可能已发布的财报（不算今后的验证点，但读者要知道）。"""
    return [f"{e['label']}推算约在 {e['date']}，可能已发布、本地尚未收录" for e in schedule if e["status"] == "recent"]


def valuation_doubts(pack: FactPack, price: float, today: date, schedule: List[dict], cfg: dict) -> List[str]:
    """估值本身可能不可靠的原因：财报太旧、应已发布的财报没收录、股价远在三种情景区间之外。"""
    val, doubts = pack.valuation, []
    period_end = val.period_end or pack.statements.period_end
    if period_end and (today - date.fromisoformat(period_end[:10])).days > cfg["statement_stale_days"]:
        doubts.append(f"估值用的是截至 {period_end[:10]} 的财报，距今 {(today - date.fromisoformat(period_end[:10])).days} 天，可能没反映最近的经营变化")
    for item in (e for e in schedule if e["status"] == "overdue"):
        doubts.append(f"按往年节奏，{item['label']}约在 {item['date']} 发布，本地财报还没有收录；估值和下面的时间都没反映这份财报")
    ratio = max(price / val.high, val.low / price)
    if ratio > cfg["gap_doubt_ratio"]:
        side = "高于乐观" if price > val.high else "低于保守"
        doubts.append(f"现价{side}情景价 {ratio:.1f} 倍，差距大到更可能是估值方法或数据不适合这家公司，先核对估值再看时间")
    return doubts


@register("value_convergence")
def value_convergence(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    """离中性情景价还差多少、差距从哪来、哪天能验证、各期限内碰到的机会。"""
    cfg, val = rules.convergence, pack.valuation
    if val.state is FactState.MISSING or None in (val.low, val.base, val.high):
        return missing(rule, [val.blocked_reason or "现金流折现估值结果"])
    if pack.quote.state is FactState.MISSING or pack.quote.price is None:
        return missing(rule, ["行情"])
    window = int(cfg["volatility_window"])
    vol = realized_volatility([b.close for b in pack.bars.bars], window, rules.thresholds["trading_days_per_year"])
    if vol is None:
        return missing(rule, [f"至少 {window + 1} 个交易日的日线"])
    if vol <= 0:
        return missing(rule, [f"有涨跌的日线（最近 {window} 个交易日收盘价一直没变，算不出波动）"])

    price, today = pack.quote.price, date.fromisoformat(pack.generated_at[:10])
    gap = val.base / price - 1.0
    # 先看离现价更近的情景边界，再看中性情景价
    targets = [("中性情景价", val.base)]
    if price < val.low:
        targets.insert(0, ("保守情景价", val.low))
    elif price > val.high:
        targets.insert(0, ("乐观情景价", val.high))
    schedule = report_schedule(pack.reports, today, cfg)
    horizons = []
    for days in cfg["horizons_days"]:
        until = today + timedelta(days=days)
        chances = [(label, touch_chance(price, target, vol, days)) for label, target in targets]
        horizons.append({
            "days": days, "until": until.isoformat(),
            "chances": [{"label": label, "chance": c, "text": chance_text(c)} for label, c in chances],
            "checkpoints": [f"{e['label']}（约 {e['date']}）" for e in schedule
                            if e["status"] == "upcoming" and e["date"] <= until.isoformat()],
        })
    doubts = valuation_doubts(pack, price, today, schedule, cfg)
    paces = pace_rows(price, val.base, vol, today, cfg)

    move = "涨" if gap >= 0 else "跌"
    parts = [f"现价要{move} {percent(abs(gap))} 才到中性情景价", *recent_report_parts(schedule)]
    nxt = next((e for e in schedule if e["status"] == "upcoming"), None)
    if nxt:
        parts.append(f"下一个验证点是{nxt['label']}，约 {nxt['date']}（{days_text((date.fromisoformat(nxt['date']) - today).days)}）")
    parts.append(pace_sentence(paces, "中性情景价"))
    verdict_text = ("估值可信度低（见展开）；" if doubts else "") + "；".join(parts)
    detail = {"convergence": {
        "direction": "up" if gap >= 0 else "down", "price": price, "volatility": vol, "volatility_window": window,
        "targets": [{"label": label, "price": target, "move": target / price - 1.0} for label, target in targets],
        "cause": val.implied_growth_note, "doubts": doubts, "doubts_title": "估值可信度低，先核对再看时间",
        "schedule": schedule, "schedule_note": "" if schedule else NO_SCHEDULE_NOTE, "horizons": horizons,
        "pace_target": {"label": "中性情景价", "price": val.base, "move": gap},
        "pace_columns": [f"机会到 {percent(c, 0)}" for c in cfg["pace_chances"]], "paces": paces, "pace_note": pace_note(cfg),
    }}
    stale = STALE_QUOTE_CAVEAT if pack.quote.state is FactState.STALE else ""
    return computed(
        pack, rule, gap, Verdict.NONE, verdict_text, as_of=pack.quote.as_of, detail=detail,
        caveats=[stale, _bars_caveat(pack), CHANCE_CAVEAT, pace_wording(cfg)[2]],
        explanation=(f"差距＝中性情景价相对现价还要涨跌多少；碰到的机会＝假设没有任何新消息，股价按最近 {window} 个交易日的"
                     "涨跌幅度随机波动，期限内至少碰到一次目标价的机会；回到中性情景价的快慢＝在同样的波动之上，"
                     "假设股价被拉向中性情景价（各种快慢的含义见表），算碰到的机会到各比例的日子；"
                     "下次财报日按去年同季的申报日推算，公司官宣前都是估计"),
        inputs=[InputUsed("股价", price, "price", pack.quote.as_of, pack.quote.source),
                InputUsed("中性情景每股价值", val.base, "price", val.as_of, val.source),
                InputUsed(f"最近 {window} 个交易日的年化波动率", vol, "pct", pack.bars.as_of, pack.bars.source),
                InputUsed("历次定期财报申报日", float(len(pack.reports.items)), "docs", None, pack.reports.source)],
    )
