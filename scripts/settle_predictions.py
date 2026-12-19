# -*- coding: utf-8 -*-
"""预测账本到期对账：每条预测在第 N 个交易日（默认 20，约一个月）按日线归档对账一次。

对账内容：
- 到期收盘价与期间收益、同期大盘（美股标普 500 基金、日股东证指数基金）收益与超额收益；
- 期间最低、最高价是否跌破悲观底价、触及乐观靶心、碰到安全买入价；
- 到期价落在悲观底价与乐观靶心之间记为“命中区间”。
只对能追溯买入价出处的预测对账（入账时已核对过归档行情）；没有出处的旧记录保持原状并计数。
当日日报输入（data/briefings/<日期>/<市场>_briefing_input.json）注明“财报不是官方年报来源”的记录照常对账，
但复盘记录标为财报未核实（UNVERIFIED_FILING），复盘成绩不计入。
到期日附近没有成交价（停牌、退市）的不对账，保持在途。结果经账本写入，自动进入哈希链。
被旧的一日对账提前结案的有出处预测，到期时照常对账；提前写入的复盘记录保留、不计成绩。
由收盘后流水线调用；规则参数见 config/daily_briefing_params.json 的 settlement 与 benchmarks。
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Callable, Dict, List, NamedTuple, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_ingestion.core import project_path  # noqa: E402
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine  # noqa: E402
from financial_core.engines.prediction_contract import (  # noqa: E402
    REVIEW_LISTED_EXCLUSION, REVIEW_UNVERIFIED_FILING, SETTLEMENT_RULE_FIELD,
)
from financial_core.engines.retrospective_review_engine import ActualMarketOutcome  # noqa: E402

ARCHIVE_DB = PROJECT_ROOT / ".cache" / "terminal" / "queue.sqlite3"
BRIEFINGS_DIR = PROJECT_ROOT / "data" / "briefings"
REVIEW_EXCLUSIONS_PATH = PROJECT_ROOT / "config" / "ledger_review_exclusions.json"


def listed_exclusions(path: Path = REVIEW_EXCLUSIONS_PATH) -> Dict[str, str]:
    """预测编号 -> 不计成绩的原因（config/ledger_review_exclusions.json）。"""
    return json.loads(path.read_text(encoding="utf-8")).get("predictions", {}) if path.is_file() else {}
RULE_VERSION = "settlement.v1"
# 有出处、却只被旧的一日对账结过案的预测，到期时按本规则重新对账，改写一日对账写下的结果（原结果留在账本事件账里）
SUPERSEDE_REASON = "到期对账取代此前的一日对账结果"


class Bar(NamedTuple):
    day: str
    close: float
    high: float
    low: float


def archive_series_loader(db_path: Path = ARCHIVE_DB) -> Callable[[str, str], List[Bar]]:
    """从日线归档读取某只股票的日线（按日期升序）；带缓存，同一次对账内每只只读一次。"""
    cache: Dict[tuple, List[Bar]] = {}

    def load(market: str, code: str) -> List[Bar]:
        key = (market, code)
        if key not in cache:
            with sqlite3.connect(db_path) as conn:
                row = conn.execute("SELECT result FROM market_archive WHERE market=? AND symbol=?", (market, code)).fetchone()
            bars: Dict[str, Bar] = {}
            if row:
                try:
                    records = json.loads(project_path(json.loads(row[0])["result_path"]).read_bytes()).get("records", [])
                except (OSError, ValueError, KeyError):
                    records = []
                for r in records:
                    close = r.get("Close")
                    if not r.get("Date") or not isinstance(close, (int, float)) or close <= 0:
                        continue
                    day = str(r["Date"])[:10]
                    bars[day] = Bar(day, float(close), float(r.get("High") or close), float(r.get("Low") or close))
            cache[key] = [bars[d] for d in sorted(bars)]
        return cache[key]

    return load


def unverified_filing_loader(briefings_dir: Path = BRIEFINGS_DIR) -> Callable[[str, str], frozenset]:
    """(市场, 预测日期) -> 当日日报输入里注明财报不是官方来源的代码集合；没有日报输入时为空集。"""
    from scripts.daily_briefing_input import UNVERIFIED_FILING_REASON, resolve_briefing_input_path

    cache: Dict[tuple, frozenset] = {}

    def load(market: str, day: str) -> frozenset:
        key = (market, day)
        if key not in cache:
            path = resolve_briefing_input_path(Path(briefings_dir) / day / f"{market}_briefing_input.json")
            reasons = json.loads(path.read_text(encoding="utf-8"))["generation"]["card_exclusions"] if path.is_file() else {}
            cache[key] = frozenset(t for t, why in reasons.items() if str(why).startswith(UNVERIFIED_FILING_REASON))
        return cache[key]

    return load


def screening_origin_loader(briefings_dir: Path = BRIEFINGS_DIR) -> Callable[[str, str], frozenset]:
    """(市场, 预测日期) -> 当日日报输入里记为初筛入选（screening_valuations）的代码集合；复盘时单独统计。"""
    from scripts.daily_briefing_input import resolve_briefing_input_path

    cache: Dict[tuple, frozenset] = {}

    def load(market: str, day: str) -> frozenset:
        key = (market, day)
        if key not in cache:
            path = resolve_briefing_input_path(Path(briefings_dir) / day / f"{market}_briefing_input.json")
            rows = json.loads(path.read_text(encoding="utf-8")).get("screening_valuations") or [] if path.is_file() else []
            cache[key] = frozenset(str(r["ticker"]) for r in rows)
        return cache[key]

    return load


def maturity_day(market: str, prediction_date: str, horizon: int) -> str:
    day = date.fromisoformat(prediction_date)
    for _ in range(horizon):
        day = ExchangeCalendarEngine.get_next_trading_day(market, day)
    return day.isoformat()


def _last_on_or_before(bars: List[Bar], day: str) -> Optional[Bar]:
    hit = None
    for bar in bars:
        if bar.day > day:
            break
        hit = bar
    return hit


def settle_market(
    ledger: Any,
    market: str,
    *,
    series: Callable[[str, str], List[Bar]],
    params: Dict[str, Any],
    unverified: Callable[[str, str], frozenset],
    exclusions: Optional[Dict[str, str]] = None,
    origins: Optional[Callable[[str, str], frozenset]] = None,
) -> Dict[str, Any]:
    """对账该市场全部到期预测；返回各类数量与本次结案的明细。

    unverified 见 unverified_filing_loader；origins 见 screening_origin_loader（复盘记录标注来源：初筛入选或核心名单）。
    """
    from scripts.screening_intake import ORIGIN as SCREENING_ORIGIN

    origins = origins or (lambda _m, _d: frozenset())
    horizon = params["settlement"]["horizon_trading_days"]
    staleness = params["settlement"]["max_price_staleness_days"]
    bench_bars = series(market, params["benchmarks"][market])
    counts = {"settled": 0, "not_due": 0, "untraceable": 0, "no_price": 0, "unverified_filing": 0, "listed_exclusion": 0,
              "screening_settled": 0}
    exclusions = listed_exclusions() if exclusions is None else exclusions
    settled: List[Dict[str, Any]] = []
    if not bench_bars:
        return {"market": market, **counts, "reason": "对账基准没有日线", "settled_items": settled}
    last_day = bench_bars[-1].day

    for p in ledger.get_unsettled_predictions(market):
        if not p.baseline_source:
            counts["untraceable"] += 1
            continue
        due = maturity_day(market, p.prediction_date, horizon)
        if due > last_day:
            counts["not_due"] += 1
            continue
        bars = series(market, p.ticker)
        at_due = _last_on_or_before(bars, due)
        b0, b1 = _last_on_or_before(bench_bars, p.prediction_date), _last_on_or_before(bench_bars, due)
        path = [b for b in bars if p.prediction_date < b.day <= due]
        if (at_due is None or not path or b0 is None or b1 is None
                or (date.fromisoformat(due) - date.fromisoformat(at_due.day)).days > staleness):
            counts["no_price"] += 1
            continue
        low, high = min(b.low for b in path), max(b.high for b in path)
        realized = (at_due.close / p.baseline_price - 1.0) * 100
        bench = (b1.close / b0.close - 1.0) * 100
        if at_due.close < p.pessimistic_floor:
            corridor = "BELOW_FLOOR"
        elif at_due.close > p.optimistic_target:
            corridor = "ABOVE_TARGET"
        else:
            corridor = "WITHIN_CORRIDOR"
        prior = ledger.get_outcome(p.prediction_id)
        ledger.record_outcome(p.prediction_id, ActualMarketOutcome(
            outcome_date=due,
            current_price=at_due.close,
            quote_timestamp=f"{at_due.day} 收盘（日线归档）",
            benchmark_return_pct=round(bench, 2),
            realized_catalysts=[f"{horizon} 个交易日到期对账：期间最低 {low:g}、最高 {high:g}，到期收盘 {at_due.close:g}"],
        ), supersede_reason=SUPERSEDE_REASON if prior else None)
        review = {
            "prediction_id": p.prediction_id,
            "review_id": f"REV-{due}-{p.prediction_id}",
            "review_date": due,
            "realized_return_pct": round(realized, 2),
            "excess_alpha_pct": round(realized - bench, 2),
            "corridor_hit": corridor == "WITHIN_CORRIDOR",
            "corridor_status": corridor,
            "touched_floor": low <= p.pessimistic_floor,
            "touched_target": high >= p.optimistic_target,
            "touched_safe_entry": low <= p.safe_entry_trigger,
            "horizon_trading_days": horizon,
            "path_low": low,
            "path_high": high,
            SETTLEMENT_RULE_FIELD: RULE_VERSION,
            "cognitive_bias_audit": "",
            "bayesian_prior_shift": 0.0,
            "origin": SCREENING_ORIGIN if p.ticker in origins(market, p.prediction_date) else "CORE",
        }
        if review["origin"] == SCREENING_ORIGIN:
            counts["screening_settled"] += 1
        if p.ticker in unverified(market, p.prediction_date):
            review["data_quality"] = REVIEW_UNVERIFIED_FILING
            counts["unverified_filing"] += 1
        elif p.prediction_id in exclusions:
            review["data_quality"] = REVIEW_LISTED_EXCLUSION
            review["exclusion_reason"] = exclusions[p.prediction_id]
            counts["listed_exclusion"] += 1
        ledger.record_review(review)
        counts["settled"] += 1
        settled.append({"prediction_id": p.prediction_id, "ticker": p.ticker, "realized_return_pct": review["realized_return_pct"],
                        "excess_alpha_pct": review["excess_alpha_pct"], "corridor_status": corridor,
                        "data_quality": review.get("data_quality"), "origin": review["origin"]})

    integrity = ledger.verify_integrity()
    if not integrity.is_valid:
        raise RuntimeError(f"对账后账本校验失败: {integrity.error}")
    return {"market": market, **counts, "settled_items": settled}


def settlement_message(summary: Dict[str, Any]) -> str:
    text = f"到期对账 {summary['settled']} 条"
    if summary.get("screening_settled"):
        text += f"（其中初筛入选 {summary['screening_settled']} 条）"
    text += f"，在途 {summary['not_due']} 条"
    if summary.get("unverified_filing"):
        text += f"（其中财报未核实 {summary['unverified_filing']} 条，不计入复盘成绩）"
    if summary["no_price"]:
        text += f"，到期无成交价 {summary['no_price']} 条"
    if summary["untraceable"]:
        text += f"，无买入价出处的旧记录 {summary['untraceable']} 条未对账"
    return text
