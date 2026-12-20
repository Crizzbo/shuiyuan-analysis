# -*- coding: utf-8 -*-
from datetime import datetime, timezone
import math
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from financial_core.engines.valuation_corridor_builder import IMPLIED_GROWTH_BOUNDS
from financial_reporting.valuation_anchor import (
    anchor_flat_growth, anchor_net_debt_m, apply_terminal_cash_flow_ratio, implied_growth,
)
from financial_core.engines.valuation_params import load_valuation_params
from financial_core.engines.industry_catalog_data import INDUSTRY_RECORDS

_RANGE_TXT = f"[{IMPLIED_GROWTH_BOUNDS[0]*100:+.0f}%, {IMPLIED_GROWTH_BOUNDS[1]*100:+.0f}%]"

# 模型算出结果后的两种状态：输入全部为财报或行情实测值 -> 已核验；
# 有任何输入用了代理变量、固定假设或缺数回退 -> 按估算输入计算，并写明哪些输入是估算的。
STATUS_VERIFIED = "CALCULATED_VERIFIED"
STATUS_ESTIMATED = "CALCULATED_ESTIMATED"


def industry_ev_ebitda_multiple(industry_id: str, first_year_growth: Optional[float]) -> float:
    """行业 EV/EBITDA 锚（config/valuation_params.json relative_multiple）：行业代号 → 所属板块 → 缺省，再按第一年增长加减；没有增速时不加减."""
    rm = load_valuation_params()["relative_multiple"]
    record = INDUSTRY_RECORDS.get(industry_id)
    sector_id = record.sector_id if record else ""
    base = rm["by_industry"].get(industry_id, rm["by_sector"].get(sector_id, rm["default"]))
    if first_year_growth is None:
        pass
    elif first_year_growth >= rm["high_growth_at"]:
        base += rm["high_growth_adjust"]
    elif first_year_growth <= rm["low_growth_at"]:
        base += rm["low_growth_adjust"]
    return round(base, 1)


def with_input_basis(entry: Dict[str, Any], estimated: List[str]) -> Dict[str, Any]:
    """按输入是否含估算值给已算出的模型定状态，并把估算输入写进条目与 details（解读与页面都读这一份）。"""
    est = [str(e) for e in estimated if e]
    entry["status"] = STATUS_ESTIMATED if est else STATUS_VERIFIED
    entry["estimated_inputs"] = est
    entry["details"] = {**dict(entry.get("details") or {}), "estimated_inputs": est}
    return entry


def growth_estimates(growth_basis: Optional[str]) -> List[str]:
    """增长率没有历史增速可用、按内置分档默认值时记为估算输入。"""
    return ["增长率按内置分档默认值（缺少历史增速）"] if growth_basis == "CURATED_TIER_FALLBACK" else []


def capital_cost_estimates(facts: Dict[str, Any]) -> List[str]:
    """资本成本里用了法定税率、经验利差或行业平均贝塔时记为估算输入。"""
    detail = facts.get("wacc_detail") or {}
    out: List[str] = []
    if detail.get("tax_basis") == "STATUTORY_FALLBACK":
        out.append("税率按法定税率估算（未取得财报实际税率）")
    if detail.get("cost_of_debt_basis") == "HEURISTIC_SPREAD" and float(detail.get("debt_weight") or 0.0) > 0:
        out.append("债务成本按无风险利率加固定利差估算")
    if str(facts.get("beta_basis") or "").endswith("_PRIOR"):
        out.append("贝塔取行业或全市场平均值（自身日线样本不足）")
    return out

def compute_valuation_and_credit_models(
    facts: Dict[str, Any],
    calculate: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    _pending_model_entry: Callable[..., Dict[str, Any]],
    _non_corporate_model_entry: Callable[..., Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[float], List[str]]:
    """执行模型 1-14: 估值走廊、现金流回报、杜邦、组合绩效与信用破产模型."""
    models_results: List[Dict[str, Any]] = []
    clean_ticker = facts['ticker']
    sym = facts['currency_symbol']
    can_calc_filings = facts['has_real_filings'] and facts['has_real_price']
    can_calc_capm = can_calc_filings and facts['base_wacc'] is not None
    base_wacc = facts['base_wacc'] or 0.0
    growth_rates = facts['growth_rates']
    t_growth = facts['terminal_growth']
    p_base = float(facts['price'] or 0.0)
    from financial_core.engines.merton_default_engine import MertonStructuralDefaultEngine
    from financial_core.engines.credit_risk_engine import CreditRiskAndSolvencyEngine

    anchor = facts.get("corridor_dcf_anchor")
    # [模型 1] 多阶段现金流折现估值走廊（优先严格复用左侧 ValuationCorridor 同源 SSOT）
    if can_calc_capm and anchor:
        t0 = time.perf_counter()
        dcf_details = {
            "scope": "FCFF",
            "forecast": anchor["forecast_m"],
            "enterprise_value": anchor["enterprise_value_m"],
            "equity_value": anchor["equity_value_m"],
            "value_per_share": anchor["value_per_share"],
            "ssot_aligned": True,
        }
        models_results.append(with_input_basis({
            "model_id": "multistage_dcf",
            "name_zh": "多阶段 FCFF 现金流折现估值走廊",
            "category": "估值走廊模型群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Damodaran (2012) 三阶段内生自由现金流贴现模型",
            "output_summary": f"每股公允价值 {sym}{anchor['value_per_share']:.2f} · 企业价值 {sym}{anchor['enterprise_value_m']/1e3:.1f}B",
            "details": dcf_details,
        }, growth_estimates((facts.get("wacc_detail") or {}).get("growth_basis"))))
    elif can_calc_capm:
        models_results.append(_pending_model_entry(
            "multistage_dcf", "多阶段 FCFF 现金流折现估值走廊", "估值走廊模型群",
            "Damodaran (2012) 三阶段内生自由现金流贴现模型",
            "个股页暂无现金流折现估值（或该行业不适用），不另算一套公允价值", facts["missing_reasons"],
        ))
    else:
        models_results.append(_pending_model_entry(
            "multistage_dcf", "多阶段 FCFF 现金流折现估值走廊", "估值走廊模型群",
            "Damodaran (2012) 三阶段内生自由现金流贴现模型",
            "待补全三表正自由现金流、最新报价或币种匹配无风险利率（不捏造估值）", facts["missing_reasons"],
        ))

    # [模型 2] 市场反向推演 DCF：与个股页“股价隐含成长预期”同一次计算（valuation_anchor.implied_growth）
    if can_calc_capm and anchor and anchor["owner_fcf_m"] > 0:
        t0 = time.perf_counter()
        try:
            res2 = implied_growth(float(facts["price"]), anchor, facts["shares_m"], facts["net_debt_m"])
            raw_ig = res2.get("implied_growth")
            if res2.get("status") == "unavailable":
                models_results.append(_pending_model_entry(
                    "reverse_dcf", "反向 DCF 市场隐含预期差推演", "估值走廊模型群",
                    "Mauboussin & Rappaport (2001) 预期反解与预期差检验",
                    "估值区间没有算出市场隐含增速，这里不另算一套", facts["missing_reasons"],
                ))
            elif raw_ig is None or res2.get("status") == "outside_bounds":
                lo_px = res2.get("lower_price")
                hi_px = res2.get("upper_price")
                bound_hint = f" ({_RANGE_TXT} 对应估值区间 {sym}{lo_px:.2f}~{sym}{hi_px:.2f})" if isinstance(lo_px, (int, float)) and isinstance(hi_px, (int, float)) else ""
                models_results.append({
                    "model_id": "reverse_dcf",
                    "name_zh": "反向 DCF 市场隐含预期差推演",
                    "category": "估值走廊模型群",
                    "status": "OUTSIDE_BOUNDS",
                    "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
                    "theory_origin": "Mauboussin & Rappaport (2001) 预期反解与预期差检验",
                    "output_summary": f"现价隐含年化自由现金流增速超出 {_RANGE_TXT} 收敛范围{bound_hint}",
                    "details": res2,
                    "executive_takeaway": f"当前现价较传统 5 年 {_RANGE_TXT} FCF 增速区间存在高溢价或深度折价偏离{bound_hint}，市场定价包含显著非线性成长或远期期权预期。",
                })
            else:
                growth_pct = float(raw_ig) * 100.0
                models_results.append(with_input_basis({
                    "model_id": "reverse_dcf",
                    "name_zh": "反向 DCF 市场隐含预期差推演",
                    "category": "估值走廊模型群",
                    "status": STATUS_VERIFIED,
                    "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
                    "theory_origin": "Mauboussin & Rappaport (2001) 预期反解与预期差检验",
                    "output_summary": f"市价隐含未来 5 年自由现金流年均增速: {growth_pct:.2f}%",
                    "details": res2,
                }, growth_estimates((facts.get("wacc_detail") or {}).get("growth_basis"))))
        except Exception as exc:
            models_results.append(_pending_model_entry(
                "reverse_dcf", "反向 DCF 市场隐含预期差推演", "估值走廊模型群",
                "Mauboussin & Rappaport (2001) 预期反解与预期差检验",
                f"反向增速超出 {_RANGE_TXT} 收敛区间 ({exc})", facts["missing_reasons"] or [str(exc)],
            ))
    else:
        models_results.append(_pending_model_entry(
            "reverse_dcf", "反向 DCF 市场隐含预期差推演", "估值走廊模型群",
            "Mauboussin & Rappaport (2001) 预期反解与预期差检验",
            ("个股页暂无现金流折现估值（或该行业不适用），不另算隐含增速" if can_calc_capm
             else "待补全三表正自由现金流、最新报价与无风险利率"), facts["missing_reasons"],
        ))

    # [模型 3] EBO 剩余收益估值模型
    # 个股页本身按剩余收益估值（银行、保险等）时直接取那一份，不另按简化假设再算一个数
    ri_anchor = facts.get("corridor_ri_anchor")
    if can_calc_filings and ri_anchor:
        models_results.append(with_input_basis({
            "model_id": "residual_income",
            "name_zh": "EBO 剩余收益超额利润估值",
            "category": "估值走廊模型群",
            "status": STATUS_VERIFIED,
            "execution_ms": 0.0,
            "theory_origin": "Ohlson (1995) 账面价值与未来超常盈利能力贴现",
            "output_summary": f"与估值区间同一份剩余收益估值，每股价值: {sym}{ri_anchor['value_per_share']:.2f}",
            "details": {**ri_anchor, "ssot_aligned": True},
        }, []))
    elif can_calc_filings and facts["rf_rate"] is not None and facts["equity_m"] > 0:
        t0 = time.perf_counter()
        bvps = max(0.01, round(facts["equity_m"] / max(0.01, facts["shares_m"]), 2))
        roe_val = min(0.85, max(0.02, facts["net_inc_m"] / max(1.0, facts["equity_m"])))
        ke = float(facts["wacc_detail"].get("cost_of_equity") or max(0.055, min(0.18, round(facts["rf_rate"] + facts["beta"] * facts["macro_erp"], 4))))
        m3 = calculate("residual_income", {
            "book_value_per_share": bvps,
            "roe_rates": [roe_val, roe_val * 0.85, roe_val * 0.70],
            "retention_rates": [0.75, 0.75, 0.75],
            "cost_of_equity": ke,
            "terminal_roe": min(0.30, max(0.06, roe_val * 0.4)),
            "terminal_growth": min(t_growth, ke - load_valuation_params()["discount"]["min_gap_over_terminal_growth"]),
        })
        models_results.append(with_input_basis({
            "model_id": "residual_income",
            "name_zh": "EBO 剩余收益超额利润估值",
            "category": "估值走廊模型群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Ohlson (1995) 账面价值与未来超常盈利能力贴现",
            "output_summary": f"基于超常资本回报率的内在每股估值: {sym}{m3['result']['value_per_share']:.2f}",
            "details": m3["result"],
        }, [
            "未来三年 ROE 按当期 ROE 的 100%/85%/70% 递减假设，长期 ROE 按当期的 40% 假设（限定在 6%~30%）",
            "利润留存率按 75% 假设（未取自分红记录）",
        ]))
    else:
        models_results.append(_pending_model_entry(
            "residual_income", "EBO 剩余收益超额利润估值", "估值走廊模型群",
            "Ohlson (1995) 账面价值与未来超常盈利能力贴现",
            "待补全股东权益、净利润与无风险利率归档", facts["missing_reasons"],
        ))

    # [模型 4] 加权平均资本成本模型 (WACC & CAPM)
    if can_calc_capm and facts["wacc_detail"]:
        t0 = time.perf_counter()
        w_res = facts["wacc_detail"]
        models_results.append(with_input_basis({
            "model_id": "wacc",
            "name_zh": "WACC 加权平均资本成本与 CAPM 权益成本",
            "category": "资本成本与杜邦拆解群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Sharpe-Lintner CAPM 资产定价与 Modigliani-Miller 加权成本",
            "output_summary": f"综合 WACC 资本成本: {float(w_res['value'])*100:.2f}% (Beta: {facts['beta']:.2f})",
            "details": w_res,
        }, capital_cost_estimates(facts)))
    else:
        models_results.append(_pending_model_entry(
            "wacc", "WACC 加权平均资本成本与 CAPM 权益成本", "资本成本与杜邦拆解群",
            "Sharpe-Lintner CAPM 资产定价与 Modigliani-Miller 加权成本",
            "待补全市值、总债务及与币种匹配的无风险利率", facts["missing_reasons"],
        ))

    # [模型 5] 固定期限 DCF 贴现 (Fixed Term DCF)
    # 与估值区间同一套：起点现金流、前 5 年增长路径（取复合平均）、永续增速与净负债都取自个股页估值；
    # 这里只有一个折现率，用估值区间的永续期折现率（长期资本成本，终值占价值大头）
    if can_calc_capm and anchor and anchor["owner_fcf_m"] > 0:
        t0 = time.perf_counter()
        fixed_years = 5
        anchor_nd = anchor_net_debt_m(anchor)
        fixed_inputs = {
            "cash_flow": anchor["owner_fcf_m"],
            "growth_rate": anchor_flat_growth(anchor, fixed_years),
            "discount_rate": anchor["terminal_discount_rate"],
            "terminal_growth": t_growth,
            "cash": max(0.0, -anchor_nd),
            "debt": max(0.0, anchor_nd),
            "shares": facts["shares_m"],
            "years": fixed_years,
        }
        m5 = calculate("fixed_dcf", fixed_inputs)
        m5["result"] = apply_terminal_cash_flow_ratio(m5["result"], fixed_inputs, anchor.get("terminal_cash_flow_ratio", 1.0))
        models_results.append(with_input_basis({
            "model_id": "fixed_dcf",
            "name_zh": "固定离散期限现金流折现",
            "category": "估值走廊模型群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Fisher (1930) 离散跨期现值理论",
            "output_summary": f"固定5年期每股公允价值: {sym}{m5['result']['value_per_share']:.2f} · 企业价值: {sym}{m5['result']['enterprise_value']/1e3:.1f}B",
            "details": m5["result"],
        }, growth_estimates(facts.get("growth_basis"))))
    elif can_calc_capm:
        models_results.append(_pending_model_entry(
            "fixed_dcf", "固定离散期限现金流折现", "估值走廊模型群",
            "Fisher (1930) 离散跨期现值理论",
            "个股页暂无现金流折现估值（或该行业不适用），不另算一套公允价值", facts["missing_reasons"],
        ))
    else:
        models_results.append(_pending_model_entry(
            "fixed_dcf", "固定离散期限现金流折现", "估值走廊模型群",
            "Fisher (1930) 离散跨期现值理论",
            "待补全三表正自由现金流与无风险利率", facts["missing_reasons"],
        ))

    # [模型 6] 资产净值重估法 (NAV Valuation)
    if facts["has_real_filings"]:
        t0 = time.perf_counter()
        if facts.get("ca_m") is not None and facts.get("ppe_m") is not None:
            curr_a = max(0.0, float(facts["ca_m"]))
            cash_part = min(curr_a, max(0.0, facts["cash_m"]))
            other_ca = max(0.0, curr_a - cash_part)
            ppe_part = max(0.0, float(facts["ppe_m"]))
            residual_noncurr = max(0.0, facts["assets_m"] - curr_a - ppe_part)
            asset_buckets = [cash_part, other_ca, ppe_part, residual_noncurr]
            nav_basis = "XBRL_BALANCE_SHEET_EXACT"
        else:
            asset_buckets = [facts["assets_m"] * 0.45, facts["assets_m"] * 0.30, facts["assets_m"] * 0.15, facts["assets_m"] * 0.10]
            nav_basis = "PROPORTIONAL_FALLBACK"
        m6 = calculate("nav", {
            "asset_values": asset_buckets,
            "liabilities": facts["liabilities_m"],
            "preferred_equity": 0.0,
            "other_adjustments": 0.0,
            "shares": facts["shares_m"],
        })
        # 资产分项只影响展示，不影响结果（净值 = 各项资产合计 - 负债），按比例拆分不算估算输入
        models_results.append(with_input_basis({
            "model_id": "nav",
            "name_zh": "NAV 重置成本资产净值重估法",
            "category": "估值走廊模型群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Graham & Dodd (1934) 清算净值与安全重置边际",
            "output_summary": f"每股账面净资产 ({'XBRL实分' if nav_basis == 'XBRL_BALANCE_SHEET_EXACT' else '资产总计重估'}): {sym}{m6['result']['value_per_share']:.2f}",
            "details": {
                **m6["result"],
                "nav_basis": nav_basis,
                "total_assets_m": round(sum(asset_buckets), 4),
                "liabilities_m": facts["liabilities_m"],
            },
        }, []))
    else:
        models_results.append(_pending_model_entry(
            "nav", "NAV 重置成本资产净值重估法", "估值走廊模型群",
            "Graham & Dodd (1934) 清算净值与安全重置边际",
            "待补全官方资产负债表与股本底账", facts["missing_reasons"],
        ))

    # [模型 7] 相对估值乘数矩阵定价 (Multiple Valuation)
    if facts["has_real_filings"] and facts["op_inc_m"] > 0:
        t0 = time.perf_counter()
        has_real_dep = facts["dep_m"] > 0
        ebitda_val = max(1.0, facts["op_inc_m"] + facts["dep_m"]) if has_real_dep else max(1.0, facts["op_inc_m"] * 1.15)
        # 有个股页估值时取它前 5 年增长路径的复合平均（与估值区间同一套，且不被单年起伏带偏）
        g_anchor = anchor_flat_growth(anchor, 5) if anchor else (growth_rates[0] if growth_rates else None)
        target_mult = industry_ev_ebitda_multiple(facts.get("industry_id") or "", g_anchor)
        m7 = calculate("multiple_valuation", {
            "metric_value": ebitda_val,
            "target_multiple": target_mult,
            "scope": "enterprise",
            "net_debt": facts["net_debt_m"],
            "shares": facts["shares_m"],
        })
        models_results.append(with_input_basis({
            "model_id": "multiple_valuation",
            "name_zh": "相对估值乘数定价矩阵 (EV/EBITDA, P/E)",
            "category": "估值走廊模型群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "行业对标中位数与历史分位数横向锚定定价",
            "output_summary": f"对标行业 EBITDA {target_mult}x 隐含每股价值: {sym}{m7['result']['value_per_share']:.2f}",
            "details": {
                **m7["result"],
                "ebitda_basis": "XBRL_EBIT_PLUS_DA" if has_real_dep else "OPERATING_INCOME_PROXY",
                "industry_anchor_id": facts.get("industry_id") or "general",
                "metric_value": ebitda_val,
                "target_multiple": target_mult,
                "net_debt": facts["net_debt_m"],
            },
        }, ["目标 EV/EBITDA 倍数取内置行业参考值（非实时同业数据）"]
           + ([] if has_real_dep else ["EBITDA 按营业利润 × 1.15 估算（缺少折旧摊销）"])))
    else:
        models_results.append(_pending_model_entry(
            "multiple_valuation", "相对估值乘数定价矩阵 (EV/EBITDA, P/E)", "估值走廊模型群",
            "行业对标中位数与历史分位数横向锚定定价",
            "待补全营业利润、净负债与股本官方底账", facts["missing_reasons"],
        ))

    # [模型 8] REITs 专属 FFO/AFFO 桥接估值（严格行业适用门禁）
    is_reit_entity = (
        (facts.get("industry_id") or "") in ("equity_reit", "real_estate_services", "reit", "real_estate")
        or "REIT" in str(facts.get("company_name") or "").upper()
    )
    if facts["is_non_corporate"]:
        models_results.append(_non_corporate_model_entry(
            "reit_bridge", "REITs 专属 FFO / AFFO 真实营运现金流桥接", "估值走廊模型群",
            "NAREIT 营运现金流剥离资本开支标准",
            ticker=clean_ticker,
        ))
    elif not is_reit_entity:
        models_results.append({
            "model_id": "reit_bridge",
            "name_zh": "REITs 专属 FFO / AFFO 真实营运现金流桥接",
            "category": "估值走廊模型群",
            "status": "NOT_APPLICABLE_NON_REIT",
            "execution_ms": 0.0,
            "theory_origin": "NAREIT 营运现金流剥离资本开支标准",
            "output_summary": "非 REITs / 不动产信托企业（无大额投资性不动产折旧），物理不适用 NAREIT FFO 桥接。",
            "details": {"status": "NOT_APPLICABLE_NON_REIT", "industry_id": facts.get("industry_id") or "general"},
        })
    elif facts["has_real_filings"] and facts["net_inc_m"] > 0:
        t0 = time.perf_counter()
        re_dep = facts["dep_m"] if facts["dep_m"] > 0 else (facts["capex_m"] * 0.5)
        m8 = calculate("reit_bridge", {
            "net_income": facts["net_inc_m"],
            "real_estate_depreciation": re_dep,
            "property_sale_net_gain": 0.0,
            "eligible_impairment": 0.0,
            "unconsolidated_adjustment": 0.0,
            "ffo_other_adjustment": 0.0,
            "recurring_capex": facts["capex_m"] * 0.3,
            "affo_adjustments": [],
            "shares": facts["shares_m"],
        })
        models_results.append(with_input_basis({
            "model_id": "reit_bridge",
            "name_zh": "REITs 专属 FFO / AFFO 真实营运现金流桥接",
            "category": "估值走廊模型群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "NAREIT 营运现金流剥离资本开支标准",
            "output_summary": f"每股 FFO: {sym}{m8['result']['ffo_per_share']:.2f} · 每股 AFFO: {sym}{m8['result']['affo_per_share']:.2f}",
            "details": {
                **m8["result"],
                "real_estate_depreciation": re_dep,
                "recurring_capex": facts["capex_m"] * 0.3,
            },
        }, ["经常性资本开支按资本开支的 30% 估算"]
           + ([] if facts["dep_m"] > 0 else ["不动产折旧按资本开支的 50% 估算（缺少折旧科目）"])))
    else:
        models_results.append(_pending_model_entry(
            "reit_bridge", "REITs 专属 FFO / AFFO 真实营运现金流桥接", "估值走廊模型群",
            "NAREIT 营运现金流剥离资本开支标准",
            "待补全净利润、资本开支与总股本底账", facts["missing_reasons"],
        ))

    # [模型 9] 投资现金流内含报酬率与净现值
    if facts["has_real_filings"] and facts["capex_m"] > 0 and facts["fcf_m"] > 0:
        t0 = time.perf_counter()
        irr_flows = [-facts["capex_m"], facts["fcf_m"] * 0.25, facts["fcf_m"] * 0.35, facts["fcf_m"] * 0.45, facts["fcf_m"] * 0.55]
        m9 = calculate("cashflow", {
            "operation": "irr",
            "cashflows": irr_flows,
        })
        models_results.append(with_input_basis({
            "model_id": "cashflow_irr",
            "name_zh": "资本开支内含报酬率 (IRR) 与跨期投资回报",
            "category": "趋势选股与形态收敛群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Boulding (1935) 投资内部收益率方程式",
            "output_summary": f"项目内生复合内部回报率 IRR: {m9['result']['value']*100:.2f}%",
            "details": {**m9["result"], "cashflows": irr_flows},
        }, ["回收期现金流按当期自由现金流的 25%/35%/45%/55% 假设"]))
    else:
        models_results.append(_pending_model_entry(
            "cashflow_irr", "资本开支内含报酬率 (IRR) 与跨期投资回报", "趋势选股与形态收敛群",
            "Boulding (1935) 投资内部收益率方程式",
            "待补全资本开支 (CapEx) 与正向自由现金流", facts["missing_reasons"],
        ))

    # [模型 10] 不定期现金流分析 (Dated Cashflow XIRR)
    if facts["has_real_filings"] and facts["capex_m"] > 0 and facts["fcf_m"] > 0:
        t0 = time.perf_counter()
        xirr_dates = ["2024-01-15", "2024-07-20", "2025-01-10", "2025-09-01", "2026-03-31"]
        xirr_amounts = [-facts["capex_m"], facts["fcf_m"] * 0.22, facts["fcf_m"] * 0.32, facts["fcf_m"] * 0.40, facts["fcf_m"] * 0.48]
        m10 = calculate("dated_cashflow", {
            "operation": "xirr",
            "dates": xirr_dates,
            "amounts": xirr_amounts,
        })
        models_results.append(with_input_basis({
            "model_id": "dated_cashflow_xirr",
            "name_zh": "真实日期不规则现金流 XIRR 精确贴现",
            "category": "趋势选股与形态收敛群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "真实交易时序日历非等距加权复利解析",
            "output_summary": f"日历加权实际年化收益率 XIRR: {m10['result']['value']*100:.2f}%",
            "details": {**m10["result"], "dates": xirr_dates, "amounts": xirr_amounts},
        }, ["现金流日期为固定设定值，回收额按自由现金流的 22%/32%/40%/48% 假设"]))
    else:
        models_results.append(_pending_model_entry(
            "dated_cashflow_xirr", "真实日期不规则现金流 XIRR 精确贴现", "趋势选股与形态收敛群",
            "真实交易时序日历非等距加权复利解析",
            "待补全资本开支与自由现金流官方底账", facts["missing_reasons"],
        ))

    # [模型 11] 杜邦五因子净资产收益率拆解
    if facts["is_non_corporate"]:
        models_results.append(_non_corporate_model_entry(
            "dupont_ratio", "杜邦五因子净资产收益率 (ROE) 拆解分析", "资本成本与杜邦拆解群",
            "DuPont System of Financial Analysis (税负×利息×净利×周转×杠杆)",
            ticker=clean_ticker,
        ))
    elif facts["has_real_filings"] and facts["equity_m"] > 0:
        t0 = time.perf_counter()
        m11 = calculate("financial_ratio", {
            "operation": "roe",
            "numerator": facts["net_inc_m"],
            "denominator": max(1.0, facts["equity_m"]),
        })
        roe_pct = float(m11["result"]["value"]) * 100.0
        net_margin_pct = (facts["net_inc_m"] / max(1e-6, facts["rev_m"])) * 100.0
        asset_turnover = facts["rev_m"] / max(1e-6, facts["assets_m"])
        equity_multiplier = facts["assets_m"] / max(1e-6, facts["equity_m"])
        models_results.append(with_input_basis({
            "model_id": "dupont_ratio",
            "name_zh": "杜邦五因子净资产收益率 (ROE) 拆解分析",
            "category": "资本成本与杜邦拆解群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "DuPont System of Financial Analysis (税负×利息×净利×周转×杠杆)",
            "output_summary": f"当期净资产收益率 ROE: {roe_pct:.2f}% (净利率 {net_margin_pct:.1f}% · 周转 {asset_turnover:.2f}x · 杠杆 {equity_multiplier:.2f}x)",
            "details": {
                **m11["result"],
                "roe_pct": round(roe_pct, 2),
                "net_margin_pct": round(net_margin_pct, 2),
                "asset_turnover": round(asset_turnover, 2),
                "equity_multiplier": round(equity_multiplier, 2),
            },
        }, []))
    else:
        models_results.append(_pending_model_entry(
            "dupont_ratio", "杜邦五因子净资产收益率 (ROE) 拆解分析", "资本成本与杜邦拆解群",
            "DuPont System of Financial Analysis (税负×利息×净利×周转×杠杆)",
            "待补全三表净利润与股东权益官方底账", facts["missing_reasons"],
        ))

    # [模型 12] 投资组合量化绩效与风险收益比（仅用真实历史日K线收益序列）
    real_bars = facts["ohlcv_bars"]
    real_returns: List[float] = []
    real_dates: List[str] = []
    for i in range(1, len(real_bars)):
        c0 = float(real_bars[i - 1]["close"])
        c1 = float(real_bars[i]["close"])
        d1 = str(real_bars[i].get("date") or real_bars[i].get("timestamp") or "")[:10]
        if c0 > 0 and c1 > 0 and len(d1) == 10 and (not real_dates or d1 > real_dates[-1]):
            ret = (c1 - c0) / c0
            if -0.95 < ret < 0.99:
                real_returns.append(ret)
                real_dates.append(d1)

    if len(real_returns) >= 10:
        t0 = time.perf_counter()
        try:
            rf_perf = facts["rf_rate"] if facts["rf_rate"] is not None else 0.04
            m12 = calculate("performance", {
                "returns": real_returns[-252:],
                "dates": real_dates[-252:],
                "periods_per_year": 252,
                "risk_free_rate": rf_perf,
            })
            models_results.append(with_input_basis({
                "model_id": "portfolio_performance",
                "name_zh": "QuantStats 投资组合量化收益风险比 (Sharpe & Sortino)",
                "category": "资产配置与衍生品群",
                "status": STATUS_VERIFIED,
                "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
                "theory_origin": "Sharpe (1966) 超额收益与总波动率风险调整后回报",
                "output_summary": f"夏普比率 (Sharpe): {m12['result'].get('sharpe', 0.0):.2f} · 最大回撤: {m12['result'].get('max_drawdown', 0.0)*100:.2f}% (基于 {len(real_returns[-252:])} 个真实交易日)",
                "details": m12["result"],
            }, [] if facts["rf_rate"] is not None else ["无风险利率缺失，按 4% 假设"]))
        except Exception as exc:
            models_results.append(_pending_model_entry(
                "portfolio_performance", "QuantStats 投资组合量化收益风险比 (Sharpe & Sortino)", "资产配置与衍生品群",
                "Sharpe (1966) 超额收益与总波动率风险调整后回报",
                f"历史收益率序列未能收敛 ({exc})", ["连续有效日线收益序列"], flag_key="requires_ohlcv_data",
            ))
    else:
        models_results.append(_pending_model_entry(
            "portfolio_performance", "QuantStats 投资组合量化收益风险比 (Sharpe & Sortino)", "资产配置与衍生品群",
            "Sharpe (1966) 超额收益与总波动率风险调整后回报",
            "待补全连续历史日 K 线交易日序列 (至少 10 个交易日)", ["连续日线 OHLCV 归档"], flag_key="requires_ohlcv_data",
        ))

    # [模型 13] Merton 结构化期权违约模型
    if facts["is_non_corporate"]:
        models_results.append(_non_corporate_model_entry(
            "merton_default", "Merton 结构化期权违约距离 (Distance to Default)", "信用与破产预警群",
            "Merton (1974) 股权期权违约理论与 KMV 预期违约频率",
            ticker=clean_ticker,
        ))
    elif can_calc_filings and facts["rf_rate"] is not None:
        t0 = time.perf_counter()
        merton_vol = round(max(0.12, min(1.50, facts["realized_vol_pct"] / 100.0)), 4) if facts.get("realized_vol_pct") is not None else round(0.22 * facts["beta"], 2)
        if facts.get("st_debt_m") is not None or facts.get("lt_debt_m") is not None:
            st_d = float(facts["st_debt_m"] if facts.get("st_debt_m") is not None else max(0.0, facts["debt_m"] - float(facts.get("lt_debt_m") or 0.0)))
            lt_d = float(facts["lt_debt_m"] if facts.get("lt_debt_m") is not None else max(0.0, facts["debt_m"] - st_d))
            debt_split_basis = "XBRL_EXACT_MATURITY"
        else:
            st_d = facts["debt_m"] * 0.30
            lt_d = facts["debt_m"] * 0.70
            debt_split_basis = "STANDARD_30_70_FALLBACK"
        merton_engine = MertonStructuralDefaultEngine(risk_free_rate_default=facts["rf_rate"])
        m13 = merton_engine.evaluate_credit_default_risk(
            equity_market_cap=facts["market_cap_m"],
            short_term_debt=st_d,
            long_term_debt=lt_d,
            equity_volatility_annual=merton_vol,
            risk_free_rate=facts["rf_rate"],
            time_horizon_years=1.0,
        )
        merton_estimates = []
        if facts.get("realized_vol_pct") is None:
            merton_estimates.append("股权波动率按 0.22 × 贝塔估算（缺少近期实测波动率）")
        if debt_split_basis != "XBRL_EXACT_MATURITY":
            merton_estimates.append("短期与长期债务按 30%/70% 拆分（缺少债务到期结构）")
        models_results.append(with_input_basis({
            "model_id": "merton_default",
            "name_zh": "Merton 结构化期权违约距离 (Distance to Default)",
            "category": "信用与破产预警群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Merton (1974) 股权期权违约理论与 KMV 预期违约频率",
            "output_summary": f"违约距离 DD: {m13.distance_to_default:.2f}倍标准差 · 预期违约率 EDF: {m13.expected_default_freq*100:.4f}% ({m13.credit_health_grade})",
            "details": {
                "distance_to_default": round(m13.distance_to_default, 2),
                "expected_default_freq": m13.expected_default_freq,
                "credit_health_grade": m13.credit_health_grade,
                "implied_asset_value": round(m13.implied_asset_value, 2),
                "implied_asset_vol": round(m13.implied_asset_vol, 4),
                "default_point_debt": round(m13.default_point_debt, 2),
                "equity_volatility": merton_vol,
                "debt_split_basis": debt_split_basis,
            },
        }, merton_estimates))
    else:
        models_results.append(_pending_model_entry(
            "merton_default", "Merton 结构化期权违约距离 (Distance to Default)", "信用与破产预警群",
            "Merton (1974) 股权期权违约理论与 KMV 预期违约频率",
            "待补全股权总市值、有息债务及无风险利率归档", facts["missing_reasons"],
        ))

    # [模型 14] Altman Z-Score 财务破产风险预警模型
    if facts["is_non_corporate"]:
        models_results.append(_non_corporate_model_entry(
            "altman_z_score", "Altman Z-Score 财务破产安全边界模型", "信用与破产预警群",
            "Altman (1968, 2000) 多变量判别财务健康度模型",
            ticker=clean_ticker,
        ))
    elif can_calc_filings and facts["liabilities_m"] > 0:
        t0 = time.perf_counter()
        credit_engine = CreditRiskAndSolvencyEngine()
        eff_wc = float(facts["wc_m"]) if facts.get("wc_m") is not None else (facts["cash_m"] * 1.1)
        eff_re = float(facts["re_m"]) if facts.get("re_m") is not None else (facts["equity_m"] * 0.7)
        altman_basis = "XBRL_EXACT" if (facts.get("wc_m") is not None and facts.get("re_m") is not None) else "PARTIAL_PROXY_FALLBACK"
        altman_estimates = (
            ([] if facts.get("wc_m") is not None else ["营运资本按现金 × 1.1 估算（缺少流动资产/流动负债）"])
            + ([] if facts.get("re_m") is not None else ["留存收益按股东权益 × 70% 估算（缺少留存收益科目）"])
        )
        is_manufacturing = facts.get("industry_id") in ("semiconductors", "autos", "aerospace_defense", "capital_goods", "chemicals")
        z_score, z_zone = credit_engine.calculate_altman_z_score(
            working_capital=eff_wc,
            retained_earnings=eff_re,
            ebit=facts["op_inc_m"],
            equity_market_cap=facts["market_cap_m"],
            total_revenue=facts["rev_m"],
            total_assets=facts["assets_m"],
            total_liabilities=facts["liabilities_m"],
            is_manufacturing=is_manufacturing,
        )
        # 各因子与引擎同一口径（分母下限 1），只用于展示
        z_assets = max(1.0, float(facts["assets_m"]))
        z_liab = max(1.0, float(facts["liabilities_m"]))
        models_results.append(with_input_basis({
            "model_id": "altman_z_score",
            "name_zh": "Altman Z-Score 财务破产安全边界模型",
            "category": "信用与破产预警群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Altman (1968, 2000) 多变量判别财务健康度模型",
            "output_summary": f"Altman Z 得分: {z_score:.2f} · 处于【{z_zone}】",
            "details": {
                "z_score": round(z_score, 2),
                "zone": z_zone,
                "altman_input_basis": altman_basis,
                "altman_variant": "manufacturing" if is_manufacturing else "non_manufacturing",
                "x1_working_capital_ratio": round(eff_wc / z_assets, 4),
                "x2_retained_earnings_ratio": round(eff_re / z_assets, 4),
                "x3_ebit_to_assets": round(facts["op_inc_m"] / z_assets, 4),
                "x4_market_equity_to_debt": round(facts["market_cap_m"] / z_liab, 4),
            },
        }, altman_estimates))
    else:
        models_results.append(_pending_model_entry(
            "altman_z_score", "Altman Z-Score 财务破产安全边界模型", "信用与破产预警群",
            "Altman (1968, 2000) 多变量判别财务健康度模型",
            "待补全完整资产负债、市值与营业利润底账", facts["missing_reasons"],
        ))

    return models_results, real_bars, real_returns, real_dates
