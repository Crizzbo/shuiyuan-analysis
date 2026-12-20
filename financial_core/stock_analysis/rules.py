# -*- coding: utf-8 -*-
"""个股分析规则表的加载与校验（config/stock_analysis_rules.json）。

规则表在这里读一次、校验一次；写错了直接报错，不带病运行。计算代码只读校验后的对象。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Mapping, Tuple

from .contracts import FactState, ReadingState, StatementGrade, Verdict

RULES_PATH = Path(__file__).resolve().parents[2] / "config" / "stock_analysis_rules.json"
STATEMENT_NEEDS = ("OFFICIAL", "ANY", "NONE")
UNITS = ("pct", "days", "money", "price", "times", "score", "count", "docs")
THRESHOLD_KEYS = (
    "bars_stale_after_days", "bars_quote_ratio_min", "bars_quote_ratio_max", "bars_min_for_trend", "volatility_window", "trading_days_per_year",
    "cash_conversion_good", "cash_conversion_watch", "events_shown", "events_kept", "disclosure_lookback_days",
)


@dataclass(frozen=True)
class ReadingRule:
    id: str
    group: str
    label: str
    unit: str
    company_only: bool
    statements: str  # OFFICIAL / ANY / NONE
    own_gap: bool = False  # 缺口不属于行情、日线、财报三类事实，缺少输入时单独列入待补清单
    skip_financial: bool = False  # 银行、保险类公司不适用（按一般企业口径计算没有意义）

    def accepts(self, grade: StatementGrade) -> bool:
        """这项读数能否用该可信等级的财报计算。"""
        if self.statements == "NONE":
            return True
        if self.statements == "OFFICIAL":
            return grade is StatementGrade.OFFICIAL
        return grade in (StatementGrade.OFFICIAL, StatementGrade.UNVERIFIED)


@dataclass(frozen=True)
class RuleBook:
    version: str
    groups: Tuple[Mapping[str, str], ...]
    readings: Tuple[ReadingRule, ...]
    thresholds: Mapping[str, float]
    statement_items: Mapping[str, str]
    credit_grades: Mapping[str, Mapping[str, str]]
    trend_checks: Mapping[str, str]
    asset_class_labels: Mapping[str, str]
    labels: Mapping[str, Any]
    financial_industries: Tuple[str, ...] = ()  # 归入这些行业的公司按金融类处理
    convergence: Mapping[str, Any] = field(default_factory=dict)  # 回到合理价要多久：期限、波动窗口、估值可信度的核对线
    option_check: Mapping[str, Any] = field(default_factory=dict)  # 核算期权合约：二叉树步数、到期日上限、反推波动的范围
    event_moves: Mapping[str, Any] = field(default_factory=dict)  # 财报前后的涨跌：平时波动的取样天数、统计最近几次、至少几次


CONVERGENCE_NUMBERS = ("volatility_window", "statement_stale_days", "gap_doubt_ratio", "report_new_after_days",
                       "report_overdue_grace_days", "pace_max_days")


def _check_paces(raw: Dict[str, Any]) -> None:
    """回到中性情景价的快慢：每种都有名称和中文假设；半程天数为正整数、从快到慢排列；
    为空（市场不认这个估值）最多一种且放最后；机会比例在 0 和 1 之间、从小到大。"""
    paces = raw.get("paces")
    if not isinstance(paces, list) or not paces or not all(
            isinstance(p, dict) and all(isinstance(p.get(k), str) and p.get(k) for k in ("label", "assumption")) for p in paces):
        raise ValueError("convergence.paces 必须列出至少一种快慢，每种都有 label 与 assumption")
    halves = [p.get("half_life_days") for p in paces]
    numbers = [h for h in halves if h is not None]
    if (not all(isinstance(h, int) and not isinstance(h, bool) and h > 0 for h in numbers) or numbers != sorted(set(numbers))
            or halves.count(None) > 1 or (None in halves and halves[-1] is not None)):
        raise ValueError("convergence.paces 的 half_life_days 必须是从快到慢的正整数天数；为空的最多一种且放最后")
    chances = raw.get("pace_chances")
    if (not isinstance(chances, list) or not chances or chances != sorted(set(chances))
            or not all(isinstance(c, (int, float)) and not isinstance(c, bool) and 0 < c < 1 for c in chances)):
        raise ValueError("convergence.pace_chances 必须是从小到大、在 0 和 1 之间的机会比例")


def _parse_convergence(raw: Any) -> Dict[str, Any]:
    """回到合理价要多久的配置：数值必须为正，期限从短到长，财报期别都有中文名，快慢写法见 _check_paces。"""
    if not isinstance(raw, dict):
        raise ValueError("个股分析规则表缺少 convergence")
    for key in CONVERGENCE_NUMBERS:
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ValueError(f"convergence.{key} 缺失或不是正数")
    horizons = raw.get("horizons_days")
    if (not isinstance(horizons, list) or not horizons or not all(isinstance(d, int) and d > 0 for d in horizons)
            or horizons != sorted(set(horizons))):
        raise ValueError("convergence.horizons_days 必须是从短到长、不重复的正整数天数")
    periods = raw.get("fiscal_periods")
    if not isinstance(periods, dict) or not {"Q1", "Q2", "Q3", "FY"} <= set(periods) or not all(isinstance(v, str) and v for v in periods.values()):
        raise ValueError("convergence.fiscal_periods 必须给出 Q1、Q2、Q3、FY 的中文名")
    _check_paces(raw)
    return dict(raw)


EVENT_MOVES_NUMBERS = ("baseline_days", "recent_events", "min_events")


def _parse_event_moves(raw: Any) -> Dict[str, Any]:
    """财报前后涨跌的配置：三个数都是正整数，统计的最近次数不少于最少次数。"""
    if not isinstance(raw, dict):
        raise ValueError("个股分析规则表缺少 event_moves")
    for key in EVENT_MOVES_NUMBERS:
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"event_moves.{key} 缺失或不是正整数")
    if raw["recent_events"] < raw["min_events"]:
        raise ValueError("event_moves.recent_events 不能少于 min_events")
    return dict(raw)


OPTION_CHECK_NUMBERS = ("tree_steps", "max_days", "volatility_tolerance", "dividend_stale_days", "dividend_mismatch_ratio",
                        "dividend_yield_max")


def _parse_option_check(raw: Any) -> Dict[str, Any]:
    """核算期权合约的配置：数值必须为正，二叉树步数在 10 到 500 之间，反推波动的范围从小到大，
    股息口径差距的倍数大于 1，股息率上限小于 1。"""
    if not isinstance(raw, dict):
        raise ValueError("个股分析规则表缺少 option_check")
    for key in OPTION_CHECK_NUMBERS:
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ValueError(f"option_check.{key} 缺失或不是正数")
    if not isinstance(raw["tree_steps"], int) or not 10 <= raw["tree_steps"] <= 500:
        raise ValueError("option_check.tree_steps 必须是 10 到 500 之间的整数")
    bounds = raw.get("volatility_bounds")
    if (not isinstance(bounds, list) or len(bounds) != 2 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in bounds)
            or not 0 < bounds[0] < bounds[1]):
        raise ValueError("option_check.volatility_bounds 必须是从小到大的两个正数")
    if raw["dividend_mismatch_ratio"] <= 1 or raw["dividend_yield_max"] >= 1:
        raise ValueError("option_check.dividend_mismatch_ratio 必须大于 1，dividend_yield_max 必须小于 1")
    return dict(raw)


def parse_rules(raw: Dict[str, Any]) -> RuleBook:
    """把规则表原文校验成 RuleBook；任何一处不合规都抛 ValueError。"""
    version = str(raw.get("version") or "").strip()
    if not version:
        raise ValueError("个股分析规则表缺少 version")
    groups = tuple(raw.get("groups") or ())
    group_ids = [g.get("id") for g in groups]
    if not groups or len(set(group_ids)) != len(group_ids) or not all(g.get("id") and g.get("label") for g in groups):
        raise ValueError("个股分析规则表 groups 为空、重复或缺少 id / label")

    readings = []
    for item in raw.get("readings") or ():
        rule = ReadingRule(
            id=str(item.get("id") or ""), group=str(item.get("group") or ""), label=str(item.get("label") or ""),
            unit=str(item.get("unit") or ""), company_only=item.get("company_only"), statements=str(item.get("statements") or ""),
            own_gap=item.get("own_gap", False),
            skip_financial=item.get("skip_financial", False),
        )
        if not rule.id or not rule.label:
            raise ValueError(f"读数规则缺少 id 或 label：{item}")
        if rule.group not in group_ids:
            raise ValueError(f"读数 {rule.id} 的分组 {rule.group} 不在 groups 里")
        if rule.unit not in UNITS:
            raise ValueError(f"读数 {rule.id} 的单位 {rule.unit} 不在允许范围 {UNITS}")
        if rule.statements not in STATEMENT_NEEDS:
            raise ValueError(f"读数 {rule.id} 的 statements 必须是 {STATEMENT_NEEDS} 之一")
        if not all(isinstance(flag, bool) for flag in (rule.company_only, rule.own_gap, rule.skip_financial)):
            raise ValueError(f"读数 {rule.id} 的 company_only、own_gap、skip_financial 必须是 true 或 false")
        readings.append(rule)
    ids = [r.id for r in readings]
    if not readings or len(set(ids)) != len(ids):
        raise ValueError("个股分析规则表 readings 为空或有重复 id")

    thresholds = raw.get("thresholds") or {}
    for key in THRESHOLD_KEYS:
        value = thresholds.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ValueError(f"阈值 {key} 缺失或不是正数")

    credit_grades = raw.get("credit_grades") or {}
    for grade, spec in credit_grades.items():
        if spec.get("verdict") not in Verdict.__members__ or not spec.get("text"):
            raise ValueError(f"信用等级 {grade} 的判断或文字不合规")
    for name in ("statement_items", "trend_checks", "asset_class_labels"):
        table = raw.get(name)
        if not isinstance(table, dict) or not table or not all(isinstance(v, str) and v for v in table.values()):
            raise ValueError(f"个股分析规则表 {name} 为空或含空文字")
    if not credit_grades:
        raise ValueError("个股分析规则表 credit_grades 为空")
    labels = raw.get("labels") or {}
    required = {"fact_states": set(FactState.__members__), "reading_states": set(ReadingState.__members__),
                "verdicts": set(Verdict.__members__), "facts": {"quote", "bars", "statements", "events"}, "markets": {"US", "JP"},
                "disclosure_stances": {"alert", "watch", "neutral"}}
    if not isinstance(labels.get("quote_sources"), dict) or not labels.get("unknown_quote_source"):
        raise ValueError("个股分析规则表 labels 缺少 quote_sources 或 unknown_quote_source")
    financial = raw.get("financial_industries")
    if not isinstance(financial, list) or not financial or not all(isinstance(i, str) and i for i in financial):
        raise ValueError("个股分析规则表 financial_industries 为空或含空值")
    if not isinstance(labels.get("financial_not_applicable"), str) or not labels["financial_not_applicable"]:
        raise ValueError("个股分析规则表 labels 缺少 financial_not_applicable")
    notes = labels.get("debt_basis_notes")
    if not isinstance(notes, dict) or not all(isinstance(v, str) and v for v in notes.values()):
        raise ValueError("个股分析规则表 labels.debt_basis_notes 缺失或含空文字")
    for name, keys in required.items():
        table = labels.get(name) or {}
        if not keys <= set(table) or not all(isinstance(v, str) and v for v in table.values()):
            raise ValueError(f"个股分析规则表 labels.{name} 缺少 {sorted(keys - set(table))} 或含空文字")

    return RuleBook(
        version=version, groups=groups, readings=tuple(readings), thresholds=dict(thresholds),
        statement_items=dict(raw["statement_items"]), credit_grades=dict(credit_grades),
        trend_checks=dict(raw["trend_checks"]), asset_class_labels=dict(raw["asset_class_labels"]), labels=dict(labels),
        financial_industries=tuple(financial), convergence=_parse_convergence(raw.get("convergence")),
        option_check=_parse_option_check(raw.get("option_check")),
        event_moves=_parse_event_moves(raw.get("event_moves")),
    )


@lru_cache(maxsize=1)
def load_rules() -> RuleBook:
    """读取并校验规则表；进程内只读一次。"""
    return parse_rules(json.loads(RULES_PATH.read_text(encoding="utf-8")))
