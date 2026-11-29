# -*- coding: utf-8 -*-
"""水源投研系统「分析理念与实战效果」四阶段验证引擎.

覆盖四大实证维度（严格使用项目内 10 年 PIT 无幸存者偏差数据与真实预测账本）：
1. 阶段一：核心理念「双共振」消融实验 (FULL_QUANTAMENTAL vs MOMENTUM_SEPA / MOAT_VALUE / VAR_TAIL_RISK)
2. 阶段二：预测账本事后对账与分层单调性 / Rank IC 检验 (predictions_ledger.sqlite3)
3. 阶段三：宏观牛熊体制切片与风控门禁开关对照 (Guards ON vs OFF / Stop-Loss ON vs OFF)
4. 阶段四：反模式与失败案例归因审计 (Top 亏损交易与平仓原因拆解)
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from financial_core.engines.dynamic_universe_screener import DynamicUniverseScreener
from scripts.run_dynamic_point_in_time_backtest import run_dynamic_point_in_time_backtest


def _spearman_rank_ic(xs: List[float], ys: List[float]) -> Optional[float]:
    """计算两组序列的 Spearman 秩相关系数（无外部 scipy 依赖）."""
    n = len(xs)
    if n < 3 or len(ys) != n:
        return None

    def _ranks(vals: List[float]) -> List[float]:
        indexed = sorted(enumerate(vals), key=lambda t: t[1])
        ranks = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
                j += 1
            avg_rank = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                ranks[indexed[k][0]] = avg_rank
            i = j + 1
        return ranks

    rx = _ranks(xs)
    ry = _ranks(ys)
    mx = sum(rx) / n
    my = sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den_x = math.sqrt(sum((a - mx) ** 2 for a in rx))
    den_y = math.sqrt(sum((b - my) ** 2 for b in ry))
    if den_x <= 0 or den_y <= 0:
        return None
    return round(num / (den_x * den_y), 4)


def run_phase1_ablation(
    *,
    top_k: int = 3,
    max_position_pct: float = 0.30,
) -> Dict[str, Any]:
    """阶段一：四类策略模型 10 年 PIT 消融回测对照."""
    models = ["FULL_QUANTAMENTAL", "MOMENTUM_SEPA", "MOAT_VALUE", "VAR_TAIL_RISK"]
    results: Dict[str, Any] = {}
    full_snapshots = []
    full_trades = []
    moat_trades = []

    for model in models:
        screener = DynamicUniverseScreener(strategy_model=model, min_lookback_bars=200)
        metrics, snaps, trades, _ = run_dynamic_point_in_time_backtest(
            initial_capital=100_000.0,
            top_k=top_k,
            max_position_pct=max_position_pct,
            min_cash_pct=0.05,
            commission_bps=10.0,
            slippage_bps=10.0,
            stop_loss_pct=-0.07,
            trailing_stop_pct=0.20,
            screener=screener,
            verbose=False,
        )
        calmar = (
            round(metrics.annualized_return_cagr / abs(metrics.max_drawdown), 3)
            if metrics.max_drawdown < 0
            else 0.0
        )
        bench_ret_pct = round(float(snaps[-1].benchmark_cumulative_return) * 100.0, 2) if snaps else 0.0
        results[model] = {
            "final_equity": round(metrics.final_equity, 2),
            "cagr_pct": round(metrics.annualized_return_cagr * 100.0, 2),
            "cumulative_return_pct": round(metrics.cumulative_return * 100.0, 2),
            "benchmark_return_pct": bench_ret_pct,
            "alpha_pct": round(metrics.alpha * 100.0, 2),
            "max_drawdown_pct": round(metrics.max_drawdown * 100.0, 2),
            "sharpe": round(metrics.sharpe_ratio, 3),
            "sortino": round(metrics.sortino_ratio, 3),
            "calmar": calmar,
            "win_rate_pct": round(metrics.win_rate * 100.0, 2),
            "profit_factor": round(metrics.profit_factor, 3),
            "total_trades": metrics.total_trades,
        }
        if model == "FULL_QUANTAMENTAL":
            full_snapshots = snaps
            full_trades = trades
        elif model == "MOAT_VALUE":
            moat_trades = trades

    return {
        "models": results,
        "_full_snapshots": full_snapshots,
        "_full_trades": full_trades,
        "_moat_trades": moat_trades,
    }


def _classify_rating_bucket(rating: str) -> str:
    r = (rating or "").strip()
    if r == "GOLDEN_STRIKE_ZONE":
        return "1_GOLDEN_STRIKE_ZONE (定量双共振)"
    if r == "NEUTRAL_HOLD":
        return "2_NEUTRAL_HOLD (定量中性观察)"
    if r == "PREMIUM_OVERVALUED":
        return "3_PREMIUM_OVERVALUED (定量估值透支)"
    if "Strong Buy" in r or "Top Pick" in r or "强力买入" in r or "强烈推荐" in r:
        return "4_SUBJECTIVE_STRONG_BUY_LEGACY (旧主观强推)"
    if "Outperform" in r or "Accumulate" in r or "增持" in r or "吸纳" in r:
        return "5_SUBJECTIVE_OUTPERFORM_LEGACY (旧主观增持)"
    return "6_OTHER"


def run_phase2_ledger_calibration(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """阶段二：基于 predictions_ledger.sqlite3 检验事后收益单调性、Rank IC 与走廊命中率."""
    target_db = db_path or (ROOT / "data/ledger/predictions_ledger.sqlite3")
    if not target_db.exists():
        return {"available": False, "reason": "predictions_ledger.sqlite3 not found"}

    with sqlite3.connect(str(target_db)) as conn:
        rows = conn.execute(
            """
            SELECT p.prediction_id, p.ticker, p.rating, p.baseline_price,
                   p.pessimistic_floor, p.neutral_fair_value, p.optimistic_target,
                   o.current_price, o.benchmark_return_pct
            FROM predictions p
            JOIN outcomes o ON p.prediction_id = o.prediction_id
            WHERE p.baseline_price > 0 AND o.current_price > 0
            """
        ).fetchall()

    mos_list: List[float] = []
    excess_list: List[float] = []
    corridor_total = 0
    corridor_hits = 0
    buckets: Dict[str, List[Tuple[float, float]]] = {}

    for _, _, rating, base_px, floor_px, fair_px, opt_px, cur_px, bench_ret in rows:
        stock_ret = ((float(cur_px) - float(base_px)) / float(base_px)) * 100.0
        bench_r = float(bench_ret or 0.0)
        excess_r = stock_ret - bench_r

        if fair_px and float(fair_px) > 0:
            mos = ((float(fair_px) - float(base_px)) / float(fair_px)) * 100.0
            mos_list.append(mos)
            excess_list.append(excess_r)

        if floor_px and opt_px and float(opt_px) >= float(floor_px) > 0:
            corridor_total += 1
            if float(floor_px) <= float(cur_px) <= float(opt_px):
                corridor_hits += 1

        bkey = _classify_rating_bucket(str(rating))
        buckets.setdefault(bkey, []).append((stock_ret, excess_r))

    bucket_stats: Dict[str, Any] = {}
    for bkey in sorted(buckets.keys()):
        items = buckets[bkey]
        cnt = len(items)
        avg_ret = sum(x[0] for x in items) / cnt
        avg_exc = sum(x[1] for x in items) / cnt
        win_rate = sum(1 for x in items if x[0] > 0) / cnt * 100.0
        beat_bench = sum(1 for x in items if x[1] > 0) / cnt * 100.0
        bucket_stats[bkey] = {
            "count": cnt,
            "avg_return_pct": round(avg_ret, 2),
            "avg_excess_vs_benchmark_pct": round(avg_exc, 2),
            "positive_return_rate_pct": round(win_rate, 2),
            "beat_benchmark_rate_pct": round(beat_bench, 2),
        }

    return {
        "available": True,
        "matched_outcomes_count": len(rows),
        "mos_vs_excess_rank_ic": _spearman_rank_ic(mos_list, excess_list),
        "corridor_hit_rate_pct": round((corridor_hits / corridor_total) * 100.0, 2) if corridor_total else None,
        "corridor_evaluated_count": corridor_total,
        "rating_buckets": bucket_stats,
    }


def run_phase3_regime_and_guards(full_snapshots: List[Any]) -> Dict[str, Any]:
    """阶段三：宏观体制切片（牛市 vs 基准回撤>=10%承压期）与风控门禁开关对照."""
    # 3A. 体制切片：按 SPY 当日自高点回撤 >= 10% 划分承压期 vs 常态趋势期
    bench_peak = 0.0
    regime_stats = {"BULL_OR_NORMAL": [], "STRESS_BENCH_DD_GE_10PCT": []}
    for snap in full_snapshots:
        bp = float(snap.benchmark_price or 0.0)
        if bp > bench_peak:
            bench_peak = bp
        bench_dd = ((bp - bench_peak) / bench_peak) if bench_peak > 0 else 0.0
        key = "STRESS_BENCH_DD_GE_10PCT" if bench_dd <= -0.10 else "BULL_OR_NORMAL"
        regime_stats[key].append(float(snap.daily_return or 0.0))

    regime_summary: Dict[str, Any] = {}
    for k, rets in regime_stats.items():
        if not rets:
            regime_summary[k] = {"days": 0, "ann_return_pct": 0.0, "ann_vol_pct": 0.0}
            continue
        mean_r = sum(rets) / len(rets)
        var_r = sum((r - mean_r) ** 2 for r in rets) / max(1, len(rets) - 1)
        regime_summary[k] = {
            "days": len(rets),
            "ann_return_pct": round(mean_r * 252.0 * 100.0, 2),
            "ann_vol_pct": round(math.sqrt(var_r) * math.sqrt(252.0) * 100.0, 2),
        }

    # 3B. 风控门禁开关对照（关闭四项风控门禁 / 关闭 7% 硬止损）
    guard_variants = {
        "ALL_GUARDS_AND_STOP_ON": (True, -0.07),
        "ALL_GATES_OFF_STOP_ON": (False, -0.07),
        "ALL_GUARDS_ON_NO_HARD_STOP": (True, -0.99),
    }
    guard_results: Dict[str, Any] = {}
    for label, (gates_on, stop_pct) in guard_variants.items():
        screener = DynamicUniverseScreener(
            strategy_model="FULL_QUANTAMENTAL",
            min_lookback_bars=200,
            enable_liquidity_gate=gates_on,
            enable_credit_gate=gates_on,
            enable_forensics_gate=gates_on,
            enable_kalman_filter=gates_on,
        )
        m, _, _, _ = run_dynamic_point_in_time_backtest(
            initial_capital=100_000.0,
            top_k=3,
            max_position_pct=0.30,
            min_cash_pct=0.05,
            commission_bps=10.0,
            slippage_bps=10.0,
            stop_loss_pct=stop_pct,
            trailing_stop_pct=0.20,
            screener=screener,
            verbose=False,
        )
        guard_results[label] = {
            "cagr_pct": round(m.annualized_return_cagr * 100.0, 2),
            "max_drawdown_pct": round(m.max_drawdown * 100.0, 2),
            "sharpe": round(m.sharpe_ratio, 3),
            "win_rate_pct": round(m.win_rate * 100.0, 2),
            "total_trades": m.total_trades,
        }

    return {"regime_slicing": regime_summary, "guard_ablation": guard_results}


def run_phase4_failure_audit(full_trades: List[Any], moat_trades: List[Any]) -> Dict[str, Any]:
    """阶段四：最大亏损交易与平仓原因拆解（识别反模式与风控减损效应）."""
    def _summarize(trades: List[Any]) -> Dict[str, Any]:
        by_reason: Dict[str, Dict[str, Any]] = {}
        losses = []
        for tr in trades:
            reason = str(tr.exit_reason or "UNKNOWN")
            rec = by_reason.setdefault(reason, {"count": 0, "net_pnl": 0.0})
            rec["count"] += 1
            rec["net_pnl"] = round(rec["net_pnl"] + float(tr.net_pnl), 2)
            if float(tr.net_pnl) < 0:
                losses.append({
                    "symbol": tr.symbol,
                    "entry_date": tr.entry_date,
                    "exit_date": tr.exit_date,
                    "return_pct": round(float(tr.return_pct) * 100.0, 2),
                    "net_pnl": round(float(tr.net_pnl), 2),
                    "exit_reason": reason,
                })
        losses.sort(key=lambda x: x["net_pnl"])
        return {
            "total_trades": len(trades),
            "losing_trades": len(losses),
            "exit_reason_breakdown": by_reason,
            "worst_5_losses": losses[:5],
        }

    return {
        "FULL_QUANTAMENTAL": _summarize(full_trades),
        "MOAT_VALUE": _summarize(moat_trades),
    }


def main() -> int:
    print("=" * 95)
    print("【水源投研系统 · 四阶段分析理念与实战效果实证评估 (pstack)】")
    print("=" * 95)

    p1_raw = run_phase1_ablation()
    p1 = p1_raw["models"]
    p2 = run_phase2_ledger_calibration()
    p3 = run_phase3_regime_and_guards(p1_raw["_full_snapshots"])
    p4 = run_phase4_failure_audit(p1_raw["_full_trades"], p1_raw["_moat_trades"])

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "phase1_dual_resonance_ablation": p1,
        "phase2_ledger_calibration": p2,
        "phase3_regime_and_guards": p3,
        "phase4_failure_audit": p4,
    }

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = ROOT / "reports/philosophy_verification" / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "verification_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n[阶段一] 10 年 PIT 消融对照:")
    for name, m in p1.items():
        print(
            f"  {name:18s} | CAGR={m['cagr_pct']:6.2f}% | Alpha={m['alpha_pct']:+6.2f}% | "
            f"MDD={m['max_drawdown_pct']:6.2f}% | Sharpe={m['sharpe']:.3f} | Calmar={m['calmar']:.3f} | Win={m['win_rate_pct']:.1f}%"
        )

    print("\n[阶段二] 预测账本事后对账:")
    print(f"  匹配样本={p2.get('matched_outcomes_count')} | MoS vs 超额收益 Rank IC={p2.get('mos_vs_excess_rank_ic')} | 走廊命中率={p2.get('corridor_hit_rate_pct')}%")
    for b, st in (p2.get("rating_buckets") or {}).items():
        print(f"  {b:42s} | n={st['count']:3d} | 均收益={st['avg_return_pct']:+6.2f}% | 超额={st['avg_excess_vs_benchmark_pct']:+6.2f}%")

    print("\n[阶段三] 体制切片与风控对照:")
    for reg, st in p3["regime_slicing"].items():
        print(f"  体制 {reg:26s} | 天数={st['days']:4d} | 年化收益={st['ann_return_pct']:+6.2f}% | 年化波动={st['ann_vol_pct']:.2f}%")
    for g, st in p3["guard_ablation"].items():
        print(f"  风控 {g:26s} | CAGR={st['cagr_pct']:6.2f}% | MDD={st['max_drawdown_pct']:6.2f}% | Sharpe={st['sharpe']:.3f}")

    print(f"\n完整实证底账已输出至: {(out_dir / 'verification_summary.json').relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
