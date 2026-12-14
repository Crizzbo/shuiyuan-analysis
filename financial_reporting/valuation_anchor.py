# -*- coding: utf-8 -*-
"""个股页面的估值锚：同一页面所有模块（估值区间、25 项指标、市场隐含增速）只读同一份估值结果。

页面展示哪一份估值由 company_analysis_mixin.resolve_display_valuation 决定（当日收盘后快照优先，
没有当日快照才现场试算）。本模块只做两件事：
1. 从那份估值里取出折现率、永续增长、首年现金流、无风险利率与资本成本明细（corridor_anchor、capital_inputs）；
2. 把估值区间已经算好的“市场隐含增速”（valuation_corridor.market_implied_growth）交给页面探针与 25 项指标。
不在这里另算任何折现率或隐含增速，避免同一页面出现两个隐含增速。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

IMPLIED_GROWTH_YEARS = 5
# 反推增速的搜索区间与估值区间共用一份，避免两处写出不同的范围
from financial_core.engines.valuation_corridor_builder import IMPLIED_GROWTH_BOUNDS  # noqa: E402


def residual_income_anchor(valuation: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """个股页按剩余收益（银行、保险、托管与券商、受监管公用事业）估值时，取中性情景的每股价值与股权成本。"""
    if not valuation or valuation.get("valuation_mode") != "RESIDUAL_INCOME":
        return None
    base = (valuation.get("valuation_corridor") or {}).get("base_fair_value") or {}
    per_share, discount_pct = base.get("value_per_share"), base.get("discount_rate_pct")
    if not (isinstance(per_share, (int, float)) and per_share > 0 and isinstance(discount_pct, (int, float))):
        return None
    terminal_pct = base.get("terminal_growth_pct")
    return {
        "value_per_share": float(per_share),
        "cost_of_equity": round(float(discount_pct) / 100.0, 4),
        "terminal_growth": round(float(terminal_pct) / 100.0, 4) if isinstance(terminal_pct, (int, float)) else None,
    }


def corridor_anchor(valuation: Optional[Dict[str, Any]], scale: float = 1.0) -> Optional[Dict[str, Any]]:
    """从 DCF 估值结果取出中性情景的锚定参数；金额除以 scale（25 项指标按百万计）。非 DCF 或缺字段时返回 None。"""
    if not valuation or valuation.get("valuation_mode") != "DCF":
        return None
    base = (valuation.get("valuation_corridor") or {}).get("base_fair_value") or {}
    forecast = base.get("forecast") or []
    growth_pct = base.get("growth_rates_pct") or []
    discount_pct, terminal_pct, per_share = base.get("discount_rate_pct"), base.get("terminal_growth_pct"), base.get("value_per_share")
    terminal_discount_pct = base.get("terminal_discount_rate_pct")
    if not isinstance(terminal_discount_pct, (int, float)):
        terminal_discount_pct = discount_pct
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
        # 永续期折现率（贝塔回归到成熟水平后的长期资本成本）；只有一个折现率的简化模型用它
        "terminal_discount_rate": round(float(terminal_discount_pct) / 100.0, 4),
        "growth_rates": [round(float(g) / 100.0, 4) for g in growth_pct],
        # 终值现金流占第 10 年现金流的比例（永续期再投资上限）；只有一个折现率的简化模型按同一比例下调终值
        "terminal_cash_flow_ratio": float((base.get("terminal_reinvestment") or {}).get("terminal_cash_flow_ratio") or 1.0),
        # 首年预测现金流按首年增速折回当年，作为反推增速的起点现金流
        "owner_fcf_m": first_cf / (1.0 + g0) if (1.0 + g0) > 0 else 0.0,
        "forecast_m": forecast_scaled,
        # 估值区间在同一现金流、折现率与预测期上反推的市场隐含增速（唯一来源）
        "market_implied_growth": (valuation.get("valuation_corridor") or {}).get("market_implied_growth"),
        "implied_price": (valuation.get("valuation_corridor") or {}).get("current_price"),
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


def anchor_flat_growth(anchor: Dict[str, Any], years: int) -> float:
    """估值区间前 years 年增长路径的复合平均增速：固定期限现金流折现与蒙特卡洛按同一条增长路径取一个平均值。"""
    path = [float(g) for g in (anchor.get("growth_rates") or [])][:max(1, int(years))]
    if not path:
        return 0.0
    compound = 1.0
    for g in path:
        compound *= 1.0 + g
    return round(compound ** (1.0 / len(path)) - 1.0, 4) if compound > 0 else round(sum(path) / len(path), 4)


def apply_terminal_cash_flow_ratio(result: Dict[str, Any], inputs: Dict[str, Any], ratio: float) -> Dict[str, Any]:
    """固定期限现金流折现（fixed_dcf）按估值区间中性情景的终值现金流比例下调终值。

    终值 = 末年现金流 ×（1 + 永续增速）÷（折现率 − 永续增速），折回 years 年；比例小于 1 时扣减差额，
    与计算器同一公式。ratio 不在 (0, 1) 内时原样返回。
    """
    if not (0.0 < ratio < 1.0):
        return result
    cf, g, r, tg, n = (float(inputs[k]) for k in ("cash_flow", "growth_rate", "discount_rate", "terminal_growth", "years"))
    cut = (1.0 - ratio) * cf * (1.0 + g) ** n * (1.0 + tg) / (r - tg) / (1.0 + r) ** n
    equity = float(result["equity_value"]) - cut
    return dict(result, enterprise_value=float(result["enterprise_value"]) - cut, equity_value=equity,
                value_per_share=equity / float(inputs["shares"]), terminal_cash_flow_ratio=round(ratio, 4))


def anchor_net_debt_m(anchor: Dict[str, Any]) -> float:
    """估值区间从企业价值减到股权价值时用的净负债（百万口径）：企业价值减股权价值。"""
    return float(anchor.get("enterprise_value_m") or 0.0) - float(anchor.get("equity_value_m") or 0.0)


def implied_growth(price: float, anchor: Dict[str, Any], shares: float, net_debt: float) -> Dict[str, Any]:
    """现价隐含的未来 5 年现金流年均增速：直接取估值区间算好的结果，不另行反推。

    估值区间按中性情景的起点现金流、折现率、永续增速和完整预测期反推（前 5 年按同一增速，之后线性过渡到永续增速），
    这里只换成页面探针与 25 项指标使用的格式。price、shares、net_debt 保留在签名里供调用方传入，
    不参与计算；估值区间没有这项结果时返回 unavailable，不退回另一套 5 年模型。
    """
    block = anchor.get("market_implied_growth") if anchor else None
    if not isinstance(block, dict) or not block.get("solve_status"):
        return {"status": "unavailable", "implied_growth": None, "source": "valuation_corridor",
                "note": "估值区间没有算出市场隐含增速"}
    pct = block.get("cash_flow_growth_5y_pct")
    result: Dict[str, Any] = {
        "source": "valuation_corridor",
        "target_price": anchor.get("implied_price"),
        "years": IMPLIED_GROWTH_YEARS,
        "text": block.get("text"),
        "band": block.get("band"),
        "scenario_equivalent_growth_pct": block.get("scenario_equivalent_growth_pct"),
        "lower_price": None,
        "upper_price": None,
    }
    if block.get("solve_status") == "SOLVED" and isinstance(pct, (int, float)):
        result.update(status="converged", implied_growth=round(float(pct) / 100.0, 4), iterations=40)
    else:
        result.update(status="outside_bounds", implied_growth=None,
                      direction="above" if block.get("solve_status") == "ABOVE_RANGE" else "below")
    return result
