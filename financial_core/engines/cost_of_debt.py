"""税前债务成本（单一来源：config/valuation_params.json cost_of_capital.cost_of_debt）。

2026-12-14.4 起债务成本随杠杆抬高：按利息覆盖倍数（营业利润 ÷ 利息费用）查信用利差表，
得到“这种偿债能力的公司现在借钱要付多少”；与报表利息 ÷ 有息负债（已发债券的历史票息）取较高者。
负债越重、覆盖倍数越低，利差越高，资本成本随之上升，风险溢价的变化也照常传到估值里。
受监管公用事业收入受监管保障，同样的覆盖倍数对应更好的信用，单独用一张表。
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from financial_core.engines.valuation_params import load_valuation_params


@dataclass(frozen=True)
class CostOfDebt:
    rate: float
    basis: str  # USER_CUSTOM / XBRL_INTEREST_IMPLIED / COVERAGE_SYNTHETIC / HEURISTIC_SPREAD
    interest_coverage: Optional[float]
    coverage_spread: Optional[float]


def coverage_table(industry_id: str) -> List[List[float]]:
    tables = load_valuation_params()["cost_of_capital"]["cost_of_debt"]["coverage_spreads"]
    return tables["by_industry"].get(industry_id, tables["default"])


def coverage_spread(coverage: float, industry_id: str) -> float:
    """利息覆盖倍数 → 信用利差。表按覆盖倍数下限从高到低排列，取第一档满足的。"""
    table = coverage_table(industry_id)
    for min_coverage, spread in table:
        if coverage >= min_coverage:
            return float(spread)
    return float(table[-1][1])


def interest_coverage(operating_income: Optional[float], interest_expense: Optional[float]) -> Optional[float]:
    if interest_expense is None or interest_expense <= 0 or operating_income is None:
        return None
    return operating_income / interest_expense


def resolve_cost_of_debt(
    *,
    risk_free_rate: float,
    market: str,
    industry_id: str,
    interest_expense: Optional[float],
    debt: Optional[float],
    operating_income: Optional[float],
    user_rate: Optional[float] = None,
) -> CostOfDebt:
    if user_rate is not None:
        return CostOfDebt(user_rate, "USER_CUSTOM", None, None)
    kd: Dict[str, Any] = load_valuation_params()["cost_of_capital"]["cost_of_debt"]
    if interest_expense is None or interest_expense < 0 or debt is None or debt <= 0:
        rate = round(max(risk_free_rate + kd["fallback_spread_over_risk_free"], kd["fallback_floor"][market]), 5)
        return CostOfDebt(rate, "HEURISTIC_SPREAD", None, None)
    lo = risk_free_rate + kd["min_spread_over_risk_free"]
    hi = risk_free_rate + kd["max_spread_over_risk_free"]
    implied = interest_expense / debt
    coverage = interest_coverage(operating_income, interest_expense)
    spread: Optional[float] = None
    basis = "XBRL_INTEREST_IMPLIED"
    candidate = implied
    if coverage is not None:
        spread = coverage_spread(coverage, industry_id)
        if risk_free_rate + spread > implied:
            candidate = risk_free_rate + spread
            basis = "COVERAGE_SYNTHETIC"
    rate = round(max(lo, min(hi, candidate)), 5)
    return CostOfDebt(rate, basis, None if coverage is None else round(coverage, 2), spread)
