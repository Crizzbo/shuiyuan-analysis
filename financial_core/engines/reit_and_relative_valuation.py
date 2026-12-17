# -*- coding: utf-8 -*-
"""REIT P/FFO Cap-Rate 定价、负现金流相对估值旁路与回购 ROIC 失真识别纯计算引擎.

严格处于四层架构底层 (`financial_core/`)，纯无状态确定性数值核算，零上层脚本依赖。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .filing_mapper import OfficialFilingMapper
from .debt_strain import apply_debt_strain
from .valuation_params import valuation_params_version


def analyze_roic_and_multiples(
    *,
    op_inc: Optional[float],
    tax_rate: float,
    equity: float,
    net_debt: Optional[float],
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
    if net_debt is not None:
        raw_ev = float(market_equity) + float(net_debt)
        ev_rounded: Optional[float] = round(raw_ev, 2)
        ev_valid = raw_ev > 0
        ev_to_ebit = round(raw_ev / op_inc, 2) if (ev_valid and op_inc is not None and op_inc > 0) else None
        ev_to_sales = round(raw_ev / rev, 2) if (ev_valid and rev is not None and rev > 0) else None
        ev_to_fcf = round(raw_ev / fcf, 2) if (ev_valid and fcf is not None and fcf > 0) else None
        net_debt_to_ebit = round(float(net_debt) / op_inc, 2) if (op_inc is not None and op_inc > 0) else None
    else:
        ev_rounded = None
        ev_to_ebit = None
        ev_to_sales = None
        ev_to_fcf = None
        net_debt_to_ebit = None

    fcf_yield_pct = round((fcf / market_equity) * 100.0, 2) if (fcf is not None and market_equity > 0) else None
    p_to_sales = round(market_equity / rev, 2) if (market_equity > 0 and rev is not None and rev > 0) else None
    p_to_fcf = round(market_equity / fcf, 2) if (market_equity > 0 and fcf is not None and fcf > 0) else None

    nopat = (op_inc * (1.0 - tax_rate)) if op_inc is not None else None
    nopat_to_assets_pct = (
        round((nopat / assets) * 100.0, 2)
        if (nopat is not None and assets > 1_000_000.0 and math.isfinite(nopat))
        else None
    )

    roic_pct: Optional[float] = None
    roic_minus_wacc_pct: Optional[float] = None
    if net_debt is not None:
        invested_capital = equity + float(net_debt)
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
        "enterprise_value": ev_rounded,
        "ev_to_ebit": ev_to_ebit,
        "ev_to_sales": ev_to_sales,
        "ev_to_fcf": ev_to_fcf,
        "p_to_sales": p_to_sales,
        "p_to_fcf": p_to_fcf,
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
    custom_discount_rate: Optional[float] = None,
    custom_terminal_growth: Optional[float] = None,
    sale_gain: Optional[float] = None,
    impairment: Optional[float] = None,
    cost_of_equity: Optional[float] = None,
    growth_cap: Optional[float] = None,
    multiple_caps: Optional[Dict[str, Any]] = None,
    preferred_dividends: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """计算权益型 REIT (equity_reit) P/FFO 与隐含资本化率 (Cap Rate) 三态估值走廊.

    sale_gain / impairment：出售房产收益与房产减值（调用方按开关传入；None 表示不调整）。
    cost_of_equity：给出时基准倍数 = 1 ÷（股权成本 − 增速），增速不超过 growth_cap；不给沿用经验资本化率。
    multiple_caps：{"conservative","base","optimistic","source_zh"}，三档倍数各不超过上市同类的市价倍数（调用方按开关传入）。
    preferred_dividends：优先股股息，从 FFO 里扣掉，得到普通股股东的 FFO（调用方按开关传入；None 不扣）。
    """
    if shares <= 0 or cur_price <= 0:
        return None

    if depreciation is not None and depreciation > 0:
        ffo = float(net_income) + float(depreciation)
        ffo_basis = "NET_INCOME_PLUS_DA"
        ffo_basis_zh = "净利润 + 折旧摊销"
        adjust_parts = []
        if sale_gain is not None and float(sale_gain) != 0.0:
            ffo -= float(sale_gain)
            adjust_parts.append("扣出售房产收益" if float(sale_gain) > 0 else "加回出售房产亏损")
        if impairment is not None and float(impairment) > 0:
            ffo += float(impairment)
            adjust_parts.append("加回房产减值")
        if preferred_dividends is not None and float(preferred_dividends) > 0:
            ffo -= float(preferred_dividends)
            adjust_parts.append("扣优先股股息")
        if adjust_parts:
            ffo_basis = "NAREIT_FFO"
            ffo_basis_zh = "净利润 + 折旧摊销，" + "、".join(adjust_parts)
    elif operating_cash_flow is not None and operating_cash_flow > 0:
        ffo = float(operating_cash_flow) * 0.85
        ffo_basis = "OCF_ADJUSTED_PROXY"
        ffo_basis_zh = "经营现金流 85% 代理口径"
    else:
        return None

    if not math.isfinite(ffo) or ffo <= 0:
        return None

    ffo_per_share = ffo / shares
    if custom_terminal_growth is not None and math.isfinite(custom_terminal_growth):
        affo_g = max(0.005, min(0.060, float(custom_terminal_growth)))
    else:
        affo_g = (
            max(0.012, min(0.045, float(raw_rev_cagr) * 0.55))
            if raw_rev_cagr is not None and math.isfinite(raw_rev_cagr)
            else 0.025
        )

    if custom_discount_rate is not None and math.isfinite(custom_discount_rate):
        base_cap = max(0.035, min(0.18, float(custom_discount_rate)))
        cons_cap = max(0.045, base_cap + 0.014)
        opt_cap = max(0.030, base_cap - 0.010)
    elif cost_of_equity is not None and math.isfinite(cost_of_equity):
        # 运营现金流按股权成本资本化（股东拿到的是扣完利息的现金），增速不超过永续增速
        g_cap = affo_g if growth_cap is None else min(affo_g, float(growth_cap))
        base_cap = max(0.045, float(cost_of_equity) - g_cap)
        cons_cap = max(0.055, base_cap + 0.014)
        opt_cap = max(0.040, base_cap - 0.010)
    else:
        cons_cap = max(0.055, risk_free_rate + 0.042 - affo_g * 0.5)
        base_cap = max(0.045, risk_free_rate + 0.028 - affo_g)
        opt_cap = max(0.040, risk_free_rate + 0.018 - min(0.050, affo_g * 1.25))

    cons_mult = round(min(22.0, max(6.5, 1.0 / cons_cap)), 2)
    base_mult = round(min(28.0, max(8.0, 1.0 / base_cap)), 2)
    opt_mult = round(min(32.0, max(10.0, 1.0 / opt_cap)), 2)

    caps_note = ""
    if multiple_caps:
        capped = []
        lim_c, lim_b, lim_o = (multiple_caps.get(k) for k in ("conservative", "base", "optimistic"))
        if lim_c and cons_mult > float(lim_c):
            cons_mult = round(float(lim_c), 2); cons_cap = 1.0 / cons_mult; capped.append(f"保守 {cons_mult:.1f}x")
        if lim_b and base_mult > float(lim_b):
            base_mult = round(float(lim_b), 2); base_cap = 1.0 / base_mult; capped.append(f"基准 {base_mult:.1f}x")
        if lim_o and opt_mult > float(lim_o):
            opt_mult = round(float(lim_o), 2); opt_cap = 1.0 / opt_mult; capped.append(f"乐观 {opt_mult:.1f}x")
        if capped:
            caps_note = (f"倍数按上市同类市价封顶（{multiple_caps.get('source_zh') or '上市房地产信托市价/FFO'}）："
                         + "、".join(capped) + "。")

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
                "description": f"基于 {ffo_basis_zh} 实算 FFO ({p_to_ffo:.1f}x 当前) 与 {base_cap * 100:.1f}% Cap Rate 基准锚",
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
            f"REIT 专属 P/FFO 定价切换：已按{ffo_basis_zh}实算 FFO "
            f"({currency_symbol}{ffo / 1e6:.1f}M, {currency_symbol}{ffo_per_share:.2f}/股)，避开重资产折旧对传统 FCFF 现金流的系统性低估。"
            + caps_note
        ),
        "multiple_caps_applied": bool(caps_note),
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


_ZERO_DEBT_MARKERS = (
    "完全无任何有息负债",
    "完全零有息负债",
    "完全无有息借款",
    "无任何有息负债",
    "零有息负债",
    "zero debt",
    "完全无净负债",
)


def enrich_jp_dossier_table(
    *,
    market: str,
    raw_table: Dict[str, Any],
    dossier: Optional[Dict[str, Any]],
    is_financial_industry: bool = False,
) -> Tuple[Dict[str, Any], Optional[str], bool]:
    """对已核验日股三表执行对称恒等补全、深潜现金抽取及有息债务完整性判定.

    严格禁止臆测有息债务：仅在明确披露零负债时记 0.0；若确未单独披露有息负债且非金融行业，
    标记 `debt_unverified_equity_only=True`，引导上层切换至纯市值相对估值倍数而非强算 DCF/EV。
    """
    tbl = dict(raw_table or {})
    notes: List[str] = []
    debt_unverified_equity_only = False
    if market != "JP" or not tbl:
        return tbl, None, False

    parsed_assets = OfficialFilingMapper.parse_optional_financial_number(tbl.get("total_assets"), "total_assets")
    parsed_liab = OfficialFilingMapper.parse_optional_financial_number(tbl.get("total_liabilities"), "total_liabilities")
    raw_eq_val = (
        tbl.get("stockholders_equity")
        if tbl.get("stockholders_equity") is not None
        else (tbl.get("equity") if tbl.get("equity") is not None else tbl.get("total_equity"))
    )
    parsed_eq = OfficialFilingMapper.parse_optional_financial_number(raw_eq_val, "stockholders_equity")

    if parsed_liab is None and parsed_assets is not None and parsed_eq is not None and parsed_assets > 0 and parsed_assets >= parsed_eq:
        parsed_liab = parsed_assets - parsed_eq
        tbl["total_liabilities"] = parsed_liab
    elif parsed_eq is None and parsed_assets is not None and parsed_liab is not None and parsed_assets > 0 and 0 <= parsed_liab <= parsed_assets:
        parsed_eq = parsed_assets - parsed_liab
        tbl["stockholders_equity"] = parsed_eq
        notes.append("按资产减负债恒等式对齐股东权益")

    deep = (dossier or {}).get("financial_statement_deep_dive") or {}
    cash_blk = deep.get("cash_and_liquidity") or {}
    debt_blk = deep.get("debt_structure_and_solvency") or {}

    if tbl.get("cash") is None and tbl.get("cash_and_equivalents") is None:
        raw_cash_txt = cash_blk.get("total_cash_and_equivalents")
        parsed_cash = OfficialFilingMapper.parse_optional_financial_number(raw_cash_txt, "cash_and_equivalents")
        if parsed_cash is not None and parsed_cash >= 0:
            tbl["cash_and_equivalents"] = parsed_cash

    if tbl.get("shares") is None and tbl.get("shares_outstanding") is None and tbl.get("diluted_shares") is None:
        ni_val = OfficialFilingMapper.parse_optional_financial_number(tbl.get("net_income"), "net_income")
        eps_val = OfficialFilingMapper.parse_optional_financial_number(tbl.get("eps"), "eps")
        if ni_val is not None and eps_val is not None and ni_val > 1_000_000.0 and eps_val > 0.5:
            tbl["shares"] = round(ni_val / eps_val, 0)

    debt_val = OfficialFilingMapper.parse_optional_financial_number(tbl.get("total_debt"), "total_debt")
    if debt_val is None:
        prose_blob = " ".join([
            str(cash_blk.get("net_cash_status") or ""),
            str(debt_blk.get("short_vs_long_term_debt") or ""),
            str(tbl.get("total_liabilities") or ""),
        ]).lower()
        if any(m in prose_blob for m in _ZERO_DEBT_MARKERS):
            tbl["total_debt"] = 0.0
            notes.append("档案披露无有息负债 (Debt=¥0)")
        else:
            tbl["total_debt"] = None
            debt_unverified_equity_only = True

    diag = f"东证三表标准化对齐：{'；'.join(notes)}" if notes else None
    return tbl, diag, debt_unverified_equity_only


def build_equity_only_relative_fallback(
    *,
    market_equity: float,
    net_inc: float,
    equity: float,
    rev: float,
    fcf: float,
    op_inc: Optional[float],
    assets: float,
    tax_rate: float,
    ratios: Dict[str, Any],
    currency_symbol: str,
) -> Dict[str, Any]:
    """当企业未拆分有息债务口径时，仅输出纯粹股权相对倍数 (P/E·P/B·P/S·FCF Yield)，绝不伪造 EV 或净负债."""
    p_to_e = round(market_equity / net_inc, 2) if (market_equity > 0 and net_inc > 0) else None
    p_to_b = round(market_equity / equity, 2) if (market_equity > 0 and equity > 0) else None
    p_to_sales = round(market_equity / rev, 2) if (market_equity > 0 and rev > 0) else None
    p_to_fcf = round(market_equity / fcf, 2) if (market_equity > 0 and fcf > 0) else None
    fcf_yield_pct = round((fcf / market_equity) * 100.0, 2) if market_equity > 0 else None
    nopat = (op_inc * (1.0 - tax_rate)) if op_inc is not None else None
    nopat_to_assets_pct = round((nopat / assets) * 100.0, 2) if (nopat is not None and assets > 1_000_000.0) else None

    parts: List[str] = [
        "当前东证决算摘要未单独拆分有息债务明细，为防误设零负债造成 EV 与 DCF 高估失真，已自动切换至纯股权相对估值倍数："
    ]
    if p_to_e is not None:
        parts.append(f"P/E = {p_to_e:.1f}x")
    if p_to_b is not None:
        parts.append(f"P/B = {p_to_b:.2f}x")
    if p_to_sales is not None:
        parts.append(f"P/S = {p_to_sales:.2f}x")
    if p_to_fcf is not None:
        parts.append(f"P/FCF = {p_to_fcf:.1f}x")
    if ratios.get("roe_pct") is not None:
        parts.append(f"ROE = {ratios['roe_pct']:.1f}%")
    if ratios.get("operating_margin_pct") is not None:
        parts.append(f"营业利润率 = {ratios['operating_margin_pct']:.1f}%")
    if market_equity > 0:
        parts.append(f"测算总市值 {currency_symbol}{market_equity / 1e9:.1f}B")

    mults: Dict[str, Any] = {
        "enterprise_value": None,
        "ev_to_ebit": None,
        "ev_to_sales": None,
        "ev_to_fcf": None,
        "p_to_e": p_to_e,
        "p_to_b": p_to_b,
        "p_to_sales": p_to_sales,
        "p_to_fcf": p_to_fcf,
        "fcf_yield_pct": fcf_yield_pct,
        "roic_pct": None,
        "roic_minus_wacc_pct": None,
        "nopat_to_assets_pct": nopat_to_assets_pct,
        "roic_distorted_by_buyback": False,
        "net_debt_to_ebit": None,
        "intangible_capex_adjusted": False,
        "sbc_adjusted": False,
        "stock_based_compensation": None,
    }
    return {
        "valuation_mode": "RELATIVE_MULTIPLES",
        "valuation_model": "EQUITY_RELATIVE_MULTIPLES",
        "valuation_model_zh": "股权相对估值锚 (P/E · P/B · P/FCF · 未拆分有息负债防误算)",
        "relative_valuation_note": " · ".join(parts),
        "valuation_multiples": mults,
    }


def assemble_valuation_payload(
    *,
    ticker: str,
    company_name: str,
    market: str,
    currency: str,
    currency_symbol: str,
    valuation_mode: str,
    valuation_model: str,
    valuation_model_zh: str,
    industry_id: str,
    industry_name_zh: str,
    cur_price: float,
    quote_timestamp: str,
    underlying_facts: Dict[str, Any],
    valuation_corridor: Optional[Dict[str, Any]],
    capital_cost_wacc: Dict[str, Any],
    profitability_ratios: Dict[str, Any],
    valuation_multiples: Dict[str, Any],
    valuation_diagnostics: List[str],
    method_version: Optional[str],
    input_sha256: Optional[str],
    implementation_path: Optional[str],
    relative_valuation_note: Optional[str] = None,
) -> Dict[str, Any]:
    """统一组装多模型估值输出信封载荷，消除 DCF / REIT / 相对估值分支间字典构建重复."""
    strain = underlying_facts.get("debt_strain")
    payload: Dict[str, Any] = {
        "ticker": ticker,
        "company_name": company_name,
        "market": market,
        "currency": currency,
        "currency_symbol": currency_symbol,
        "valuation_mode": valuation_mode,
        "valuation_model": valuation_model,
        "valuation_model_zh": valuation_model_zh,
        "industry_id": industry_id,
        "industry_name_zh": industry_name_zh,
        "current_price": cur_price,
        "quote_timestamp": quote_timestamp,
        "underlying_facts": underlying_facts,
        "valuation_corridor": apply_debt_strain(valuation_corridor, strain),
        "capital_cost_wacc": capital_cost_wacc,
        "profitability_ratios": profitability_ratios,
        "valuation_multiples": valuation_multiples,
        "valuation_diagnostics": [*valuation_diagnostics, strain["note_zh"]] if strain else valuation_diagnostics,
        "valuation_params_version": valuation_params_version(),  # 本次估值所用假设参数版本（三种估值路径共用）
        "calculation_provenance": {
            "method_version": method_version,
            "input_sha256": input_sha256,
            "implementation_path": implementation_path,
        },
    }
    if relative_valuation_note is not None:
        payload["relative_valuation_note"] = relative_valuation_note
    return payload
