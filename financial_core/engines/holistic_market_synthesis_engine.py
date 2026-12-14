# -*- coding: utf-8 -*-
"""大盘综合研判引擎 (Layer 1: financial_core)。

把五个方面的读数合成一个结论与股票仓位上限：
1. 利率与市场波动（波动率指数、美国十年期国债收益率、美元指数、长短端利差）
2. 大盘与跨资产走势（标普500 与五十日均线、半导体、黄金）
3. 上涨股票的广泛程度（均线上方占比、新高新低、涨跌家数）
4. 可操作的候选股数量（全市场筛选结果）
5. 重大消息冲击（近期最高与次高级别消息）

判定分界全部来自调用方传入的规则（config/market_regime_rules.json，由
financial_reporting.market_regime_rules 读入并校验），本模块不含分界数字。

缺数据不当作证据：没有读数的方面不计入，综合分只在有数据的方面之间按权重折算；
有数据的方面权重合计低于规则里的下限时，不给结论与仓位。
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

CONCLUSION_PILLAR_ID = "portfolio_model_stance"


def _to_float(val: Any) -> Optional[float]:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    # 利差卡片显示为“+52 基点”，研判按数字读，单位字样一并去掉
    s = str(val).strip()
    for unit in ("%", ",", "+", "bps", "个基点", "基点"):
        s = s.replace(unit, "")
    s = s.strip()
    if not s or s in ("—", "-", "N/A", "待同步"):
        return None
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def band_for(bands: List[Mapping[str, Any]], value: float) -> Mapping[str, Any]:
    """自上而下取第一个满足的档；最后一档没有下限，兜住其余读数（读入规则时已校验）。"""
    for band in bands:
        if "min" in band:
            if value >= band["min"]:
                return band
        elif "gt" in band:
            if value > band["gt"]:
                return band
        else:
            return band
    raise ValueError("规则缺少兜底档")


def _flag(value: Any) -> Optional[float]:
    """真假读数转成 1 / 0；没有读数保持为空。"""
    return 1.0 if value is True else (0.0 if value is False else None)


def _collect_readings(
    rules: Mapping[str, Any],
    macro_gauges: List[Dict[str, Any]],
    benchmark_indices: List[Dict[str, Any]],
    macro_multi_assets: List[Dict[str, Any]],
    market_stats: Dict[str, Any],
    qualified_meta: Dict[str, Any],
    events_summary: Dict[str, Any],
) -> Tuple[Dict[str, Optional[float]], Set[str], Dict[str, str], Dict[str, Any]]:
    """从各来源取出读数。返回：读数、此刻不适用的读数、各方面的补充说明、路由用到的原始数。"""
    gauges = {str(g.get("id") or "").lower().lstrip("^"): g for g in (macro_gauges or [])}
    assets = {str(m.get("ticker") or ""): m for m in (macro_multi_assets or [])}
    indices = {str(b.get("ticker") or ""): b for b in (benchmark_indices or [])}

    def gauge(name: str) -> Optional[float]:
        return _to_float((gauges.get(name) or {}).get("value"))

    def momentum(ticker: str) -> Optional[float]:
        return _to_float((assets.get(ticker) or {}).get("momentum_20d_pct"))

    spy_above = (assets.get("SPY") or {}).get("above_ma50")
    gld_20d = momentum("GLD")

    stats = market_stats or {}
    adv = stats.get("advance_decline") or {}
    ma = stats.get("ma_penetration") or {}
    high_low = ma.get("high_low") or {}
    funnel = stats.get("sepa_funnel") or {}

    # 全市场筛选结果文件存在才算筛过；没筛过不等于“没有候选股”
    meta = qualified_meta or {}
    screened = bool(meta)
    vcp = int(funnel.get("stage_4_vcp_candidates") or 0)
    pivot_ready = int(meta.get("tier0_pivot_ready_count") or 0)
    watchlist = int(meta.get("tier1_watchlist_count") or 0)
    scanned = int(meta.get("scanned_universe_count") or funnel.get("total_screened") or 0)

    events = events_summary or {}
    severity = events.get("severity_counts") or {}
    has_recent = "recent_7d_p0_count" in events
    p0 = int(events.get("recent_7d_p0_count") or 0) if has_recent else int(severity.get("P0", 0) or 0)
    p1 = int(events.get("recent_7d_p1_count") or 0) if has_recent else int(severity.get("P1", 0) or 0)
    total_events = int(events.get("total_events") or 0)
    rumors = int((events.get("verification_counts") or {}).get("Unverified_Rumor", 0) or 0)
    levels = rules["event_levels"]
    feed_age = events.get("feed_age_days")
    stale_after = levels.get("stale_after_days")
    feed_stale = (
        isinstance(feed_age, (int, float)) and isinstance(stale_after, (int, float)) and stale_after > 0
        and float(feed_age) > float(stale_after)
    )
    if total_events <= 0 or feed_stale:
        shock: Optional[float] = None
    elif p0 >= levels["p0_severe"]:
        shock = 2.0
    elif p0 >= levels["p0_alert"] or p1 >= levels["p1_alert"]:
        shock = 1.0
    else:
        shock = 0.0

    values: Dict[str, Optional[float]] = {
        "vix": gauge("vix"),
        "us_10y": gauge("tnx"),
        "dxy": gauge("dxy"),
        "curve_bps": gauge("t10y2y"),
        "spy_trend": _flag(spy_above),
        "spy_day": _flag((indices.get("SPY") or {}).get("is_up")),
        "smh_20d": momentum("SMH"),
        # 黄金只在大盘跌破五十日均线时作为避险信号看
        "gold_haven": gld_20d if spy_above is False else None,
        "above_50d_pct": _to_float(ma.get("above_50d_pct")),
        # 日线历史不足时新高新低没有统计，不能当作“净差为零”
        "net_hl": None if high_low.get("status_code") == "NO_DATA" else _to_float(high_low.get("net_expansion")),
        "us_ad": _to_float((adv.get("us") or {}).get("ad_ratio")),
        "actionable": float(max(vcp, pivot_ready)) if screened else None,
        "event_shock": shock,
    }
    not_applicable = {"gold_haven"} if spy_above is not False else set()

    window = "近七天" if has_recent else "累计"
    notes = {
        "sepa_value_funnel": f"本次筛选覆盖 {scanned:,} 只，另有 {watchlist} 只在观察" if screened else "",
        "event_radar": (
            f"消息库已有 {float(feed_age):.0f} 天没有更新，超过 {float(stale_after):g} 天，近期消息不计入判断；"
            "在「事件情报」页点「采集最新消息」，或保持本机服务运行（消息采集每小时自动跑一次）后恢复"
            if feed_stale else
            f"{window}最高级别消息 {p0} 条、次高级别 {p1} 条；消息库共 {total_events} 条，其中待核实传闻 {rumors} 条"
            if total_events > 0 else ""
        ),
    }
    context = {"spy_above": spy_above, "gld_20d": gld_20d, "p0": p0}
    return values, not_applicable, notes, context


def _evaluate_pillar(
    spec: Mapping[str, Any],
    rules: Mapping[str, Any],
    values: Mapping[str, Optional[float]],
    not_applicable: Set[str],
    note: str,
) -> Dict[str, Any]:
    """按规则给一个方面落档。只有带分值的读数计入；没有任何带分值读数的方面记为缺数据。"""
    evidence: List[str] = []
    missing: List[str] = []
    signals: List[float] = []
    for inp in spec["inputs"]:
        fallback_for = inp.get("only_if_missing")
        if inp["id"] in not_applicable or (fallback_for and values.get(fallback_for) is not None):
            continue
        value = values.get(inp["id"])
        if value is None:
            if not fallback_for:
                missing.append(inp["label"])
            continue
        band = band_for(inp["bands"], value)
        shown = f" {inp['format'].format(value)}，" if inp.get("format") else "："
        evidence.append(f"{inp['label']}{shown}{band['label']}")
        if band["signal"] is not None:
            signals.append(float(band["signal"]))

    available = bool(signals)
    score = round(sum(signals) / len(signals), 3) if available else None
    status = band_for(rules["pillar_status"], score) if available else rules["unavailable_status"]
    summary = "；".join(evidence) if evidence else spec["missing"]
    if note:
        summary = f"{summary}（{note}）"
    return {
        "id": spec["id"],
        "name_zh": spec["name"],
        "responsibility_zh": spec["question"],
        "status": status["code"],
        "status_zh": status["label"],
        "tone": status["tone"],
        "score": score,
        "available": available,
        "evidence_zh": evidence,
        "missing_zh": missing,
        "summary_zh": summary,
    }


def _find_divergences(
    rules: Mapping[str, Any],
    values: Mapping[str, Optional[float]],
    context: Mapping[str, Any],
    funnel_score: Optional[float],
) -> List[str]:
    """几个方面互相矛盾的地方。每一条都要求两边的读数都在。"""
    t = rules["divergences"]
    vix, us_10y, us_ad = values.get("vix"), values.get("us_10y"), values.get("us_ad")
    above_50, gld_20d = values.get("above_50d_pct"), context.get("gld_20d")
    found: List[str] = []
    if context.get("spy_above") is True and above_50 is not None and above_50 < t["breadth_below_pct"]:
        found.append(f"指数与多数股票不同步：标普500 站在五十日均线上方，但站上五十日均线的股票不到 {t['breadth_below_pct']:.0f}%，是少数大股票在撑指数。")
    if vix is not None and vix >= t["vix_at_least"] and us_ad is not None and us_ad >= t["us_ad_at_least"]:
        found.append("紧张情绪与当日走势不同步：波动率指数仍然偏高，但当日上涨家数明显占优，反弹中容易反复。")
    if us_10y is not None and us_10y >= t["us_10y_at_least"] and funnel_score is not None and funnel_score > 0:
        found.append("利率与成长股相互拉扯：国债收益率处在高位会压低远期盈利的现值，选股时要留足安全边际。")
    if gld_20d is not None and gld_20d > t["gold_20d_above"] and context.get("spy_above") is False:
        found.append("资金在转向避险：黄金走强而大盘跌破五十日均线。")
    return found


def _route(
    rules: Mapping[str, Any],
    composite: float,
    values: Mapping[str, Optional[float]],
    context: Mapping[str, Any],
    divergences: List[str],
) -> Tuple[str, int]:
    """由综合分与关键读数选定结论档与股票仓位上限。"""
    r = rules["routing"]
    vix = values.get("vix")
    below_trend = context.get("spy_above") is False
    crisis = r["crisis"]
    if (
        (vix is not None and vix >= crisis["vix_at_least"])
        or composite <= crisis["score_at_most"]
        or (below_trend and composite < crisis["below_trend_score_below"])
    ):
        # 仓位降到零需要“波动率指数极高”这条证据；没有该读数时用本档的基础上限
        extreme = vix is not None and vix >= crisis["no_exposure_vix_at_least"]
        return "crisis", 0 if extreme else int(crisis["exposure_pct"])
    defensive = r["defensive"]
    if (
        composite < defensive["score_below"]
        or (vix is not None and vix >= defensive["vix_at_least"])
        or int(context.get("p0") or 0) >= defensive["p0_at_least"]
    ):
        key = "defensive"
    elif composite >= r["offensive"]["score_at_least"] and not divergences:
        key = "offensive"
    else:
        key = "selective"
    e = r[key]["exposure"]
    return key, int(max(e["min"], min(e["max"], round(e["base"] + composite * e["slope"]))))


def _conclusion_pillar(stance: Mapping[str, Any], composite: Optional[float], summary: str) -> Dict[str, Any]:
    """结论本身也放进方面列表的最后一项，供晨报等沿用旧结构的读者使用。"""
    return {
        "id": CONCLUSION_PILLAR_ID,
        "name_zh": "综合结论与仓位",
        "responsibility_zh": "把以上各方面合成一个结论与股票仓位上限",
        "status": stance["code"],
        "status_zh": stance["short"],
        "tone": stance["tone"],
        "score": composite,
        "available": composite is not None,
        "is_conclusion": True,
        "evidence_zh": [],
        "missing_zh": [],
        "summary_zh": summary,
    }


def withhold_conclusion(synthesis: Mapping[str, Any], rules: Mapping[str, Any], reason: str) -> Dict[str, Any]:
    """收回结论、综合分与仓位上限，各方面的读数原样保留。依据不足时只能这样输出。"""
    stance = rules["stances"]["insufficient"]
    evidence = [p for p in synthesis.get("pillars", []) if p.get("id") != CONCLUSION_PILLAR_ID]
    return {
        **synthesis,
        "overall_stance": stance["code"],
        "overall_stance_zh": stance["label"],
        "stance_short_zh": stance["short"],
        "regime_code": stance["regime_code"],
        "stance_tone": stance["tone"],
        "composite_score": None,
        "recommended_strategy_model": None,
        "suggested_equity_exposure_pct": None,
        "executive_thesis_zh": reason,
        "divergences": [],
        "pillars": evidence + [_conclusion_pillar(stance, None, "依据不足，暂不给出结论与仓位")],
        "action_checklist_zh": ["先补齐缺少的数据，再查看结论与仓位建议。"],
        "data_insufficient": True,
    }


def synthesize_holistic_market_thinking(
    *,
    rules: Mapping[str, Any],
    macro_gauges: List[Dict[str, Any]],
    benchmark_indices: List[Dict[str, Any]],
    macro_multi_assets: List[Dict[str, Any]],
    market_stats: Dict[str, Any],
    qualified_meta: Dict[str, Any],
    events_summary: Dict[str, Any],
) -> Dict[str, Any]:
    """合成大盘综合研判：各方面的状态、综合结论、股票仓位上限与依据的完整程度。"""
    values, not_applicable, notes, context = _collect_readings(
        rules, macro_gauges, benchmark_indices, macro_multi_assets, market_stats, qualified_meta, events_summary
    )
    pillars = [
        _evaluate_pillar(spec, rules, values, not_applicable, notes.get(spec["id"], ""))
        for spec in rules["pillars"]
    ]
    weights = {spec["id"]: float(spec["weight"]) for spec in rules["pillars"]}
    used = [p for p in pillars if p["available"]]
    unused = [p["name_zh"] for p in pillars if not p["available"]]
    evidence_weight = sum(weights[p["id"]] for p in used)
    base = {
        "evidence_weight_pct": int(round(evidence_weight * 100)),
        "pillars_used_count": len(used),
        "pillars_total_count": len(pillars),
        "missing_pillars_zh": unused,
        "stop_loss_policy_zh": rules["risk_discipline"],
        "pillars": pillars,
    }

    if evidence_weight < rules["min_evidence_weight"]:
        lacking = "、".join(unused) or "多个方面"
        return withhold_conclusion(
            base, rules,
            f"{len(pillars)} 个方面里只有 {len(used)} 个有数据（缺：{lacking}），依据不足，暂不给出结论与仓位建议。",
        )

    composite = round(sum(p["score"] * weights[p["id"]] for p in used) / evidence_weight, 3)
    funnel_score = next((p["score"] for p in pillars if p["id"] == "sepa_value_funnel"), None)
    divergences = _find_divergences(rules, values, context, funnel_score)
    key, exposure = _route(rules, composite, values, context, divergences)
    stance = rules["stances"][key]

    adverse = [p["name_zh"] for p in used if p["tone"] in ("warning", "critical")]
    supportive = [p["name_zh"] for p in used if p["tone"] == "good"]
    thesis = [
        f"综合有数据的 {len(used)} 个方面，当前判断为“{stance['short']}”，股票仓位建议不超过 {exposure}%。"
    ]
    if adverse:
        thesis.append(f"偏不利的方面：{'、'.join(adverse)}。")
    if supportive:
        thesis.append(f"偏有利的方面：{'、'.join(supportive)}。")
    if unused:
        thesis.append(f"缺数据、没有计入的方面：{'、'.join(unused)}。")
    if divergences:
        thesis.append(f"另有 {len(divergences)} 处相互矛盾的信号需要留意。")

    conclusion = _conclusion_pillar(stance, composite, f"{stance['label']}；股票仓位不超过 {exposure}%")
    return {
        **base,
        "overall_stance": stance["code"],
        "overall_stance_zh": stance["label"],
        "stance_short_zh": stance["short"],
        "regime_code": stance["regime_code"],
        "stance_tone": stance["tone"],
        "composite_score": composite,
        "recommended_strategy_model": stance["model"],
        "suggested_equity_exposure_pct": exposure,
        "executive_thesis_zh": "".join(thesis),
        "divergences": divergences,
        "pillars": pillars + [conclusion],
        "action_checklist_zh": [f"股票总仓位控制在 {exposure}% 以内。", *rules["discipline_lines"], rules["risk_discipline"] + "。"],
        "data_insufficient": False,
    }
