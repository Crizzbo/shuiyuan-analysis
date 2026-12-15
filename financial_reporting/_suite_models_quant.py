# -*- coding: utf-8 -*-
from datetime import datetime, timezone
import math
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from financial_reporting.terminal_mixins._company_probes import build_sepa_trade_plan
from financial_reporting._suite_models_valuation import STATUS_VERIFIED, growth_estimates, with_input_basis
from financial_reporting.valuation_anchor import anchor_flat_growth, anchor_net_debt_m

# 流动性模型估算价格冲击所用的单笔订单金额（交易币种）；与引擎缺省值一致，写明以便页面说明
AMIHUD_IMPACT_ORDER_VALUE = 50_000.0

# 资产配置模型采用实测协方差至少需要的共同交易日数；不足时改用固定的经验协方差，并在结果里写明
BL_MIN_COMMON_DAYS = 30


def black_litterman_daily_returns(svc: Any, tickers: List[str], own_ticker: str,
                                  own_bars: List[Dict[str, Any]]) -> List[Dict[str, float]]:
    """资产配置模型各标的的日收益率（日期 → 收益率），顺序与 tickers 一致。

    标的本身用已经读入的日线；对照标的读同一口径的完整日线归档（_load_single_ticker_ohlcv）。
    不读“日线索引”：索引对日常归档只留最近 30 个收盘价（供走势线用），最多凑出 29 个共同交易日，
    达不到 BL_MIN_COMMON_DAYS，实测协方差就一直不会被采用。
    """
    series: List[Dict[str, float]] = []
    for tk in tickers:
        bars = (own_bars if tk == own_ticker else ((svc._load_single_ticker_ohlcv(tk) or (None, []))[1])) or []
        returns: Dict[str, float] = {}
        for i in range(1, len(bars)):
            c0, c1 = float(bars[i - 1]["close"]), float(bars[i]["close"])
            dt = str(bars[i].get("date") or "")[:10]
            if c0 > 0 and c1 > 0 and dt:
                r = (c1 - c0) / c0
                if -0.5 < r < 0.8:  # 单日涨跌超出这个范围的视为数据异常，不计入
                    returns[dt] = r
        series.append(returns)
    return series

def compute_quant_and_timing_models(
    facts: Dict[str, Any],
    real_bars: List[Dict[str, Any]],
    real_returns: List[float],
    real_dates: List[str],
    svc: Optional[Any],
    _pending_model_entry: Callable[..., Dict[str, Any]],
    _non_corporate_model_entry: Callable[..., Dict[str, Any]],
    _utc_now_iso: Callable[[], str],
) -> List[Dict[str, Any]]:
    """执行模型 15-25: Beneish法证、Amihud、GARCH、Kalman、BL收缩、衍生品、MC、SEPA与所有者盈余."""
    models_results: List[Dict[str, Any]] = []
    clean_ticker = facts['ticker']
    sym = facts['currency_symbol']
    can_calc_filings = facts['has_real_filings'] and facts['has_real_price']
    can_calc_capm = can_calc_filings and facts['base_wacc'] is not None
    base_wacc = facts['base_wacc'] or 0.0
    growth_rates = facts['growth_rates']
    t_growth = facts['terminal_growth']
    p_base = float(facts['price'] or 0.0)
    from financial_core.engines.amihud_liquidity_engine import AmihudLiquidityEngine
    from financial_core.engines.garch_volatility_engine import GARCHVolatilityEngine
    from financial_core.engines.mean_reversion_kalman_engine import MeanReversionKalmanEngine
    from financial_core.engines.black_litterman_shrinkage_engine import BlackLittermanShrinkageEngine
    from financial_core.engines.american_option_tree_engine import AmericanOptionTreeEngine, AmericanOptionTreeInput
    from financial_core.engines.volatility_surface_engine import VolatilitySurfaceGreeksEngine
    from financial_core.engines.monte_carlo_engine import MonteCarloValuationEngine, MonteCarloDCFInput
    from financial_core.engines.business_quality_and_moat_engine import BusinessQualityAndMoatEngine, OwnerEarningsInput

    # [模型 15] Beneish M-Score 八维财务操纵与舞弊排查手术刀
    from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier

    if AssetClassClassifier.is_non_corporate_instrument(facts["ticker"], facts.get("company_name", "")):
        models_results.append({
            "model_id": "beneish_m_score",
            "name_zh": "Beneish M-Score 8 因子财务舞弊操纵手术刀",
            "category": "法证与舞弊排查群",
            "status": "NOT_APPLICABLE_NON_CORPORATE",
            "execution_ms": 0.0,
            "theory_origin": "Beneish (1999) 法务会计侦测财务粉饰与欺诈模型",
            "output_summary": "非企业经营实体（ETF/贵金属信托/市场指数）不编制营业收入与应收账款三表，物理不适用本法证模型。",
            "details": {
                "status": "NOT_APPLICABLE_NON_CORPORATE",
                "ticker": facts["ticker"],
                "data_completeness": "NOT_APPLICABLE",
            },
        })
    elif facts["has_real_filings"] and facts["liabilities_m"] > 0:
        t0 = time.perf_counter()
        from financial_core.engines.forensics_and_trailing_exit_engine import ForensicsAndTrailingExitEngine

        # 只用财报里真实取到的科目（与个股分析主干的同名读数同一实现）；缺任何一项都不计算，不估算上一期
        # 营业成本：本表把缺失记成 0，所以只认大于零的数；否则由收入减毛利得出
        cost = lambda rev, cogs, gp: cogs if cogs else (rev - gp if rev is not None and gp is not None else None)  # noqa: E731
        m15_inputs = {
            "curr_sales": ("营业收入", facts.get("rev_m")), "curr_cogs": ("营业成本", cost(facts.get("rev_m"), facts.get("cogs_m"), facts.get("gross_profit_m"))),
            "curr_receivables": ("应收账款", facts.get("ar_m")), "curr_current_assets": ("流动资产", facts.get("ca_m")),
            "curr_ppe_net": ("固定资产", facts.get("ppe_m")), "curr_total_assets": ("总资产", facts.get("assets_m")),
            "curr_depreciation": ("折旧摊销", facts.get("dep_m")), "curr_sga": ("销售与管理费用", facts.get("sga_m")),
            "curr_long_term_debt": ("有息负债", facts.get("debt_m")), "curr_current_liabilities": ("流动负债", facts.get("cl_m")),
            "curr_net_income": ("净利润", facts.get("net_inc_m")), "curr_cfo": ("经营现金流", facts.get("ocf_m")),
            "prev_sales": ("上一期营业收入", facts.get("rev_prior_m")), "prev_cogs": ("上一期营业成本", cost(facts.get("rev_prior_m"), None, facts.get("gp_prior_m"))),
            "prev_receivables": ("上一期应收账款", facts.get("ar_prior_m")), "prev_current_assets": ("上一期流动资产", facts.get("ca_prior_m")),
            "prev_ppe_net": ("上一期固定资产", facts.get("ppe_prior_m")), "prev_total_assets": ("上一期总资产", facts.get("assets_prior_m")),
            "prev_depreciation": ("上一期折旧摊销", facts.get("dep_prior_m")), "prev_sga": ("上一期销售与管理费用", facts.get("sga_prior_m")),
            "prev_long_term_debt": ("上一期有息负债", facts.get("debt_prior_m")), "prev_current_liabilities": ("上一期流动负债", facts.get("cl_prior_m")),
        }
        m15_lacking = [label for label, value in m15_inputs.values() if value is None]
        m15_res, m15_issue = None, f"缺少{'、'.join(m15_lacking)}" if m15_lacking else ""
        if not m15_lacking:
            try:  # 比率与金额单位无关，直接用百万口径
                m15_res = ForensicsAndTrailingExitEngine().compute_beneish_m_score(
                    **{key: float(value) for key, (_, value) in m15_inputs.items()}, curr_securities=0.0, prev_securities=0.0)
            except ValueError as exc:
                m15_issue = str(exc)
        if m15_res is None:
            models_results.append(_pending_model_entry(
                "beneish_m_score", "Beneish M-Score 8 因子财务舞弊操纵手术刀", "法证与舞弊排查群",
                "Beneish (1999) 法务会计侦测财务粉饰与欺诈模型",
                f"这项筛查要用连续两期的十二个科目：{m15_issue}", facts["missing_reasons"],
            ))
        else:
            m15_vars = m15_res.metrics.labeled()
            models_results.append(with_input_basis({
                "model_id": "beneish_m_score",
                "name_zh": "Beneish M-Score 8 因子财务舞弊操纵手术刀",
                "category": "法证与舞弊排查群",
                "status": STATUS_VERIFIED,
                "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
                "theory_origin": "Beneish (1999) 法务会计侦测财务粉饰与欺诈模型",
                "output_summary": (f"M 综合得分: {m15_res.m_score:.3f} (门槛 -1.78 · 官方两年期真实同比) · "
                                   f"操纵概率: {m15_res.manipulation_probability_pct:.2f}% ({m15_res.risk_rating})"),
                "details": {
                    "symbol": clean_ticker, "m_score": m15_res.m_score, "is_manipulation_suspect": m15_res.is_manipulation_suspect,
                    "risk_rating": m15_res.risk_rating, "manipulation_probability_pct": m15_res.manipulation_probability_pct,
                    "flagged_dimensions": m15_res.flagged_dimensions, "variables": m15_vars, **{k.lower(): v for k, v in m15_vars.items()},
                    "data_completeness": "COMPARATIVE_2Y_VERIFIED",
                    "comparison_basis_zh": "连续两期财报的十二个科目实算，系数与分项定义按贝尼什 1999 年原文",
                },
            }, []))
    else:
        models_results.append(_pending_model_entry(
            "beneish_m_score", "Beneish M-Score 8 因子财务舞弊操纵手术刀", "法证与舞弊排查群",
            "Beneish (1999) 法务会计侦测财务粉饰与欺诈模型",
            "待补全三表营业成本、现金流及资产结构底账", facts["missing_reasons"],
        ))

    # [模型 16] Amihud 非流动性溢价与价格冲击测算模型（仅使用真实日线序列）
    amihud_bars = [{"close": float(b["close"]), "volume": float(b.get("volume") or 0)} for b in real_bars if float(b.get("volume") or 0) > 0]
    if len(amihud_bars) >= 20:
        t0 = time.perf_counter()
        amihud_engine = AmihudLiquidityEngine()
        m16 = amihud_engine.evaluate_liquidity(
            symbol=clean_ticker, bars=amihud_bars[-60:], market="JP" if facts["is_jp"] else "US",
            intended_order_value=AMIHUD_IMPACT_ORDER_VALUE,
        )
        models_results.append(with_input_basis({
            "model_id": "amihud_liquidity",
            "name_zh": "Amihud 微观流动性深度与大单冲击滑点模型",
            "category": "微观流动性与波动率群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Amihud (2002) 价格冲击弹性与不流动性溢价",
            "output_summary": f"流动性分级: {m16.capacity_tier} · 大单冲击滑点: {m16.market_impact_penalty_bps:.2f} bps (真实 {len(amihud_bars[-60:])} 日量价)",
            "details": {
                "capacity_tier": m16.capacity_tier,
                "amihud_ratio": round(m16.amihud_illiquidity_ratio, 6),
                "impact_penalty_bps": round(m16.market_impact_penalty_bps, 2),
                "recommended_max_order_size": m16.recommended_max_order_size,
                # 成交额、订单金额与比率都用本币（日股为日元），解读时按 usd_to_local 换回美元口径比较
                "impact_order_value": round(AMIHUD_IMPACT_ORDER_VALUE * amihud_engine.usd_to_local("JP" if facts["is_jp"] else "US"), 2),
                "usd_to_local": amihud_engine.usd_to_local("JP" if facts["is_jp"] else "US"),
            },
        }, []))
    else:
        models_results.append(_pending_model_entry(
            "amihud_liquidity", "Amihud 微观流动性深度与大单冲击滑点模型", "微观流动性与波动率群",
            "Amihud (2002) 价格冲击弹性与不流动性溢价",
            "待补全带真实成交量的历史日 K 线序列 (至少 20 日)", ["带成交量日线 OHLCV 归档"], flag_key="requires_ohlcv_data",
        ))

    # [模型 17] GARCH(1,1) 条件异方差波动率前瞻预测（仅使用真实收益率序列）
    if len(real_returns) >= 30:
        t0 = time.perf_counter()
        garch_engine = GARCHVolatilityEngine()
        m17_fit = garch_engine.fit_garch(returns=real_returns[-252:])
        m17_forecast = garch_engine.forecast_volatility(m17_fit, last_residual=real_returns[-1])
        models_results.append(with_input_basis({
            "model_id": "garch_volatility",
            "name_zh": "GARCH(1,1) 条件异方差与前瞻波动率聚类预测",
            "category": "微观流动性与波动率群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Bollerslev (1986) 广义自回归条件异方差模型",
            "output_summary": f"长期无条件年化波动率: {m17_fit.unconditional_vol_annual*100:.2f}% · 次日前瞻波动率: {m17_forecast.forecast_1d_annual*100:.2f}%",
            "details": {
                "unconditional_vol": round(m17_fit.unconditional_vol_annual, 4),
                "persistence": round(m17_fit.persistence, 4),
                "forecast_1d": round(m17_forecast.forecast_1d_annual, 4),
                "forecast_22d": round(m17_forecast.forecast_22d_annual, 4),
            },
        }, []))
    else:
        models_results.append(_pending_model_entry(
            "garch_volatility", "GARCH(1,1) 条件异方差与前瞻波动率聚类预测", "微观流动性与波动率群",
            "Bollerslev (1986) 广义自回归条件异方差模型",
            "待补全至少 30 个交易日真实日收益率序列", ["连续日线 OHLCV 归档"], flag_key="requires_ohlcv_data",
        ))

    # [模型 18] 卡尔曼滤波状态空间均值回归与动态通道（仅使用真实历史收盘价序列）
    if len(real_bars) >= 25:
        t0 = time.perf_counter()
        kalman_engine = MeanReversionKalmanEngine()
        real_closes = [float(b["close"]) for b in real_bars[-60:]]
        m18_ou = kalman_engine.fit_ou_process(price_series=real_closes)
        m18_kf = kalman_engine.apply_kalman_filter(price_series=real_closes)
        models_results.append(with_input_basis({
            "model_id": "kalman_filter",
            "name_zh": "卡尔曼滤波动态状态估计与 OU 均值回归通道",
            "category": "微观流动性与波动率群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Kalman (1960) 状态空间滤波与 Ornstein-Uhlenbeck 均值回归",
            "output_summary": f"卡尔曼平滑价格: {sym}{m18_kf.filtered_price:.2f} · 通道区间: [{sym}{m18_kf.kalman_lower_band:.2f}, {sym}{m18_kf.kalman_upper_band:.2f}]",
            "details": {
                "filtered_price": round(m18_kf.filtered_price, 2),
                "upper_band": round(m18_kf.kalman_upper_band, 2),
                "lower_band": round(m18_kf.kalman_lower_band, 2),
                "signal": m18_ou.signal_recommendation,
                "zscore": round(m18_ou.current_zscore, 2),
            },
        }, []))
    else:
        models_results.append(_pending_model_entry(
            "kalman_filter", "卡尔曼滤波动态状态估计与 OU 均值回归通道", "微观流动性与波动率群",
            "Kalman (1960) 状态空间滤波与 Ornstein-Uhlenbeck 均值回归",
            "待补全真实 25 日以上连续日线序列", ["连续日线 OHLCV 归档"], flag_key="requires_ohlcv_data",
        ))

    # [模型 19] Black-Litterman 贝叶斯收缩资产配置模型（仅需真实报价与对齐日线 OHLCV，适用于个股与 ETF/黄金信托）
    if facts["has_real_price"] and (len(real_returns) >= 30 or can_calc_filings):
        t0 = time.perf_counter()
        bl_engine = BlackLittermanShrinkageEngine(default_risk_aversion=3.0, max_single_weight=0.60)
        b_alt = ("6857" if clean_ticker != "6857" else "8035") if facts["is_jp"] else ("AAPL" if clean_ticker != "AAPL" else "MSFT")
        b_idx = ("1306" if clean_ticker != "1306" else "8035") if facts["is_jp"] else ("SPY" if clean_ticker != "SPY" else "QQQ")
        bl_tickers = [clean_ticker, b_alt, b_idx]

        # 从真实日线 OHLCV 计算对齐收益率矩阵与 Ledoit-Wolf 收缩协方差矩阵
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService
        bl_svc = svc or WatersourceTerminalService()
        ret_series = black_litterman_daily_returns(bl_svc, bl_tickers, clean_ticker, real_bars)

        common_dates = sorted(set(ret_series[0]).intersection(ret_series[1], ret_series[2]))
        cov_basis = "LEDOIT_WOLF_EMPIRICAL_OHLCV"
        if len(common_dates) >= BL_MIN_COMMON_DAYS:
            aligned_mat = [[ret_series[col][d] * math.sqrt(252.0) for col in range(3)] for d in common_dates[-252:]]
            shrink_res = bl_engine.compute_ledoit_wolf_shrinkage(aligned_mat)
            cov_mat = shrink_res.shrunk_covariance
            shrink_delta = shrink_res.optimal_shrinkage_intensity
            excess_ann = sum(ret_series[0][d] - ret_series[2][d] for d in common_dates[-60:]) / max(1, len(common_dates[-60:])) * 252.0
            view_ret = round(max(-0.10, min(0.18, 0.5 * excess_ann)), 4)
        else:
            cov_basis = "HEURISTIC_COVARIANCE_FALLBACK"
            shrink_delta = 0.0
            cov_mat = [
                [0.08, 0.02, 0.015],
                [0.02, 0.05, 0.01],
                [0.015, 0.01, 0.04],
            ]
            view_ret = 0.05

        bl_bench_weights = [0.50, 0.30, 0.20]
        bl_confidence = 0.70
        m19 = bl_engine.optimize_black_litterman(
            tickers=bl_tickers,
            covariance_matrix=cov_mat,
            market_benchmark_weights=bl_bench_weights,
            views_dict={clean_ticker: view_ret},
            views_confidence={clean_ticker: bl_confidence},
        )
        bl_estimates = ["基准权重按 50%/30%/20% 设定（不是市值权重）", "观点置信度按 70% 设定"]
        if cov_basis == "HEURISTIC_COVARIANCE_FALLBACK":
            bl_estimates += ["协方差矩阵为固定经验值（对齐日线不足 30 日）", "观点收益按固定 5% 设定"]
        else:
            bl_estimates.append("观点收益按近 60 日相对指数超额收益的一半推算")
        models_results.append(with_input_basis({
            "model_id": "black_litterman",
            "name_zh": "Black-Litterman 贝叶斯后验收缩最优资产配置",
            "category": "资产配置与衍生品群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Black & Litterman (1992) 贝叶斯先验均衡与主观观点融合配置",
            "output_summary": f"标的建议最优配比: {clean_ticker} {m19.optimized_weights.get(clean_ticker, 0.5)*100:.1f}% ({'Ledoit-Wolf 实算协方差' if cov_basis == 'LEDOIT_WOLF_EMPIRICAL_OHLCV' else '回退矩阵'})",
            "details": {
                "optimized_weights": m19.optimized_weights,
                "active_tilts": m19.active_tilts,
                "prior_expected_returns": m19.prior_expected_returns,
                "posterior_expected_returns": m19.posterior_expected_returns,
                "covariance_basis": cov_basis,
                "shrinkage_intensity": shrink_delta,
                "aligned_days": len(common_dates),
                "benchmark_weights": dict(zip(bl_tickers, bl_bench_weights)),
                "view_return": view_ret,
                "view_confidence": bl_confidence,
            },
        }, bl_estimates))
    else:
        models_results.append(_pending_model_entry(
            "black_litterman", "Black-Litterman 贝叶斯后验收缩最优资产配置", "资产配置与衍生品群",
            "Black & Litterman (1992) 贝叶斯先验均衡与主观观点融合配置",
            "待标的完成基础三表及市值锚定", facts["missing_reasons"],
        ))

    # [模型 20] CRR 美式期权二叉树提前行权定价
    if facts["has_real_price"] and facts["rf_rate"] is not None:
        t0 = time.perf_counter()
        crr_vol = round(max(0.12, min(1.20, facts["realized_vol_pct"] / 100.0)), 4) if facts.get("realized_vol_pct") is not None else round(0.22 * facts["beta"], 2)
        crr_div, crr_tenor = 0.005, 0.25
        crr_engine = AmericanOptionTreeEngine()
        m20 = crr_engine.price_crr_tree(AmericanOptionTreeInput(
            spot_price=p_base,
            strike_price=p_base,
            time_to_expiry_years=crr_tenor,
            risk_free_rate=facts["rf_rate"],
            implied_vol=crr_vol,
            dividend_yield=crr_div,
            is_call=True,
            steps=100,
        ))
        crr_estimates = [
            "波动率以近期实测波动率代替期权隐含波动率" if facts.get("realized_vol_pct") is not None
            else "波动率按 0.22 × 贝塔估算（缺少近期实测波动率）",
            "股息率按 0.5% 假设",
        ]
        models_results.append(with_input_basis({
            "model_id": "american_option_tree",
            "name_zh": "CRR 美式期权二叉树早偿定价与完整 Greeks",
            "category": "资产配置与衍生品群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Cox, Ross & Rubinstein (1979) 美式提前行权离散网格动态规划",
            "output_summary": f"平价看涨美式定价: {sym}{m20['american_price']:.2f} · 欧式对照: {sym}{m20['european_price']:.2f} · 早偿溢价: {sym}{m20['early_exercise_premium']:.2f}",
            "details": {**m20, "input_implied_vol": crr_vol, "dividend_yield": crr_div, "time_to_expiry_years": crr_tenor},
        }, crr_estimates))
    else:
        models_results.append(_pending_model_entry(
            "american_option_tree", "CRR 美式期权二叉树早偿定价与完整 Greeks", "资产配置与衍生品群",
            "Cox, Ross & Rubinstein (1979) 美式提前行权离散网格动态规划",
            "待补全实时现价与对应无风险利率基准", facts["missing_reasons"],
        ))

    # [模型 21] SVI 波动率曲面微笑偏斜
    if facts["has_real_price"] and facts["rf_rate"] is not None:
        t0 = time.perf_counter()
        atm_iv = round(max(0.15, min(0.85, facts["realized_vol_pct"] / 100.0)), 4) if facts.get("realized_vol_pct") is not None else 0.33
        k_strikes = [p_base * 0.9, p_base * 0.95, p_base, p_base * 1.05, p_base * 1.1]
        m21_skew = VolatilitySurfaceGreeksEngine.analyze_volatility_skew(
            strikes=k_strikes,
            implied_vols=[round(atm_iv + 0.05, 4), round(atm_iv + 0.02, 4), atm_iv, round(max(0.08, atm_iv - 0.01), 4), round(max(0.08, atm_iv - 0.02), 4)],
            spot=p_base,
            time_to_expiry_years=0.25,
            risk_free_rate=facts["rf_rate"],
            dividend_yield=0.005,
        )
        svi_estimates = ["各行权价隐含波动率由平值波动率加固定偏斜构造（不是期权报价）"]
        svi_estimates.append(
            "平值波动率以近期实测波动率代替" if facts.get("realized_vol_pct") is not None
            else "平值波动率按 33% 假设（缺少近期实测波动率）"
        )
        models_results.append(with_input_basis({
            "model_id": "volatility_surface_svi",
            "name_zh": "SVI 波动率微笑偏斜与尾部风险溢价拟合",
            "category": "资产配置与衍生品群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Gatheral (2004) 随机波动率 SVI 无套利曲面参数化",
            "output_summary": f"25 Delta 偏斜: {m21_skew.skew_25d*100:.2f}% · 情绪信号: {m21_skew.market_sentiment_signal_zh}",
            "details": m21_skew.to_dict(),
        }, svi_estimates))
    else:
        models_results.append(_pending_model_entry(
            "volatility_surface_svi", "SVI 波动率微笑偏斜与尾部风险溢价拟合", "资产配置与衍生品群",
            "Gatheral (2004) 随机波动率 SVI 无套利曲面参数化",
            "待补全实时现价与对应无风险利率基准", facts["missing_reasons"],
        ))

    # [模型 22] 蒙特卡洛 5,000 次内在价值模拟
    # 均值与估值区间同一套：起点现金流、前 5 年逐年增长路径、永续增速与净负债都取自个股页估值；
    # 这里只有一个折现率，用估值区间的永续期折现率（长期资本成本）
    anchor = facts.get("corridor_dcf_anchor")
    if can_calc_capm and anchor and anchor["owner_fcf_m"] > 0:
        t0 = time.perf_counter()
        mc_engine = MonteCarloValuationEngine()
        mc_years = 5
        mc_rate = anchor["terminal_discount_rate"]
        m22 = mc_engine.run_monte_carlo_dcf(
            ticker=clean_ticker,
            params=MonteCarloDCFInput(
                base_cash_flow=anchor["owner_fcf_m"],
                current_price=p_base,
                shares_outstanding=facts["shares_m"],
                net_debt=anchor_net_debt_m(anchor),
                forecast_years=mc_years,
                growth_mean=anchor_flat_growth(anchor, mc_years),
                growth_std=0.03,
                wacc_mean=mc_rate,
                wacc_std=0.015,
                # 抽样上下限放宽到包住均值，避免折现率均值本身被截断
                wacc_min=min(MonteCarloDCFInput.wacc_min, mc_rate),
                wacc_max=max(MonteCarloDCFInput.wacc_max, mc_rate),
                terminal_g_mean=t_growth,
                terminal_g_std=0.005,
                terminal_cash_flow_ratio=anchor.get("terminal_cash_flow_ratio", 1.0),
                # 逐年均值按估值区间同一条增长路径（路径已含增速回落，不再另按每年 12% 递减）
                growth_path=tuple(anchor["growth_rates"][:mc_years]) if len(anchor.get("growth_rates") or []) >= mc_years else None,
            ),
            iterations=5000,
            random_seed=42,
        )
        models_results.append(with_input_basis({
            "model_id": "monte_carlo_var",
            "name_zh": "蒙特卡洛 5,000 次内在价值概率分布与低估概率",
            "category": "资产配置与衍生品群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Hertz (1964) 投资风险分析与连续概率分布随机贴现",
            "output_summary": f"蒙特卡洛中位数估值: {sym}{m22.median_fair_value:.2f} · 买方低估获胜概率: {m22.prob_undervalued_pct:.1f}%",
            "details": {
                "mean_value": round(m22.mean_fair_value, 2),
                "median_value": round(m22.median_fair_value, 2),
                "p10_conservative": round(m22.percentile_10, 2),
                "p90_optimistic": round(m22.percentile_90, 2),
                "prob_undervalued_pct": round(m22.prob_undervalued_pct, 1),
            },
        }, ["增长率、折现率与永续增长的波动幅度为设定值（3%/1.5%/0.5%）"] + growth_estimates(facts.get("growth_basis"))))
    elif can_calc_capm:
        models_results.append(_pending_model_entry(
            "monte_carlo_var", "蒙特卡洛 5,000 次内在价值概率分布与低估概率", "资产配置与衍生品群",
            "Hertz (1964) 投资风险分析与连续概率分布随机贴现",
            "个股页暂无现金流折现估值（或该行业不适用），不另算一套公允价值", facts["missing_reasons"],
        ))
    else:
        models_results.append(_pending_model_entry(
            "monte_carlo_var", "蒙特卡洛 5,000 次内在价值概率分布与低估概率", "资产配置与衍生品群",
            "Hertz (1964) 投资风险分析与连续概率分布随机贴现",
            "待补全三表正自由现金流、最新报价与 WACC 基准", facts["missing_reasons"],
        ))

    # [模型 23] Minervini SEPA 第二阶段与 VCP：与个股页交易计划同一次计算（build_sepa_trade_plan），买点止损阶段口径一致
    sepa_bars = facts.get("ohlcv_bars") or []
    sepa_plan = None
    if facts.get("ohlcv_tier") == "daily_archive" and len(sepa_bars) >= 60:
        t0 = time.perf_counter()
        universe_entry = svc._get_universe_entry(clean_ticker) if (svc is not None and hasattr(svc, "_get_universe_entry")) else None
        _, sepa_plan = build_sepa_trade_plan(
            clean_ticker=clean_ticker, market=facts["market"], bars=sepa_bars,
            universe_entry=universe_entry, ref_price=facts["price"],
        )
    if sepa_plan and sepa_plan.get("status") == "READY":
        levels = sepa_plan.get("price_levels") or {}
        models_results.append(with_input_basis({
            "model_id": "sepa_vcp",
            "name_zh": "Minervini SEPA 趋势模板第二阶段与 VCP 波动收缩判定",
            "category": "趋势选股与形态收敛群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Mark Minervini (2013) 动量主升浪与波动收缩枢轴买点理论",
            "output_summary": f"形态判定: {sepa_plan.get('trend_stage_zh')} · 信号: {sepa_plan.get('buy_signal_zh')} · 足迹: {sepa_plan.get('vcp_footprint')}",
            "details": {
                "trend_stage": sepa_plan.get("trend_stage"),
                "trend_stage_zh": sepa_plan.get("trend_stage_zh"),
                "vcp_status": sepa_plan.get("vcp_status"),
                "vcp_status_zh": sepa_plan.get("vcp_status_zh"),
                "buy_signal": sepa_plan.get("buy_signal"),
                "buy_signal_zh": sepa_plan.get("buy_signal_zh"),
                "technical_footprint": sepa_plan.get("vcp_footprint"),
                "is_trend_template_passed": sepa_plan.get("trend_template_passed"),
                "pivot_price": levels.get("pivot_price"),
                "hard_stop_loss_price": levels.get("hard_stop_loss_price"),
            },
        }, []))
    else:
        models_results.append(_pending_model_entry(
            "sepa_vcp", "Minervini SEPA 趋势模板第二阶段与 VCP 波动收缩判定", "趋势选股与形态收敛群",
            "Mark Minervini (2013) 动量主升浪与波动收缩枢轴买点理论",
            f"当前日线归档 {len(sepa_bars)} 根，需至少 60 根日线归档方可生成趋势与交易计划", ["60+ 交易日日线归档"], flag_key="requires_ohlcv_data",
        ))

    # [模型 24] 官方资产负债表刚性平账自检
    if facts["has_real_filings"]:
        t0 = time.perf_counter()
        test_assets = facts["assets_m"]
        test_liabilities = facts["liabilities_m"]
        test_equity = facts["equity_m"]
        discrepancy = round(test_assets - (test_liabilities + test_equity), 4)
        tolerance = max(1.0, test_assets * 0.001)
        is_identity_holds = abs(discrepancy) <= tolerance
        models_results.append({
            "model_id": "three_statement_identity",
            "name_zh": "资产负债表底层刚性勾稽自检 (Assets = Liabilities + Equity)",
            "category": "法证与舞弊排查群",
            "status": STATUS_VERIFIED if is_identity_holds else "WARNING",
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Luca Pacioli (1494) 复式簿记平衡会计恒等式",
            "output_summary": f"总资产 {sym}{test_assets:,.1f}M = 负债 {sym}{test_liabilities:,.1f}M + 权益 {sym}{test_equity:,.1f}M · {'绝对平账自检通过' if is_identity_holds else '存在平账偏差'}",
            "details": {
                "total_assets": test_assets,
                "total_liabilities": test_liabilities,
                "total_equity": test_equity,
                "discrepancy": discrepancy,
                "is_balanced": is_identity_holds,
            },
        })
    else:
        models_results.append(_pending_model_entry(
            "three_statement_identity", "资产负债表底层刚性勾稽自检 (Assets = Liabilities + Equity)", "法证与舞弊排查群",
            "Luca Pacioli (1494) 复式簿记平衡会计恒等式",
            "待补全官方资产、负债与所有者权益三表底账", facts["missing_reasons"],
        ))

    # [模型 25] 巴菲特真实股东所有者盈余模型
    if facts["is_non_corporate"]:
        models_results.append(_non_corporate_model_entry(
            "buffett_owner_earnings", "巴菲特所有者收益与真实造血模型", "估值走廊模型群",
            "Warren Buffett (1986) 伯克希尔所有者真实自由盈余定义",
            ticker=clean_ticker,
        ))
    elif facts["has_real_filings"]:
        t0 = time.perf_counter()
        moat_engine = BusinessQualityAndMoatEngine()
        da_val = facts["dep_m"] if facts["dep_m"] > 0 else (facts["capex_m"] * 0.9)
        sbc_val = facts["sbc_m"] if facts.get("sbc_m") is not None else max(0.0, facts["net_inc_m"] * 0.08)
        if facts.get("wc_m") is not None and facts.get("ca_prior_m") is not None and facts.get("cl_prior_m") is not None:
            wc_prior_m = float(facts["ca_prior_m"]) - float(facts["cl_prior_m"])
            wc_delta = float(facts["wc_m"]) - wc_prior_m
        else:
            wc_delta = facts["fcf_m"] * 0.04
        maintenance_ratio = 0.65
        buffett_estimates = [f"维护性资本开支按资本开支的 {maintenance_ratio:.0%} 估算"]
        if facts["dep_m"] <= 0:
            buffett_estimates.append("折旧摊销按资本开支的 90% 估算（缺少折旧科目）")
        if facts.get("sbc_m") is None:
            buffett_estimates.append("股权激励按净利润的 8% 估算（缺少股权激励科目）")
        if not (facts.get("wc_m") is not None and facts.get("ca_prior_m") is not None and facts.get("cl_prior_m") is not None):
            buffett_estimates.append("营运资本变动按自由现金流的 4% 估算（缺少上一期营运资本）")
        m25 = moat_engine.calculate_buffett_owner_earnings(OwnerEarningsInput(
            reported_net_income=facts["net_inc_m"],
            depreciation_amortization=da_val,
            total_capex=facts["capex_m"],
            maintenance_capex_ratio=maintenance_ratio,
            stock_based_compensation=sbc_val,
            working_capital_change=wc_delta,
            shares_outstanding=facts["shares_m"],
        ))
        models_results.append(with_input_basis({
            "model_id": "buffett_owner_earnings",
            "name_zh": "巴菲特所有者收益与真实造血模型",
            "category": "估值走廊模型群",
            "status": STATUS_VERIFIED,
            "execution_ms": round((time.perf_counter() - t0) * 1000, 2),
            "theory_origin": "Warren Buffett (1986) 伯克希尔所有者真实自由盈余定义",
            "output_summary": f"真实每股所有者收益: {sym}{m25['owner_earnings_per_share']:.2f} · 造血匹配度: {m25['earnings_quality_ratio']*100:.1f}% ({m25['earnings_quality_verdict_zh']})",
            "details": {
                **m25,
                "sbc_basis": "XBRL_EXACT" if facts.get("sbc_m") is not None else "PROXY_8PCT_NI",
                "maintenance_capex_ratio": maintenance_ratio,
            },
        }, buffett_estimates))
    else:
        models_results.append(_pending_model_entry(
            "buffett_owner_earnings", "巴菲特所有者收益与真实造血模型", "估值走廊模型群",
            "Warren Buffett (1986) 伯克希尔所有者真实自由盈余定义",
            "待补全净利润、资本开支与总股本底账", facts["missing_reasons"],
        ))

    return models_results
