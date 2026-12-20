# -*- coding: utf-8 -*-
"""财报前后两天通常涨跌多少，以及期权权利金给财报留了多大的涨跌。

事件日：事件日历登记表里登记过的例行业绩发布日（官方临时报告“经营业绩”一项的申报日，
业绩预告、预期修正等非例行发布另列、不算进去）；没登记的公司改用定期报告（10-Q、10-K 等）的申报日。
不少公司先发业绩、几天甚至几周后才提交定期报告，那时申报日前后不是业绩公布的那两天，统计会偏小——使用限制里写明。

窗口：申报日前一个交易日收盘 → 申报日后一个交易日收盘，共两个交易日；盘前、盘后公布都落在里面。
三根日线必须是连续的交易日（用交易所日历判断），中间有缺口、或跨过拆股生效日的窗口不算。

平时：每次窗口之前 baseline_days 个交易日的日涨跌（避开更早的事件窗口与缺口），
按同样两个交易日折算成“平时两天平均涨跌多少”。倍数＝事件两天的涨跌幅 ÷ 当时平时两天的平均涨跌幅，
用来跨年份比较（波动大的年份平时也大）。

期权核算：权利金里含的总波动（年化，按日历日计）乘以到期天数，是到期前的总波动；
减去现在的平时日波动乘以除财报两天以外的交易日数，余下的就是给每次财报那两天留的波动，
折算成平均涨跌幅，与过去几次实际的平均涨跌幅对照。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import fmean, stdev
from typing import Dict, List, Optional, Sequence, Set, Tuple

from ..engines.exchange_calendar_engine import ExchangeCalendarEngine
from .contracts import Bar, FactPack, FactState, InputUsed, Reading, Verdict
from .readings import _bars_caveat, computed, missing, percent, register
from .rules import ReadingRule, RuleBook

MEAN_ABS = math.sqrt(2 / math.pi)  # 正态分布涨跌幅的平均绝对值 ÷ 标准差
WINDOW_DAYS = 2                    # 事件窗口含几个交易日的涨跌
FILING_DATE_CAVEAT = ("这家公司还没登记业绩发布日，事件日用的是定期报告的申报日；先发业绩、几天后才申报的公司，"
                      "申报日前后不是业绩公布的那两天，这里的涨跌会偏小")
PAIR_DAYS = 45  # 业绩发布后这么多天内提交的定期报告，算作同一期（用来给发布日标上是哪一期）
RELEASE_LABEL = "业绩发布"  # 对应的定期报告还没收录时的写法
SAMPLE_CAVEAT = "次数少，平均数容易被一两次大涨大跌带偏；还没有用更多公司的样本核对"


@dataclass(frozen=True)
class EventMove:
    date: str        # 申报日
    label: str       # 哪一期，如“第二季报”
    move: float      # 两个交易日的涨跌幅（小数）
    typical: float   # 当时平时两天的平均涨跌幅（小数，不分方向）

    @property
    def multiple(self) -> float:
        return abs(self.move) / self.typical


@dataclass(frozen=True)
class EventMoveSummary:
    moves: Tuple[EventMove, ...]  # 全部有完整窗口的事件，旧的在前
    recent: Tuple[EventMove, ...]  # 统计用的最近几次
    average: float                # 最近几次两天涨跌幅的平均（不分方向）
    typical: float                # 最近几次当时平时两天的平均涨跌幅
    daily_now: Optional[float]    # 现在的平时日波动（标准差，按日）；算不出时为空
    bars_from: str                # 统计用的日线从哪天起
    sources: Tuple[str, ...]      # 日线来源
    by_release: bool              # 事件日是登记过的业绩发布日（否则是定期报告申报日）
    skipped: Tuple[str, ...]      # 落在日线范围内、但前后日线不全或之前的日线不够算“平时”而没算进去的事件日

    @property
    def multiple(self) -> float:
        return self.average / self.typical


def merged_bars(pack: FactPack) -> Tuple[List[Bar], Set[str], Tuple[str, ...]]:
    """多年日线（较早）与近一年日线（较新）合在一起；同一天两边都有时用近一年的。返回日线、拆股生效日、来源。"""
    by_day: Dict[str, Bar] = {}
    splits: Set[str] = set()
    sources = []
    for fact in (pack.history, pack.bars):
        if fact.state is FactState.MISSING or not fact.bars:
            continue
        by_day.update({b.date: b for b in fact.bars})
        splits.update(fact.splits)
        sources.append(fact.source)
    return [by_day[d] for d in sorted(by_day)], splits, tuple(s for s in sources if s)


def _daily_returns(bars: Sequence[Bar], splits: Set[str], market: str) -> List[Optional[float]]:
    """第 k 个位置是第 k 根日线相对前一根的对数涨跌；两根不是相邻交易日、跨拆股生效日或价格不为正时为空。"""
    out: List[Optional[float]] = [None]
    for prev, cur in zip(bars, bars[1:]):
        adjacent = ExchangeCalendarEngine.get_next_trading_day(market, prev.date).isoformat() == cur.date
        ok = adjacent and cur.date not in splits and prev.close > 0 and cur.close > 0
        out.append(math.log(cur.close / prev.close) if ok else None)
    return out


def _windows(bars: Sequence[Bar], returns: Sequence[Optional[float]], filed: Sequence[str]) -> List[int]:
    """申报日在日线里的位置；申报日前后两段涨跌都有效（相邻交易日、不跨拆股）才算完整窗口。"""
    index = {b.date: i for i, b in enumerate(bars)}
    return [index[d] for d in filed
            if d in index and 0 < index[d] < len(bars) - 1
            and returns[index[d]] is not None and returns[index[d] + 1] is not None]


def _baseline(returns: Sequence[Optional[float]], end: int, skip: Set[int], days: int) -> Optional[float]:
    """位置 end 之前（不含）最近 days 个有效、且不在事件窗口里的日涨跌的标准差；不够一半时为空。"""
    picked: List[float] = []
    k = end - 1
    while k > 0 and len(picked) < days:
        r = returns[k]
        if r is not None and k not in skip:
            picked.append(r)
        k -= 1
    return stdev(picked) if len(picked) >= max(2, days // 2) else None


def event_days(pack: FactPack, rules: RuleBook) -> Dict[str, str]:
    """事件日 → 哪一期。登记过业绩发布日的用发布日，按之后 PAIR_DAYS 天内最早提交的定期报告标期别；
    否则用定期报告申报日（同一天多份只记一次）。"""
    names = rules.convergence["fiscal_periods"]
    filings = sorted(pack.reports.items, key=lambda r: r.filed)
    if pack.releases.state is FactState.MISSING:
        out: Dict[str, str] = {}
        for r in filings:
            out.setdefault(r.filed, names.get(r.fiscal_period, r.form))
        return out
    out = {}
    for d in pack.releases.dates:
        limit = (date.fromisoformat(d) + timedelta(days=PAIR_DAYS)).isoformat()
        match = next((r for r in filings if d <= r.filed <= limit), None)
        out[d] = names.get(match.fiscal_period, match.form) if match else RELEASE_LABEL
    return out


def summarize(pack: FactPack, rules: RuleBook) -> Optional[EventMoveSummary]:
    """历次财报前后两天的涨跌；没有事件日或日线时为空，完整窗口不够时 moves 可能少于 min_events。"""
    cfg = rules.event_moves
    label_of = event_days(pack, rules)
    bars, splits, sources = merged_bars(pack)
    if not label_of or len(bars) < 3:
        return None
    market = pack.identity.market
    returns = _daily_returns(bars, splits, market)
    positions = _windows(bars, returns, sorted(label_of))
    in_window = {k for i in positions for k in (i, i + 1)}
    days = int(cfg["baseline_days"])
    moves: List[EventMove] = []
    for i in positions:
        sd = _baseline(returns, i, in_window, days)
        if sd is None or sd <= 0:
            continue
        move = bars[i + 1].close / bars[i - 1].close - 1.0
        moves.append(EventMove(bars[i].date, label_of[bars[i].date], move, typical_two_days(sd)))
    counted = {m.date for m in moves}
    skipped = tuple(d for d in sorted(label_of) if bars[0].date <= d <= bars[-1].date and d not in counted)
    recent = tuple(moves[-int(cfg["recent_events"]):])
    now = _baseline(returns, len(bars), in_window, days)
    by_release = pack.releases.state is not FactState.MISSING
    if not recent:
        return EventMoveSummary((), (), 0.0, 0.0, now, bars[0].date, sources, by_release, skipped)
    return EventMoveSummary(tuple(moves), recent, fmean(abs(m.move) for m in recent), fmean(m.typical for m in recent),
                            now, bars[0].date, sources, by_release, skipped)


def _skipped_caveat(summary: EventMoveSummary) -> str:
    if not summary.skipped:
        return ""
    years = sorted({d[:4] for d in summary.skipped})
    return (f"{len(summary.skipped)} 次事件（{'、'.join(years)} 年）前后的本地日线不全、或之前的日线不够算“平时”，没算进去；"
            "最近几次因此可能隔了一段")


def trading_days_between(market: str, start: date, end: date) -> int:
    """start 之后（不含）到 end（含）之间的交易日数。"""
    count, day = 0, start
    while True:
        day = ExchangeCalendarEngine.get_next_trading_day(market, day)
        if day > end:
            return count
        count += 1


def implied_event_move(implied: float, calendar_days: int, trading_days: int, daily_now: float, events: int) -> Optional[float]:
    """权利金给每次财报那两天留的平均涨跌幅（不分方向）。总波动连其余交易日的平时波动都不够时为空。"""
    total = implied ** 2 * calendar_days / 365.0
    ordinary = daily_now ** 2 * max(0, trading_days - WINDOW_DAYS * events)
    per_event = (total - ordinary) / events
    return math.sqrt(per_event) * MEAN_ABS if per_event > 0 else None


def typical_two_days(daily: float) -> float:
    """日波动（标准差）折算成两个交易日的平均涨跌幅（不分方向）。"""
    return daily * math.sqrt(WINDOW_DAYS) * MEAN_ABS


def _row(m: EventMove) -> dict:
    return {"date": m.date, "label": m.label, "move": m.move, "typical": m.typical, "multiple": m.multiple}


@register("earnings_moves")
def earnings_moves(pack: FactPack, rule: ReadingRule, rules: RuleBook) -> Reading:
    """最近几次财报前后两天平均涨跌多少，是当时平时两天的几倍。"""
    cfg = rules.event_moves
    summary = summarize(pack, rules)
    if summary is None:
        return missing(rule, ["历次定期财报申报日与日线"])
    if len(summary.moves) < int(cfg["min_events"]):
        return missing(rule, [f"至少 {cfg['min_events']} 次财报前后完整的日线（现有 {len(summary.moves)} 次）"],
                       explanation=f"统计用的日线从 {summary.bars_from} 起；申报日前后要有连续的交易日")
    recent = summary.recent
    ups = sum(1 for m in recent if m.move > 0)
    text = (f"最近 {len(recent)} 次财报前后两天平均涨跌 {percent(summary.average)}，"
            f"是当时平时两天（约 {percent(summary.typical)}）的 {summary.multiple:.1f} 倍；其中 {ups} 次涨、{len(recent) - ups} 次跌")
    biggest = max(recent, key=lambda m: abs(m.move))
    detail = {"event_moves": {
        "events": [_row(m) for m in reversed(summary.moves)], "recent": len(recent), "total": len(summary.moves),
        "average": summary.average, "typical": summary.typical, "multiple": summary.multiple,
        "biggest": _row(biggest), "bars_from": summary.bars_from,
    }}
    detail["event_moves"].update({"by_release": summary.by_release, "skipped": list(summary.skipped),
                                  "source_url": pack.releases.url if summary.by_release else ""})
    source = "；".join(summary.sources)
    day_name = "业绩发布日" if summary.by_release else "定期报告申报日"
    day_source = pack.releases.source if summary.by_release else pack.reports.source
    return computed(
        pack, rule, summary.average, Verdict.NONE, text, as_of=recent[-1].date, detail=detail,
        caveats=["" if summary.by_release else FILING_DATE_CAVEAT, _skipped_caveat(summary),
                 SAMPLE_CAVEAT if len(recent) < int(cfg["recent_events"]) else "", _bars_caveat(pack)],
        explanation=(f"两天涨跌＝{day_name}前一个交易日收盘到后一个交易日收盘的涨跌幅，盘前、盘后发布都落在里面；"
                     f"平时两天＝每次之前 {cfg['baseline_days']} 个交易日（避开更早的财报）的日波动折算成两天的平均涨跌幅；"
                     "倍数用来跨年份比较。期权核算会拿它对照权利金"
                     + (f"。业绩预告、预期修正等非例行发布（{pack.releases.off_cycle} 次）不算进去" if summary.by_release
                        and pack.releases.off_cycle else "")),
        inputs=[InputUsed(f"最近 {len(recent)} 次{day_name}", float(len(recent)), "count", recent[-1].date, day_source),
                InputUsed(f"前后日线完整的事件（日线 {summary.bars_from} 起）", float(len(summary.moves)), "count",
                          recent[-1].date, source)],
    )
