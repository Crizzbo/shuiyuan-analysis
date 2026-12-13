# -*- coding: utf-8 -*-
"""模型参数解读 — 估值、资本成本、现金流回报与组合绩效模块.

每个读数都取自模型输出（details）或核算事实（_facts）；缺失时显示“—”且不下结论。
状态级别与结论按 config/model_interpretation_thresholds.json 的分界判断。
"""

from typing import Any, Dict, List, Optional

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

# 旧的导入路径（model_parameter_interpreter 从这里导入 _fmt_m）
_fmt_m = fmt_m


def _growth_list(src: Optional[Dict[str, Any]]) -> List[float]:
    raw = (src or {}).get("growth_rates") or []
    return [float(g) for g in raw if isinstance(g, (int, float)) and not isinstance(g, bool)]


def _growth_text(g_list: List[float]) -> str:
    return " -> ".join(f"{g * 100:.1f}%" for g in g_list) if g_list else DASH


def _net_debt_text(sym: str, net_debt_m: Optional[float]) -> str:
    if net_debt_m is None:
        return DASH
    label = "净现金" if net_debt_m < 0 else "净负债"
    return f"{label} {fmt_m(sym, abs(net_debt_m))}"


def _discount_rate_row(name: str, key: str, rate: Optional[float], t: Dict[str, Any], intuition: str,
                       implication: str) -> Dict[str, str]:
    bench = f"常见 {t['typical_low'] * 100:g}%~{t['typical_high'] * 100:g}%"
    if rate is None:
        return missing_row(name, key, bench, intuition)
    if rate < t["typical_low"]:
        status, note = WARNING, "低于常见区间，估值对该折现率较敏感，偏低会抬高估值。"
    elif rate > t["typical_high"]:
        status, note = WARNING, "高于常见区间，估值会被明显压低。"
    else:
        status, note = INFO, implication
    return row(name, key, fmt_pct(rate), bench, status, intuition, note)


def _terminal_growth_row(t_growth: Optional[float], wacc: Optional[float], high: float) -> Dict[str, str]:
    bench = f"<= {high * 100:g}%，且必须低于折现率"
    intuition = "预测期之后长期维持的名义增速，通常不超过长期名义经济增速。"
    if t_growth is None:
        return missing_row("永续增长率", "terminal_growth", bench, intuition)
    if wacc is not None and t_growth >= wacc:
        status, note = CRITICAL, "永续增长率不低于折现率，终值公式失效。"
    elif t_growth > high:
        status, note = WARNING, "永续增长率偏高，终值占比会被放大。"
    else:
        status, note = INFO, "处于常见取值范围。"
    return row("永续增长率", "terminal_growth", fmt_pct(t_growth), bench, status, intuition, note)


def _interpret_multistage_dcf(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("multistage_dcf")
    f = facts_of(d)
    sym = currency_symbol(d)
    anchor = f.get("corridor_dcf_anchor") or {}
    src = anchor if anchor else f
    v_share = num(d, "value_per_share")
    ev = num(d, "enterprise_value")
    fcf_m = num(anchor, "owner_fcf_m") if anchor else num(f, "fcf_m")
    wacc = num(anchor, "discount_rate") if anchor else num(f, "base_wacc")
    t_growth = num(src, "terminal_growth")
    g_list = _growth_list(src)
    net_debt_m = num(f, "net_debt_m")
    rf = num(f, "rf_rate")
    price = num(f, "price")

    if v_share is None:
        takeaway = f"{ticker} 的现金流折现结果缺失，本模型不作判断。"
    else:
        bits = [f"多阶段现金流折现测算 {ticker} 每股价值 {fmt_price(sym, v_share)}"]
        if ev is not None:
            bits.append(f"企业价值 {fmt_m(sym, ev)}")
        if price is not None and price > 0:
            gap = v_share / price - 1.0
            bits.append(f"较现价 {fmt_price(sym, price)} {'高' if gap >= 0 else '低'} {abs(gap) * 100:.1f}%")
        bits.append(f"增长假设 {_growth_text(g_list)}，折现率 {fmt_pct(wacc)}，永续增长 {fmt_pct(t_growth)}")
        takeaway = "，".join(bits) + "。与估值区间使用同一组参数。"

    if fcf_m is None:
        fcf_row = missing_row("起点自由现金流", "cash_flow", "> 0", "折现计算的起点现金流。")
    else:
        fcf_row = row("起点自由现金流", "cash_flow", fmt_m(sym, fcf_m), "> 0", SAFE if fcf_m > 0 else WARNING,
                      "折现计算的起点现金流。",
                      "现金流为正。" if fcf_m > 0 else "现金流不为正，折现估值的参考意义有限。")
    if net_debt_m is None:
        nd_row = missing_row("净负债", "net_debt", "<= 0 为净现金", "有息负债减去现金；负值表示净现金。")
    else:
        nd_row = row("净负债", "net_debt", _net_debt_text(sym, net_debt_m), "<= 0 为净现金", SAFE if net_debt_m <= 0 else INFO,
                     "有息负债减去现金；负值表示净现金。",
                     "净现金会加到股权价值中。" if net_debt_m <= 0 else "净负债会从企业价值中扣除。")
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            fcf_row,
            row("分阶段增长率", "growth_rates", _growth_text(g_list), "逐段递减至永续增速", INFO,
                "预测期各阶段的现金流增速假设。",
                "增速为假设值，可在估值区间的敏感度表中对照。" if g_list else NO_VALUE_NOTE),
            _discount_rate_row("折现率", "discount_rate", wacc, t["discount_rate"], "加权平均资本成本，用来折现未来现金流。",
                               f"无风险利率 {fmt_pct(rf)} 加风险溢价得出。" if rf is not None else "处于常见区间。"),
            _terminal_growth_row(t_growth, wacc, t["terminal_growth"]["typical_high"]),
            nd_row,
        ],
    }


def _interpret_reverse_dcf(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("reverse_dcf")["implied_growth"]
    f = facts_of(d)
    sym = currency_symbol(d)
    g = num(d, "implied_growth")
    target_p = num(d, "target_price") if num(d, "target_price") is not None else num(f, "price")
    anchor = f.get("corridor_dcf_anchor") or {}
    wacc = num(anchor, "discount_rate") if anchor else num(f, "base_wacc")
    t_growth = num(anchor, "terminal_growth") if anchor else num(f, "terminal_growth")
    assumptions = f"折现率 {fmt_pct(wacc)} · 永续 {fmt_pct(t_growth)}"
    assumption_row = row("折现率与永续增长", "discount_terminal_assumptions", assumptions, "与估值区间同一组参数", INFO,
                         "反推时使用的折现率与永续增长率。", "与多阶段现金流折现使用同一组参数。")
    price_row = row("现价", "target_price", fmt_price(sym, target_p), "最新有效报价", INFO,
                    "反推所用的市场价格。", "用价格反推市场隐含的增长预期。" if target_p is not None else NO_VALUE_NOTE)

    from financial_core.engines.valuation_corridor_builder import IMPLIED_GROWTH_BOUNDS
    lo_b, hi_b = IMPLIED_GROWTH_BOUNDS
    range_txt = f"[{lo_b * 100:+.0f}%, {hi_b * 100:+.0f}%]"
    if d.get("status") == "unavailable":
        return {
            "executive_takeaway": f"{ticker} 的估值区间没有算出市场隐含增速，这里不另算一套。",
            "parameter_interpretations": [],
        }
    if g is None and d.get("status") != "outside_bounds":
        return {
            "executive_takeaway": f"{ticker} 的市场隐含增速缺少数值，本模型不作判断。",
            "parameter_interpretations": [
                missing_row("现价隐含增速", "implied_growth", f"求解范围 {range_txt}",
                            "使折现价值等于现价所需的未来 5 年现金流年均增速。"),
                price_row,
                assumption_row,
            ],
        }
    if d.get("status") == "outside_bounds":
        above = d.get("direction") == "above"
        direction_txt = f"> {hi_b * 100:+.1f}%" if above else f"< {lo_b * 100:+.1f}%"
        return {
            "executive_takeaway": (
                f"按现价 {fmt_price(sym, target_p)} 反推 {ticker} 未来 5 年现金流增速，结果超出 {range_txt} 的求解范围"
                f"（需要 {direction_txt}）。" + ("现价隐含的增长预期很高。" if above else "现价隐含现金流明显下降。")
            ),
            "parameter_interpretations": [
                row("现价隐含增速", "implied_growth", f"{direction_txt}（超出求解范围）", f"求解范围 {range_txt}", WARNING,
                    "使折现价值等于现价所需的未来 5 年现金流年均增速。",
                    "定价包含较高的增长预期或远期价值。" if above else "定价隐含现金流收缩。"),
                price_row,
                assumption_row,
            ],
        }

    if g > t["demanding_above"]:
        g_status, g_note = WARNING, "隐含增速较高，现价对增长兑现的要求较高。"
    elif g < 0:
        g_status, g_note = INFO, "隐含增速为负，现价对应的是现金流收缩的预期。"
    else:
        g_status, g_note = SAFE, "隐含增速不高，现价对增长的要求不苛刻。"
    return {
        "executive_takeaway": (
            f"按现价 {fmt_price(sym, target_p)} 反推，{ticker} 需要未来 5 年现金流年均增长 {g * 100:.2f}% 才能支撑当前价格。"
            f"{g_note}"
        ),
        "parameter_interpretations": [
            row("现价隐含增速", "implied_growth", fmt_pct(g), f"> {t['demanding_above'] * 100:g}% 要求较高", g_status,
                "使折现价值等于现价所需的未来 5 年现金流年均增速。",
                f"实际增速若持续高于 {g * 100:.2f}%，现价有上调空间；反之有下调压力。"),
            price_row,
            assumption_row,
        ],
    }


def _interpret_residual_income(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    f = facts_of(d)
    sym = currency_symbol(d)
    v_share = num(d, "value_per_share")
    equity_m, shares_m, net_inc_m = num(f, "equity_m"), num(f, "shares_m"), num(f, "net_inc_m")
    bvps = equity_m / shares_m if (equity_m is not None and shares_m) else None
    roe = net_inc_m / equity_m if (net_inc_m is not None and equity_m and equity_m > 0) else None
    ke = num(f.get("wacc_detail") or {}, "cost_of_equity")

    if v_share is None:
        takeaway = f"{ticker} 的剩余收益估值缺失，本模型不作判断。"
    else:
        takeaway = (f"剩余收益模型以每股净资产 {fmt_price(sym, bvps)} 为起点，当期 ROE {fmt_pct(roe, 1)}、"
                    f"股权成本 {fmt_pct(ke)}，测算每股价值 {fmt_price(sym, v_share)}。")
        if roe is not None and ke is not None:
            takeaway += "ROE 高于股权成本，账面资本在创造超额收益。" if roe > ke else "ROE 未超过股权成本，账面资本没有创造超额收益。"

    if roe is None or ke is None:
        roe_status = INFO
        roe_note = NO_VALUE_NOTE if roe is None else "缺少股权成本，无法比较。"
    elif roe > ke:
        roe_status, roe_note = SAFE, "ROE 高于股权成本，估值可高于账面净资产。"
    else:
        roe_status, roe_note = WARNING, "ROE 不高于股权成本，估值难以高于账面净资产。"
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("每股净资产", "book_value_per_share", fmt_price(sym, bvps), "账面所有者权益 / 股本", INFO,
                "资产负债表上的每股权益。", "剩余收益估值的起点。" if bvps is not None else NO_VALUE_NOTE),
            row("当期 ROE", "roe_rates", fmt_pct(roe, 1), f"与股权成本 {fmt_pct(ke)} 比较", roe_status,
                "净利润 / 股东权益；超过股权成本的部分形成剩余收益。", roe_note),
            row("股权成本", "cost_of_equity", fmt_pct(ke), "资本资产定价模型", INFO,
                "股东要求的回报率，用于折现剩余收益。", "与资本成本模型同一口径。" if ke is not None else NO_VALUE_NOTE),
        ],
    }


def _interpret_wacc(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("wacc")
    f = facts_of(d)
    wacc = num(d, "value", "wacc")
    ke = num(d, "cost_of_equity")
    kd = num(d, "after_tax_cost_of_debt")
    ew = num(d, "equity_weight")
    dw = num(d, "debt_weight")
    rf = num(f, "rf_rate")
    beta = num(f, "beta")
    erp = num(f, "macro_erp")

    if wacc is None:
        takeaway = f"{ticker} 的资本成本缺失，本模型不作判断。"
    else:
        takeaway = (f"{ticker} 的加权平均资本成本为 {fmt_pct(wacc)}（权益权重 {fmt_pct(ew, 1)}，债务权重 {fmt_pct(dw, 1)}）。"
                    f"无风险利率 {fmt_pct(rf)}、贝塔 {fmt_num(beta)} 下，股权成本为 {fmt_pct(ke)}。")

    tb = t["beta"]
    if beta is None:
        b_status, b_note = INFO, NO_VALUE_NOTE
    elif beta > tb["high_above"]:
        b_status, b_note = WARNING, "贝塔偏高，股价对大盘波动更敏感，股权成本相应抬高。"
    elif beta < tb["typical_low"]:
        b_status, b_note = INFO, "贝塔偏低，股价对大盘波动不敏感。"
    else:
        b_status, b_note = SAFE, "贝塔处于常见区间。"
    tk = t["cost_of_equity"]
    if ke is None:
        k_status, k_note = INFO, NO_VALUE_NOTE
    elif tk["typical_low"] <= ke <= tk["typical_high"]:
        k_status, k_note = INFO, "处于常见区间。"
    else:
        k_status, k_note = WARNING, "超出常见区间，估值对该参数较敏感。"
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("无风险利率", "risk_free_rate", fmt_pct(rf), "与币种匹配的 10 年期国债收益率", INFO,
                "资本成本的基准。", "利率上升会压低长久期资产的估值。" if rf is not None else NO_VALUE_NOTE),
            row("贝塔", "beta", fmt_num(beta), f"常见 {tb['typical_low']:g}~{tb['high_above']:g}", b_status,
                "股价相对大盘的系统性波动系数。", b_note),
            row("股权成本", "cost_of_equity", fmt_pct(ke) + (f"（风险溢价 {fmt_pct(erp, 1)}）" if erp is not None else ""),
                f"常见 {tk['typical_low'] * 100:g}%~{tk['typical_high'] * 100:g}%", k_status,
                "无风险利率 + 贝塔 × 股权风险溢价。", k_note),
            row("税后债务成本", "cost_of_debt_after_tax", fmt_pct(kd) + (f"（权重 {fmt_pct(dw, 1)}）" if dw is not None else ""),
                "考虑利息抵税后的借款成本", INFO, "债务融资的实际成本。",
                (f"债务在资本结构中占 {fmt_pct(dw, 1)}。" if dw is not None else "缺少债务权重。") if kd is not None else NO_VALUE_NOTE),
        ],
    }


def _interpret_fixed_dcf(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("fixed_dcf")["growth_rate"]
    f = facts_of(d)
    sym = currency_symbol(d)
    v_share = num(d, "value_per_share")
    ev = num(d, "enterprise_value")
    g_list = _growth_list(f)
    g_mid = g_list[min(1, len(g_list) - 1)] if g_list else None
    cash_m = num(f, "cash_m")
    debt_m = num(f, "debt_m")

    if v_share is None:
        takeaway = f"{ticker} 的固定期限折现结果缺失，本模型不作判断。"
    else:
        takeaway = (f"固定 5 年期现金流折现测算 {ticker} 每股价值 {fmt_price(sym, v_share)}（企业价值 {fmt_m(sym, ev)}），"
                    f"采用年增速 {fmt_pct(g_mid, 1)}，加回现金 {fmt_m(sym, cash_m)}，扣除有息负债 {fmt_m(sym, debt_m)}。")
    if g_mid is None:
        g_status, g_note = INFO, NO_VALUE_NOTE
    elif g_mid > t["typical_high"]:
        g_status, g_note = WARNING, "增速假设偏高，估值对此较敏感。"
    elif g_mid < t["typical_low"]:
        g_status, g_note = INFO, "增速假设偏低，估值偏保守。"
    else:
        g_status, g_note = INFO, "增速假设处于常见区间，用于与多阶段模型交叉对照。"
    if cash_m is None or debt_m is None:
        debt_status = INFO
    else:
        debt_status = SAFE if debt_m <= cash_m else INFO
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("5 年固定增长率", "growth_rate", fmt_pct(g_mid, 1),
                f"常见 {t['typical_low'] * 100:g}%~{t['typical_high'] * 100:g}%", g_status,
                "预测期内恒定的现金流增速假设。", g_note),
            row("加回现金", "cash_addition", fmt_m(sym, cash_m), "资产负债表现金及等价物", INFO,
                "现金归属股东，从企业价值换算到股权价值时加回。", "已加回。" if cash_m is not None else NO_VALUE_NOTE),
            row("扣除有息负债", "debt_deduction", fmt_m(sym, debt_m), "资产负债表有息负债", debt_status,
                "债权人优先受偿，从企业价值中扣除。",
                ("现金不少于有息负债。" if debt_m <= cash_m else "有息负债多于现金。")
                if (cash_m is not None and debt_m is not None) else NO_VALUE_NOTE),
        ],
    }


def _interpret_nav(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    sym = currency_symbol(d)
    v_share = num(d, "value_per_share")
    equity = num(d, "equity_value")
    assets = num(d, "total_assets_m")
    liab = num(d, "liabilities_m")
    basis = text(d, "nav_basis")
    coverage = assets / liab if (assets is not None and liab and liab > 0) else None

    if v_share is None:
        takeaway = f"{ticker} 的资产净值结果缺失，本模型不作判断。"
    else:
        takeaway = (f"按资产负债表账面值计算，{ticker} 每股资产净值为 {fmt_price(sym, v_share)}"
                    + (f"（净资产 {fmt_m(sym, equity)}）" if equity is not None else "")
                    + "。资产按账面值计入，未做变现折价，不等同于清算价值。")
        if equity is not None and equity < 0:
            takeaway += "净资产为负。"

    if coverage is None:
        cov_status, cov_note = INFO, NO_VALUE_NOTE
    elif coverage < 1.0:
        cov_status, cov_note = CRITICAL, "总资产低于总负债。"
    else:
        cov_status, cov_note = INFO, f"总资产约为总负债的 {coverage:.2f} 倍。"
    basis_zh = {"XBRL_BALANCE_SHEET_EXACT": "按资产负债表分项", "PROPORTIONAL_FALLBACK": "按总资产固定比例拆分"}.get(
        basis or "", basis)
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("总资产", "total_assets", fmt_m(sym, assets), basis_zh or "资产负债表", INFO,
                "计入资产净值的各项资产合计（账面值）。", "账面值，未做变现折价。" if assets is not None else NO_VALUE_NOTE),
            row("总负债", "liabilities", fmt_m(sym, liab), "资产负债表", INFO,
                "优先于股东受偿的全部负债。", "已全额扣除。" if liab is not None else NO_VALUE_NOTE),
            row("资产 / 负债", "asset_coverage", fmt_num(coverage, 2, "x"), "< 1 表示资不抵债", cov_status,
                "总资产对总负债的覆盖倍数。", cov_note),
            row("净资产", "net_asset_value", fmt_m(sym, equity), "> 0", (SAFE if equity > 0 else CRITICAL) if equity is not None else INFO,
                "总资产减总负债。", ("为正。" if equity > 0 else "为负。") if equity is not None else NO_VALUE_NOTE),
        ],
    }


def _interpret_multiple_valuation(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("multiple_valuation")["target_multiple"]
    f = facts_of(d)
    sym = currency_symbol(d)
    v_share = num(d, "value_per_share")
    mult = num(d, "target_multiple")
    ebitda = num(d, "metric_value")
    ev = num(d, "enterprise_value")
    net_debt = num(d, "net_debt") if num(d, "net_debt") is not None else num(f, "net_debt_m")
    basis = text(d, "ebitda_basis")
    industry = text(d, "industry_anchor_id")
    price = num(f, "price")

    if v_share is None:
        takeaway = f"{ticker} 的乘数估值缺失，本模型不作判断。"
    else:
        takeaway = (f"按 {fmt_num(mult, 1, 'x')} 企业价值/EBITDA 倍数测算 {ticker} 每股价值 {fmt_price(sym, v_share)}"
                    + (f"（现价 {fmt_price(sym, price)}）" if price is not None else "")
                    + "。倍数取内置的行业参考值并按增速微调，不是实时同业中位数。")
    if mult is None:
        m_status, m_note = INFO, NO_VALUE_NOTE
    elif mult > t["high_above"]:
        m_status, m_note = WARNING, "倍数偏高，估值对市场情绪较敏感。"
    else:
        m_status, m_note = INFO, "倍数处于常见区间。"
    ebitda_note = {"XBRL_EBIT_PLUS_DA": "营业利润加折旧摊销。",
                   "OPERATING_INCOME_PROXY": "缺少折旧摊销，按营业利润的 1.15 倍估算。"}.get(basis or "", NO_VALUE_NOTE)
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("EBITDA", "metric_value", fmt_m(sym, ebitda), "息税折旧摊销前利润", INFO,
                "乘数估值的盈利基数。", ebitda_note if ebitda is not None else NO_VALUE_NOTE),
            row("目标倍数 (EV/EBITDA)", "target_multiple", fmt_num(mult, 1, "x"),
                f"> {t['high_above']:g}x 偏高" + (f"（行业：{industry}）" if industry else ""), m_status,
                "每单位 EBITDA 对应的企业价值。", m_note),
            row("企业价值", "enterprise_value", fmt_m(sym, ev), "EBITDA × 倍数", INFO,
                "按倍数推算的企业价值。", "由盈利基数与倍数相乘得到。" if ev is not None else NO_VALUE_NOTE),
            row("净负债调整", "equity_translation", _net_debt_text(sym, net_debt), "从企业价值换算到股权价值", INFO,
                "企业价值减去净负债得到股权价值。", "已按净负债调整。" if net_debt is not None else NO_VALUE_NOTE),
        ],
    }


def _interpret_reit_bridge(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    ref = thresholds("reit_bridge")["affo_to_ffo"]["reference"]
    sym = currency_symbol(d)
    ffo_s = num(d, "ffo_per_share")
    affo_s = num(d, "affo_per_share")
    ffo = num(d, "ffo")
    affo = num(d, "affo")
    capex = num(d, "recurring_capex")
    ratio = affo / ffo if (affo is not None and ffo and ffo > 0) else None

    if affo_s is None:
        takeaway = f"{ticker} 的 FFO/AFFO 结果缺失，本模型不作判断。"
    else:
        takeaway = (f"按 NAREIT 口径，{ticker} 每股 FFO 为 {fmt_price(sym, ffo_s)}，扣除经常性资本开支后每股 AFFO 为 "
                    f"{fmt_price(sym, affo_s)}。经常性资本开支按资本开支的固定比例估算。")
    if ratio is None:
        r_status, r_note = INFO, NO_VALUE_NOTE
    elif ratio >= ref:
        r_status, r_note = SAFE, "大部分 FFO 可转化为可分配现金。"
    else:
        r_status, r_note = WARNING, "维护性开支占用较多 FFO。"
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("每股 FFO", "ffo_per_share", fmt_price(sym, ffo_s), "> 0", (SAFE if ffo_s > 0 else WARNING) if ffo_s is not None else INFO,
                "净利润加回不动产折旧、剔除处置损益后的营运现金流。",
                ("为正。" if ffo_s > 0 else "不为正。") if ffo_s is not None else NO_VALUE_NOTE),
            row("每股 AFFO", "affo_per_share", fmt_price(sym, affo_s), "> 0", (SAFE if affo_s > 0 else WARNING) if affo_s is not None else INFO,
                "FFO 再扣除经常性资本开支后的可分配现金。",
                "用于衡量分红的现金来源。" if affo_s is not None else NO_VALUE_NOTE),
            row("AFFO / FFO", "affo_to_ffo", fmt_pct(ratio, 1), f">= {ref * 100:g}% 较好", r_status,
                "FFO 中能转化为可分配现金的比例。", r_note),
            row("经常性资本开支", "recurring_capex", fmt_m(sym, capex), "维持物业运转的开支", INFO,
                "从 FFO 中扣除的维护性开支。", "按资本开支的固定比例估算。" if capex is not None else NO_VALUE_NOTE),
        ],
    }


def _spread_row(rate: Optional[float], wacc: Optional[float], clear_above: float) -> Dict[str, str]:
    bench = f"> {clear_above * 100:g}% 明显高于资本成本"
    intuition = "回报率减去加权平均资本成本。"
    if rate is None or wacc is None:
        return missing_row("超出资本成本的利差", "spread", bench, intuition)
    spread = rate - wacc
    if spread > clear_above:
        status, note = SAFE, "回报率明显高于资本成本。"
    elif spread >= 0:
        status, note = INFO, "回报率略高于资本成本。"
    else:
        status, note = WARNING, "回报率低于资本成本。"
    return row("超出资本成本的利差", "spread", fmt_signed_pct(spread), bench, status, intuition,
               note + f"（资本成本 {fmt_pct(wacc)}）")


def _interpret_cashflow_irr(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("cashflow_irr")["spread_over_wacc"]
    f = facts_of(d)
    irr = num(d, "value")
    wacc = num(f, "base_wacc")
    flows = [float(x) for x in (d.get("cashflows") or []) if isinstance(x, (int, float)) and not isinstance(x, bool)]
    sym = currency_symbol(d)

    if irr is None:
        takeaway = f"{ticker} 的内部收益率缺失，本模型不作判断。"
    else:
        takeaway = (f"以当期资本开支为投入、后续 4 年按当期自由现金流的固定比例回收，测算内部收益率为 {irr * 100:.2f}%"
                    + (f"，资本成本为 {wacc * 100:.2f}%" if wacc is not None else "")
                    + "。回收现金流是示意性假设，结果只说明量级。")
    flows_txt = " / ".join(fmt_m(sym, x) for x in flows) if flows else DASH
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("内部收益率 (IRR)", "irr_rate", fmt_pct(irr), "与资本成本比较", INFO,
                "使各期现金流现值之和为零的折现率。", "需结合下方利差判断。" if irr is not None else NO_VALUE_NOTE),
            _spread_row(irr, wacc, t["clear_above"]),
            row("现金流序列", "cashflows", flows_txt, "第 0 期为投入", INFO,
                "计算所用的投入与回收现金流（百万口径）。",
                "回收期现金流按当期自由现金流的固定比例假设。" if flows else NO_VALUE_NOTE),
        ],
    }


def _interpret_dated_cashflow_xirr(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("cashflow_irr")["spread_over_wacc"]
    f = facts_of(d)
    xirr = num(d, "value")
    wacc = num(f, "base_wacc")
    dates = [str(x) for x in (d.get("dates") or [])]
    period = f"{dates[0]} 至 {dates[-1]}" if len(dates) >= 2 else DASH

    if xirr is None:
        takeaway = f"{ticker} 的按日期内部收益率缺失，本模型不作判断。"
    else:
        takeaway = (f"按设定的现金流日期计算的年化内部收益率 (XIRR) 为 {xirr * 100:.2f}%"
                    + (f"，资本成本为 {wacc * 100:.2f}%" if wacc is not None else "")
                    + "。日期与回收比例为示意性假设，结果只说明量级。")
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("按日期年化收益率 (XIRR)", "xirr_rate", fmt_pct(xirr), "与资本成本比较", INFO,
                "按实际日期间隔复利计算的内部收益率。", "需结合下方利差判断。" if xirr is not None else NO_VALUE_NOTE),
            _spread_row(xirr, wacc, t["clear_above"]),
            row("现金流区间", "cashflow_period", period, "设定的现金流日期", INFO,
                "计算所用的首末现金流日期。", "日期为设定值，不是实际项目日期。" if dates else NO_VALUE_NOTE),
        ],
    }


def _interpret_dupont_ratio(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("dupont_ratio")
    roe_pct = num(d, "roe_pct")
    roe = roe_pct / 100.0 if roe_pct is not None else num(d, "value")
    nm_pct = num(d, "net_margin_pct")
    nm = nm_pct / 100.0 if nm_pct is not None else None
    turn = num(d, "asset_turnover")
    mult = num(d, "equity_multiplier")
    lev_high = t["equity_multiplier"]["high_above"]

    if roe is None:
        takeaway = f"{ticker} 的 ROE 缺失，本模型不作判断。"
    else:
        takeaway = (f"杜邦拆解：{ticker} 当期 ROE 为 {roe * 100:.2f}% = 净利率 {fmt_pct(nm)} × 资产周转率 "
                    f"{fmt_num(turn, 2, ' 次')} × 权益乘数 {fmt_num(mult, 2, 'x')}。")
        if mult is not None:
            takeaway += "财务杠杆对 ROE 的贡献较大。" if mult > lev_high else "ROE 主要来自经营而非财务杠杆。"

    def _ref_row(name: str, key: str, value: Optional[float], ref: float, shown: str, bench: str, intuition: str,
                 good: str, low: str) -> Dict[str, str]:
        if value is None:
            return missing_row(name, key, bench, intuition)
        return row(name, key, shown, bench, SAFE if value >= ref else WARNING, intuition, good if value >= ref else low)

    if mult is None:
        lev_row = missing_row("权益乘数", "leverage", f"<= {lev_high:g}x 较稳", "总资产 / 股东权益，越接近 1 杠杆越低。")
    elif mult < 0:
        lev_row = row("权益乘数", "leverage", f"{mult:.2f}x", f"<= {lev_high:g}x 较稳", CRITICAL,
                      "总资产 / 股东权益，越接近 1 杠杆越低。", "股东权益为负，ROE 不具可比性。")
    else:
        lev_row = row("权益乘数", "leverage", f"{mult:.2f}x", f"<= {lev_high:g}x 较稳", SAFE if mult <= lev_high else WARNING,
                      "总资产 / 股东权益，越接近 1 杠杆越低。",
                      "杠杆处于常见区间。" if mult <= lev_high else "杠杆偏高，ROE 对盈利波动更敏感。")
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            _ref_row("净资产收益率 (ROE)", "roe", roe, t["roe"]["reference"], fmt_pct(roe),
                     f">= {t['roe']['reference'] * 100:g}% 较好", "净利润 / 股东权益。",
                     "股东资本回报处于较好水平。", "股东资本回报偏低。"),
            _ref_row("净利率", "net_margin", nm, t["net_margin"]["reference"], fmt_pct(nm),
                     f">= {t['net_margin']['reference'] * 100:g}% 较好", "净利润 / 营业收入。",
                     "盈利能力较好。", "净利率偏低，需关注成本与定价。"),
            _ref_row("资产周转率", "asset_turnover", turn, t["asset_turnover"]["reference"], fmt_num(turn, 2, " 次/年"),
                     f">= {t['asset_turnover']['reference']:g} 次较好", "营业收入 / 总资产。",
                     "资产使用效率较好。", "周转偏慢（重资产或资产闲置）。"),
            lev_row,
        ],
    }


def _interpret_portfolio_performance(d: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    t = thresholds("portfolio_performance")
    sharpe = num(d, "sharpe")
    sortino = num(d, "sortino")
    mdd = num(d, "max_drawdown")
    vol = num(d, "volatility")
    cagr = num(d, "cagr")

    ts = t["sharpe"]
    if sharpe is None:
        s_status, s_note = INFO, NO_VALUE_NOTE
    elif sharpe > ts["strong_above"]:
        s_status, s_note = SAFE, "风险调整后收益很高；样本期较短时该数值不稳定。"
    elif sharpe > ts["good_above"]:
        s_status, s_note = SAFE, "风险调整后收益较好。"
    elif sharpe >= 0:
        s_status, s_note = INFO, "风险调整后收益一般。"
    else:
        s_status, s_note = WARNING, "收益低于无风险利率。"
    tm = t["max_drawdown"]
    if mdd is None:
        m_status, m_note = INFO, NO_VALUE_NOTE
    elif mdd < tm["severe_below"]:
        m_status, m_note = CRITICAL, "回撤很深。"
    elif mdd < tm["deep_below"]:
        m_status, m_note = WARNING, "回撤较深，持有期间波动较大。"
    else:
        m_status, m_note = SAFE, "回撤处于较浅水平。"
    so_ref = t["sortino"]["good_above"]
    if sortino is None:
        so_status, so_note = INFO, NO_VALUE_NOTE
    elif sortino > so_ref:
        so_status, so_note = SAFE, "下行波动相对收益较小。"
    elif sortino >= 0:
        so_status, so_note = INFO, "下行风险补偿一般。"
    else:
        so_status, so_note = WARNING, "收益低于无风险利率。"

    if sharpe is None and mdd is None:
        takeaway = f"{ticker} 的绩效读数缺失，本模型不作判断。"
    else:
        takeaway = (f"按近一年日收益计算，{ticker} 夏普比率 {fmt_num(sharpe)}，索提诺比率 {fmt_num(sortino)}，"
                    f"最大回撤 {fmt_pct(mdd)}，年化波动率 {fmt_pct(vol)}。这是历史表现，不代表未来。")
    return {
        "executive_takeaway": takeaway,
        "parameter_interpretations": [
            row("夏普比率", "sharpe", fmt_num(sharpe), f"> {ts['good_above']:g} 较好，> {ts['strong_above']:g} 很好", s_status,
                "超额收益 / 总波动率。", s_note),
            row("最大回撤", "max_drawdown", fmt_pct(mdd),
                f"浅于 {tm['deep_below'] * 100:g}% 较浅，深于 {tm['severe_below'] * 100:g}% 很深", m_status,
                "样本期内从高点到低点的最大跌幅。", m_note),
            row("索提诺比率", "sortino", fmt_num(sortino), f"> {so_ref:g} 较好", so_status,
                "超额收益 / 下行波动率。", so_note),
            row("年化收益与波动", "cagr_and_volatility", f"收益 {fmt_pct(cagr)} · 波动 {fmt_pct(vol)}", "历史值", INFO,
                "样本期年化复合收益率与年化波动率。",
                "历史读数，仅作参考。" if (cagr is not None or vol is not None) else NO_VALUE_NOTE),
        ],
    }
