"""多阶段 DCF 与金融机构剩余收益估值走廊核心计算构建器 (Layer 1: financial_core).

从终端混合控制器中剥离纯无状态数学折现、Owner FCF 校准、增长率阶梯与三态情景走廊合成逻辑，
保持表现层精简且核心金融数学完全可独立单测。
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Tuple


def calibrate_owner_fcf(
    *,
    fcf: float,
    net_inc: float,
    adj_cash_flow: Optional[float],
    depreciation: Optional[float],
    capex: Optional[float],
    intangible_capex: Optional[float],
    sbc: Optional[float],
    currency_symbol: str,
    diagnostics: List[str],
) -> Tuple[float, bool, bool]:
    """执行无形资本开支扣减、单期营运资金扰动收敛及 SBC 全额扣减校准."""
    intangible_adjusted = False
    sbc_adjusted = False
    if adj_cash_flow is not None:
        return adj_cash_flow, intangible_adjusted, sbc_adjusted

    out_fcf = fcf
    if (
        intangible_capex is not None
        and intangible_capex > 0
        and depreciation is not None
        and depreciation > abs(capex or 0.0) * 3.5
        and out_fcf > intangible_capex
    ):
        out_fcf = round(out_fcf - intangible_capex, 2)
        intangible_adjusted = True
        diagnostics.append(
            f"经济自由现金流校准：D&A 远超 PP&E 资本开支，已扣减经常性无形/用户资产新增支出 ({currency_symbol}{intangible_capex / 1e6:.1f}M)"
        )

    if net_inc > 0 and out_fcf > net_inc * 3.5 and (depreciation or 0.0) < out_fcf * 0.25:
        raw_orig = out_fcf
        out_fcf = round(
            max(net_inc * 1.25 + max(0.0, (depreciation or 0.0) - abs(capex or 0.0)), net_inc * 2.0),
            2,
        )
        diagnostics.append(
            f"营运资金异常扰动校准：单期 FCF ({currency_symbol}{raw_orig / 1e6:.1f}M) 远超净利润 ({raw_orig / net_inc:.1f}x) 且非由 D&A 驱动，已按稳态现金转化 ({currency_symbol}{out_fcf / 1e6:.1f}M) 收敛"
        )

    if sbc is not None and sbc > 0 and out_fcf > 0 and sbc > out_fcf * 0.18:
        out_fcf = round(out_fcf - sbc, 2)
        sbc_adjusted = True
        diagnostics.append(
            f"真实股东自由现金流 (Owner FCF) 校准：股权激励 (SBC {currency_symbol}{sbc / 1e6:.1f}M) 占报表 FCF 偏高，已全额扣减稀释成本"
        )
    return out_fcf, intangible_adjusted, sbc_adjusted


def compute_profitability_ratios(
    calc_fn: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    *,
    rev: float,
    gross_prof: float,
    op_inc: float,
    net_inc: float,
    assets: float,
    equity: float,
    fcf: float,
) -> Dict[str, Any]:
    """基于平账三表事实调用底层比率模型计算盈利与现金流转化指标."""
    ratios: Dict[str, Any] = {}
    try:
        if equity > 0 and net_inc != 0:
            ratios["roe_pct"] = round(calc_fn("financial_ratio", {"operation": "roe", "numerator": net_inc, "denominator": equity})["result"]["value"] * 100.0, 2)
        if assets > 0 and net_inc != 0:
            ratios["roa_pct"] = round(calc_fn("financial_ratio", {"operation": "roa", "numerator": net_inc, "denominator": assets})["result"]["value"] * 100.0, 2)
        if rev > 0 and gross_prof > 0:
            ratios["gross_margin_pct"] = round(calc_fn("financial_ratio", {"operation": "gross_margin", "numerator": gross_prof, "denominator": rev})["result"]["value"] * 100.0, 2)
        if rev > 0 and op_inc != 0:
            ratios["operating_margin_pct"] = round(calc_fn("financial_ratio", {"operation": "operating_margin", "numerator": op_inc, "denominator": rev})["result"]["value"] * 100.0, 2)
        if net_inc > 0 and fcf > 0:
            ratios["fcf_conversion_pct"] = round((fcf / net_inc) * 100.0, 2)
    except Exception:
        pass
    return ratios


def build_growth_and_discount_scenarios(
    *,
    clean_ticker: str,
    market: str,
    industry_id: str,
    rev: float,
    op_inc: Optional[float],
    net_debt: Optional[float],
    market_equity: float,
    risk_free_rate: float,
    computed_wacc: float,
    raw_growth: Any,
    raw_rev_cagr: Optional[float],
    raw_fcf_cagr: Optional[float],
    adj_discount_rate: Optional[float],
    adj_terminal_growth: Optional[float],
    diagnostics: List[str],
) -> Dict[str, Any]:
    """构建保守/基准/乐观三态增长曲线与风险调节后折现参数."""
    base_term_g = adj_terminal_growth if adj_terminal_growth is not None else (0.015 if market == "JP" else 0.025)
    if adj_discount_rate is not None:
        base_r = adj_discount_rate
    else:
        spread = 0.030 if industry_id in ("utilities", "equity_reit") else (0.042 if market == "JP" else 0.038)
        asset_floor = round(risk_free_rate + spread, 4)
        base_r = round(max(base_term_g + 0.015, computed_wacc, asset_floor), 4)
        if asset_floor > computed_wacc + 0.004:
            diagnostics.append(
                f"无杠杆资产折现下沿保护：避免低波动或债务税盾将折现率压低至 {asset_floor * 100:.1f}% 以下"
            )

    growth_basis = "CURATED_TIER_FALLBACK"
    is_neg_trend = False
    if isinstance(raw_growth, list) and len(raw_growth) >= 1:
        base_rates = [float(g) for g in raw_growth]
        if not all(math.isfinite(g) for g in base_rates):
            raise ValueError("growth_rates 包含 NaN/Inf")
        growth_basis = "USER_CUSTOM"
    elif isinstance(raw_growth, str) and raw_growth.strip():
        base_rates = [float(x.strip()) / 100.0 for x in raw_growth.split(",") if x.strip()]
        if not base_rates or not all(math.isfinite(g) for g in base_rates):
            raise ValueError("growth_rates 解析失败")
        growth_basis = "USER_CUSTOM"
    elif raw_rev_cagr is not None or raw_fcf_cagr is not None:
        eff_fcf = raw_fcf_cagr
        if raw_rev_cagr is not None and raw_fcf_cagr is not None:
            fcf_cap = max(0.12, max(0.0, raw_rev_cagr) * 2.0 + 0.06)
            eff_fcf = max(-0.15, min(fcf_cap, raw_fcf_cagr))
        blended = (
            0.65 * raw_rev_cagr + 0.35 * eff_fcf
            if (raw_rev_cagr is not None and eff_fcf is not None)
            else (raw_rev_cagr if raw_rev_cagr is not None else float(eff_fcf))
        )
        if blended < 0.0:
            is_neg_trend = True
            g1 = round(max(-0.04, blended * 0.6), 4)
            base_term_g = min(base_term_g, 0.010 if market == "JP" else 0.015)
            base_rates = [round(g1 * (1.0 - s * 0.22) + base_term_g * (s * 0.22), 4) for s in range(5)]
            growth_basis = "XBRL_NEGATIVE_TREND_CONSERVATIVE"
            diagnostics.append(
                f"营收收缩防护：近 3 年复合增速 {blended * 100:.1f}%，已解除正增长下限并下调永续增速至 {base_term_g * 100:.1f}%"
            )
        else:
            g1 = round(max(0.01, min(0.24, blended)), 4)
            ebit_margin = (op_inc / rev) if (rev > 0 and op_inc is not None) else None
            if (
                ebit_margin is not None
                and ebit_margin < 0.08
                and industry_id not in ("software", "semiconductors", "biotech", "digital_platforms")
                and g1 > 0.15
            ):
                g1 = 0.15
                diagnostics.append(
                    f"低营业利润率分销/服务约束：实测营业利润率 {ebit_margin * 100:.1f}% (<8%)，5年初始增速封顶 15.0%"
                )
            base_rates = [
                round(max(base_term_g + 0.005, g1 * (1.0 - s * 0.18) + base_term_g * (s * 0.18)), 4)
                for s in range(5)
            ]
            growth_basis = "XBRL_HISTORICAL_CAGR"
    elif clean_ticker in ("NVDA", "AMD", "PLTR", "TSLA"):
        base_rates = [0.22, 0.18, 0.14, 0.10, 0.06]
    elif clean_ticker in ("AAPL", "MSFT", "GOOGL", "META", "AVGO", "TSM", "8035", "6857"):
        base_rates = [0.13, 0.11, 0.09, 0.07, 0.05]
    elif industry_id in ("autos", "oil_gas", "metals_mining", "chemicals", "transport_logistics"):
        base_rates = [0.045, 0.038, 0.032, 0.025, 0.020]
    else:
        base_rates = [0.08, 0.07, 0.055, 0.045, 0.035]

    is_extreme_lev = net_debt is not None and (net_debt > market_equity * 1.0 or (op_inc and op_inc > 0 and net_debt / op_inc > 4.5))
    is_mod_lev = net_debt is not None and net_debt > market_equity * 0.65 and (raw_rev_cagr is None or raw_rev_cagr < 0.06)
    if adj_discount_rate is None and (is_extreme_lev or is_mod_lev):
        lev_spread = 0.048 if is_extreme_lev else 0.035
        base_r = round(max(base_r, risk_free_rate + lev_spread), 4)
        base_term_g = min(base_term_g, 0.015)
        diagnostics.append(
            f"高杠杆保守校准：净负债/市值比 {(float(net_debt or 0.0) / max(market_equity, 1.0)) * 100:.0f}% 偏高，下调永续增速并设定风险折现率 {base_r * 100:.1f}%"
        )

    if base_term_g >= base_r:
        base_term_g = round(base_r - 0.015, 3)

    cons_r = min(0.16, base_r + 0.015)
    cons_term_g = max(0.008 if market == "JP" else 0.01, base_term_g - 0.01)
    cons_rates = (
        [round(min(g - 0.005, g * 0.5 - 0.005), 4) for g in base_rates]
        if is_neg_trend
        else [max(0.005, round(g * 0.45, 4)) for g in base_rates]
    )
    opt_term_g = min(0.035, base_term_g + 0.005)
    opt_r = max(opt_term_g + 0.015, min(0.15, base_r - 0.01))
    opt_rates = [
        min(0.35, round((g * 1.45) if g >= 0 else max(g * 0.55, g + 0.02), 4))
        for g in base_rates
    ]

    return {
        "growth_basis": growth_basis,
        "base_discount_rate": base_r,
        "base_terminal_growth": base_term_g,
        "base_growth_rates": base_rates,
        "cons_discount_rate": cons_r,
        "cons_terminal_growth": cons_term_g,
        "cons_growth_rates": cons_rates,
        "opt_discount_rate": opt_r,
        "opt_terminal_growth": opt_term_g,
        "opt_growth_rates": opt_rates,
    }


def execute_corridor_valuation(
    calc_fn: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    *,
    use_residual_income: bool,
    cur_price: float,
    currency_symbol: str,
    shares: float,
    equity: float,
    net_inc: float,
    fcf: float,
    net_debt: Optional[float],
    ke_val_dec: float,
    adj_discount_rate: Optional[float],
    scenarios: Dict[str, Any],
) -> Dict[str, Any]:
    """执行三态剩余收益 (银行/保险) 或多阶段 FCFF DCF 测算，组装估值走廊与安全边际评级."""
    base_r = scenarios["base_discount_rate"]
    cons_r = scenarios["cons_discount_rate"]
    opt_r = scenarios["opt_discount_rate"]
    base_tg = scenarios["base_terminal_growth"]
    cons_tg = scenarios["cons_terminal_growth"]
    opt_tg = scenarios["opt_terminal_growth"]
    base_g = scenarios["base_growth_rates"]
    cons_g = scenarios["cons_growth_rates"]
    opt_g = scenarios["opt_growth_rates"]
    growth_basis = scenarios["growth_basis"]

    if use_residual_income:
        ke = max(base_tg + 0.015, adj_discount_rate if adj_discount_rate is not None else ke_val_dec)
        bvps = equity / shares
        trailing_roe = max(-0.15, min(0.28, net_inc / equity)) if equity > 0 else 0.10
        if growth_basis == "USER_CUSTOM" and base_g:
            padded = (base_g + [base_g[-1]] * 5)[:5]
            base_roes = [round(max(-0.15, min(0.45, r)), 4) for r in padded]
            base_term_roe = base_roes[-1]
        else:
            base_term_roe = round(max(0.02, min(0.18, trailing_roe * 0.45 + ke * 0.50)), 4)
            base_roes = [round(trailing_roe * (1.0 - 0.18 * s) + base_term_roe * (0.18 * s), 4) for s in range(5)]
        retention = [0.65] * 5

        cons_r = min(0.16, ke + 0.015)
        cons_term_roe = round(max(0.01, base_term_roe * 0.72), 4)
        cons_roes = [
            round(max(-0.22, (r * 0.78) if r >= 0 else (r * 1.22)), 4)
            for r in base_roes
        ]

        opt_r = max(opt_tg + 0.015, ke - 0.008)
        opt_term_roe = round(min(0.24, max(0.04, base_term_roe * 1.18)), 4)
        opt_roes = [
            round(min(0.35, (r * 1.15) if r >= 0 else (r * 0.85)), 4)
            for r in base_roes
        ]
        base_r = ke
        if growth_basis != "USER_CUSTOM":
            growth_basis = "FINANCIAL_RESIDUAL_INCOME_ROE"

        dcf_base = calc_fn("residual_income", {
            "book_value_per_share": bvps, "roe_rates": base_roes, "retention_rates": retention,
            "cost_of_equity": ke, "terminal_roe": base_term_roe, "terminal_growth": base_tg,
        })
        dcf_cons = calc_fn("residual_income", {
            "book_value_per_share": bvps, "roe_rates": cons_roes, "retention_rates": retention,
            "cost_of_equity": cons_r, "terminal_roe": cons_term_roe, "terminal_growth": cons_tg,
        })
        dcf_opt = calc_fn("residual_income", {
            "book_value_per_share": bvps, "roe_rates": opt_roes, "retention_rates": retention,
            "cost_of_equity": opt_r, "terminal_roe": opt_term_roe, "terminal_growth": opt_tg,
        })
        sc_cons_g, sc_base_g, sc_opt_g = cons_roes, base_roes, opt_roes
    else:
        fcff_net_debt = float(net_debt or 0.0)
        dcf_base = calc_fn("multistage_dcf", {
            "cash_flow": fcf, "growth_rates": base_g, "discount_rate": base_r,
            "terminal_growth": base_tg, "shares": shares, "net_debt": fcff_net_debt, "scope": "FCFF",
        })
        dcf_cons = calc_fn("multistage_dcf", {
            "cash_flow": fcf, "growth_rates": cons_g, "discount_rate": cons_r,
            "terminal_growth": cons_tg, "shares": shares, "net_debt": fcff_net_debt, "scope": "FCFF",
        })
        dcf_opt = calc_fn("multistage_dcf", {
            "cash_flow": fcf, "growth_rates": opt_g, "discount_rate": opt_r,
            "terminal_growth": opt_tg, "shares": shares, "net_debt": fcff_net_debt, "scope": "FCFF",
        })
        sc_cons_g, sc_base_g, sc_opt_g = cons_g, base_g, opt_g

    fair_val = max(0.0, round(float(dcf_base["result"]["value_per_share"]), 2))
    floor_val = min(fair_val, max(0.0, round(float(dcf_cons["result"]["value_per_share"]), 2)))
    target_val = max(fair_val, max(0.0, round(float(dcf_opt["result"]["value_per_share"]), 2)))
    mos_pct = round(((fair_val - cur_price) / fair_val) * 100.0, 2) if fair_val > 0 else -100.0

    if fair_val <= 0.0:
        verdict = (
            f"超额回报侵蚀预警 · 当前净资产回报率 (ROE) 显著低于股权资本成本 (Ke={base_r * 100:.1f}%)，"
            f"剩余收益折现净值低于账面净资产缓冲（股东权益受有限责任保护计 {currency_symbol}0.00），需核验盈利修复拐点。"
            if use_residual_income
            else (
                f"债务重压预警 · 当前净负债高于保守现金流折现企业价值（股东权益受有限责任保护计 {currency_symbol}0.00），"
                "单期自由现金流偏弱不足以覆盖债务本息，需核验非经常性资本开支或盈利修复拐点。"
            )
        )
        grade = "OVERVALUED"
    elif cur_price < floor_val:
        verdict = f"深度低估 · 当前市价 ({currency_symbol}{cur_price:.2f}) 已跌破保守底线估值 ({currency_symbol}{floor_val:.2f})，拥有高达 {mos_pct}% 的安全边际，内生自由现金流对企业市值提供强劲支撑。"
        grade = "DEEPLY_UNDERVALUED"
    elif cur_price <= fair_val:
        verdict = f"合理偏低估 · 当前市价处于基准公允价值 ({currency_symbol}{fair_val:.2f}) 下方，具备 {mos_pct}% 的安全边际，下行空间受坚实业务基本面保护，具备优良投资性价比。"
        grade = "FAIR_TO_UNDERVALUED"
    elif cur_price <= target_val:
        verdict = f"合理偏充分 · 股价较基准公允价值溢价 {abs(mos_pct)}%，已基本反映当前稳态盈利预期；达成乐观成长靶心 ({currency_symbol}{target_val:.2f}) 需依托行业新一轮增量催化。"
        grade = "FAIR_TO_OPTIMISTIC"
    else:
        verdict = f"估值透支 · 股价已超越乐观成长靶心 ({currency_symbol}{target_val:.2f})，充分反映甚至透支了未来数年的高景气预期，短期需警惕估值压缩与市场情绪波动风险。"
        grade = "OVERVALUED"

    corridor_block = {
        "conservative_floor": {
            "value_per_share": floor_val,
            "equity_value": dcf_cons["result"].get("equity_value", round(floor_val * shares, 2)),
            "enterprise_value": dcf_cons["result"].get("enterprise_value"),
            "discount_rate_pct": round(cons_r * 100, 1),
            "terminal_growth_pct": round(cons_tg * 100, 1),
            "growth_rates_pct": [round(r * 100, 1) for r in sc_cons_g],
            "label": "保守底价",
            "scenario_status": "DEFENSIVE_FLOOR",
            "scenario_tag": "严苛防御",
            "description": "严苛股权成本与保守 ROE 下的价值底线" if use_residual_income else "严苛折现与保守增长情景下的价值底线",
        },
        "base_fair_value": {
            "value_per_share": fair_val,
            "equity_value": dcf_base["result"].get("equity_value", round(fair_val * shares, 2)),
            "enterprise_value": dcf_base["result"].get("enterprise_value"),
            "discount_rate_pct": round(base_r * 100, 1),
            "terminal_growth_pct": round(base_tg * 100, 1),
            "growth_rates_pct": [round(r * 100, 1) for r in sc_base_g],
            "forecast": dcf_base["result"].get("forecast", []),
            "label": "中性公允价",
            "scenario_status": "FAIR_VALUE_ANCHOR",
            "scenario_tag": "公允基准",
            "description": "基于账面净资产与超额回报 (ROE - Ke) 剩余收益内在价值" if use_residual_income else "基于真实自由现金流与 WACC 资本成本的内在价值",
        },
        "optimistic_target": {
            "value_per_share": target_val,
            "equity_value": dcf_opt["result"].get("equity_value", round(target_val * shares, 2)),
            "enterprise_value": dcf_opt["result"].get("enterprise_value"),
            "discount_rate_pct": round(opt_r * 100, 1),
            "terminal_growth_pct": round(opt_tg * 100, 1),
            "growth_rates_pct": [round(r * 100, 1) for r in sc_opt_g],
            "label": "乐观靶心价",
            "scenario_status": "GROWTH_TARGET",
            "scenario_tag": "景气爆发",
            "description": "高 ROE 与有利利率环境下的金融估值上限" if use_residual_income else "高景气爆发与成长溢价情景下的远期靶心",
        },
        "current_price": cur_price,
        "margin_of_safety_pct": mos_pct,
        "verdict_grade": grade,
        "valuation_verdict": verdict,
    }
    return {
        "corridor_block": corridor_block,
        "growth_basis": growth_basis,
        "base_discount_rate": base_r,
        "method_version": dcf_base.get("method_version"),
        "input_sha256": dcf_base.get("input_sha256"),
        "implementation_path": dcf_base.get("implementation_path"),
    }
