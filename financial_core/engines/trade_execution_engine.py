# -*- coding: utf-8 -*-
"""选股交易执行计划、交互 K 线技术序列表征与双市场仓位风控引擎 (trade_execution_engine.py).

严格遵循《AGENTS.md》底层核心计算层架构纪律:
1. 仅使用 Python 标准库与 financial_core 内部相对导入，零外层依赖与网络 I/O；
2. 复用 SepaBuySignalEngine（趋势模板/VCP/价格边界）与 ForensicsAndTrailingExitEngine（Chandelier 移动止盈）；
3. 内置美股 (1 股) 与日股东证 (単元株 100 股/手) 实盘仓位与单笔亏损硬约束计算，消除非法挂单与满仓越界风险。
"""
from __future__ import annotations

import math
from statistics import fmean
from typing import Any, Dict, List, Optional, Sequence

from .forensics_and_trailing_exit_engine import ForensicsAndTrailingExitEngine
from .market_adaptive_params import SepaAdaptiveParams
from .sepa_buy_signal_engine import (
    ExecutionProfile,
    SepaBuySignalEngine,
    SepaInputFacts,
    extract_vcp_contractions,
)

TREND_CRITERIA_LABELS_ZH: Dict[str, str] = {
    "1_price_above_150d_and_200d": "现价高于 150 日与 200 日均线",
    "2_150d_above_200d": "150 日均线位于 200 日均线上方",
    "3_200d_trending_up_1month": "200 日牛熊线近 20 日保持上行",
    "4_50d_above_150d_and_200d": "50 日均线同时站在 150/200 日均线上方",
    "5_price_above_50d": "现价站稳 50 日均线之上",
    "6_price_up_at_least_30pct_from_52w_low": "现价较 52 周最低点涨幅 >= 30%",
    "7_price_within_25pct_of_52w_high": "现价距 52 周最高点回撤 <= 25%",
    "8_rs_rank_above_threshold": "市场相对强度 RS 达到领导股门槛 (>=70)",
}


def _safe_pos_float(val: Any) -> Optional[float]:
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)) and math.isfinite(val) and float(val) > 0:
        return float(val)
    return None


def build_technical_series_with_mas(
    bars: Sequence[Dict[str, Any]],
    *,
    max_bars: int = 250,
) -> Dict[str, Any]:
    """从升序日线 OHLCV 序列生成带 MA20/50/150/200 与量比的可视化看盘载荷."""
    cleaned: List[Dict[str, Any]] = []
    for raw in bars:
        dt = str(raw.get("date") or raw.get("Date") or "")[:10]
        cl = _safe_pos_float(raw.get("close") if raw.get("close") is not None else raw.get("Close"))
        if not dt or cl is None:
            continue
        op = _safe_pos_float(raw.get("open") if raw.get("open") is not None else raw.get("Open")) or cl
        hi = _safe_pos_float(raw.get("high") if raw.get("high") is not None else raw.get("High")) or max(op, cl)
        lo = _safe_pos_float(raw.get("low") if raw.get("low") is not None else raw.get("Low")) or min(op, cl)
        hi = max(hi, op, cl)
        lo = min(lo, op, cl)
        vol_raw = raw.get("volume") if raw.get("volume") is not None else raw.get("Volume")
        vol = float(vol_raw) if isinstance(vol_raw, (int, float)) and math.isfinite(vol_raw) and vol_raw >= 0 else 0.0
        cleaned.append({
            "date": dt,
            "open": round(op, 4),
            "high": round(hi, 4),
            "low": round(lo, 4),
            "close": round(cl, 4),
            "volume": round(vol, 2),
        })

    if not cleaned:
        return {
            "bars": [],
            "has_ohlc": False,
            "has_volume": False,
            "total_input_bars": 0,
            "summary": {},
        }

    n = len(cleaned)
    closes = [b["close"] for b in cleaned]
    vols = [b["volume"] for b in cleaned]

    def _rolling_sma(arr: List[float], win: int) -> List[Optional[float]]:
        out: List[Optional[float]] = [None] * len(arr)
        running = 0.0
        for idx, val in enumerate(arr):
            running += val
            if idx >= win:
                running -= arr[idx - win]
            if idx >= win - 1:
                out[idx] = round(running / win, 4)
        return out

    ma20 = _rolling_sma(closes, 20)
    ma50 = _rolling_sma(closes, 50)
    ma150 = _rolling_sma(closes, 150)
    ma200 = _rolling_sma(closes, 200)
    vol_ma50 = _rolling_sma(vols, 50)

    cap = max(10, int(max_bars))
    start_idx = max(0, n - cap)
    enriched: List[Dict[str, Any]] = []
    has_ohlc = False
    has_volume = False
    for idx in range(start_idx, n):
        b = cleaned[idx]
        if b["high"] > b["low"] or b["open"] != b["close"]:
            has_ohlc = True
        if b["volume"] > 0:
            has_volume = True
        v_avg = vol_ma50[idx]
        vol_ratio = round(b["volume"] / v_avg, 2) if (v_avg is not None and v_avg > 0 and b["volume"] > 0) else None
        enriched.append({
            **b,
            "ma20": ma20[idx],
            "ma50": ma50[idx],
            "ma150": ma150[idx],
            "ma200": ma200[idx],
            "vol_ma50": round(v_avg, 1) if v_avg is not None else None,
            "vol_ratio": vol_ratio,
        })

    latest = enriched[-1]
    period_high = max(b["high"] for b in enriched)
    period_low = min(b["low"] for b in enriched)

    # 14日 ATR 波动幅度 (% 现价)
    atr14_pct: Optional[float] = None
    if len(cleaned) >= 15:
        trs = []
        for idx in range(n - 14, n):
            h, l, prev_c = cleaned[idx]["high"], cleaned[idx]["low"], cleaned[idx - 1]["close"]
            trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
        if latest["close"] > 0 and trs:
            atr14_pct = round((fmean(trs) / latest["close"]) * 100.0, 2)

    return {
        "bars": enriched,
        "has_ohlc": has_ohlc,
        "has_volume": has_volume,
        "total_input_bars": n,
        "summary": {
            "as_of_date": latest["date"],
            "latest_close": latest["close"],
            "ma20": latest["ma20"],
            "ma50": latest["ma50"],
            "ma150": latest["ma150"],
            "ma200": latest["ma200"],
            "vol_ma50": latest["vol_ma50"],
            "latest_vol_ratio": latest["vol_ratio"],
            "period_high": round(period_high, 4),
            "period_low": round(period_low, 4),
            "atr14_pct": atr14_pct,
        },
    }


def calculate_position_sizing_plan(
    *,
    account_capital: float,
    risk_budget_pct: float,
    entry_price: float,
    stop_price: float,
    market: str = "US",
    target_price: Optional[float] = None,
    profile: str = ExecutionProfile.STANDARD_INSTITUTIONAL.value,
) -> Dict[str, Any]:
    """按单笔最大亏损上限、账户可用本金与交易所最小手数规则核算实盘建仓股数与盈亏比."""
    if not math.isfinite(account_capital) or account_capital <= 0:
        raise ValueError("账户总资金必须为有限正数")
    if not math.isfinite(risk_budget_pct) or not (0.05 <= risk_budget_pct <= 20.0):
        raise ValueError("单笔最大风控回撤比例须在 0.05% ~ 20.0% 区间")
    if not math.isfinite(entry_price) or entry_price <= 0:
        raise ValueError("计划买入价格必须为有限正数")
    if not math.isfinite(stop_price) or stop_price < 0:
        raise ValueError("止损价必须为有限非负数")

    mkt = (market or "US").strip().upper()
    is_jp = mkt == "JP"
    curr_sym = "¥" if is_jp else "$"
    lot_size = 100 if is_jp else 1

    unit_risk = entry_price - stop_price
    max_risk_budget = account_capital * (risk_budget_pct / 100.0)
    effective_target = (
        float(target_price)
        if (target_price is not None and math.isfinite(target_price) and target_price > entry_price)
        else round(entry_price + max(unit_risk, 0.0) * (6.0 if "Aggressive" in profile else 3.0), 2)
    )

    if unit_risk <= 1e-6:
        return {
            "market": mkt,
            "currency_symbol": curr_sym,
            "lot_size": lot_size,
            "account_capital": round(account_capital, 2),
            "risk_budget_pct": round(risk_budget_pct, 2),
            "max_risk_amount": round(max_risk_budget, 2),
            "entry_price": round(entry_price, 2),
            "stop_price": round(stop_price, 2),
            "target_price": round(effective_target, 2),
            "shares": 0,
            "lots": 0,
            "position_value": 0.0,
            "position_weight_pct": 0.0,
            "actual_risk_amount": 0.0,
            "actual_risk_pct": 0.0,
            "stop_distance_pct": 0.0,
            "reward_risk_ratio": 0.0,
            "expected_profit_amount": 0.0,
            "is_executable": False,
            "blocked_reason": "止损价必须严格低于计划买入价，方可控制单笔下行风险。",
            "tranches": [],
        }

    raw_by_risk = int(math.floor(max_risk_budget / unit_risk))
    raw_by_cash = int(math.floor(account_capital / entry_price))
    capped_raw = min(raw_by_risk, raw_by_cash)
    lots = capped_raw // lot_size
    shares = lots * lot_size

    blocked_reason: Optional[str] = None
    if shares <= 0:
        min_lot_cost = entry_price * lot_size
        min_lot_risk = unit_risk * lot_size
        if is_jp:
            blocked_reason = (
                f"按当前 {risk_budget_pct:.2f}% 风险预算 ({curr_sym}{max_risk_budget:,.0f}) 或账户本金，"
                f"不足东证最小交易单位 1 手 (100 股需市值 {curr_sym}{min_lot_cost:,.0f}，止损风险敞口 {curr_sym}{min_lot_risk:,.0f})。"
            )
        else:
            blocked_reason = (
                f"风险预算 {curr_sym}{max_risk_budget:,.2f} 不足以承担单股风险 {curr_sym}{unit_risk:,.2f}，"
                "建议放宽止损距离评估或适度提高单笔风险预算。"
            )

    pos_val = round(shares * entry_price, 2)
    pos_weight = round((pos_val / account_capital) * 100.0, 2) if shares > 0 else 0.0
    actual_risk = round(shares * unit_risk, 2)
    actual_risk_pct = round((actual_risk / account_capital) * 100.0, 3) if shares > 0 else 0.0
    stop_dist_pct = round((unit_risk / entry_price) * 100.0, 2)
    reward_per_share = max(0.0, effective_target - entry_price)
    rr_ratio = round(reward_per_share / unit_risk, 2) if unit_risk > 0 else 0.0
    expected_profit = round(shares * reward_per_share, 2)

    tranches: List[Dict[str, Any]] = []
    if shares > 0:
        if lots >= 3 or (not is_jp and shares >= 3):
            units = lots if is_jp else shares
            u1 = max(1, round(units * 0.50))
            u2 = max(1, round(units * 0.30))
            u3 = max(0, units - u1 - u2)
            s1, s2, s3 = u1 * lot_size, u2 * lot_size, u3 * lot_size
            tranches = [
                {"stage": "首仓突破试探 (50%)", "trigger_price": round(entry_price, 2), "shares": s1},
                {"stage": "确认脱离成本 (+3%)", "trigger_price": round(entry_price * 1.03, 2), "shares": s2},
            ]
            if s3 > 0:
                tranches.append({"stage": "主升锁仓加码 (+6%)", "trigger_price": round(entry_price * 1.06, 2), "shares": s3})
        else:
            tranches = [{"stage": "单笔轻仓试探 (100%)", "trigger_price": round(entry_price, 2), "shares": shares}]

    return {
        "market": mkt,
        "currency_symbol": curr_sym,
        "lot_size": lot_size,
        "account_capital": round(account_capital, 2),
        "risk_budget_pct": round(risk_budget_pct, 2),
        "max_risk_amount": round(max_risk_budget, 2),
        "entry_price": round(entry_price, 2),
        "stop_price": round(stop_price, 2),
        "target_price": round(effective_target, 2),
        "shares": shares,
        "lots": lots,
        "position_value": pos_val,
        "position_weight_pct": pos_weight,
        "actual_risk_amount": actual_risk,
        "actual_risk_pct": actual_risk_pct,
        "stop_distance_pct": stop_dist_pct,
        "reward_risk_ratio": rr_ratio,
        "expected_profit_amount": expected_profit,
        "is_executable": shares > 0,
        "blocked_reason": blocked_reason,
        "tranches": tranches,
    }


def build_trading_execution_plan(
    *,
    ticker: str,
    market: str,
    bars: Sequence[Dict[str, Any]],
    current_price: Optional[float] = None,
    sepa_record: Optional[Dict[str, Any]] = None,
    account_capital: Optional[float] = None,
    risk_budget_pct: float = 1.0,
) -> Dict[str, Any]:
    """统一合成 SEPA 8 项趋势模板核验、Chandelier 22 日移动止盈与双风格仓位方案."""
    mkt = (market or "US").strip().upper()
    curr_sym = "¥" if mkt == "JP" else "$"
    default_cap = 10_000_000.0 if mkt == "JP" else 100_000.0
    cap = float(account_capital) if (account_capital and math.isfinite(account_capital) and account_capital > 0) else default_cap

    tech = build_technical_series_with_mas(bars, max_bars=250)
    enriched = tech["bars"]
    if not enriched:
        return {
            "status": "INSUFFICIENT_BARS",
            "ticker": ticker,
            "market": mkt,
            "currency_symbol": curr_sym,
            "note": "缺少历史 OHLCV 日线，无法合成技术趋势检查与交易执行边界。",
        }

    closes = [b["close"] for b in enriched]
    highs = [b["high"] for b in enriched]
    lows = [b["low"] for b in enriched]
    vols = [b["volume"] for b in enriched]
    as_of_date = enriched[-1]["date"]

    p_now = (
        float(current_price)
        if (current_price is not None and math.isfinite(current_price) and current_price > 0)
        else float(closes[-1])
    )
    ma50 = float(tech["summary"].get("ma50") or fmean(closes[-min(len(closes), 50):]))
    ma150 = float(tech["summary"].get("ma150") or fmean(closes[-min(len(closes), 150):]))
    ma200 = float(tech["summary"].get("ma200") or ma150)

    # 精确回推 20 个交易日前的 MA200 (若样本>=220则取全量均线，否则平滑对比)
    ma200_prev = ma200
    if len(enriched) >= 21 and enriched[-21].get("ma200"):
        ma200_prev = float(enriched[-21]["ma200"])
    elif len(closes) >= 200:
        ma200_prev = float(fmean(closes[:-20][-200:]))
    elif len(closes) >= 60:
        ma200_prev = float(fmean(closes[:-20]))

    look_52w = enriched[-min(len(enriched), 250):]
    high_52w = max(b["high"] for b in look_52w)
    low_52w = min(b["low"] for b in look_52w)

    piv_cand = _safe_pos_float((sepa_record or {}).get("pivot_price")) or max(b["high"] for b in enriched[-min(len(enriched), 60):])
    rs_rank = float((sepa_record or {}).get("rs_rank") or (78.0 if p_now > ma50 > ma150 else 55.0))

    raw_contractions = (sepa_record or {}).get("contractions")
    if isinstance(raw_contractions, list) and raw_contractions:
        pct_contractions = [float(c.get("drop_pct", 0.0)) for c in raw_contractions if isinstance(c, dict)]
    else:
        pct_contractions = [float(c.get("drop_pct", 0.0)) for c in extract_vcp_contractions(enriched)]
    if not pct_contractions:
        pull_pct = ((high_52w - p_now) / max(0.01, high_52w)) * 100.0
        pct_contractions = [round(max(2.0, min(35.0, pull_pct or 8.0)), 1)]

    avg_vol_50d = float(tech["summary"].get("vol_ma50") or (fmean([v for v in vols if v > 0]) if any(v > 0 for v in vols) else 1_000_000.0))
    cur_vol = vols[-1] if vols[-1] > 0 else avg_vol_50d * 0.8
    recent_vols = [v for v in vols[-20:] if v > 0]
    dryup_min = min(recent_vols) if recent_vols else cur_vol

    facts = SepaInputFacts(
        ticker=ticker,
        val_current_price=p_now,
        val_ma_50=ma50,
        val_ma_150=ma150,
        val_ma_200=ma200,
        val_ma_200_20d_ago=ma200_prev,
        val_low_52w=low_52w,
        val_high_52w=high_52w,
        num_rs_rank=rs_rank,
        val_pivot_price=piv_cand,
        pct_recent_contractions=pct_contractions,
        days_base_duration=min(84, max(14, len(enriched[-60:]))),
        num_current_volume=cur_vol,
        num_avg_volume_50d=max(1.0, avg_vol_50d),
        num_dryup_volume_min=max(1.0, dryup_min),
        market=mkt,
        currency_symbol=curr_sym,
    )

    sepa_engine = SepaBuySignalEngine(SepaAdaptiveParams())
    std_res = sepa_engine.evaluate_buy_signal(facts, profile=ExecutionProfile.STANDARD_INSTITUTIONAL, raw_bars=enriched)
    agg_res = sepa_engine.evaluate_buy_signal(facts, profile=ExecutionProfile.AGGRESSIVE_SMALL_CAP, raw_bars=enriched)

    chandelier: Optional[Dict[str, Any]] = None
    if len(enriched) >= 22 and tech["has_ohlc"]:
        try:
            ce = ForensicsAndTrailingExitEngine(chandelier_period=22, chandelier_atr_mult=3.0).compute_chandelier_exit(
                ticker=ticker,
                as_of_date=as_of_date,
                high_series=highs,
                low_series=lows,
                close_series=closes,
            )
            chandelier = ce.to_dict()
        except Exception:
            chandelier = None

    b_std = std_res.price_boundaries
    b_agg = agg_res.price_boundaries

    inst_sizing = calculate_position_sizing_plan(
        account_capital=cap,
        risk_budget_pct=risk_budget_pct,
        entry_price=min(max(p_now, b_std.val_pivot_price), b_std.val_extended_limit_price)
        if b_std.is_within_buy_range else b_std.val_pivot_price,
        stop_price=b_std.val_stop_loss_price,
        market=mkt,
        target_price=b_std.val_target_profit_price,
        profile=ExecutionProfile.STANDARD_INSTITUTIONAL.value,
    )
    agg_sizing = calculate_position_sizing_plan(
        account_capital=cap,
        risk_budget_pct=risk_budget_pct,
        entry_price=b_agg.val_pivot_price,
        stop_price=b_agg.val_stop_loss_price,
        market=mkt,
        target_price=b_agg.val_target_profit_price,
        profile=ExecutionProfile.AGGRESSIVE_SMALL_CAP.value,
    )

    checks_list = [
        {
            "key": k,
            "label": TREND_CRITERIA_LABELS_ZH.get(k, k),
            "passed": bool(v),
        }
        for k, v in std_res.trend_criteria_checks.items()
    ]
    passed_count = sum(1 for item in checks_list if item["passed"])

    return {
        "status": "READY",
        "ticker": ticker,
        "market": mkt,
        "currency_symbol": curr_sym,
        "as_of_date": as_of_date,
        "bars_used": len(enriched),
        "has_full_ohlcv": tech["has_ohlc"] and tech["has_volume"],
        "trend_stage": std_res.status_trend_stage,
        "trend_stage_zh": std_res.status_trend_stage_zh,
        "trend_template_passed": std_res.is_trend_template_passed,
        "trend_passed_count": passed_count,
        "trend_total_count": len(checks_list),
        "trend_criteria_checks": checks_list,
        "vcp_status": std_res.status_vcp_contraction,
        "vcp_status_zh": std_res.status_vcp_contraction_zh,
        "vcp_footprint": std_res.technical_footprint_code,
        "rs_rank": round(rs_rank, 1),
        "is_volume_dryup_confirmed": std_res.is_volume_dryup_confirmed,
        "is_breakout_volume_confirmed": std_res.is_breakout_volume_confirmed,
        "buy_signal": std_res.status_buy_signal,
        "buy_signal_zh": std_res.status_buy_signal_zh,
        "directive_zh": std_res.directive_action_zh,
        "narrative_zh": std_res.narrative_zh,
        "price_levels": {
            "current_price": round(p_now, 2),
            "pivot_price": b_std.val_pivot_price,
            "extended_limit_price": b_std.val_extended_limit_price,
            "hard_stop_loss_price": b_std.val_stop_loss_price,
            "recommended_stop_price": b_std.val_recommended_stop_price,
            "aggressive_stop_price": b_agg.val_stop_loss_price,
            "breakeven_trigger_price": b_std.val_breakeven_trigger_price,
            "target_profit_price": b_std.val_target_profit_price,
            "aggressive_target_price": b_agg.val_target_profit_price,
            "chandelier_stop_price": chandelier["ratchet_stop_price"] if chandelier else None,
            "current_to_pivot_pct": b_std.pct_current_to_pivot,
            "is_within_buy_range": b_std.is_within_buy_range,
            "ma20": round(float(tech["summary"]["ma20"]), 2) if tech["summary"].get("ma20") else None,
            "ma50": round(ma50, 2),
            "ma150": round(ma150, 2),
            "ma200": round(ma200, 2),
            "high_52w": round(high_52w, 2),
            "low_52w": round(low_52w, 2),
        },
        "chandelier_exit": chandelier,
        "default_sizing": {
            "institutional": inst_sizing,
            "aggressive": agg_sizing,
            "small_cap_pyramid": agg_res.small_cap_plan.to_dict() if agg_res.small_cap_plan else None,
        },
    }
