# -*- coding: utf-8 -*-
"""全盘六维协同研判引擎 (Layer 1: financial_core).

将原本孤立的六大分析支柱：
1. 宏观流动性与利率定价锚 (Macro Liquidity & Rates: ^TNX, DXY, T10Y2Y, ^VIX, EFFR)
2. 跨资产与核心大盘趋势 (Cross-Asset & Index Trend: SPY, QQQ, 1306, ^N225, GLD, TLT, SMH)
3. 全市场涨跌广度与均线结构 (Market Breadth & MA Penetration: ADR, 50D/200D%, 52W Net Highs)
4. 双共振选股漏斗密度 (SEPA × Value Resonance Funnel)
5. 事件雷达与尾部冲击 (Event Radar P0/P1 Shocks & Unverified Rumor Quarantine)
6. 组合策略模型路由 (Portfolio Model Stance & Exposure Budget)

统一归口为单一、无矛盾、可解释的全盘顶层决策结论，严格保持零外层逆向依赖。
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple


def _to_float(val: Any) -> Optional[float]:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    s = str(val).strip().replace("%", "").replace(",", "").replace("+", "").replace("bps", "").strip()
    if not s or s in ("—", "-", "N/A", "待同步"):
        return None
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def _status_from_score(score: float, available: bool = True) -> Tuple[str, str]:
    if not available:
        return "UNAVAILABLE", "info"
    if score >= 0.35:
        return "FAVORABLE", "good"
    if score >= -0.15:
        return "NEUTRAL", "accent"
    if score >= -0.55:
        return "CAUTION", "warning"
    return "ADVERSE", "critical"


def _evaluate_macro_pillar(macro_gauges: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_id = {str(g.get("id") or ""): g for g in (macro_gauges or [])}
    vix = _to_float((by_id.get("^VIX") or by_id.get("vix") or {}).get("value"))
    tnx = _to_float((by_id.get("^TNX") or by_id.get("tnx") or {}).get("value"))
    dxy = _to_float((by_id.get("DXY") or by_id.get("dxy") or {}).get("value"))
    spread = _to_float((by_id.get("T10Y2Y") or by_id.get("t10y2y") or {}).get("value"))

    signals: List[float] = []
    notes: List[str] = []
    if vix is not None:
        if vix >= 28.0:
            signals.append(-0.9)
            notes.append(f"VIX={vix:.2f} 高恐慌避险")
        elif vix >= 22.0:
            signals.append(-0.35)
            notes.append(f"VIX={vix:.2f} 波动警戒")
        else:
            signals.append(0.55)
            notes.append(f"VIX={vix:.2f} 波动温和")

    if tnx is not None:
        if tnx >= 4.75:
            signals.append(-0.5)
            notes.append(f"10Y美债={tnx:.2f}% 折现率高压")
        elif tnx >= 4.25:
            signals.append(-0.15)
            notes.append(f"10Y美债={tnx:.2f}% 中性偏紧")
        else:
            signals.append(0.45)
            notes.append(f"10Y美债={tnx:.2f}% 利率友好")

    if dxy is not None:
        if dxy >= 106.0:
            signals.append(-0.3)
            notes.append(f"DXY={dxy:.1f} 强美元紧缩")
        elif dxy <= 101.0:
            signals.append(0.35)
            notes.append(f"DXY={dxy:.1f} 美元温和")

    if spread is not None and spread < 0:
        signals.append(-0.25)
        notes.append(f"10Y-2Y={spread:+.0f}bps 倒挂")

    avail = len(signals) > 0
    score = round(sum(signals) / len(signals), 3) if avail else 0.0
    status, tone = _status_from_score(score, avail)
    return {
        "id": "macro_liquidity",
        "name_zh": "宏观流动性与利率定价锚",
        "responsibility_zh": "判定无风险折现率压力与隐含波动率体制",
        "status": status,
        "tone": tone,
        "score": score,
        "vix": vix,
        "tnx": tnx,
        "summary_zh": " · ".join(notes) if notes else "宏观利率/VIX 数据待同步",
    }


def _evaluate_cross_asset_pillar(
    benchmarks: List[Dict[str, Any]],
    multi_assets: List[Dict[str, Any]],
) -> Tuple[Dict[str, Any], Dict[str, Optional[float]]]:
    idx_map = {str(b.get("ticker") or ""): b for b in (benchmarks or [])}
    ma_map = {str(m.get("ticker") or ""): m for m in (multi_assets or [])}

    spy = idx_map.get("SPY") or {}
    qqq = idx_map.get("QQQ") or {}
    gld = ma_map.get("GLD") or {}
    tlt = ma_map.get("TLT") or {}
    smh = ma_map.get("SMH") or {}

    spy_up = spy.get("is_up")
    qqq_up = qqq.get("is_up")
    gld_20d = _to_float(gld.get("momentum_20d_pct"))
    tlt_20d = _to_float(tlt.get("momentum_20d_pct"))
    smh_20d = _to_float(smh.get("momentum_20d_pct"))
    spy_above_ma50 = (ma_map.get("SPY") or {}).get("above_ma50")

    signals: List[float] = []
    notes: List[str] = []
    if spy_above_ma50 is True:
        signals.append(0.6)
        notes.append("SPY 站稳 MA50 上方")
    elif spy_above_ma50 is False:
        signals.append(-0.6)
        notes.append("SPY 跌破 MA50 趋势转弱")
    elif spy_up is not None:
        signals.append(0.3 if spy_up else -0.3)
        notes.append("美股核心指数" + ("收涨" if spy_up else "承压"))

    if smh_20d is not None:
        if smh_20d > 2.0:
            signals.append(0.45)
            notes.append(f"半导体 SMH 20D {smh_20d:+.1f}% 领涨")
        elif smh_20d < -4.0:
            signals.append(-0.45)
            notes.append(f"半导体 SMH 20D {smh_20d:+.1f}% 退潮")

    if gld_20d is not None and gld_20d > 3.0 and spy_above_ma50 is False:
        signals.append(-0.25)
        notes.append(f"黄金 GLD 20D {gld_20d:+.1f}% 避险走强")

    avail = len(signals) > 0
    score = round(sum(signals) / len(signals), 3) if avail else 0.0
    status, tone = _status_from_score(score, avail)
    ctx = {
        "spy_above_ma50": 1.0 if spy_above_ma50 is True else (0.0 if spy_above_ma50 is False else None),
        "gld_20d": gld_20d,
        "tlt_20d": tlt_20d,
        "qqq_up": 1.0 if qqq_up else (0.0 if qqq_up is False else None),
    }
    return (
        {
            "id": "cross_asset_trend",
            "name_zh": "跨资产与大盘趋势体制",
            "responsibility_zh": "识别股/债/金/半导体的风险偏好与资金轮动方向",
            "status": status,
            "tone": tone,
            "score": score,
            "summary_zh": " · ".join(notes) if notes else "跨资产趋势数据待同步",
        },
        ctx,
    )


def _evaluate_breadth_pillar(market_stats: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Optional[float]]]:
    adv = (market_stats or {}).get("advance_decline") or {}
    us = adv.get("us") or {}
    jp = adv.get("jp") or {}
    ma = (market_stats or {}).get("ma_penetration") or {}
    hl = ma.get("high_low") or {}

    us_ad = _to_float(us.get("ad_ratio"))
    jp_ad = _to_float(jp.get("ad_ratio"))
    above_50 = _to_float(ma.get("above_50d_pct"))
    above_200 = _to_float(ma.get("above_200d_pct"))
    net_hl = _to_float(hl.get("net_expansion"))

    signals: List[float] = []
    notes: List[str] = []
    if above_50 is not None:
        if above_50 >= 60.0:
            signals.append(0.65)
        elif above_50 >= 45.0:
            signals.append(0.15)
        else:
            signals.append(-0.6)
        notes.append(f"MA50上方占比 {above_50:.1f}%")

    if net_hl is not None:
        if net_hl >= 50:
            signals.append(0.5)
        elif net_hl <= -100:
            signals.append(-0.55)
        else:
            signals.append(0.0)
        notes.append(f"52周净新高 {int(net_hl):+d}")

    if us_ad is not None:
        if us_ad >= 1.4:
            signals.append(0.45)
        elif us_ad < 0.75:
            signals.append(-0.45)
        else:
            signals.append(0.0)
        notes.append(f"美股ADR={us_ad:.2f}" + (f" / 日股={jp_ad:.2f}" if jp_ad is not None else ""))

    avail = len(signals) > 0
    score = round(sum(signals) / len(signals), 3) if avail else 0.0
    status, tone = _status_from_score(score, avail)
    return (
        {
            "id": "market_breadth",
            "name_zh": "全市场广度与均线结构",
            "responsibility_zh": "辨别全盘普涨健康度 vs 少数权重股虚胖分化",
            "status": status,
            "tone": tone,
            "score": score,
            "summary_zh": " · ".join(notes) if notes else "市场广度统计待归档",
        },
        {"above_50d_pct": above_50, "above_200d_pct": above_200, "net_hl": net_hl, "us_ad": us_ad},
    )


def _evaluate_funnel_pillar(
    market_stats: Dict[str, Any],
    qualified_meta: Dict[str, Any],
) -> Dict[str, Any]:
    funnel = (market_stats or {}).get("sepa_funnel") or {}
    total_screened = int(funnel.get("total_screened") or 0)
    vcp_cands = int(funnel.get("stage_4_vcp_candidates") or 0)
    pivot_ready = int((qualified_meta or {}).get("tier0_pivot_ready_count") or 0)
    watchlist_cnt = int((qualified_meta or {}).get("tier1_watchlist_count") or 0)
    actionable = max(vcp_cands, pivot_ready)

    if total_screened <= 0 and actionable <= 0:
        status, tone = _status_from_score(0.0, False)
        return {
            "id": "sepa_value_funnel",
            "name_zh": "双共振选股漏斗密度",
            "responsibility_zh": "量化 Stage 2 + VCP 击球区可操作标的供给",
            "status": status,
            "tone": tone,
            "score": 0.0,
            "summary_zh": "待运行全市场 OHLCV 初筛批次",
        }

    if actionable >= 10:
        score = 0.65
    elif actionable >= 3:
        score = 0.25
    else:
        score = -0.35
    status, tone = _status_from_score(score, True)
    return {
        "id": "sepa_value_funnel",
        "name_zh": "双共振选股漏斗密度",
        "responsibility_zh": "量化 Stage 2 + VCP 击球区可操作标的供给",
        "status": status,
        "tone": tone,
        "score": score,
        "summary_zh": f"全盘初筛 {total_screened:,} 家 · VCP候选 {vcp_cands} 只 · 枢轴就绪 {pivot_ready} / 观察 {watchlist_cnt} 只",
    }


def _evaluate_event_pillar(events_summary: Dict[str, Any]) -> Dict[str, Any]:
    sev = (events_summary or {}).get("severity_counts") or {}
    ver = (events_summary or {}).get("verification_counts") or {}
    has_recent = "recent_7d_p0_count" in (events_summary or {})
    p0 = int(events_summary.get("recent_7d_p0_count") or 0) if has_recent else int(sev.get("P0", 0) or 0)
    p1 = int(events_summary.get("recent_7d_p1_count") or 0) if has_recent else int(sev.get("P1", 0) or 0)
    rumor = int(ver.get("Unverified_Rumor", 0) or 0)
    total = int((events_summary or {}).get("total_events") or 0)

    if p0 >= 3:
        score = -0.75
    elif p0 >= 1 or p1 >= 5:
        score = -0.35
    elif total > 0:
        score = 0.15
    else:
        score = 0.0
    status, tone = _status_from_score(score, total > 0)
    window_label = "近7日活跃" if has_recent else "累计"
    return {
        "id": "event_radar",
        "name_zh": "事件雷达与尾部冲击",
        "responsibility_zh": "监控 P0/P1 宏观与供应链冲击及传闻隔离熔断",
        "status": status,
        "tone": tone,
        "score": score,
        "p0_count": p0,
        "p1_count": p1,
        "summary_zh": f"{window_label} P0={p0} / P1={p1}（总归档 {total} 条 · 传闻隔离 {rumor} 条）",
    }


def synthesize_holistic_market_thinking(
    *,
    macro_gauges: List[Dict[str, Any]],
    benchmark_indices: List[Dict[str, Any]],
    macro_multi_assets: List[Dict[str, Any]],
    market_stats: Dict[str, Any],
    qualified_meta: Dict[str, Any],
    events_summary: Dict[str, Any],
) -> Dict[str, Any]:
    """合成六维全盘思考与组合策略路由器结论."""
    p_macro = _evaluate_macro_pillar(macro_gauges)
    p_cross, cross_ctx = _evaluate_cross_asset_pillar(benchmark_indices, macro_multi_assets)
    p_breadth, breadth_ctx = _evaluate_breadth_pillar(market_stats)
    p_funnel = _evaluate_funnel_pillar(market_stats, qualified_meta)
    p_event = _evaluate_event_pillar(events_summary)

    # 加权合成全盘置信分 [-1.0, +1.0]
    weighted_terms: List[Tuple[float, float]] = [
        (p_macro["score"], 0.25),
        (p_cross["score"], 0.25),
        (p_breadth["score"], 0.25),
        (p_funnel["score"], 0.15),
        (p_event["score"], 0.10),
    ]
    composite_score = round(sum(s * w for s, w in weighted_terms), 3)

    # 检测跨支柱背离 / 冲突信号
    divergences: List[str] = []
    if cross_ctx.get("spy_above_ma50") == 1.0 and (breadth_ctx.get("above_50d_pct") or 100.0) < 45.0:
        divergences.append("指数与广度背离：SPY 站稳均线但全市场 MA50 上方占比不足 45%，属于少数龙头拉升。")
    if (p_macro.get("vix") or 0.0) >= 22.0 and (breadth_ctx.get("us_ad") or 1.0) >= 1.5:
        divergences.append("恐慌与现货错位：VIX 仍处警戒区但当日涨跌比偏强，需防反弹中的波动反复。")
    if (p_macro.get("tnx") or 0.0) >= 4.5 and p_funnel["score"] > 0:
        divergences.append("利率与成长拉扯：高美债收益率压制长久期 DCF 估值上限，选股需严格索取安全边际。")
    if (cross_ctx.get("gld_20d") or 0.0) > 3.0 and cross_ctx.get("spy_above_ma50") == 0.0:
        divergences.append("避险轮动信号：黄金动量走强且大盘跌破 MA50，资金正在向防御资产迁徙。")

    vix_num = p_macro.get("vix")
    p0_cnt = int(p_event.get("p0_count") or 0)

    # 路由组合模型与建议股票仓位上限
    if (vix_num is not None and vix_num >= 28.0) or composite_score <= -0.45 or cross_ctx.get("spy_above_ma50") == 0.0 and composite_score < -0.20:
        stance = "CRISIS_CAPITAL_PRESERVATION"
        stance_zh = "危机防线 · 现金为王 / 暂停新开仓"
        stance_tone = "critical"
        rec_model = "VAR_TAIL_RISK"
        exposure = 20 if (vix_num and vix_num < 32.0) else 0
    elif composite_score < 0.0 or (vix_num is not None and vix_num >= 22.0) or p0_cnt >= 2:
        stance = "DEFENSIVE_CASH_RESERVE"
        stance_zh = "防御精选 · 严控仓位与 ATR 止损"
        stance_tone = "warning"
        rec_model = "FULL_QUANTAMENTAL"
        exposure = max(25, min(55, int(round(45 + composite_score * 30))))
    elif composite_score >= 0.35 and not divergences:
        stance = "OFFENSIVE_EXPANSION"
        stance_zh = "多头共振 · 积极配置双共振主升浪"
        stance_tone = "good"
        rec_model = "MOMENTUM_SEPA"
        exposure = max(70, min(95, int(round(75 + composite_score * 25))))
    else:
        stance = "SELECTIVE_RESONANCE"
        stance_zh = "结构性共振 · 聚焦 Stage 2 × 安全边际"
        stance_tone = "accent"
        rec_model = "FULL_QUANTAMENTAL"
        exposure = max(45, min(75, int(round(55 + composite_score * 30))))

    p_router = {
        "id": "portfolio_model_stance",
        "name_zh": "组合模型路由与仓位预算",
        "responsibility_zh": "将宏观/跨资产/广度/漏斗/事件合成单一模型与仓位上限",
        "status": "FAVORABLE" if stance in ("OFFENSIVE_EXPANSION", "SELECTIVE_RESONANCE") else "CAUTION",
        "tone": stance_tone,
        "score": composite_score,
        "summary_zh": f"推荐模型 {rec_model} · 建议权益仓位上限 {exposure}% · 自适应止损 [-12%, -7%]",
    }

    thesis_parts = [
        f"全盘六维合成置信分 {composite_score:+.2f}（{stance_zh}），路由至 {rec_model} 模型并建议权益总仓位不超过 {exposure}%。",
        f"宏观面：{p_macro['summary_zh']}；广度面：{p_breadth['summary_zh']}；漏斗面：{p_funnel['summary_zh']}。",
    ]
    if divergences:
        thesis_parts.append(f"当前检测到 {len(divergences)} 项跨市场背离：{divergences[0]}")

    actions = [
        f"1. 组合路由：当前优先采用 {rec_model} 模型，总权益敞口控制在 {exposure}% 以内。",
        "2. 选股纪律：仅允许对同时满足 Stage 2 主升浪与非估值透支（MoS/走廊可控）的标的开新仓，严禁弱动量凑数。",
        "3. 风控防线：启用 2.5×ATR(20) 自适应硬止损 [-12%, -7%] 与 20% 移动跟踪止盈，P0/未核验传闻事件自动降权。",
    ]

    return {
        "overall_stance": stance,
        "overall_stance_zh": stance_zh,
        "stance_tone": stance_tone,
        "composite_score": composite_score,
        "recommended_strategy_model": rec_model,
        "suggested_equity_exposure_pct": exposure,
        "stop_loss_policy_zh": "2.5×ATR(20) 自适应 [-12%, -7%] · 20% 移动止盈",
        "executive_thesis_zh": " ".join(thesis_parts),
        "divergences": divergences,
        "pillars": [p_macro, p_cross, p_breadth, p_funnel, p_event, p_router],
        "action_checklist_zh": actions,
    }
