"""“偿债吃紧”判定（单一来源：config/valuation_params.json leverage.debt_strain，2026-12-17 用户定）。

高负债公司的合理价等于企业价值减去负债，负债越重，经营或利率的小变化对每股价值的影响越大，
而债务成本抬高只反映“借钱更贵”，反映不了“可能还不上”。因此营业利润付利息都勉强、负债又超过市值的公司：
合理价照常给出，但不说“低估”、不给买入类评级、不参与便宜程度排名。
列表页、公司页、自选榜与日报都读估值结果里的这一份结论，不各自再算。
"""

from typing import Any, Dict, Optional

from .cost_of_debt import interest_coverage
from .valuation_params import load_valuation_params

STRAIN_LABEL_ZH = "偿债吃紧"
STRAIN_VERDICT_GRADE = "DEBT_STRAINED"
_UNDERVALUED_GRADES = ("DEEPLY_UNDERVALUED", "FAIR_TO_UNDERVALUED")


def assess_debt_strain(
    *,
    operating_income: Optional[float],
    interest_expense: Optional[float],
    net_debt: Optional[float],
    market_equity: Optional[float],
    book_value_model: bool = False,
) -> Optional[Dict[str, Any]]:
    """两项同时成立才算偿债吃紧；任何一项缺数都不下结论，返回 None。

    book_value_model：按账面净资产估值的银行、券商，利息主要付给储户、负债是经营原料，
    与高杠杆规则同样豁免（leverage.exempt_book_value_models）。
    """
    leverage = load_valuation_params()["leverage"]
    if book_value_model and leverage["exempt_book_value_models"]:
        return None
    coverage = interest_coverage(operating_income, interest_expense)
    if coverage is None or net_debt is None or not market_equity or market_equity <= 0:
        return None
    rule = leverage["debt_strain"]
    debt_to_cap = net_debt / market_equity
    if coverage >= rule["min_interest_coverage"] or debt_to_cap <= rule["max_net_debt_to_market_cap"]:
        return None
    earnings = f"营业利润只有利息的 {coverage:.1f} 倍" if operating_income > 0 else "营业亏损，付不出利息"
    return {
        "label_zh": STRAIN_LABEL_ZH,
        "interest_coverage": round(coverage, 2),
        "net_debt_to_market_cap": round(debt_to_cap, 2),
        "note_zh": (f"{STRAIN_LABEL_ZH}：{earnings}，净负债是市值的 {debt_to_cap:.1f} 倍；"
                    "合理价受经营和利率的小变化影响很大，只供参考，不给买入类评级，也不参与便宜程度排名"),
    }


def apply_debt_strain(corridor: Optional[Dict[str, Any]], strain: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """偿债吃紧时把“低估”类结论换成偿债提示；价格与安全边际数字不动，偏贵的结论照旧。"""
    if not corridor or not strain or corridor.get("verdict_grade") not in _UNDERVALUED_GRADES:
        return corridor
    return {**corridor, "verdict_grade": STRAIN_VERDICT_GRADE, "valuation_verdict": strain["note_zh"]}
