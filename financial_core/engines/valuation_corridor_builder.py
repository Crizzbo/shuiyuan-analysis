"""多阶段 DCF 与金融机构剩余收益估值走廊核心计算构建器 (Layer 1: financial_core).

从终端混合控制器中剥离纯无状态数学折现、Owner FCF 校准、增长率阶梯与三态情景走廊合成逻辑，
保持表现层精简且核心金融数学完全可独立单测。
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Tuple

from .base_rate_paths import (
    SCENARIO_QUANTILE,
    base_rates_version,
    borrowed_dispersion_paths,
    cash_flow_growth_rates,
    conversion_path,
    margin_tier_label,
    revenue_growth_path,
)
from .valuation_params import load_valuation_params, pick_by_membership


def add_back_growth_capex(
    *,
    fcf: float,
    capex: Optional[float],
    depreciation: Optional[float],
    operating_income: Optional[float],
    net_income: Optional[float],
    industry_id: str,
    currency_symbol: str,
    diagnostics: List[str],
    is_cyclical: Optional[bool] = None,
) -> Tuple[float, Optional[float]]:
    """扩张期资本开支：资本开支远超折旧时，超出折旧的部分视为扩张投入，估值只按折旧扣维持性开支.

    规则（参数 maintenance_capex，2026-12-06.2 起，主观规则，非统计结果）：资本开支超过折旧摊销的
    capex_to_depreciation_trigger 倍、营业利润为正、且不属周期行业（采矿等的开发投入用于弥补资源消耗，
    不算扩张）时，自由现金流加回（资本开支 − 折旧）。报表自由现金流已超过净利润
    skip_when_fcf_over_net_income 倍的不调整：这类现金流由放贷、营运资金等驱动，随后会按稳态现金转化收敛，
    资本开支口径对它没有意义。返回 (调整后自由现金流, 加回金额或 None)。
    """
    rules = load_valuation_params()["maintenance_capex"]
    cyclical = is_cyclical if is_cyclical is not None else industry_id in load_valuation_params()["cyclical"]["industries"]
    # 周期行业一般不加回；cyclical_add_back_industries 里的行业（矿业，2026-12-14.19 起用户定）照常加回
    cyclical_add_back = cyclical and industry_id in (rules.get("cyclical_add_back_industries") or [])
    if (capex is None or depreciation is None or depreciation <= 0 or (operating_income or 0.0) <= 0
            or (cyclical and not cyclical_add_back)
            or (net_income or 0.0) > 0 and fcf > net_income * rules["skip_when_fcf_over_net_income"]):
        return fcf, None
    spend = abs(capex)
    if spend <= depreciation * rules["capex_to_depreciation_trigger"]:
        return fcf, None
    growth = round(spend - depreciation, 2)
    diagnostics.append(
        f"扩张期资本开支：资本开支 {currency_symbol}{spend / 1e9:.2f}B 是折旧摊销 {currency_symbol}{depreciation / 1e9:.2f}B 的 "
        f"{spend / depreciation:.1f} 倍，超出折旧的 {currency_symbol}{growth / 1e9:.2f}B 视为扩张投入，估值只按折旧扣维持性开支；"
        "若扩张投入带不来相应增长，估值会偏高"
        + ("；矿业的新矿与扩产按扩张投入算，资源消耗部分已按折旧扣除" if cyclical_add_back else "")
    )
    return round(fcf + growth, 2), growth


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
    intangible_recurring: bool = False,
) -> Tuple[float, bool, bool]:
    """股东自由现金流校准，依次：扣无形资产投入 → 扣股权激励 → 单期营运资金扰动向净利润收敛.

    先扣股权激励再判断是否收敛（2026-12-06 起）：股权激励是已知的非现金成本，扣掉后仍远超净利润的部分才算营运资金扰动；
    收敛锚用的净利润里已含股权激励费用，所以收敛后不会再扣一次。
    阈值见参数 owner_fcf；收敛倍数与扩张期资本开支规则共用 maintenance_capex.skip_when_fcf_over_net_income。
    intangible_recurring：近几年每年都有、金额稳定的无形资产投入（如康卡斯特的软件开发），不看折旧与资本开支之比也扣
    （owner_fcf.deduct_recurring_intangible_capex，由调用方按年报历史判断）。
    """
    params = load_valuation_params()
    rules = params["owner_fcf"]
    converge_multiple = params["maintenance_capex"]["skip_when_fcf_over_net_income"]
    intangible_adjusted = False
    sbc_adjusted = False
    if adj_cash_flow is not None:
        return adj_cash_flow, intangible_adjusted, sbc_adjusted

    out_fcf = fcf
    if (
        intangible_capex is not None
        and intangible_capex > 0
        and (intangible_recurring
             or (depreciation is not None
                 and depreciation > abs(capex or 0.0) * rules["intangible_trigger_depreciation_to_capex"]))
        and out_fcf > intangible_capex
    ):
        out_fcf = round(out_fcf - intangible_capex, 2)
        intangible_adjusted = True
        diagnostics.append(
            f"经济自由现金流校准：D&A 远超 PP&E 资本开支，已扣减经常性无形/用户资产新增支出 ({currency_symbol}{intangible_capex / 1e6:.1f}M)"
        )

    if sbc is not None and sbc > 0 and out_fcf > 0 and sbc > out_fcf * rules["sbc_deduct_above_fcf_share"]:
        out_fcf = round(out_fcf - sbc, 2)
        sbc_adjusted = True
        diagnostics.append(
            f"真实股东自由现金流 (Owner FCF) 校准：股权激励 (SBC {currency_symbol}{sbc / 1e6:.1f}M) 是给员工的真实成本，已全额扣减"
        )

    if (net_inc > 0 and out_fcf > net_inc * converge_multiple
            and (depreciation or 0.0) < out_fcf * rules["converge_depreciation_below_fcf_share"]):
        raw_orig = out_fcf
        out_fcf = round(
            max(net_inc * rules["converge_net_income_multiple"] + max(0.0, (depreciation or 0.0) - abs(capex or 0.0)),
                net_inc * rules["converge_net_income_floor_multiple"]),
            2,
        )
        diagnostics.append(
            f"营运资金异常扰动校准：单期 FCF ({currency_symbol}{raw_orig / 1e6:.1f}M) 远超净利润 ({raw_orig / net_inc:.1f}x) 且非由 D&A 驱动，已按稳态现金转化 ({currency_symbol}{out_fcf / 1e6:.1f}M) 收敛"
        )
    return out_fcf, intangible_adjusted, sbc_adjusted


def compute_profitability_ratios(
    calc_fn: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    *,
    rev: float,
    gross_prof: Optional[float],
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
        if rev > 0 and gross_prof is not None and gross_prof > 0:
            ratios["gross_margin_pct"] = round(calc_fn("financial_ratio", {"operation": "gross_margin", "numerator": gross_prof, "denominator": rev})["result"]["value"] * 100.0, 2)
        if rev > 0 and op_inc != 0:
            ratios["operating_margin_pct"] = round(calc_fn("financial_ratio", {"operation": "operating_margin", "numerator": op_inc, "denominator": rev})["result"]["value"] * 100.0, 2)
        if net_inc > 0 and fcf > 0:
            ratios["fcf_conversion_pct"] = round((fcf / net_inc) * 100.0, 2)
    except Exception:
        pass
    return ratios


def _fade_weight(step: int, fade_per_year: float) -> float:
    """第 step 年向永续增速过渡的比例，最多 100%（之后保持永续增速，不越过）。"""
    return min(1.0, step * fade_per_year)


def _extend_to_horizon(rates: List[float], horizon: int, terminal_growth: float) -> List[float]:
    """兜底路径不足预测期时，剩余年份从最后一年直线过渡到永续增速。"""
    if len(rates) >= horizon:
        return list(rates[:horizon])
    last, remaining = rates[-1], horizon - len(rates)
    return list(rates) + [round(last + (terminal_growth - last) * k / remaining, 4) for k in range(1, remaining + 1)]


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
    base_wacc: float,
    long_run_wacc: float,
    base_terminal_wacc: float,
    long_run_terminal_wacc: float,
    raw_growth: Any,
    raw_rev_cagr: Optional[float],
    raw_fcf_cagr: Optional[float],
    adj_discount_rate: Optional[float],
    adj_terminal_growth: Optional[float],
    diagnostics: List[str],
    start_conversion: Optional[float] = None,
    mid_cycle_cash_flow: Optional[float] = None,
    cap_conversion_at_start: bool = False,
    is_cyclical: Optional[bool] = None,
    terminal_growth_cap: Optional[float] = None,
    current_weight_in_base: Optional[float] = None,
    book_value_model: bool = False,
) -> Dict[str, Any]:
    """构建保守/基准/乐观三态增长曲线与折现参数（全部假设取自 config/valuation_params.json）.

    美股有近 3 年营收增速时，增长路径按历史规律表（config/valuation_base_rates.json）：
    三种情景分别取同类公司之后实际表现的 25%/50%/75% 分位；start_conversion（当年现金转化率）
    可用时，现金流再随转化率向同类公司的历史水平逐年过渡。日股与用户自定义增速沿用下方规则。

    三种情景只改变经营结果（增长路径），折现率与永续增速统一用中性值：中性折现用“市场隐含回报”下的
    资本成本 base_wacc，衡量相对市场的贵贱。四项假设同向叠加会把区间放大到失去参考意义，故不再叠加。
    市场估值回落参考价（normalized_*）：经营按中性情景，折现改用“长期常规回报”下的资本成本
    long_run_wacc，并受资产风险下限约束；与经营情景分开列示。
    预测期用各自的资本成本；永续阶段用贝塔回归成熟水平后的资本成本（*_terminal_wacc）。
    周期行业（params["cyclical"]）：营收增速主要是商品价格周期，查表改用“营收大致持平”那一档，不外推价格涨幅；
    mid_cycle_cash_flow（近几年报表自由现金流平均，调用方只在低于当前现金流时传入）作为保守情景的现金流基数；
    中性情景用当前与周期中位的加权（cyclical.current_weight_in_base），乐观情景用当前现金流。
    """
    params = load_valuation_params()
    years = range(params["forecast_years"])
    disc, grow, lev = params["discount"], params["growth"], params["leverage"]
    gap = disc["min_gap_over_terminal_growth"]
    spread = disc["low_risk_asset_spread"] if industry_id in disc["low_risk_industries"] else disc["asset_risk_spread"][market]
    asset_floor = round(risk_free_rate + spread, 4)

    base_term_g = adj_terminal_growth if adj_terminal_growth is not None else disc["terminal_growth"][market]
    # 细分业务的永续增速上限（valuation_params.model_routing，如炼油）；用户手填永续增速时不覆盖
    if adj_terminal_growth is None and terminal_growth_cap is not None and terminal_growth_cap < base_term_g:
        diagnostics.append(
            f"细分业务永续增速：按 {terminal_growth_cap * 100:.1f}% 计（市场默认 {base_term_g * 100:.1f}%），"
            "长期需求不随经济同步增长"
        )
        base_term_g = terminal_growth_cap
    if adj_discount_rate is not None and disc.get("user_rate_keeps_terminal_spread", True):
        # 用户填的是预测期折现率；成熟期折现率按自动算出的两者差同幅移动（discount.user_rate_keeps_terminal_spread），
        # 照填页面显示的折现率得到同一个估值
        auto_r = max(base_term_g + gap, base_wacc)
        auto_terminal_r = max(base_term_g + gap, base_terminal_wacc)
        base_r = adj_discount_rate
        base_terminal_r = round(max(base_term_g + gap, adj_discount_rate + (auto_terminal_r - auto_r)), 4)
    elif adj_discount_rate is not None:
        base_r = adj_discount_rate
        base_terminal_r = adj_discount_rate
    else:
        base_r = round(max(base_term_g + gap, base_wacc), 4)
        base_terminal_r = round(max(base_term_g + gap, base_terminal_wacc), 4)

    growth_basis = "CURATED_TIER_FALLBACK"
    use_base_rates = False
    cyc = params["cyclical"]
    # is_cyclical 由调用方按细分业务给出（valuation_profile）；未给时按行业周期名单
    if is_cyclical is None:
        is_cyclical = industry_id in cyc["industries"]
    reported_rev_cagr = raw_rev_cagr  # 高杠杆判定用公司实际增速，不用周期行业改写后的假定增速
    if is_cyclical and raw_rev_cagr is not None:
        diagnostics.append(
            f"周期行业不外推价格周期：近 3 年营收增速 {raw_rev_cagr * 100:.1f}% 主要随行业周期（商品价格或下游投资）起落，"
            f"增长路径改按营收大致持平（{cyc['assumed_trailing_cagr'] * 100:.1f}%）的同类公司查表"
        )
        raw_rev_cagr, raw_fcf_cagr = cyc["assumed_trailing_cagr"], None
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
    elif market == "US" and raw_rev_cagr is not None:
        # 三种情景的路径在永续增速最终确定后计算（见函数末尾）
        use_base_rates = True
        growth_basis = "OFFICIAL_BASE_RATES"
        base_rates = []
    elif raw_rev_cagr is not None or raw_fcf_cagr is not None:
        eff_fcf = raw_fcf_cagr
        if raw_rev_cagr is not None and raw_fcf_cagr is not None:
            cap = grow["fcf_cagr_cap"]
            fcf_cap = max(cap["min"], max(0.0, raw_rev_cagr) * cap["revenue_multiple"] + cap["add"])
            eff_fcf = max(grow["fcf_cagr_floor"], min(fcf_cap, raw_fcf_cagr))
        weight = grow["blend_weight"]
        blended = (
            weight["revenue"] * raw_rev_cagr + weight["fcf"] * eff_fcf
            if (raw_rev_cagr is not None and eff_fcf is not None)
            else (raw_rev_cagr if raw_rev_cagr is not None else float(eff_fcf))
        )
        if blended < 0.0:
            neg = grow["negative_trend"]
            g1 = round(max(neg["first_year_floor"], blended * neg["first_year_factor"]), 4)
            base_term_g = min(base_term_g, neg["terminal_growth_cap"][market])
            fade = neg["fade_per_year"]
            base_rates = [round(g1 * (1.0 - _fade_weight(s, fade)) + base_term_g * _fade_weight(s, fade), 4) for s in years]
            growth_basis = "XBRL_NEGATIVE_TREND_CONSERVATIVE"
            diagnostics.append(
                f"营收收缩防护：近 3 年复合增速 {blended * 100:.1f}%，已解除正增长下限并下调永续增速至 {base_term_g * 100:.1f}%"
            )
        else:
            pos, low = grow["positive_trend"], grow["low_margin_cap"]
            g1 = round(max(pos["first_year_min"], min(pos["first_year_max"], blended)), 4)
            ebit_margin = (op_inc / rev) if (rev > 0 and op_inc is not None) else None
            if (
                ebit_margin is not None
                and ebit_margin < low["operating_margin_below"]
                and industry_id not in low["exempt_industries"]
                and g1 > low["first_year_cap"]
            ):
                g1 = low["first_year_cap"]
                diagnostics.append(
                    f"低营业利润率分销/服务约束：实测营业利润率 {ebit_margin * 100:.1f}% "
                    f"(<{low['operating_margin_below'] * 100:.0f}%)，5年初始增速封顶 {g1 * 100:.1f}%"
                )
            fade = pos["fade_per_year"]
            base_rates = [
                round(max(base_term_g + pos["min_spread_over_terminal_growth"], g1 * (1.0 - _fade_weight(s, fade)) + base_term_g * _fade_weight(s, fade)), 4)
                for s in years
            ]
            growth_basis = "XBRL_HISTORICAL_CAGR"
    else:
        base_rates = _extend_to_horizon(
            list(pick_by_membership(grow["fallback_paths"], ticker=clean_ticker, industry=industry_id)["rates"]),
            params["forecast_years"],
            base_term_g,
        )

    # 按账面净资产估值的银行、托管银行与券商：负债是经营原料，不按净负债判高杠杆（leverage.exempt_book_value_models）
    lev_exempt = industry_id in lev["exempt_industries"] or (book_value_model and bool(lev.get("exempt_book_value_models", True)))
    lev_growth = reported_rev_cagr if lev.get("moderate_uses_reported_growth", True) else raw_rev_cagr
    is_extreme_lev = not lev_exempt and net_debt is not None and (
        net_debt > market_equity * lev["extreme_net_debt_to_market_cap"]
        or (op_inc and op_inc > 0 and net_debt / op_inc > lev["extreme_net_debt_to_operating_income"])
    )
    is_mod_lev = not lev_exempt and net_debt is not None and net_debt > market_equity * lev["moderate_net_debt_to_market_cap"] and (
        lev_growth is None or lev_growth < lev["moderate_max_revenue_cagr"]
    )
    if adj_discount_rate is None and (is_extreme_lev or is_mod_lev):
        lev_ratio_pct = (float(net_debt or 0.0) / max(market_equity, 1.0)) * 100
        # 说明实际触发的那一项：只按净负债/营业利润触发时，市值比可能很低，不能写成“市值比偏高”
        if is_extreme_lev and net_debt <= market_equity * lev["extreme_net_debt_to_market_cap"]:
            lev_reason = f"净负债是营业利润的 {net_debt / op_inc:.1f} 倍（上限 {lev['extreme_net_debt_to_operating_income']:g} 倍）"
        else:
            lev_reason = f"净负债/市值比 {lev_ratio_pct:.0f}% 偏高"
        if lev["discount_floor_enabled"]:
            lev_spread = lev["extreme_spread"] if is_extreme_lev else lev["moderate_spread"]
            base_r = round(max(base_r, risk_free_rate + lev_spread), 4)
            base_terminal_r = round(max(base_terminal_r, risk_free_rate + lev_spread), 4)
        if adj_terminal_growth is None:
            # 用户手填的永续增速不再被杠杆上限改回（与细分业务上限一致）
            base_term_g = min(base_term_g, lev["terminal_growth_cap"])
        if lev["discount_floor_enabled"]:
            diagnostics.append(
                f"高杠杆保守校准：{lev_reason}，下调永续增速并设定风险折现率 {base_r * 100:.1f}%"
            )
        elif adj_terminal_growth is not None:
            diagnostics.append(
                f"高杠杆提示：{lev_reason}，永续增速按你填的 {base_term_g * 100:.1f}% 计算（默认会压到 "
                f"{lev['terminal_growth_cap'] * 100:.1f}%）；杠杆风险已按偿债能力计入债务成本"
            )
        else:
            diagnostics.append(
                f"高杠杆保守校准：{lev_reason}，永续增速下调到 {base_term_g * 100:.1f}%；"
                "杠杆风险已按偿债能力计入债务成本"
            )

    # 永续增速与折现率至少差 min_gap_over_terminal_growth：用户手填的两项太接近时终值会被放大到不合理
    if base_term_g > min(base_r, base_terminal_r) - gap + 1e-9:
        capped = round(min(base_r, base_terminal_r) - gap, 4)
        if adj_terminal_growth is not None or adj_discount_rate is not None:
            diagnostics.append(
                f"永续增速 {base_term_g * 100:.2f}% 与折现率 {min(base_r, base_terminal_r) * 100:.2f}% 相差不足 "
                f"{gap * 100:.1f} 个百分点，按 {capped * 100:.2f}% 计算"
            )
        base_term_g = capped

    cons_term_g = opt_term_g = base_term_g
    cons_r = opt_r = base_r
    cons_terminal_r = opt_terminal_r = base_terminal_r
    if adj_discount_rate is not None or long_run_wacc <= base_wacc:
        # 用户指定折现率，或中性价本就按长期常规回报（市场反推样本不足）：没有可回落的市场溢价
        normalized_r = normalized_terminal_r = None
    else:
        cap = params["market_normalized"]["discount_cap"]
        normalized_r = round(max(base_r, min(cap, max(long_run_wacc, asset_floor))), 4)
        normalized_terminal_r = round(max(base_terminal_r, min(cap, max(base_term_g + gap, long_run_terminal_wacc, asset_floor))), 4)
    drivers: Dict[str, Any] = {}
    fade_spread = 0.0
    if use_base_rates:
        terminal = {"conservative": cons_term_g, "base": base_term_g, "optimistic": opt_term_g}
        rs = revenue_path_settings(industry_id, raw_rev_cagr, terminal, op_inc, rev, params)
        revenue_quantile, margin, fade_spread, fade_end = rs["revenue_quantile"], rs["margin"], rs["fade_spread"], rs["fade_end"]
        growth_shift, industry_shift, own_reference = rs["growth_shift"], rs["industry_shift"], rs["own_reference"]
        paths = {s: _base_rate_scenario(raw_rev_cagr, start_conversion, revenue_quantile[s], SCENARIO_QUANTILE[s],
                                        terminal[s], params["forecast_years"], cap_conversion_at_start, margin,
                                        fade_end[s], growth_shift + industry_shift, rs["fade_not_above_start"])
                 for s in SCENARIO_QUANTILE}
        cons_rates, base_rates, opt_rates = (paths[s]["cash_flow_growth"] for s in ("conservative", "base", "optimistic"))
        drivers = {s: {k: v for k, v in p.items() if k != "cash_flow_growth"} for s, p in paths.items()}
        base_path = drivers["base"]
        diagnostics.append(
            f"增长路径按官方年报历史规律：近 3 年营收增速 {raw_rev_cagr * 100:.1f}% "
            + (f"、营业利润率 {margin * 100:.1f}%（{margin_tier_label(margin)}档）" if margin is not None else "")
            + f"的同类公司，之后 5 年营收增速中位 "
            f"{(base_path['revenue_growth'][0] + growth_shift + industry_shift) * 100:.1f}%（保守 {(drivers['conservative']['revenue_growth'][0] + growth_shift + industry_shift) * 100:.1f}% / "
            f"乐观 {(drivers['optimistic']['revenue_growth'][0] + growth_shift + industry_shift) * 100:.1f}%）"
            + (
                f"；现金转化率由当年 {start_conversion:.2f} 逐年过渡到第 10 年 {base_path['fcf_conversion'][-1]:.2f}"
                + ("（已按折旧加回扩张期资本开支，转化率只回落不回升，避免重复计入资本开支回落）" if cap_conversion_at_start else "")
                if base_path["fcf_conversion"] else "；当年现金转化率不适用回归（自由现金流基数过低或营业利润率过低），现金流随营收增长"
            )
            + (
                f"；第 6–10 年营收增速过渡到 {fade_end['base'] * 100:.1f}%（永续增速加 {fade_spread * 100:.1f} 个百分点），第 11 年起按永续增速"
                if fade_end["base"] is not None else ""
            )
        )
        if industry_shift:
            diagnostics.append(
                f"按行业修正历史规律：全市场规律用到本行业的公司时，之后 5 年实际营收增速系统性"
                f"{'偏低' if industry_shift < 0 else '偏高'}，前 5 年营收增速三个情景各{'上调' if industry_shift < 0 else '下调'} "
                f"{abs(industry_shift) * 100:.1f} 个百分点，中性情景为 {base_path['revenue_growth'][0] * 100:.1f}%"
                f"（依据：SEC 年报逐行业留出检验，见估值参数页）"
            )
        if growth_shift > 0:
            diagnostics.append(
                f"成熟行业按自身增速：前 5 年营收增速从公司近 3 年增速 {raw_rev_cagr * 100:.1f}% 出发"
                f"（同类公司中位 {own_reference * 100:.1f}%，不低于永续增速），三个情景各下调 {growth_shift * 100:.1f} 个百分点"
            )
        if revenue_quantile["base"] is not SCENARIO_QUANTILE["base"]:
            diagnostics.append(
                f"营收下滑公司的幸存者偏差折扣：历史样本不含下滑后退市的公司，“恢复”统计偏乐观；"
                f"中性情景营收增速改取 25% 与 50% 分位的中点 {base_path['revenue_growth'][0] * 100:.1f}%（主观折扣，非统计结果）"
            )
    else:
        # 没有统计情景的路径：借用美股历史规律的好坏幅度（中性路径不变）
        lookup = raw_rev_cagr if raw_rev_cagr is not None else base_rates[0]
        spread_paths = borrowed_dispersion_paths(base_rates, lookup, start_conversion)
        cons_rates, opt_rates = spread_paths["conservative"], spread_paths["optimistic"]
        diagnostics.append(
            f"保守/乐观情景借用美股同类公司历史规律的好坏幅度（按{'近 3 年营收增速' if raw_rev_cagr is not None else '中性路径首年增速'} "
            f"{lookup * 100:.1f}% 查表，25%/75% 分位相对中位的差）；跨市场借用，未经本市场统计校准"
        )

    return {
        "growth_basis": growth_basis,
        "base_discount_rate": base_r,
        "base_terminal_discount_rate": base_terminal_r,
        "base_terminal_growth": base_term_g,
        "base_growth_rates": base_rates,
        "cons_discount_rate": cons_r,
        "cons_terminal_discount_rate": cons_terminal_r,
        "cons_terminal_growth": cons_term_g,
        "cons_growth_rates": cons_rates,
        "opt_discount_rate": opt_r,
        "opt_terminal_discount_rate": opt_terminal_r,
        "opt_terminal_growth": opt_term_g,
        "opt_growth_rates": opt_rates,
        "normalized_discount_rate": normalized_r,
        "normalized_terminal_discount_rate": normalized_terminal_r,
        "growth_drivers": drivers,
        "fade_end_over_terminal": fade_spread,
        "is_cyclical": is_cyclical,
        "cons_cash_flow": mid_cycle_cash_flow if (is_cyclical and mid_cycle_cash_flow) else None,
        "cyclical_current_weight_in_base": (
            current_weight_in_base if current_weight_in_base is not None else cyc["current_weight_in_base"]
        ),
        "params_version": params["version"],
        "base_rates_version": base_rates_version() if use_base_rates else None,
    }


def revenue_path_settings(industry_id: str, raw_rev_cagr: float, terminal: Dict[str, float], op_inc: Optional[float],
                          rev: Optional[float], params: Dict[str, Any]) -> Dict[str, Any]:
    """历史规律营收路径的各项设定（个股估值与综合分析页共用一份规则，见 growth 一节）。terminal：各情景永续增速."""
    grow = params["growth"]
    revenue_quantile: Dict[str, Any] = dict(SCENARIO_QUANTILE)
    decline = grow["declining_survivorship_discount"]
    if raw_rev_cagr < decline["trailing_cagr_below"]:
        revenue_quantile["base"] = decline["base_revenue_quantile_weights"]
    # 营收增速按营业利润率分档查表（growth.revenue_growth_by_margin，2026-12-14.21 起用户定）
    margin = (op_inc / rev) if (grow.get("revenue_growth_by_margin") and rev and rev > 0 and op_inc is not None) else None
    # 第 6–10 年过渡终点 = 永续增速 + fade_end_over_terminal（growth 一节；0 为旧做法：直接过渡到永续增速）
    fade_spread = float(grow.get("fade_end_over_terminal") or 0.0)
    fade_end = {s: (round(terminal[s] + fade_spread, 4) if fade_spread > 0 else None) for s in terminal}
    # 按公司自身近 3 年营收增速出发（growth.own_trailing_growth，2026-12-14.27 起用户定）：成熟行业不按全市场规律向均值回升。
    # 中性情景第 1–5 年增速 = 自身近 3 年增速（不高于同类中位、不低于永续增速），三个情景同幅下调，保留好坏差距
    own = grow.get("own_trailing_growth") or {}
    growth_shift = 0.0
    own_reference = None
    if industry_id in (own.get("industries") or []):
        own_reference = revenue_growth_path(raw_rev_cagr, revenue_quantile["base"], terminal["base"],
                                            params["forecast_years"], margin, fade_end["base"])[0]
        anchor = max(min(raw_rev_cagr, own_reference), terminal["base"])
        growth_shift = round(max(0.0, own_reference - anchor), 6)
    # 按行业修正全市场规律（growth.industry_bias_correction，2026-12-14.28 起）：正数下调、负数上调；已按自身增速出发的行业不叠加
    bias_cfg = grow.get("industry_bias_correction") or {}
    industry_shift = 0.0
    if bias_cfg.get("enabled") and own_reference is None:
        industry_shift = float((bias_cfg.get("by_industry") or {}).get(industry_id) or 0.0)
    return {"revenue_quantile": revenue_quantile, "margin": margin, "fade_spread": fade_spread, "fade_end": fade_end,
            "growth_shift": growth_shift, "industry_shift": industry_shift, "own_reference": own_reference,
            "fade_not_above_start": bool(grow.get("fade_end_not_above_explicit", True))}


def base_revenue_growth_path(industry_id: str, raw_rev_cagr: float, terminal_growth: float, op_inc: Optional[float],
                             rev: Optional[float], params: Dict[str, Any]) -> List[float]:
    """中性情景的营收增速路径（不含现金转化率回归），规则与个股估值相同。综合分析页在个股页没有估值时用它."""
    terminal = {s: terminal_growth for s in SCENARIO_QUANTILE}
    rs = revenue_path_settings(industry_id, raw_rev_cagr, terminal, op_inc, rev, params)
    path = revenue_growth_path(raw_rev_cagr, rs["revenue_quantile"]["base"], terminal_growth, params["forecast_years"],
                               rs["margin"], rs["fade_end"]["base"], rs["growth_shift"] + rs["industry_shift"],
                               rs["fade_not_above_start"])
    return [round(g, 4) for g in path]


def _base_rate_scenario(
    trailing_cagr: float,
    start_conversion: Optional[float],
    revenue_quantile: Any,
    conversion_quantile: str,
    terminal_growth: float,
    horizon: int,
    cap_conversion_at_start: bool = False,
    operating_margin: Optional[float] = None,
    fade_end: Optional[float] = None,
    growth_shift: float = 0.0,
    fade_not_above_start: bool = False,
) -> Dict[str, Any]:
    """一个情景的营收增速、现金转化率与合成后的现金流增速。

    转化率路径使某年现金流增速超出计算器允许范围（±95%）时，该情景不做转化率回归。
    cap_conversion_at_start：已按折旧加回扩张期资本开支时，转化率路径不高于当年值（历史规律里的回升含资本开支回落，不重复计入）。
    """
    revenue = revenue_growth_path(trailing_cagr, revenue_quantile, terminal_growth, horizon, operating_margin, fade_end, growth_shift,
                                  fade_not_above_start)
    conversions = conversion_path(start_conversion, conversion_quantile, horizon) if start_conversion is not None else None
    if conversions is not None and cap_conversion_at_start:
        conversions = [min(c, start_conversion) for c in conversions]
    growth = cash_flow_growth_rates(revenue, conversions, start_conversion)
    if conversions is not None and any(not -0.95 < g < 0.95 for g in growth):
        conversions, growth = None, cash_flow_growth_rates(revenue, None, None)
    return {
        "revenue_growth": [round(g, 4) for g in revenue],
        "fcf_conversion": [round(c, 4) for c in conversions] if conversions else None,
        "cash_flow_growth": growth,
    }


def _driver_fields(driver: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """历史规律路径的两项驱动（营收增速、现金转化率）；growth_rates_pct 为两者合成后的现金流增速。"""
    if not driver:
        return {}
    return {
        "revenue_growth_pct": [round(g * 100, 1) for g in driver["revenue_growth"]],
        "fcf_conversion_path": driver["fcf_conversion"],
    }


def _reinvestment_fields(info: Optional[Dict[str, Any]], return_on_capital: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """中性情景终值现金流的再投资上限（金额同估值口径）；未启用时为 None。

    existing_return_on_capital_pct 是公司现有投入资本回报率（没有时为 None），供市场反推按
    各自的试算折现率重算上限。
    """
    if not info:
        return None
    return {
        "final_year_nopat": round(float(info["final_year_nopat"]), 2),
        "return_on_new_capital_pct": round(float(info["return_on_new_capital"]) * 100, 2),
        "existing_return_on_capital_pct": round(float(return_on_capital) * 100, 2) if return_on_capital is not None else None,
        "cash_flow_ceiling": round(float(info["cash_flow_ceiling"]), 2),
        "terminal_cash_flow_ratio": round(float(info["terminal_cash_flow_ratio"]), 4),
    }


IMPLIED_GROWTH_BOUNDS = (-0.30, 0.80)  # 反推增速的搜索区间；超出即如实说明“低于/高于”


def _dcf_value(calc_fn: Callable[[str, Dict[str, Any]], Dict[str, Any]], growth: List[float], **kw: Any) -> float:
    return float(calc_fn("multistage_dcf", {"growth_rates": growth, "scope": "FCFF", **kw})["result"]["value_per_share"])


def _implied_path(g: float, terminal_growth: float, horizon: int, fade_end: Optional[float] = None) -> List[float]:
    """前 5 年每年增长 g，第 6 年起直线过渡到永续增速或 fade_end（与历史规律路径同形）。"""
    head = min(5, horizon)
    tail = horizon - head
    target = terminal_growth if fade_end is None else fade_end
    return [g] * head + [g + (target - g) * k / tail for k in range(1, tail + 1)]


def solve_implied_growth(
    calc_fn: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    *,
    cur_price: float,
    horizon: int,
    terminal_growth: float,
    fade_end: Optional[float] = None,
    **dcf_kw: Any,
) -> Tuple[Optional[float], str]:
    """反推现价要求的未来 5 年现金流年均增速（折现率、永续增速与中性情景相同）。

    返回 (增速, 状态)：状态为 SOLVED / ABOVE_RANGE / BELOW_RANGE。估值随增速单调上升，二分 40 次。
    """
    lo, hi = IMPLIED_GROWTH_BOUNDS

    def value(g: float) -> float:
        return _dcf_value(calc_fn, _implied_path(g, terminal_growth, horizon, fade_end), terminal_growth=terminal_growth, **dcf_kw)

    if cur_price >= value(hi):
        return None, "ABOVE_RANGE"
    if cur_price <= value(lo):
        return None, "BELOW_RANGE"
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if value(mid) < cur_price else (lo, mid)
    return round((lo + hi) / 2, 4), "SOLVED"


def describe_implied_growth(
    implied: Optional[float],
    status: str,
    cur_price: float,
    scenario_values: Dict[str, float],
    scenario_equivalents: Dict[str, Optional[float]],
    base_rate_path: bool,
) -> Dict[str, Any]:
    """把现价放到三种情景（历史规律 25%/50%/75% 分位）之间，给出通俗说明。

    分档按现价与三个情景价格比较（与账本评级同一把尺）；三个情景价格也用同一公式换算成“等效 5 年增速”，
    与现价要求的增速放在一起展示。不直接比较各情景路径的 5 年平均增速：路径前低后高时平均值会误导。
    """
    floor, fair, opt = (scenario_values[k] for k in ("conservative", "base", "optimistic"))
    ref = "同类公司历史上" if base_rate_path else "按借用的历史规律幅度，同类公司"
    if cur_price > opt:
        band, tail = "ABOVE_OPTIMISTIC", f"高于乐观情景，{ref}只有不到四分之一做到过"
    elif cur_price > fair:
        band, tail = "BASE_TO_OPTIMISTIC", f"介于中性与乐观情景之间，{ref}约四分之一到一半能做到"
    elif cur_price > floor:
        band, tail = "CONSERVATIVE_TO_BASE", f"介于保守与中性情景之间，{ref}一半以上能做到"
    else:
        band, tail = "BELOW_CONSERVATIVE", f"低于保守情景，{ref}四分之三以上能做到"
    names = {"conservative": "保守", "base": "中性", "optimistic": "乐观"}
    eq_txt = " / ".join(
        f"{names[k]} {scenario_equivalents[k] * 100:.1f}%" for k in names if scenario_equivalents.get(k) is not None
    )
    head = (
        f"现价要求未来 5 年现金流每年增长 {implied * 100:.1f}%" if implied is not None
        else f"现价要求的增速超出测算范围（{'高于' if status == 'ABOVE_RANGE' else '低于'}"
             f"{IMPLIED_GROWTH_BOUNDS[1 if status == 'ABOVE_RANGE' else 0] * 100:.0f}%）"
    )
    return {
        "cash_flow_growth_5y_pct": round(implied * 100, 1) if implied is not None else None,
        "solve_status": status,
        "band": band,
        "scenario_equivalent_growth_pct": {
            k: (round(v * 100, 1) if v is not None else None) for k, v in scenario_equivalents.items()
        },
        "text": f"{head}，{tail}" + (f"（按同一口径，三种情景相当于每年增长：{eq_txt}）。" if eq_txt else "。"),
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
    long_run_ke_dec: float,
    adj_discount_rate: Optional[float],
    scenarios: Dict[str, Any],
    after_tax_interest: float = 0.0,
    terminal_reinvestment: Optional[Dict[str, Optional[float]]] = None,
    other_claims: float = 0.0,
    residual_income_params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """执行三态剩余收益 (银行/保险) 或多阶段 FCFF DCF 测算，组装估值走廊与安全边际评级.

    三态只改变经营结果（增长或 ROE 路径），折现率统一；另算一档“市场估值回落参考价”：
    经营按中性情景，折现改用长期常规回报下的资本成本（long_run_ke_dec / normalized_*），单独列示。

    after_tax_interest：企业自由现金流口径下加回的税后利息。年报自由现金流（经营现金流 − 资本开支）
    已扣利息，企业价值随后又整体扣净负债，不加回就会把债务算两遍。三个情景与反推增速同样加回。

    terminal_reinvestment：{"nopat": 当年税后营业利润, "return_on_capital": 现有投入资本回报率或 None}。
    传入时企业自由现金流折现的终值现金流不高于末年税后营业利润 ×（1 − 永续增速 ÷ 新增投资回报率）
    （参数 terminal_reinvestment）；三个情景、回落参考价与反推增速同一规则。
    """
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
        # 参数见 valuation_params.residual_income（model_routing 的规则可覆盖），数值与此前写死的相同
        rip = residual_income_params or load_valuation_params()["residual_income"]
        roe_lo, roe_hi = rip["trailing_roe_bounds"]
        term_lo, term_hi = rip["terminal_roe_bounds"]
        fade = rip["fade_per_year"]
        min_gap = float(load_valuation_params()["discount"]["min_gap_over_terminal_growth"])
        ke = max(base_tg + min_gap, adj_discount_rate if adj_discount_rate is not None else ke_val_dec)
        bvps = equity / shares
        trailing_roe = max(roe_lo, min(roe_hi, net_inc / equity)) if equity > 0 else 0.10
        if growth_basis == "USER_CUSTOM" and base_g:
            padded = (base_g + [base_g[-1]] * 5)[:5]
            base_roes = [round(max(-0.15, min(0.45, r)), 4) for r in padded]
            base_term_roe = base_roes[-1]
        else:
            base_term_roe = round(max(term_lo, min(term_hi, trailing_roe * rip["terminal_roe_trailing_weight"]
                                                   + ke * rip["terminal_roe_ke_weight"])), 4)
            base_roes = [round(trailing_roe * (1.0 - fade * s) + base_term_roe * (fade * s), 4) for s in range(5)]
        retention = [rip["retention"]] * 5

        cons_r = ke  # 三态折现率统一，只变 ROE 路径
        cons_term_roe = round(max(0.01, base_term_roe * 0.72), 4)
        cons_roes = [
            round(max(-0.22, (r * 0.78) if r >= 0 else (r * 1.22)), 4)
            for r in base_roes
        ]

        opt_r = ke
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
        # 与现金流折现同一判定：没有可回落的市场溢价时不另算
        norm_r = norm_terminal_r = None if scenarios["normalized_discount_rate"] is None else max(ke, base_tg + 0.015, long_run_ke_dec)
        dcf_norm = None if norm_r is None else calc_fn("residual_income", {
            "book_value_per_share": bvps, "roe_rates": base_roes, "retention_rates": retention,
            "cost_of_equity": norm_r, "terminal_roe": base_term_roe, "terminal_growth": base_tg,
        })
        sc_cons_g, sc_base_g, sc_opt_g = cons_roes, base_roes, opt_roes
    else:
        # 少数股东权益、优先股与净负债一起从企业价值里扣除（valuation_params.equity_claims）
        fcff_net_debt = float(net_debt or 0.0) + float(other_claims or 0.0)
        # 周期行业：保守用周期中位现金流，中性用当前与周期中位的加权，乐观用当前；非周期三者都是当前现金流。
        # 低谷年份（周期中位高于当前，cyclical.two_sided 开启时才会传入）反过来：保守用当前，乐观用周期中位
        ati = float(after_tax_interest or 0.0)
        mid_cycle = scenarios.get("cons_cash_flow")
        current_flow = round(fcf + ati, 2)
        mid_flow = round((mid_cycle or fcf) + ati, 2)
        if mid_cycle and mid_cycle > fcf:
            cons_cash_flow, opt_cash_flow = current_flow, mid_flow
        else:
            cons_cash_flow, opt_cash_flow = mid_flow, current_flow
        # 中性情景始终按“当前占 w、周期中位占 1 − w”加权
        w = scenarios.get("cyclical_current_weight_in_base", 1.0)
        base_cash_flow = round(w * current_flow + (1.0 - w) * mid_flow, 2)
        drivers_by_scenario = scenarios.get("growth_drivers") or {}

        def reinvest_kw(scenario: Optional[str], horizon: int) -> Dict[str, Any]:
            """永续期再投资上限的参数；scenario 为 None（反推增速）时税后营业利润随现金流路径增长。"""
            if not terminal_reinvestment or terminal_reinvestment.get("nopat") is None:
                return {}
            kw: Dict[str, Any] = {"nopat": terminal_reinvestment["nopat"]}
            if terminal_reinvestment.get("return_on_capital") is not None:
                kw["return_on_capital"] = terminal_reinvestment["return_on_capital"]
            revenue = (drivers_by_scenario.get(scenario) or {}).get("revenue_growth") if scenario else None
            if revenue and len(revenue) == horizon:
                kw["nopat_growth_rates"] = list(revenue)
            return kw

        dcf_base = calc_fn("multistage_dcf", {
            "cash_flow": base_cash_flow, "growth_rates": base_g, "discount_rate": base_r,
            "terminal_discount_rate": scenarios["base_terminal_discount_rate"],
            "terminal_growth": base_tg, "shares": shares, "net_debt": fcff_net_debt, "scope": "FCFF",
            **reinvest_kw("base", len(base_g)),
        })
        dcf_cons = calc_fn("multistage_dcf", {
            "cash_flow": cons_cash_flow, "growth_rates": cons_g, "discount_rate": cons_r,
            "terminal_discount_rate": scenarios["cons_terminal_discount_rate"],
            "terminal_growth": cons_tg, "shares": shares, "net_debt": fcff_net_debt, "scope": "FCFF",
            **reinvest_kw("conservative", len(cons_g)),
        })
        dcf_opt = calc_fn("multistage_dcf", {
            "cash_flow": opt_cash_flow, "growth_rates": opt_g, "discount_rate": opt_r,
            "terminal_discount_rate": scenarios["opt_terminal_discount_rate"],
            "terminal_growth": opt_tg, "shares": shares, "net_debt": fcff_net_debt, "scope": "FCFF",
            **reinvest_kw("optimistic", len(opt_g)),
        })
        norm_r, norm_terminal_r = scenarios["normalized_discount_rate"], scenarios["normalized_terminal_discount_rate"]
        dcf_norm = None if norm_r is None else calc_fn("multistage_dcf", {
            "cash_flow": base_cash_flow, "growth_rates": base_g, "discount_rate": norm_r,
            "terminal_discount_rate": norm_terminal_r,
            "terminal_growth": base_tg, "shares": shares, "net_debt": fcff_net_debt, "scope": "FCFF",
            **reinvest_kw("base", len(base_g)),
        })
        sc_cons_g, sc_base_g, sc_opt_g = cons_g, base_g, opt_g

    fair_val = max(0.0, round(float(dcf_base["result"]["value_per_share"]), 2))
    # 每股价值算出负数（扣完负债、少数股东权益与优先股后不剩）时显示 0，并告诉调用方哪些情景是这样
    below_zero = [name for name, res in (("base", dcf_base), ("conservative", dcf_cons), ("optimistic", dcf_opt))
                  if float(res["result"]["value_per_share"]) < 0]
    floor_val = min(fair_val, max(0.0, round(float(dcf_cons["result"]["value_per_share"]), 2)))
    target_val = max(fair_val, max(0.0, round(float(dcf_opt["result"]["value_per_share"]), 2)))
    normalized_block = None
    if dcf_norm is not None:
        norm_val = min(fair_val, max(0.0, round(float(dcf_norm["result"]["value_per_share"]), 2)))
        normalized_block = {
            "value_per_share": norm_val,
            "discount_rate_pct": round(norm_r * 100, 1),
            "terminal_discount_rate_pct": round(norm_terminal_r * 100, 1) if not use_residual_income else None,
            "terminal_growth_pct": round(base_tg * 100, 1),
            "label": "市场估值回落参考价",
            "description": "经营按中性情景、折现按长期常规风险溢价：整体市场估值回到长期常规水平时的价格（不与保守底价叠加）",
        }
    mos_pct = round(((fair_val - cur_price) / fair_val) * 100.0, 2) if fair_val > 0 else -100.0

    implied_block = None
    if not use_residual_income and fcf > 0 and cur_price > 0:
        # 以中性情景的现金流为起点、同一折现口径反推：现价与三个情景价格都换算成“等效 5 年增速”
        solve_kw = dict(
            horizon=len(base_g), terminal_growth=base_tg, cash_flow=base_cash_flow, discount_rate=base_r,
            fade_end=(round(base_tg + scenarios["fade_end_over_terminal"], 4) if scenarios.get("fade_end_over_terminal") else None),
            terminal_discount_rate=scenarios["base_terminal_discount_rate"], shares=shares,
            net_debt=float(net_debt or 0.0) + float(other_claims or 0.0),
            **reinvest_kw(None, len(base_g)),
        )
        implied, status = solve_implied_growth(calc_fn, cur_price=cur_price, **solve_kw)
        values = {"conservative": floor_val, "base": fair_val, "optimistic": target_val}
        equivalents = {k: (solve_implied_growth(calc_fn, cur_price=v, **solve_kw)[0] if v > 0 else None) for k, v in values.items()}
        implied_block = describe_implied_growth(
            implied, status, cur_price, values, equivalents, growth_basis == "OFFICIAL_BASE_RATES",
        )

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

    drivers = scenarios.get("growth_drivers") or {}
    corridor_block = {
        "conservative_floor": {
            "value_per_share": floor_val,
            "equity_value": dcf_cons["result"].get("equity_value", round(floor_val * shares, 2)),
            "enterprise_value": dcf_cons["result"].get("enterprise_value"),
            "discount_rate_pct": round(cons_r * 100, 1),
            "terminal_discount_rate_pct": round(scenarios["cons_terminal_discount_rate"] * 100, 1) if not use_residual_income else None,
            "terminal_growth_pct": round(cons_tg * 100, 1),
            "growth_rates_pct": [round(r * 100, 1) for r in sc_cons_g],
            **_driver_fields(drivers.get("conservative")),
            "label": "保守底价",
            "scenario_status": "DEFENSIVE_FLOOR",
            "scenario_tag": "严苛防御",
            "description": (
                "保守 ROE 路径下的价值底线（股权成本同中性）" if use_residual_income
                else "周期中位现金流 + 经营结果偏差情景下的价值底线（折现率同中性）" if scenarios.get("cons_cash_flow")
                else "经营结果偏差情景下的价值底线（折现率同中性）"
            ),
        },
        "base_fair_value": {
            "value_per_share": fair_val,
            "equity_value": dcf_base["result"].get("equity_value", round(fair_val * shares, 2)),
            "enterprise_value": dcf_base["result"].get("enterprise_value"),
            "discount_rate_pct": round(base_r * 100, 1),
            "terminal_discount_rate_pct": round(scenarios["base_terminal_discount_rate"] * 100, 1) if not use_residual_income else None,
            "terminal_growth_pct": round(base_tg * 100, 1),
            "growth_rates_pct": [round(r * 100, 1) for r in sc_base_g],
            **_driver_fields(drivers.get("base")),
            "forecast": dcf_base["result"].get("forecast", []),
            "terminal_reinvestment": _reinvestment_fields(
                dcf_base["result"].get("terminal_reinvestment"),
                (terminal_reinvestment or {}).get("return_on_capital"),
            ),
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
            "terminal_discount_rate_pct": round(scenarios["opt_terminal_discount_rate"] * 100, 1) if not use_residual_income else None,
            "terminal_growth_pct": round(opt_tg * 100, 1),
            "growth_rates_pct": [round(r * 100, 1) for r in sc_opt_g],
            **_driver_fields(drivers.get("optimistic")),
            "label": "乐观靶心价",
            "scenario_status": "GROWTH_TARGET",
            "scenario_tag": "景气爆发",
            "description": "较高 ROE 路径下的金融估值上限（股权成本同中性）" if use_residual_income else "经营结果偏好情景下的远期靶心（折现率同中性）",
        },
        "market_normalized_value": normalized_block,
        "market_implied_growth": implied_block,
        "current_price": cur_price,
        "margin_of_safety_pct": mos_pct,
        "verdict_grade": grade,
        "valuation_verdict": verdict,
    }
    return {
        "corridor_block": corridor_block,
        "scenarios_below_zero": below_zero,
        "growth_basis": growth_basis,
        "base_discount_rate": base_r,
        "method_version": dcf_base.get("method_version"),
        "input_sha256": dcf_base.get("input_sha256"),
        "implementation_path": dcf_base.get("implementation_path"),
    }
