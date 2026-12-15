# -*- coding: utf-8 -*-
"""模型参数解读 — 信用、财报质量、量化风险与价格形态模块.

每个读数都取自模型输出（details）或核算事实（_facts）；缺失时显示“—”且不下结论。
状态级别与结论按 config/model_interpretation_thresholds.json 的分界判断。
"""

import math
from typing import Any, Dict, List, Optional, Tuple

from ._model_interpretation_common import (
    CRITICAL,
    DASH,
    INFO,
    NO_VALUE_NOTE,
    SAFE,
    WARNING,
    currency_symbol,
    facts_of,
    fmt_m,
    fmt_num,
    fmt_pct,
    fmt_price,
    fmt_signed_pct,
    missing_row,
    num,
    row,
    text,
    thresholds,
)


_MERTON_GRADE_ZH = {
    "INVESTMENT_GRADE_AAA": "投资级（AAA 档）",
    "INVESTMENT_GRADE_BBB": "投资级（BBB 档）",
    "SPECULATIVE_BB": "投机级（BB 档）",
    "DISTRESSED_CCC": "困境（CCC 档）",
    "CRITICAL_DEFAULT_D": "接近违约（D 档）",
}


def _interpret_merton_default(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("merton_default")
    sym = currency_symbol(d)
    dd = num(d, "distance_to_default")
    edf = num(d, "expected_default_freq")
    grade_raw = text(d, "credit_health_grade")
    grade = _MERTON_GRADE_ZH.get(grade_raw or "", grade_raw)
    asset_v = num(d, "implied_asset_value")
    asset_vol = num(d, "implied_asset_vol")
    default_point = num(d, "default_point_debt")

    td = t["distance_to_default"]
    dd_bench = (
        f"> {td['very_safe_above']:g} 很安全，> {td['safe_above']:g} 安全，"
        f"{td['watch_above']:g}~{td['safe_above']:g} 需关注，< {td['watch_above']:g} 危险（单位：标准差）"
    )
    if dd is None:
        dd_status, dd_conclusion = INFO, None
    elif dd > td["very_safe_above"]:
        dd_status, dd_conclusion = SAFE, "资产价值离违约点很远，按模型一年内违约的可能性很低"
    elif dd > td["safe_above"]:
        dd_status, dd_conclusion = SAFE, "违约距离处于安全区间"
    elif dd >= td["watch_above"]:
        dd_status, dd_conclusion = WARNING, "违约距离不足安全线，需关注负债规模与股价波动的变化"
    else:
        dd_status, dd_conclusion = CRITICAL, "违约距离低于危险线，按模型违约风险较高"

    te = t["expected_default_freq"]
    if edf is None:
        edf_status, edf_note = INFO, NO_VALUE_NOTE
    elif edf < te["low_below"]:
        edf_status, edf_note = SAFE, "按模型推算的一年违约概率很低。"
    elif edf < te["elevated_below"]:
        edf_status, edf_note = WARNING, "违约概率不可忽略，宜结合债务到期安排复核。"
    else:
        edf_status, edf_note = CRITICAL, "按模型推算的违约概率偏高，需重点核查偿债能力。"

    if dd is None:
        takeaway = f"{ticker} 的违约距离缺少数值，本模型不作信用判断。"
    else:
        parts = [f"Merton 模型测算 {ticker} 的违约距离为 {dd:.2f} 个标准差"]
        if edf is not None:
            parts.append(f"对应一年预期违约概率 {edf * 100:.4f}%")
        if grade:
            parts.append(f"模型分档为{grade}")
        takeaway = "，".join(parts) + f"。{dd_conclusion}。"

    params: List[Dict[str, str]] = [
        row("违约距离", "distance_to_default", fmt_num(dd, 2, " 个标准差"), dd_bench, dd_status,
            "资产市场价值距离违约点（短期债务 + 一半长期债务）相差多少个资产波动标准差。",
            f"{dd_conclusion}。" if dd_conclusion else NO_VALUE_NOTE),
        row("预期违约概率", "expected_default_freq", fmt_pct(edf, 4),
            f"< {te['low_below'] * 100:g}% 很低，{te['low_below'] * 100:g}%~{te['elevated_below'] * 100:g}% 需关注，"
            f">= {te['elevated_below'] * 100:g}% 偏高",
            edf_status, "由违约距离按标准正态分布换算的一年内违约概率（理论值，不是评级机构的违约率）。", edf_note),
    ]
    if asset_v is None:
        params.append(missing_row("隐含资产价值", "implied_asset_value", "与违约点负债对照",
                                  "由股权市值、股价波动与负债反推出的企业资产市场价值。"))
    else:
        cover_note = (
            f"隐含资产约为违约点负债（{fmt_m(sym, default_point)}）的 {asset_v / default_point:.1f} 倍。"
            if default_point and default_point > 0 else "缺少违约点负债，无法计算覆盖倍数。"
        )
        params.append(row("隐含资产价值", "implied_asset_value", fmt_m(sym, asset_v), "与违约点负债对照", INFO,
                          "由股权市值、股价波动与负债反推出的企业资产市场价值。", cover_note))
    tv = t["implied_asset_vol"]
    vol_bench = f"常见 {tv['typical_low'] * 100:g}%~{tv['typical_high'] * 100:g}%"
    vol_intuition = "扣除财务杠杆影响后，企业资产价值本身的年化波动率。"
    if asset_vol is None:
        params.append(missing_row("隐含资产波动率", "implied_asset_vol", vol_bench, vol_intuition))
    else:
        if asset_vol > tv["typical_high"]:
            vol_note = "资产波动高于常见区间，违约距离对股价下跌更敏感。"
        elif asset_vol < tv["typical_low"]:
            vol_note = "资产波动低于常见区间。"
        else:
            vol_note = "资产波动处于常见区间。"
        params.append(row("隐含资产波动率", "implied_asset_vol", fmt_pct(asset_vol), vol_bench, INFO,
                          vol_intuition, vol_note))
    return {"executive_takeaway": takeaway, "parameter_interpretations": params}


def _altman_ratio_row(
    name: str, key: str, value: Optional[float], ref: float, intuition: str,
    as_multiple: bool = False, floor: float = 0.0,
) -> Dict[str, str]:
    bench = f">= {ref:g}x 较充足" if as_multiple else f">= {ref * 100:g}% 较充足"
    if value is None:
        return missing_row(name, key, bench, intuition)
    shown = f"{value:.2f}x" if as_multiple else fmt_pct(value)
    if value >= ref:
        status, note = SAFE, "高于参考线。"
    elif value >= floor:
        status, note = INFO, "低于参考线。"
    else:
        status, note = WARNING, "明显偏低，拖累 Z 值。"
    return row(name, key, shown, bench, status, intuition, note)


def _interpret_altman_z_score(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("altman_z_score")
    z = num(d, "z_score")
    variant = "non_manufacturing" if d.get("altman_variant") == "non_manufacturing" else "manufacturing"
    zt = t[variant]
    variant_zh = "非制造业四因子版" if variant == "non_manufacturing" else "制造业五因子版"
    bench = (
        f"> {zt['safe_above']:g} 安全区，{zt['distress_below']:g}~{zt['safe_above']:g} 灰色区，"
        f"< {zt['distress_below']:g} 困境区（{variant_zh}）"
    )
    if z is None:
        status, conclusion = INFO, None
        takeaway = f"{ticker} 的 Altman Z 值缺少数值，本模型不作判断。"
    else:
        if z > zt["safe_above"]:
            status, conclusion = SAFE, "处于安全区，按该模型近期出现财务困境的可能性较低"
        elif z >= zt["distress_below"]:
            status, conclusion = WARNING, "处于灰色区，财务状况需要持续跟踪"
        else:
            status, conclusion = CRITICAL, "处于困境区，按该模型存在较高的财务困境风险"
        takeaway = f"Altman Z 值（{variant_zh}）为 {z:.2f}，{conclusion}。"

    x4 = t["x4_market_equity_to_liabilities"]
    params = [
        row("Altman Z 值", "z_score", fmt_num(z), bench, status,
            "把营运资本、留存收益、息税前利润、股权市值与负债之比等因子加权合成的财务困境判别值。",
            f"{conclusion}。" if conclusion else NO_VALUE_NOTE),
        _altman_ratio_row("营运资本 / 总资产 (X1)", "x1_working_capital_ratio", num(d, "x1_working_capital_ratio"),
                          t["x1_working_capital_ratio"]["reference"],
                          "净营运资本占总资产的比重，反映短期偿债缓冲。"),
        _altman_ratio_row("留存收益 / 总资产 (X2)", "x2_retained_earnings_ratio", num(d, "x2_retained_earnings_ratio"),
                          t["x2_retained_earnings_ratio"]["reference"],
                          "累计留存收益占总资产的比重，反映历年盈利积累。"),
        _altman_ratio_row("息税前利润 / 总资产 (X3)", "x3_ebit_to_assets", num(d, "x3_ebit_to_assets"),
                          t["x3_ebit_to_assets"]["reference"],
                          "息税前利润与总资产之比，反映资产的盈利能力。"),
        _altman_ratio_row("股权市值 / 总负债 (X4)", "x4_market_equity_to_debt", num(d, "x4_market_equity_to_debt"),
                          x4["reference"], "股权市值与总负债之比，反映市值对债权人的保护程度。",
                          as_multiple=True, floor=x4["low_below"]),
    ]
    return {"executive_takeaway": takeaway, "parameter_interpretations": params}


def _interpret_beneish_m_score(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("beneish_m_score")
    vars_map = {str(k).lower(): v for k, v in (d.get("variables") or {}).items()}
    m = num(d, "m_score")
    if m is None:
        return {
            "executive_takeaway": f"标的 {ticker} 暂缺 M-Score 得分，本模型不作判断。",
            "parameter_interpretations": [],
        }
    prob = num(d, "manipulation_probability_pct")
    line = t["m_score"]["warning_above"]
    rating = text(d, "risk_rating")
    is_suspect = m > line
    basis_note = text(d, "comparison_basis_zh")
    extras = []
    if prob is not None:
        extras.append(f"模型概率 {prob:.2f}%")
    if rating:
        extras.append(f"评级 {rating}")
    if basis_note:
        extras.append(f"口径：{basis_note}")
    extra_txt = f"（{'；'.join(extras)}）" if extras else ""
    takeaway = (
        f"Beneish M-Score 为 {m:.3f}，高于 {line:g} 的警戒线{extra_txt}，需核查应收账款、毛利率或应计项目的异常变动。"
        if is_suspect
        else f"Beneish M-Score 为 {m:.3f}，低于 {line:g} 的警戒线{extra_txt}，未见明显的报表操纵信号。"
    )

    def _var(name: str) -> Optional[float]:
        prefix = name.lower()
        for k, v in vars_map.items():
            if (k == prefix or k.startswith(f"{prefix}_")) and isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
        return num(d, prefix, name.upper())

    def _index_row(name: str, key: str, value: Optional[float], limit: float, at_or_above: bool,
                   digits: int, intuition: str, note: str) -> Dict[str, str]:
        bench = f"{'<' if at_or_above else '<='} {limit:g} 正常，{'>=' if at_or_above else '>'} {limit:g} 需关注"
        if value is None:
            return missing_row(name, key, bench, intuition)
        flagged = value >= limit if at_or_above else value > limit
        return row(name, key, fmt_num(value, digits), bench, WARNING if flagged else SAFE, intuition,
                   note if flagged else "处于正常范围。")

    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("Beneish M-Score", "m_score", f"{m:.3f}", f"< {line:g} 低风险，> {line:g} 需警惕",
                WARNING if is_suspect else SAFE,
                "法证会计概率模型，数值越低越不像报表操纵；高于警戒线时需要穿透附注核查。",
                "需结合连续两期年报附注复核会计政策。" if is_suspect else "当前口径下未见异常应计扩张信号。"),
            _index_row("应收账款指数 (DSRI)", "dsri", _var("dsri"), t["dsri"]["warning_above"], False, 2,
                       "应收账款占收入比例的同比变化；明显大于 1 可能意味着提前确认收入或放宽赊销。",
                       "应收增长快于收入，需核查回款与坏账计提。"),
            _index_row("毛利率指数 (GMI)", "gmi", _var("gmi"), t["gmi"]["warning_above"], False, 2,
                       "上期毛利率除以当期毛利率；大于 1 表示毛利率下滑，可能带来修饰报表的动机。",
                       "毛利率下滑，需跟踪定价与成本变化。"),
            _index_row("销售管理费用指数 (SGAI)", "sgai", _var("sgai"), t["sgai"]["warning_above"], False, 2,
                       "销售与管理费用率的同比变化。",
                       "费用率上升，需核查费用控制与资本化处理。"),
            _index_row("应计项目比率 (TATA)", "tata", _var("tata"), t["tata"]["warning_at_or_above"], True, 3,
                       "(净利润 - 经营现金流) / 总资产；越低说明利润越有现金支撑。",
                       "账面利润明显高于经营现金流，需核查应计项目。"),
        ],
    }


_AMIHUD_TIER = {
    "MEGA_LIQUID": ("流动性很高", SAFE),
    "LARGE_CAP": ("流动性较高", SAFE),
    "MID_CAP": ("流动性中等", INFO),
    "SMALL_CAP": ("流动性偏低", WARNING),
    "ILLIQUID_TRAP": ("流动性不足", CRITICAL),
}


def _interpret_amihud_liquidity(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("amihud_liquidity")
    sym = currency_symbol(d)
    tier = text(d, "capacity_tier")
    tier_zh, tier_status = _AMIHUD_TIER.get(tier or "", (tier, INFO))
    penalty = num(d, "impact_penalty_bps")
    order_size = num(d, "recommended_max_order_size")
    order_value = num(d, "impact_order_value")
    ratio = num(d, "amihud_ratio")
    # 日股比率按每百万日元计，乘以换算系数回到美元口径再和门槛比较
    fx = num(d, "usd_to_local") or 1.0
    ratio_usd_basis = None if ratio is None else ratio * fx

    ta = t["amihud_ratio"]
    if ratio is None:
        ratio_status, ratio_note = INFO, NO_VALUE_NOTE
    elif ratio_usd_basis < ta["very_liquid_below"]:
        ratio_status, ratio_note = SAFE, "单位成交额引起的价格变动很小。"
    elif ratio_usd_basis < ta["liquid_below"]:
        ratio_status, ratio_note = SAFE, "单位成交额引起的价格变动较小。"
    elif ratio_usd_basis < ta["moderate_below"]:
        ratio_status, ratio_note = INFO, "价格对成交额较敏感，大额交易宜分批。"
    else:
        ratio_status, ratio_note = WARNING, "价格对成交额很敏感，大额交易冲击成本高。"

    tp = t["impact_penalty_bps"]
    order_txt = f"单笔 {fmt_price(sym, order_value, 0)} 订单" if order_value is not None else "参考单笔订单"
    if penalty is None:
        pen_status, pen_note = INFO, NO_VALUE_NOTE
    elif penalty < tp["low_below"]:
        pen_status, pen_note = SAFE, "冲击成本很低。"
    elif penalty > tp["high_above"]:
        pen_status, pen_note = WARNING, "冲击成本偏高，宜控制单笔规模。"
    else:
        pen_status, pen_note = INFO, "冲击成本处于中等水平。"

    if tier_zh is None and penalty is None:
        takeaway = f"{ticker} 的流动性读数缺失，本模型不作判断。"
    else:
        bits = []
        if tier_zh:
            bits.append(f"Amihud 流动性评估将 {ticker} 归为“{tier_zh}”")
        if penalty is not None:
            bits.append(f"按{order_txt}估算的价格冲击约 {penalty:.2f} 个基点")
        if order_size is not None:
            bits.append(f"单笔建议上限约 {fmt_price(sym, order_size, 0)}（近期日均成交额的 2%）")
        takeaway = "，".join(bits) + "。"

    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("流动性分级", "capacity_tier", tier_zh or DASH, "很高 / 较高 / 中等 / 偏低 / 不足", tier_status,
                "按日均成交额与 Amihud 比率划分的流动性档位。",
                f"当前为“{tier_zh}”。" if tier_zh else NO_VALUE_NOTE),
            row("价格冲击估算", "impact_penalty_bps", fmt_num(penalty, 2, " bps"),
                f"< {tp['low_below']:g} bps 很低，> {tp['high_above']:g} bps 偏高", pen_status,
                f"{order_txt}按平方根冲击法则估算的价格冲击（1 bps = 0.01%）。", pen_note),
            row("Amihud 不流动性比率", "amihud_ratio", fmt_num(ratio, 4),
                f"< {ta['very_liquid_below'] / fx:.3g} 很高，< {ta['liquid_below'] / fx:.3g} 较高，< {ta['moderate_below'] / fx:.3g} 中等",
                ratio_status, f"每百万{'日元' if fx != 1.0 else '美元'}成交额对应的日收益率绝对值均值，越小流动性越好。", ratio_note),
            row("单笔建议上限", "recommended_max_order_size", fmt_price(sym, order_size, 0), "近期日均成交额的 2%",
                INFO, "单笔订单不超过日均成交额 2% 的经验上限。",
                "超过此规模宜分批成交。" if order_size is not None else NO_VALUE_NOTE),
        ],
    }


def _interpret_garch_volatility(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("garch_volatility")
    uncond = num(d, "unconditional_vol")
    fc_1d = num(d, "forecast_1d")
    fc_22d = num(d, "forecast_22d")
    persist = num(d, "persistence")
    tu, tp, tr = t["unconditional_vol"], t["persistence"], t["forecast_to_long_run_ratio"]

    half_life = math.log(0.5) / math.log(persist) if (persist is not None and 0 < persist < 1) else None

    if persist is None:
        p_status, p_note = INFO, NO_VALUE_NOTE
    elif persist >= tp["explosive_at_or_above"]:
        p_status, p_note = CRITICAL, "持续性达到或超过 1，波动冲击不会衰减，模型拟合不可靠。"
    elif persist > tp["normal_high"]:
        p_status, p_note = WARNING, "持续性很高，波动冲击衰减很慢。"
    elif persist >= tp["normal_low"]:
        p_status, p_note = SAFE, "持续性处于常见区间，波动冲击会逐步回落。"
    else:
        p_status, p_note = INFO, "持续性较低，波动冲击衰减较快。"

    def _vs_long_run(fc: Optional[float]) -> Tuple[str, str]:
        if fc is None:
            return INFO, NO_VALUE_NOTE
        if uncond is None or uncond <= 0:
            return INFO, "缺少长期波动率，无法比较。"
        ratio = fc / uncond
        if ratio > tr["elevated_above"]:
            return WARNING, f"约为长期水平的 {ratio:.2f} 倍，近期波动偏大。"
        if ratio < tr["subdued_below"]:
            return INFO, f"约为长期水平的 {ratio:.2f} 倍，近期波动偏小。"
        return INFO, "与长期水平接近。"

    if uncond is None and fc_1d is None:
        takeaway = f"{ticker} 的波动率读数缺失，本模型不作判断。"
    else:
        bits = [f"GARCH(1,1) 估计 {ticker} 的长期年化波动率为 {fmt_pct(uncond)}，次日预测年化波动率为 {fmt_pct(fc_1d)}"]
        if persist is not None:
            bits.append(f"持续性参数 {persist:.3f}")
        if half_life is not None:
            bits.append(f"波动冲击的半衰期约 {half_life:.0f} 个交易日")
        takeaway = "，".join(bits) + "。"

    if uncond is None:
        u_status, u_note = INFO, NO_VALUE_NOTE
    elif uncond > tu["typical_high"]:
        u_status, u_note = WARNING, "长期波动高于常见区间，持仓与止损宜留出更大空间。"
    elif uncond < tu["typical_low"]:
        u_status, u_note = INFO, "长期波动低于常见区间。"
    else:
        u_status, u_note = INFO, "长期波动处于常见区间。"
    s1, n1 = _vs_long_run(fc_1d)
    s22, n22 = _vs_long_run(fc_22d)
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("长期年化波动率", "unconditional_vol", fmt_pct(uncond),
                f"常见 {tu['typical_low'] * 100:g}%~{tu['typical_high'] * 100:g}%", u_status,
                "模型参数隐含的长期平均波动水平。", u_note),
            row("波动持续性", "persistence", fmt_num(persist, 3),
                f"{tp['normal_low']:g}~{tp['normal_high']:g} 常见，>= {tp['explosive_at_or_above']:g} 不收敛", p_status,
                "一次波动冲击在后续交易日里保留的比例（alpha + beta）。"
                + (f"半衰期约 {half_life:.0f} 个交易日。" if half_life is not None else ""), p_note),
            row("次日预测波动率", "forecast_1d", fmt_pct(fc_1d), "与长期波动率比较", s1,
                "结合最近一日收益冲击外推的下一交易日年化波动率。", n1),
            row("22 日预测波动率", "forecast_22d", fmt_pct(fc_22d), "与长期波动率比较", s22,
                "未来约一个月的平均年化波动率预测。", n22),
        ],
    }


_KALMAN_SIGNAL_ZH = {
    "OVERSOLD_BUY": "偏离均值下方（超跌）",
    "OVERBOUGHT_SELL": "偏离均值上方（超买）",
    "HOLD_WAIT": "未触发偏离信号",
}


def _interpret_kalman_filter(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("kalman_filter")
    sym = currency_symbol(d)
    filtered = num(d, "filtered_price")
    up = num(d, "upper_band")
    low = num(d, "lower_band")
    z = num(d, "zscore", "current_zscore")
    price = num(facts_of(d), "price")
    sig_raw = text(d, "signal")
    sig = _KALMAN_SIGNAL_ZH.get(sig_raw or "", sig_raw)
    z_lim = t["zscore"]["normal_abs_below"]

    if price is not None and up is not None and price > up:
        pos_status, pos_note = WARNING, "现价高于通道上轨，短期涨幅偏大。"
    elif price is not None and low is not None and price < low:
        pos_status, pos_note = WARNING, "现价低于通道下轨，短期跌幅偏大。"
    elif price is not None and up is not None and low is not None:
        pos_status, pos_note = SAFE, "现价位于通道之内。"
    else:
        pos_status, pos_note = INFO, "缺少现价或通道边界，无法比较位置。"

    if z is None:
        z_status, z_note = INFO, NO_VALUE_NOTE
    elif abs(z) < z_lim:
        z_status, z_note = SAFE, "偏离程度处于常态区间。"
    else:
        z_status, z_note = WARNING, f"偏离超过 {z_lim:g} 个标准差，价格被拉伸。"

    if filtered is None:
        takeaway = f"{ticker} 的滤波价格缺失，本模型不作判断。"
    else:
        bits = [f"卡尔曼滤波估计 {ticker} 的平滑价格为 {fmt_price(sym, filtered)}"]
        if up is not None and low is not None:
            bits.append(f"通道区间 [{fmt_price(sym, low)}, {fmt_price(sym, up)}]")
        if z is not None:
            bits.append(f"相对均值偏离 {z:+.2f} 个标准差")
        if sig:
            bits.append(f"信号：{sig}")
        takeaway = "，".join(bits) + "。" + (pos_note if pos_status != INFO else "")

    band_txt = f"[{fmt_price(sym, low)}, {fmt_price(sym, up)}]" if (low is not None and up is not None) else DASH
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("平滑估计价格", "filtered_price", fmt_price(sym, filtered), f"现价 {fmt_price(sym, price)}", pos_status,
                "用卡尔曼滤波剔除日间噪声后的价格估计。", pos_note),
            row("通道下轨", "lower_band", fmt_price(sym, low), band_txt, INFO,
                "滤波价格减去估计误差后的下边界。",
                "跌破下轨说明短期抛压偏重。" if low is not None else NO_VALUE_NOTE),
            row("通道上轨", "upper_band", fmt_price(sym, up), band_txt, INFO,
                "滤波价格加上估计误差后的上边界。",
                "高于上轨说明短期涨幅偏大。" if up is not None else NO_VALUE_NOTE),
            row("均值偏离度", "current_zscore", fmt_num(z, 2, " 个标准差"), f"-{z_lim:g} ~ +{z_lim:g} 常态", z_status,
                "现价相对均值回归中枢的标准差距离。", z_note),
        ],
    }


_BL_COV_ZH = {
    "LEDOIT_WOLF_EMPIRICAL_OHLCV": "按日线实测并做 Ledoit-Wolf 收缩",
    "HEURISTIC_COVARIANCE_FALLBACK": "日线不足，使用固定的经验协方差",
}


def _interpret_black_litterman(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("black_litterman")
    w_opt = num(d.get("optimized_weights") or {}, ticker)
    tilt = num(d.get("active_tilts") or {}, ticker)
    w_bench = num(d.get("benchmark_weights") or {}, ticker)
    view = num(d, "view_return")
    conf = num(d, "view_confidence")
    cov_basis = text(d, "covariance_basis")
    cov_zh = _BL_COV_ZH.get(cov_basis or "", cov_basis)
    cap = t["weight_cap"]
    tilt_lim = t["active_tilt"]["normal_abs_below"]
    view_txt = (f"{view * 100:+.1f}%" + (f"（置信度 {conf * 100:.0f}%）" if conf is not None else "")) if view is not None else DASH

    if w_opt is None:
        takeaway = f"{ticker} 的配置权重缺失，本模型不作判断。"
    else:
        bits = [f"Black-Litterman 模型在三资产组合中给 {ticker} 的后验权重为 {w_opt * 100:.1f}%"]
        if w_bench is not None:
            bits.append(f"基准权重 {w_bench * 100:.1f}%")
        if view is not None:
            bits.append(f"所用观点为年化超额 {view_txt}")
        takeaway = "，".join(bits) + "。该结果依赖设定的基准权重与观点，只适合作配置参考。"

    if tilt is None:
        tilt_status, tilt_note = INFO, NO_VALUE_NOTE
    elif abs(tilt) < tilt_lim:
        tilt_status, tilt_note = SAFE, "偏离基准的幅度在常见范围内。"
    else:
        tilt_status, tilt_note = WARNING, "偏离基准幅度较大，组合集中度上升。"
    if w_opt is None:
        w_status, w_note = INFO, NO_VALUE_NOTE
    elif w_opt >= cap - 1e-9:
        w_status, w_note = WARNING, f"权重触及单一资产上限 {cap * 100:.0f}%，结果受上限约束。"
    else:
        w_status, w_note = INFO, "在先验均衡与观点之间按协方差加权得到的配置比例。"

    if cov_basis == "HEURISTIC_COVARIANCE_FALLBACK":
        cov_note = "使用经验矩阵时结果仅作示意。"
    elif cov_zh:
        cov_note = "按实测收益计算。"
    else:
        cov_note = NO_VALUE_NOTE
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("基准权重", "benchmark_weight", fmt_pct(w_bench, 1), "模型设定的先验配置", INFO,
                "作为配置起点的先验权重。", "该权重为设定值，不是市值权重。" if w_bench is not None else NO_VALUE_NOTE),
            row("观点与置信度", "investor_view", view_txt, "年化超额收益观点", INFO,
                "对该标的的年化超额收益观点；置信度越高，后验越靠近观点。",
                (("观点为固定设定值。" if cov_basis == "HEURISTIC_COVARIANCE_FALLBACK" else "观点由近期走势推算，不代表对未来的判断。")
                 if view is not None else NO_VALUE_NOTE)),
            row("后验建议权重", "optimized_weight", fmt_pct(w_opt, 1), f"单一资产上限 {cap * 100:.0f}%", w_status,
                "融合先验与观点后的组合权重。", w_note),
            row("相对基准偏离", "active_tilt", fmt_signed_pct(tilt, 1), f"-{tilt_lim * 100:g}% ~ +{tilt_lim * 100:g}%",
                tilt_status, "后验权重减去基准权重。", tilt_note),
            row("协方差来源", "covariance_basis", cov_zh or DASH, "日线实测优先", INFO,
                "计算组合风险所用协方差矩阵的来源。", cov_note),
        ],
    }


def _interpret_american_option_tree(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("american_option_tree")
    sym = currency_symbol(d)
    am = num(d, "american_price")
    euro = num(d, "european_price")
    prem = num(d, "early_exercise_premium")
    prem_ratio = num(d, "early_exercise_premium_ratio_pct")
    delta = num(d, "delta")
    vol = num(d, "input_implied_vol")
    div = num(d, "dividend_yield")
    tenor = num(d, "time_to_expiry_years")
    notable = t["early_exercise_premium_ratio_pct"]["notable_above"]

    if am is None:
        takeaway = f"{ticker} 的期权定价结果缺失，本模型不作判断。"
    else:
        bits = [f"CRR 二叉树对 {ticker} 平值美式看涨期权"
                + (f"（期限 {tenor:g} 年）" if tenor is not None else "")
                + f"的理论价为 {fmt_price(sym, am)}"]
        if euro is not None:
            bits.append(f"欧式对照价 {fmt_price(sym, euro)}")
        if prem is not None:
            bits.append(f"提前行权溢价 {fmt_price(sym, prem)}")
        if vol is not None:
            bits.append(f"波动率输入 {vol * 100:.1f}%")
        takeaway = "，".join(bits) + "。这是按假设参数计算的理论价，不是市场报价。"

    if prem_ratio is None:
        prem_status, prem_note = INFO, NO_VALUE_NOTE
    elif prem_ratio > notable:
        prem_status, prem_note = WARNING, f"提前行权溢价占期权价值 {prem_ratio:.2f}%，提前行权有一定价值。"
    else:
        prem_status, prem_note = INFO, f"提前行权溢价占期权价值 {prem_ratio:.2f}%，持有到期与提前行权差别不大。"

    has_inputs = vol is not None or div is not None
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("美式期权理论价", "american_price", fmt_price(sym, am), "平值、按设定期限与波动率", INFO,
                "二叉树逆向递推得到的价格，包含到期前任意时点行权的权利。",
                "可与期权市场报价对照；差异主要来自波动率假设。" if am is not None else NO_VALUE_NOTE),
            row("提前行权溢价", "early_exercise_premium", fmt_price(sym, prem),
                f"占期权价值 <= {notable:g}% 时影响很小", prem_status,
                "美式价格减去欧式价格；股息越高、利率越低，该溢价越大。", prem_note),
            row("欧式对照价", "european_price", fmt_price(sym, euro), "只能到期行权的对照价", INFO,
                "同参数下只能在到期日行权的期权价格。", "用于衡量提前行权的价值。" if euro is not None else NO_VALUE_NOTE),
            row("Delta", "delta", fmt_num(delta, 2), "平值看涨期权通常在 0.5 左右", INFO,
                "标的价格变动 1 单位时期权价格的变动。",
                f"对冲一份期权约需 {delta:.2f} 份标的。" if delta is not None else NO_VALUE_NOTE),
            row("波动率与股息输入", "pricing_inputs",
                f"波动率 {fmt_pct(vol, 1)} · 股息率 {fmt_pct(div, 2)}" if has_inputs else DASH,
                "定价假设", INFO, "二叉树定价所用的波动率与股息率。",
                "波动率取近期实测波动（缺失时按贝塔估算），股息率为固定假设。" if has_inputs else NO_VALUE_NOTE),
        ],
    }


def _interpret_volatility_surface_svi(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("volatility_surface_svi")
    skew = num(d, "skew_25d")
    sig = text(d, "market_sentiment_signal_zh")
    atm = num(d, "atm_implied_vol")
    wing = num(d, "tail_risk_wing_10d")
    curv = num(d, "skew_curvature_convexity")
    ts = t["skew_25d"]

    if skew is None:
        s_status, s_note = INFO, NO_VALUE_NOTE
    elif skew > ts["stressed_above"]:
        s_status, s_note = WARNING, "偏斜较陡，下行保护的定价偏贵。"
    elif skew > ts["normal_high"]:
        s_status, s_note = INFO, "偏斜高于常态区间上沿。"
    elif skew >= ts["flat_below"]:
        s_status, s_note = INFO, "偏斜处于常态区间。"
    else:
        s_status, s_note = INFO, "偏斜很平。"

    source_note = "本模型的隐含波动率由近期实测波动率加固定的行权价偏斜假设构造，不是期权市场报价，偏斜结果主要反映该假设。"
    if skew is None:
        takeaway = f"{ticker} 的波动率偏斜读数缺失，本模型不作判断。"
    else:
        takeaway = (f"波动率曲面测算 {ticker} 的 25 Delta 偏斜为 {skew * 100:.2f}%"
                    + (f"，平值波动率 {atm * 100:.2f}%" if atm is not None else "")
                    + (f"，信号：{sig}" if sig else "") + f"。{source_note}")
    constructed = "由构造的行权价偏斜决定。"
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("25 Delta 偏斜", "skew_25d", fmt_pct(skew),
                f"{ts['flat_below'] * 100:g}%~{ts['normal_high'] * 100:g}% 常态，> {ts['stressed_above'] * 100:g}% 偏陡",
                s_status, "25 Delta 看跌与看涨期权的隐含波动率之差，反映下行保护的相对价格。", s_note),
            row("偏斜信号", "market_sentiment", sig or DASH, "平缓 / 常态 / 偏陡", INFO,
                "按偏斜大小给出的分类。", "输入为构造值，信号不代表期权市场的真实情绪。" if sig else NO_VALUE_NOTE),
            row("平值隐含波动率", "atm_vol", fmt_pct(atm), "取近期实测波动率", INFO,
                "平值期权对应的年化波动率。", "等于构造曲面所用的基准波动率。" if atm is not None else NO_VALUE_NOTE),
            row("10 Delta 尾部溢价", "tail_risk_wing_10d", fmt_pct(wing), "与 25 Delta 偏斜对照", INFO,
                "深度虚值看跌期权相对平值的波动率溢价。", constructed if wing is not None else NO_VALUE_NOTE),
            row("微笑曲率", "wing_curvature", fmt_num(curv, 4), "参考值", INFO,
                "波动率微笑两翼的弯曲程度。", constructed if curv is not None else NO_VALUE_NOTE),
        ],
    }


def _interpret_monte_carlo_var(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("monte_carlo_var")["prob_undervalued_pct"]
    sym = currency_symbol(d)
    med = num(d, "median_value")
    p10 = num(d, "p10_conservative")
    p90 = num(d, "p90_optimistic")
    mean_val = num(d, "mean_value")
    prob = num(d, "prob_undervalued_pct")
    price = num(facts_of(d), "price")

    if price is None or med is None:
        pos_status, pos_note = INFO, "缺少现价或中位数，无法比较位置。"
    elif p10 is not None and price < p10:
        pos_status, pos_note = SAFE, "现价低于模拟分布的 10% 分位。"
    elif p90 is not None and price > p90:
        pos_status, pos_note = WARNING, "现价高于模拟分布的 90% 分位。"
    else:
        pos_status, pos_note = INFO, f"现价{'低于' if price < med else '不低于'}模拟中位数，位于 10%~90% 分位之间。"

    if prob is None:
        prob_status, prob_note = INFO, NO_VALUE_NOTE
    elif prob > t["high_above"]:
        prob_status, prob_note = SAFE, "多数模拟路径的价值高于现价。"
    elif prob < t["low_below"]:
        prob_status, prob_note = WARNING, "多数模拟路径的价值低于现价。"
    else:
        prob_status, prob_note = INFO, "模拟价值高于与低于现价的路径数量接近。"

    if med is None:
        takeaway = f"{ticker} 的模拟估值缺失，本模型不作判断。"
    else:
        takeaway = (f"蒙特卡洛 5,000 次模拟给出 {ticker} 每股价值中位数 {fmt_price(sym, med)}"
                    + (f"，10%~90% 分位区间 {fmt_price(sym, p10)} ~ {fmt_price(sym, p90)}" if p10 is not None and p90 is not None else "")
                    + (f"，现价 {fmt_price(sym, price)}" if price is not None else "")
                    + (f"，模拟价值高于现价的比例 {prob:.1f}%" if prob is not None else "")
                    + "。分布宽度取决于增长率与折现率的设定波动幅度。")
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("10% 分位价值", "p10", fmt_price(sym, p10), "模拟分布下沿", INFO,
                "全部模拟路径中价值最低的 10% 的分界。", "偏保守情景下的估值参考。" if p10 is not None else NO_VALUE_NOTE),
            row("中位数价值", "median", fmt_price(sym, med), f"现价 {fmt_price(sym, price)}", pos_status,
                "模拟价值分布的中位数。", pos_note),
            row("90% 分位价值", "p90", fmt_price(sym, p90), "模拟分布上沿", INFO,
                "全部模拟路径中价值最高的 10% 的分界。", "偏乐观情景下的估值参考。" if p90 is not None else NO_VALUE_NOTE),
            row("模拟均值", "mean_value", fmt_price(sym, mean_val), "与中位数对照", INFO,
                "全部模拟路径的平均价值；明显高于中位数说明分布右偏。",
                ("均值高于中位数，分布右偏。" if mean_val > med else "均值不高于中位数。")
                if (mean_val is not None and med is not None) else NO_VALUE_NOTE),
            row("价值高于现价的比例", "prob_undervalued_pct", fmt_num(prob, 1, "%"),
                f"> {t['high_above']:g}% 偏高，< {t['low_below']:g}% 偏低", prob_status,
                "模拟价值高于现价的路径占比。", prob_note),
        ],
    }


_SEPA_STAGE_STATUS = {
    "Stage_2_Markup": SAFE,
    "Stage_1_Consolidation": INFO,
    "Stage_3_Distribution": WARNING,
    "Stage_4_Capitulation": WARNING,
}


def _interpret_sepa_vcp(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("sepa_vcp")["stop_loss_pct"]
    sym = currency_symbol(d)
    stage_raw = text(d, "trend_stage")
    stage = text(d, "trend_stage_zh") or stage_raw
    vcp = text(d, "vcp_status_zh") or text(d, "vcp_status")
    signal = text(d, "buy_signal_zh") or text(d, "buy_signal")
    pivot = num(d, "pivot_price")
    stop = num(d, "hard_stop_loss_price")
    footprint = text(d, "technical_footprint")
    passed = d.get("is_trend_template_passed")
    stop_pct = (1.0 - stop / pivot) if (pivot is not None and pivot > 0 and stop is not None) else None

    stage_status = _SEPA_STAGE_STATUS.get(stage_raw or "", INFO)
    if stage is None:
        takeaway = f"{ticker} 的趋势阶段缺失，本模型不作判断。"
    else:
        bits = [f"趋势模板判定 {ticker} 处于“{stage}”"]
        if passed is True:
            bits.append("趋势模板条件全部满足")
        elif passed is False:
            bits.append("趋势模板条件未全部满足")
        if vcp:
            bits.append(f"形态：{vcp}" + (f"（{footprint}）" if footprint else ""))
        if signal:
            bits.append(f"信号：{signal}")
        if pivot is not None:
            bits.append(f"枢轴价 {fmt_price(sym, pivot)}")
        if stop is not None:
            bits.append(f"止损价 {fmt_price(sym, stop)}" + (f"（枢轴下方 {stop_pct * 100:.1f}%）" if stop_pct is not None else ""))
        takeaway = "，".join(bits) + "。"

    if stop_pct is None:
        stop_status, stop_note = INFO, NO_VALUE_NOTE
    elif stop_pct > t["typical_high"]:
        stop_status, stop_note = WARNING, "止损距离宽于常见区间，单笔亏损上限偏大。"
    elif stop_pct < t["typical_low"]:
        stop_status, stop_note = INFO, "止损距离窄于常见区间，容易被正常波动触发。"
    else:
        stop_status, stop_note = SAFE, "止损距离处于常见区间。"

    if not stage:
        stage_note = NO_VALUE_NOTE
    elif stage_status == SAFE:
        stage_note = "处于上升趋势阶段。"
    else:
        stage_note = "不在上升趋势阶段，按该方法不考虑买入。"
    stop_shown = fmt_price(sym, stop) + (f"（-{stop_pct * 100:.1f}%）" if stop_pct is not None else "")
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("趋势阶段", "trend_stage", stage or DASH, "只在第二阶段（上升趋势）考虑买入", stage_status,
                "按 50/150/200 日均线排列与 52 周高低点判断的趋势阶段。", stage_note),
            row("波动收缩形态", "vcp_status", vcp or DASH, "2~4 次逐级收窄的回调", INFO,
                "价格回调幅度是否逐级收窄。" + (f"回调足迹：{footprint}。" if footprint else ""),
                "形态完成度只是买点条件之一，需结合成交量确认。" if vcp else NO_VALUE_NOTE),
            row("买点信号", "buy_signal", signal or DASH, "突破枢轴价时触发", INFO,
                "综合趋势与形态给出的信号分级。", "信号仅描述当前形态，不是买入建议。" if signal else NO_VALUE_NOTE),
            row("枢轴价", "pivot_price", fmt_price(sym, pivot), "整理形态的高点", INFO,
                "形态完成的关键价位。", "放量突破该价位才视为形态确认。" if pivot is not None else NO_VALUE_NOTE),
            row("止损价", "hard_stop_loss", stop_shown,
                f"枢轴下方 {t['typical_low'] * 100:g}%~{t['typical_high'] * 100:g}%", stop_status,
                "假突破或走势转弱时离场的价位。", stop_note),
        ],
    }


def _interpret_three_statement_identity(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("three_statement_identity")
    sym = currency_symbol(d)
    assets = num(d, "total_assets")
    liab = num(d, "total_liabilities")
    eq = num(d, "total_equity")
    diff = num(d, "discrepancy")
    raw_bal = d.get("is_balanced")
    is_bal: Optional[bool] = raw_bal if isinstance(raw_bal, bool) else None
    eq_ratio = (eq / assets) if (eq is not None and assets is not None and assets > 0) else None
    ref = t["equity_ratio"]["reference"]

    if assets is None or liab is None or eq is None:
        takeaway = f"{ticker} 的资产、负债或权益数值缺失，无法核对资产负债表。"
    else:
        verdict = {True: "资产等于负债加权益，核对通过", False: "资产与负债加权益存在差额，需核对原始报表"}.get(
            is_bal, "未给出核对结论")
        takeaway = (f"{ticker} 资产负债表核对：总资产 {fmt_m(sym, assets)}，负债 {fmt_m(sym, liab)}，"
                    f"所有者权益 {fmt_m(sym, eq)}，差额 {fmt_num(diff, 4)}，{verdict}。")

    bal_status = {True: SAFE, False: CRITICAL}.get(is_bal, INFO)
    if eq_ratio is None:
        eq_status, eq_note = INFO, NO_VALUE_NOTE
    elif eq_ratio < 0:
        eq_status, eq_note = CRITICAL, "所有者权益为负，负债超过资产。"
    elif eq_ratio >= ref:
        eq_status, eq_note = SAFE, "权益占比高于参考线，资本结构较稳。"
    else:
        eq_status, eq_note = WARNING, "权益占比低于参考线，负债占比较高。"
    if is_bal is True:
        diff_note = "差额在容差之内。"
    elif is_bal is False:
        diff_note = "差额超出容差。"
    else:
        diff_note = NO_VALUE_NOTE
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("会计恒等式", "accounting_identity",
                f"资产 {fmt_m(sym, assets)} = 负债 {fmt_m(sym, liab)} + 权益 {fmt_m(sym, eq)}",
                "差额不超过总资产的 0.1%", bal_status,
                "资产 = 负债 + 所有者权益，是其他财报模型可用的前提。",
                {True: "核对通过。", False: "存在差额，依赖资产负债表的模型需谨慎使用。"}.get(is_bal, NO_VALUE_NOTE)),
            row("核对差额", "discrepancy", fmt_num(diff, 4), "接近 0", bal_status,
                "总资产减去负债与所有者权益之和（百万口径）。", diff_note),
            row("权益占总资产比例", "equity_ratio", fmt_pct(eq_ratio), f">= {ref * 100:g}% 较稳", eq_status,
                "股东权益占总资产的比例。", eq_note),
        ],
    }


def _interpret_buffett_owner_earnings(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("buffett_owner_earnings")["earnings_quality_ratio"]
    sym = currency_symbol(d)
    oe = num(d, "owner_earnings")
    oe_ps = num(d, "owner_earnings_per_share")
    eps = num(d, "reported_eps")
    ratio = num(d, "earnings_quality_ratio")
    maint = num(d, "maintenance_capex")
    maint_ratio = num(d, "maintenance_capex_ratio")
    verdict = text(d, "earnings_quality_verdict_zh")

    if ratio is None:
        r_status, r_note = INFO, NO_VALUE_NOTE
    elif ratio >= t["good_at_or_above"]:
        r_status, r_note = SAFE, "所有者收益与账面利润匹配较好。"
    elif ratio >= t["weak_below"]:
        r_status, r_note = WARNING, "所有者收益明显低于账面利润，利润的现金含量偏低。"
    else:
        r_status, r_note = CRITICAL, "所有者收益远低于账面利润，需核查资本开支与营运资本占用。"

    if oe is None:
        takeaway = f"{ticker} 的所有者收益缺失，本模型不作判断。"
        oe_status, oe_note = INFO, NO_VALUE_NOTE
    else:
        takeaway = (f"所有者收益模型测算 {ticker} 的所有者收益为 {fmt_m(sym, oe)}"
                    + (f"，每股 {fmt_price(sym, oe_ps)}" if oe_ps is not None else "")
                    + (f"（账面每股收益 {fmt_price(sym, eps)}）" if eps is not None else "")
                    + (f"，与净利润之比 {ratio * 100:.1f}%" if ratio is not None else "")
                    + (f"，评级“{verdict}”" if verdict else "") + "。")
        oe_status, oe_note = (SAFE, "为正。") if oe > 0 else (WARNING, "不为正，经营所得不足以维持现有规模。")
    if oe_ps is not None and eps is not None:
        ps_note = "高于账面每股收益。" if oe_ps >= eps else "低于账面每股收益。"
    else:
        ps_note = NO_VALUE_NOTE
    bench = f">= {t['good_at_or_above'] * 100:g}% 较好，< {t['weak_below'] * 100:g}% 偏弱"
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("所有者收益", "owner_earnings", fmt_m(sym, oe), "> 0", oe_status,
                "净利润加回折旧摊销，减去维护性资本开支、股权激励与营运资本增加后的金额。", oe_note),
            row("每股所有者收益", "owner_earnings_per_share", fmt_price(sym, oe_ps), f"账面每股收益 {fmt_price(sym, eps)}",
                INFO, "所有者收益除以稀释股本。", ps_note),
            row("所有者收益 / 净利润", "earnings_quality_ratio", fmt_pct(ratio, 1), bench, r_status,
                "衡量账面利润中有多少可以作为股东可支配现金。", r_note),
            row("维护性资本开支", "maintenance_capex", fmt_m(sym, maint),
                f"按资本开支的 {maint_ratio * 100:.0f}% 估算" if maint_ratio is not None else "资本开支的一部分", INFO,
                "维持现有经营规模所需的资本开支。",
                "财报不单独披露维护性开支，该项为按比例估算。" if maint is not None else NO_VALUE_NOTE),
        ],
    }


def _default_interpreter(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    shown = [
        (k, v) for k, v in d.items()
        if not str(k).startswith("_") and isinstance(v, (int, float, str)) and not isinstance(v, bool)
    ][:4]
    return {
        "executive_takeaway": f"模型已完成 {ticker} 的计算，以下列出原始输出，未做解读。",
        "parameter_interpretations": [
            row(str(k), str(k), str(v), "未设定判断标准", INFO, "模型原始输出。", "未设定判断标准，不作结论。")
            for k, v in shown
        ],
    }
