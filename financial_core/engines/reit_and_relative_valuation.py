# -*- coding: utf-8 -*-
"""REIT P/FFO Cap-Rate 定价、负现金流相对估值旁路与回购 ROIC 失真识别纯计算引擎.

严格处于四层架构底层 (`financial_core/`)，纯无状态确定性数值核算，零上层脚本依赖。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional


def analyze_roic_and_multiples(
    *,
    op_inc: Optional[float],
    tax_rate: float,
    equity: float,
    net_debt: float,
    assets: float,
    rev: float,
    fcf: Optional[float],
    market_equity: float,
    wacc_value: Optional[float],
    intangible_capex_adjusted: bool = False,
    sbc_adjusted: bool = False,
    raw_sbc: Optional[float] = None,
    p_to_ffo: Optional[float] = None,
    implied_cap_rate_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """统一核算 EV 倍数、ROIC、NOPAT/总资产对照率与大额回购股本扭曲警示."""
    ev = max(0.0, float(market_equity) + float(net_debt))
    ev_to_ebit = round(ev / op_inc, 2) if (op_inc is not None and op_inc > 0) else None
    ev_to_sales = round(ev / rev, 2) if (rev is not None and rev > 0) else None
    ev_to_fcf = round(ev / fcf, 2) if (fcf is not None and fcf > 0) else None
    fcf_yield_pct = round((fcf / market_equity) * 100.0, 2) if (fcf is not None and market_equity > 0) else None
    net_debt_to_ebit = round(net_debt / op_inc, 2) if (op_inc is not None and op_inc > 0) else None

    nopat = (op_inc * (1.0 - tax_rate)) if op_inc is not None else None
    nopat_to_assets_pct = (
        round((nopat / assets) * 100.0, 2)
        if (nopat is not None and assets > 1_000_000.0 and math.isfinite(nopat))
        else None
    )

    invested_capital = equity + net_debt
    roic_pct: Optional[float] = None
    roic_minus_wacc_pct: Optional[float] = None
    if nopat is not None and invested_capital > 1_000_000.0 and math.isfinite(nopat):
        roic_raw = nopat / invested_capital
        roic_pct = round(roic_raw * 100.0, 2)
        if wacc_value is not None and math.isfinite(wacc_value):
            roic_minus_wacc_pct = round((roic_raw - wacc_value) * 100.0, 2)

    # 连续大额回购导致库藏股冲减净资产 (如 CAH, A, IHG)，分母缩水引发 ROIC 虚高 (>80% 或负股东权益)
    roic_distorted_by_buyback = bool(
        (equity <= 0.0 and assets > 1_000_000.0)
        or (roic_pct is not None and abs(roic_pct) > 80.0)
    )

    payload: Dict[str, Any] = {
        "enterprise_value": round(ev, 2),
        "ev_to_ebit": ev_to_ebit,
        "ev_to_sales": ev_to_sales,
        "ev_to_fcf": ev_to_fcf,
        "fcf_yield_pct": fcf_yield_pct,
        "roic_pct": roic_pct,
        "roic_minus_wacc_pct": roic_minus_wacc_pct,
        "nopat_to_assets_pct": nopat_to_assets_pct,
        "roic_distorted_by_buyback": roic_distorted_by_buyback,
        "net_debt_to_ebit": net_debt_to_ebit,
        "intangible_capex_adjusted": bool(intangible_capex_adjusted),
        "sbc_adjusted": bool(sbc_adjusted),
        "stock_based_compensation": raw_sbc,
    }
    if p_to_ffo is not None:
        payload["p_to_ffo"] = round(float(p_to_ffo), 2)
    if implied_cap_rate_pct is not None:
        payload["implied_cap_rate_pct"] = round(float(implied_cap_rate_pct), 2)
    return payload


def compute_reit_ffo_valuation(
    *,
    net_income: float,
    depreciation: Optional[float],
    operating_cash_flow: Optional[float],
    shares: float,
    cur_price: float,
    risk_free_rate: float,
    net_debt: float,
    assets: float,
    market_equity: float,
    raw_rev_cagr: Optional[float],
    currency_symbol: str,
) -> Optional[Dict[str, Any]]:
    """计算权益型 REIT (equity_reit) P/FFO 与隐含资本化率 (Cap Rate) 三态估值走廊."""
    if shares <= 0 or cur_price <= 0:
        return None

    if depreciation is not None and depreciation > 0:
        ffo = float(net_income) + float(depreciation)
        ffo_basis = "NET_INCOME_PLUS_DA"
    elif operating_cash_flow is not None and operating_cash_flow > 0:
        ffo = float(operating_cash_flow) * 0.85
        ffo_basis = "OCF_ADJUSTED_PROXY"
    else:
        return None

    if not math.isfinite(ffo) or ffo <= 0:
        return None

    ffo_per_share = ffo / shares
    affo_g = (
        max(0.012, min(0.045, float(raw_rev_cagr) * 0.55))
        if raw_rev_cagr is not None and math.isfinite(raw_rev_cagr)
        else 0.025
    )

    cons_cap = max(0.055, risk_free_rate + 0.042 - affo_g * 0.5)
    base_cap = max(0.045, risk_free_rate + 0.028 - affo_g)
    opt_cap = max(0.040, risk_free_rate + 0.018 - min(0.050, affo_g * 1.25))

    cons_mult = round(min(22.0, max(6.5, 1.0 / cons_cap)), 2)
    base_mult = round(min(28.0, max(8.0, 1.0 / base_cap)), 2)
    opt_mult = round(min(32.0, max(10.0, 1.0 / opt_cap)), 2)

    lev_ratio = net_debt / max(assets, 1.0) if assets > 0 else 0.0
    lev_factor = max(0.75, 1.0 - (lev_ratio - 0.55) * 0.8) if lev_ratio > 0.55 else 1.0

    floor_val = max(0.0, round(ffo_per_share * cons_mult * lev_factor, 2))
    fair_val = max(0.0, round(ffo_per_share * base_mult * lev_factor, 2))
    target_val = max(0.0, round(ffo_per_share * opt_mult * lev_factor, 2))

    p_to_ffo = round(cur_price / ffo_per_share, 2)
    ev = max(1_000_000.0, market_equity + max(0.0, net_debt))
    implied_cap_rate_pct = round((ffo / ev) * 100.0, 2)
    mos_pct = round(((fair_val - cur_price) / fair_val) * 100.0, 2) if fair_val > 0 else -100.0

    if cur_price < floor_val:
        verdict_grade = "DEEPLY_UNDERVALUED"
        verdict_zh = (
            f"REIT 深度折价 · 现价 {currency_symbol}{cur_price:.2f} 低于严苛 P/FFO {cons_mult:.1f}x 底线 "
            f"({currency_symbol}{floor_val:.2f})，隐含 FFO 收益率较高 ({p_to_ffo:.1f}x P/FFO)。"
        )
    elif floor_val <= cur_price <= fair_val:
        verdict_grade = "FAIR_TO_UNDERVALUED"
        verdict_zh = (
            f"REIT 具备安全边际 · 现价处于基准 P/FFO {base_mult:.1f}x ({currency_symbol}{fair_val:.2f}) 下方，"
            f"当前 P/FFO {p_to_ffo:.1f}x，隐含资本化率 {implied_cap_rate_pct:.2f}%。"
        )
    elif fair_val < cur_price <= target_val:
        verdict_grade = "FAIR_TO_OPTIMISTIC"
        verdict_zh = (
            f"REIT 估值合理偏高 · 当前 P/FFO {p_to_ffo:.1f}x 高于基准锚 {base_mult:.1f}x ({currency_symbol}{fair_val:.2f})，"
            f"达乐观 {opt_mult:.1f}x ({currency_symbol}{target_val:.2f}) 需租金/降息催化。"
        )
    else:
        verdict_grade = "OVERVALUED"
        verdict_zh = (
            f"REIT 估值溢价显著 · 当前 P/FFO {p_to_ffo:.1f}x 已超越乐观靶心 {opt_mult:.1f}x ({currency_symbol}{target_val:.2f})，"
            "隐含 Cap Rate 偏窄，对长端利率反弹敏感。"
        )

    growth_pct = round(affo_g * 100.0, 1)
    cons_ev = round(floor_val * shares + max(0.0, net_debt), 2)
    base_ev = round(fair_val * shares + max(0.0, net_debt), 2)
    opt_ev = round(target_val * shares + max(0.0, net_debt), 2)

    return {
        "ffo": round(ffo, 2),
        "ffo_per_share": round(ffo_per_share, 2),
        "ffo_basis": ffo_basis,
        "p_to_ffo": p_to_ffo,
        "implied_cap_rate_pct": implied_cap_rate_pct,
        "floor_val": floor_val,
        "fair_val": fair_val,
        "target_val": target_val,
        "margin_of_safety_pct": mos_pct,
        "verdict_grade": verdict_grade,
        "valuation_verdict": verdict_zh,
        "base_discount_rate": base_cap,
        "base_terminal_growth": affo_g,
        "base_growth_rates": [affo_g] * 5,
        "corridor": {
            "conservative_floor": {
                "value_per_share": floor_val,
                "equity_value": round(floor_val * shares, 2),
                "enterprise_value": cons_ev,
                "discount_rate_pct": round(cons_cap * 100, 1),
                "terminal_growth_pct": growth_pct,
                "growth_rates_pct": [round(growth_pct * 0.7, 1)] * 3,
                "label": "保守底价",
                "scenario_status": "DEFENSIVE_FLOOR",
                "scenario_tag": f"P/FFO {cons_mult:.1f}x",
                "description": f"以严苛要求回报率 {cons_cap * 100:.1f}% 倒推 {cons_mult:.1f}x FFO 物业防御底线",
            },
            "base_fair_value": {
                "value_per_share": fair_val,
                "equity_value": round(fair_val * shares, 2),
                "enterprise_value": base_ev,
                "discount_rate_pct": round(base_cap * 100, 1),
                "terminal_growth_pct": growth_pct,
                "growth_rates_pct": [growth_pct] * 3,
                "forecast": [],
                "label": "中性公允价",
                "scenario_status": "FAIR_VALUE_ANCHOR",
                "scenario_tag": f"P/FFO {base_mult:.1f}x",
                "description": f"基于 Net Income + D&A 实算 FFO ({p_to_ffo:.1f}x 当前) 与 {base_cap * 100:.1f}% Cap Rate 基准锚",
            },
            "optimistic_target": {
                "value_per_share": target_val,
                "equity_value": round(target_val * shares, 2),
                "enterprise_value": opt_ev,
                "discount_rate_pct": round(opt_cap * 100, 1),
                "terminal_growth_pct": growth_pct,
                "growth_rates_pct": [round(min(5.0, growth_pct * 1.25), 1)] * 3,
                "label": "乐观靶心价",
                "scenario_status": "GROWTH_TARGET",
                "scenario_tag": f"P/FFO {opt_mult:.1f}x",
                "description": f"降息扩张与租约景气下按 {opt_cap * 100:.1f}% Cap Rate ({opt_mult:.1f}x P/FFO) 测算上沿",
            },
            "current_price": cur_price,
            "margin_of_safety_pct": mos_pct,
            "verdict_grade": verdict_grade,
            "valuation_verdict": verdict_zh,
        },
        "diagnostic": (
            f"REIT 专属 P/FFO 定价切换：已按净利润 + 折旧摊销实算 FFO "
            f"(${ffo / 1e6:.1f}M, ${ffo_per_share:.2f}/股)，避开重资产折旧对传统 FCFF 现金流的系统性低估。"
        ),
    }


def build_relative_multiples_fallback(
    *,
    fcf: float,
    multiples: Dict[str, Any],
    ratios: Dict[str, Any],
    currency_symbol: str,
) -> Dict[str, Any]:
    """为负自由现金流或重资本开支周期公司构建相对估值锚结构（不伪造 DCF 公平价格）."""
    ev_sales = multiples.get("ev_to_sales")
    ev_ebit = multiples.get("ev_to_ebit")
    gm = ratios.get("gross_margin_pct")
    om = ratios.get("operating_margin_pct")
    nopat_a = multiples.get("nopat_to_assets_pct")

    summary_parts: List[str] = [
        f"当前口径 Owner FCF 为 {currency_symbol}{fcf / 1e6:.1f}M（负自由现金流/重资本开支扩张期），"
        "严禁以负现金流强行外推多阶段 DCF 公允价，已切换至相对估值倍数锚。"
    ]
    if ev_sales is not None:
        summary_parts.append(f"EV/Sales = {ev_sales:.2f}x")
    if ev_ebit is not None:
        summary_parts.append(f"EV/EBIT = {ev_ebit:.2f}x")
    if gm is not None:
        summary_parts.append(f"毛利率 = {gm:.1f}%")
    if om is not None:
        summary_parts.append(f"营业利润率 = {om:.1f}%")
    if nopat_a is not None:
        summary_parts.append(f"NOPAT/总资产 = {nopat_a:.2f}%")

    return {
        "valuation_mode": "RELATIVE_MULTIPLES",
        "valuation_model": "EV_SALES_EBIT_RELATIVE_MULTIPLES",
        "valuation_model_zh": "负自由现金流相对估值锚 (EV/Sales · EV/EBIT · 不强算假 DCF)",
        "relative_valuation_note": " · ".join(summary_parts),
    }
