# -*- coding: utf-8 -*-
"""个股分析主干：事实包 → 各项读数 → 结论。

analyze 是唯一入口。先做共用准入（是否经营性公司、财报可信等级），再调用各读数的计算函数，
最后按读数归纳结论。结论只是把读数的判断分门别类列出来，不打综合分。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .contracts import (
    Conclusion, FactPack, FactState, Reading, ReadingState, StatementGrade, StockAnalysis, Verdict,
)
from . import event_moves  # noqa: F401  注册“财报前后两天通常涨跌多少”的计算函数
from .readings import RUNNERS, UNVERIFIED_CAVEAT, check_registry, missing, not_applicable, percent
from .rules import ReadingRule, RuleBook, load_rules

NON_COMPANY_REASON = "基金、票据与商品类产品不编制企业财报，这项不适用"
UNKNOWN_REASON = "名称表、登记名单、行情与财报里都查不到这个代码"
CURRENCY_NAMES = {"USD": "美元", "JPY": "日元"}


def _gate(pack: FactPack, rule: ReadingRule, book: RuleBook) -> Optional[Reading]:
    """共用准入；返回 None 表示放行。"""
    if not pack.identity.known:
        return not_applicable(rule, UNKNOWN_REASON)
    if rule.company_only and not pack.identity.is_company:
        return not_applicable(rule, NON_COMPANY_REASON)
    if rule.skip_financial and pack.industry.industry_id in book.financial_industries:
        return not_applicable(rule, book.labels["financial_not_applicable"])
    if rule.statements == "NONE":
        return None
    if pack.statements.state is FactState.MISSING or pack.statements.grade is StatementGrade.NONE:
        return missing(rule, ["财报"])
    if not rule.accepts(pack.statements.grade):
        return missing(rule, ["官方财报（现有财报为人工整理稿，未与原件核对，这项不据此计算）"])
    return None


def format_value(reading: Reading, currency: str) -> str:
    """结论句子里的数值写法；页面上的数值由前端统一格式化。"""
    value, unit = reading.value, reading.unit
    if value is None:
        return ""
    if unit == "pct":
        return percent(value)
    if unit == "days":
        return f"{value:.0f} 天"
    if unit == "times":
        return f"{value:.1f} 倍"
    if unit == "score":
        return f"{value:.2f}"
    if unit == "count":
        return f"{value:.0f}/{reading.detail.get('total', '')} 项"
    if unit == "docs":
        return f"{value:.0f} 份"
    name = CURRENCY_NAMES.get(currency, currency)
    if unit == "money":
        return f"{value / 1e8:,.1f} 亿{name}"
    return f"{value:,.2f} {name}"


def _conclude(pack: FactPack, readings: List[Reading], book: RuleBook) -> Conclusion:
    currency = pack.identity.currency
    own_gap = {rule.id for rule in book.readings if rule.own_gap}
    strengths, concerns = [], []
    blocked: Dict[Tuple[str, ...], List[str]] = {}  # 缺的东西相同的读数并成一句
    to_collect: List[str] = []
    for r in readings:
        if r.state is ReadingState.COMPUTED and r.verdict in (Verdict.GOOD, Verdict.WATCH, Verdict.ALERT):
            note = "，财报未核对" if UNVERIFIED_CAVEAT in r.caveat else ""
            line = f"{r.label}：{r.verdict_text}（{format_value(r, currency)}{note}）"
            (strengths if r.verdict is Verdict.GOOD else concerns).append(line)
        elif r.state is ReadingState.MISSING_INPUT:
            blocked.setdefault(r.missing, []).append(r.label)
    unknowns = [f"{'、'.join(labels)}：缺{'、'.join(items)}" for items, labels in blocked.items()]

    if pack.identity.known:
        if pack.quote.state is FactState.MISSING:
            to_collect.append("行情")
        elif pack.quote.state is FactState.STALE:
            to_collect.append("最新行情（现有行情已过期）")
        if pack.bars.state is FactState.MISSING:
            to_collect.append("过去一年的日线")
        elif pack.bars.state is FactState.STALE:
            to_collect.append(f"最新日线（现有日线只到 {pack.bars.as_of}）")
        if pack.identity.is_company:
            if pack.statements.grade is StatementGrade.NONE:
                to_collect.append("官方财报")
            elif pack.statements.grade is StatementGrade.UNVERIFIED:
                to_collect.append("官方财报原件（现有为人工整理稿）")
        for r in readings:
            if r.state is not ReadingState.MISSING_INPUT:
                continue
            # 官方财报已有、但个别科目或附注缺失的，逐项列出；缺口自成一类的读数（如监管申报）也逐项列出
            if r.id in own_gap or pack.statements.grade is StatementGrade.OFFICIAL:
                to_collect.extend(item for item in r.missing if item not in to_collect)
    return Conclusion(tuple(strengths), tuple(concerns), tuple(unknowns), tuple(to_collect))


def analyze(pack: FactPack, rules: Optional[RuleBook] = None) -> StockAnalysis:
    """对一只股票的事实包做全部读数并归纳结论。"""
    book = rules or load_rules()
    check_registry(book)
    readings = [_gate(pack, rule, book) or RUNNERS[rule.id](pack, rule, book) for rule in book.readings]
    return StockAnalysis(pack=pack, readings=tuple(readings), conclusion=_conclude(pack, readings, book), rules_version=book.version)
