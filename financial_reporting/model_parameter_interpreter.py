# -*- coding: utf-8 -*-
"""24 大专业量化金融模型多参数结构化解读与业务推演引擎 (model_parameter_interpreter.py).

严格遵循《AGENTS.md》与《CLAUDE.md》：
1. 彻底杜绝单个孤立数值或机械打分，提供全方位多参数结构化解读；
2. 每个模型必须包含：
   - 顶层商业决策与投资逻辑总结 (executive_takeaway)；
   - 关键输入事实、过程指标与结果边界的多参数解读矩阵 (parameter_interpretations，每模型 4~6 项关键参数)；
   - 每个参数包含：参数名称、键名、当前数值、行业/市场安全基准区间、状态评级、经济学含义与传导机制、买方决策启示。
3. 严格去工程符号化：界面与自然语言展示贴近真实商业与投资直觉。
4. 严格边界防御与纯本地 0-Token 物理计算。
"""

from typing import Any, Dict, List, Optional


def get_model_interpretation(
    model_id: str,
    details: Dict[str, Any],
    ticker: str = "NVDA",
    facts: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """为指定模型生成顶层业务研判与多参数结构化解读矩阵 (严禁硬编码替身值)."""
    d_in = dict(details or {})
    if d_in.get("status") == "NOT_APPLICABLE_NON_CORPORATE":
        return {
            "executive_takeaway": (
                f"标的 {ticker} 为指数/ETF/贵金属信托等非企业经营实体，无公司级经营三表或有息负债结构，"
                "系统已自动豁免公司会计与违约模型测算。"
            ),
            "parameter_interpretations": [],
            "core_param_reflection": "非企业实体免测隔离：请切换至上方的 ETF 成分股穿透、费率摩擦或贵金属 TIPS 实际利率定价面板。",
        }
    if d_in.get("requires_filing_data") or d_in.get("requires_ohlcv_data") or d_in.get("requires_macro_rate"):
        missing = d_in.get("missing_reasons") or ["官方三表或日线序列归档"]
        missing_str = "、".join(str(x) for x in missing[:4])
        return {
            "executive_takeaway": (
                f"标的 {ticker} 当前暂缺【{missing_str}】，系统严格恪守零虚构红线已暂缓测算，"
                "拒绝生成模板化假设数值。"
            ),
            "parameter_interpretations": [],
            "core_param_reflection": f"数据准入待补全 ({missing_str})：待真实监管原文、行情或 K 线序列入库后自动激活。",
        }

    if facts:
        d_in["_facts"] = facts
    builder = _INTERPRETATION_REGISTRY.get(model_id, _default_interpreter)
    res = builder(d_in, ticker)
    if "core_param_reflection" not in res:
        params = res.get("parameter_interpretations", [])
        if params:
            reflections = []
            for p in params[:3]:
                p_name = p.get("param_name", "")
                p_val = p.get("param_value", "")
                p_intuition = p.get("economic_intuition", "")
                reflections.append(f"{p_name} ({p_val})：{p_intuition}")
            res["core_param_reflection"] = "；".join(reflections)
        else:
            res["core_param_reflection"] = "各项数理参数均基于已核实财报与报价计算得出。"
    return res


from ._model_interpreters_valuation import (
    _fmt_m,
    _interpret_multistage_dcf,
    _interpret_reverse_dcf,
    _interpret_residual_income,
    _interpret_wacc,
    _interpret_fixed_dcf,
    _interpret_nav,
    _interpret_multiple_valuation,
    _interpret_reit_bridge,
    _interpret_cashflow_irr,
    _interpret_dated_cashflow_xirr,
    _interpret_dupont_ratio,
    _interpret_portfolio_performance,
)
from ._model_interpreters_quant import (
    _interpret_merton_default,
    _interpret_altman_z_score,
    _interpret_beneish_m_score,
    _interpret_amihud_liquidity,
    _interpret_garch_volatility,
    _interpret_kalman_filter,
    _interpret_black_litterman,
    _interpret_american_option_tree,
    _interpret_volatility_surface_svi,
    _interpret_monte_carlo_var,
    _interpret_sepa_vcp,
    _interpret_three_statement_identity,
    _interpret_buffett_owner_earnings,
    _default_interpreter,
)

_INTERPRETATION_REGISTRY = {
    "multistage_dcf": _interpret_multistage_dcf,
    "reverse_dcf": _interpret_reverse_dcf,
    "residual_income": _interpret_residual_income,
    "wacc": _interpret_wacc,
    "fixed_dcf": _interpret_fixed_dcf,
    "nav": _interpret_nav,
    "multiple_valuation": _interpret_multiple_valuation,
    "reit_bridge": _interpret_reit_bridge,
    "cashflow_irr": _interpret_cashflow_irr,
    "dated_cashflow_xirr": _interpret_dated_cashflow_xirr,
    "dupont_ratio": _interpret_dupont_ratio,
    "portfolio_performance": _interpret_portfolio_performance,
    "merton_default": _interpret_merton_default,
    "altman_z_score": _interpret_altman_z_score,
    "beneish_m_score": _interpret_beneish_m_score,
    "amihud_liquidity": _interpret_amihud_liquidity,
    "garch_volatility": _interpret_garch_volatility,
    "kalman_filter": _interpret_kalman_filter,
    "black_litterman": _interpret_black_litterman,
    "american_option_tree": _interpret_american_option_tree,
    "volatility_surface_svi": _interpret_volatility_surface_svi,
    "monte_carlo_var": _interpret_monte_carlo_var,
    "sepa_vcp": _interpret_sepa_vcp,
    "three_statement_identity": _interpret_three_statement_identity,
    "buffett_owner_earnings": _interpret_buffett_owner_earnings,
}
