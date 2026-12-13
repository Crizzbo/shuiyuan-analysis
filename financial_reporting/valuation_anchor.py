# -*- coding: utf-8 -*-
"""个股页面的估值锚：同一页面所有模块（估值区间、25 项指标、市场隐含增速）只读同一份估值结果。

页面展示哪一份估值由 company_analysis_mixin.resolve_display_valuation 决定（当日收盘后快照优先，
没有当日快照才现场试算）。本模块只做两件事：
1. 从那份估值里取出折现率、永续增长、首年现金流、无风险利率与资本成本明细（corridor_anchor、capital_inputs）；
2. 用这些参数反推现价隐含的未来 5 年自由现金流增速（implied_growth），供页面探针与 25 项指标共用。
不在这里另算任何折现率，避免同一页面出现几套口径。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

IMPLIED_GROWTH_YEARS = 5
IMPLIED_GROWTH_BOUNDS = (-0.3, 0.6)  # 反推增速的搜索区间；超出即报“超出区间”，不外推


def corridor_anchor(valuation: Optional[Dict[str, Any]], scale: float = 1.0) -> Optional[Dict[str, Any]]:
    """从 DCF 估值结果取出中性情景的锚定参数；金额除以 scale（25 项指标按百万计）。非 DCF 或缺字段时返回 None。"""
    if not valuation or valuation.get("valuation_mode") != "DCF":
        return None
    base = (valuation.get("valuation_corridor") or {}).get("base_fair_value") or {}
    forecast = base.get("forecast") or []
    growth_pct = base.get("growth_rates_pct") or []
    discount_pct, terminal_pct, per_share = base.get("discount_rate_pct"), base.get("terminal_growth_pct"), base.get("value_per_share")
    if not (isinstance(per_share, (int, float)) and per_share > 0 and forecast and growth_pct
            and discount_pct is not None and terminal_pct is not None):
        return None
    g0 = float(growth_pct[0]) / 100.0
    first_cf = float(forecast[0].get("cash_flow") or 0.0) / scale
    forecast_scaled: List[Dict[str, Any]] = [
        {"year": int(row.get("year") or idx + 1),
         "cash_flow": float(row.get("cash_flow") or 0.0) / scale,
         "present_value": float(row.get("present_value") or 0.0) / scale}
        for idx, row in enumerate(forecast)
    ]
    return {
        "value_per_share": float(per_share),
        "enterprise_value_m": float(base.get("enterprise_value") or 0.0) / scale,
        "equity_value_m": float(base.get("equity_value") or 0.0) / scale,
        "discount_rate": round(float(discount_pct) / 100.0, 4),
        "terminal_growth": round(float(terminal_pct) / 100.0, 4),
        "growth_rates": [round(float(g) / 100.0, 4) for g in growth_pct],
        # 首年预测现金流按首年增速折回当年，作为反推增速的起点现金流
        "owner_fcf_m": first_cf / (1.0 + g0) if (1.0 + g0) > 0 else 0.0,
        "forecast_m": forecast_scaled,
    }


def capital_inputs(valuation: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """估值结果里的无风险利率、贝塔与资本成本明细（与估值区间同一口径）；缺字段时返回 None。"""
    if not valuation:
        return None
    wacc = valuation.get("capital_cost_wacc") or {}
    rf = (valuation.get("underlying_facts") or {}).get("risk_free_rate")
    if not isinstance(wacc.get("wacc_pct"), (int, float)) or not isinstance(rf, (int, float)):
        return None

    def ratio(key: str) -> Optional[float]:
        value = wacc.get(key)
        return round(float(value) / 100.0, 6) if isinstance(value, (int, float)) else None

    return {
        "risk_free_rate": float(rf),
        "beta": wacc.get("beta"),
        "wacc_detail": {
            "value": ratio("wacc_pct"),
            "wacc": ratio("wacc_pct"),
            "cost_of_equity": ratio("cost_of_equity_pct"),
            "after_tax_cost_of_debt": ratio("after_tax_cost_of_debt_pct"),
            "equity_weight": ratio("equity_weight_pct"),
            "debt_weight": ratio("debt_weight_pct"),
            "tax_basis": wacc.get("tax_basis"),
            "cost_of_debt_basis": wacc.get("kd_basis"),
            "growth_basis": wacc.get("growth_basis"),
        },
    }


def implied_growth(price: float, anchor: Dict[str, Any], shares: float, net_debt: float) -> Dict[str, Any]:
    """现价隐含的未来 5 年自由现金流年化增速；金额单位须与 anchor 一致（anchor 按什么 scale 取，shares/net_debt 也按什么）。"""
    from finance_tools.forensics_and_valuation.valuation import reverse_dcf

    return reverse_dcf(
        target_price=price,
        cash_flow=anchor["owner_fcf_m"],
        years=IMPLIED_GROWTH_YEARS,
        discount_rate=anchor["discount_rate"],
        terminal_growth=anchor["terminal_growth"],
        shares=shares,
        scope="FCFF",
        net_debt=net_debt,
        lower=IMPLIED_GROWTH_BOUNDS[0],
        upper=IMPLIED_GROWTH_BOUNDS[1],
    )
