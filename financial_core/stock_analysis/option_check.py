# -*- coding: utf-8 -*-
"""核算一张期权合约：用户给出合约条款与每股权利金，结合事实包回答——
盈亏平衡价在哪、权利金里含多大的波动（与过去一年的实际波动对照）、到期前有哪些验证点与其他事件、
到期时股价落在现价与三种情景价各赚亏多少；另给出不含涨跌方向判断的机会。

只做核算与机会计算，不给买卖建议。美股个股期权按美式（到期前可随时行权）定价，其余市场按欧式。
定价的唯一实现在 engines/american_option_tree_engine.py（美式二叉树、欧式解析式）；机会的模型与“回到合理价要多久”相同。
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from ..engines.american_option_tree_engine import AmericanOptionTreeEngine, AmericanOptionTreeInput
from .calendar import events_before
from .contracts import FactPack, FactState, OptionContract
from .event_moves import implied_event_move, summarize as summarize_event_moves, trading_days_between, typical_two_days
from .models import finish_beyond_chance, reach_chance, realized_volatility, solve_increasing
from .readings import (NO_SCHEDULE_NOTE, about_chance, chance_text, pace_wording, percent, recent_report_parts, report_schedule,
                       valuation_doubts)
from .rules import RuleBook

KIND_LABELS = {"call": "认购", "put": "认沽"}
CURRENCY_SYMBOLS = {"USD": "$", "JPY": "¥"}
_ENGINE = AmericanOptionTreeEngine()

CHANCE_NOTE = ("机会按没有涨跌方向的随机波动计算，只说明波动够不够大；"
               "系统还没有历史样本核对这些机会准不准，只作参考")
SCENARIO_NOTE = "情景价是公司长期价值的测算，不是到期那天的股价预测；股价何时向情景价靠拢，要看验证点前后的事实"
DOUBTS_TITLE = "估值可信度低，情景赚亏先当参考"
NO_DIVIDEND_NOTE = "没有可用的每股股息记录，按不分红计算；若这家公司分红，认购反推出的波动会偏低、认沽会偏高"


def _pace_note(conv: dict) -> str:
    """“到期前碰到中性情景价”分快慢的说明，名称取自规则表。"""
    pulled, unpulled, _ = pace_wording(conv)
    note = "“到期前碰到中性情景价”按回到合理价的几种快慢各算一行"
    if pulled:
        note += f"：{pulled}假设股价被拉向中性情景价，速度是假设、还没有历史样本核对"
    return note + (f"；“{unpulled}”一行与其余各行一样没有涨跌方向" if unpulled else "")


class OptionCheckError(ValueError):
    """合约条款无法核算（到期日超出范围、没有股价等）；信息是给用户看的中文原因。"""


def option_price(is_call: bool, spot: float, strike: float, years: float, rate: float, dividend_yield: float,
                 volatility: float, american: bool, steps: int) -> float:
    """按给定波动率算一张合约的每股理论价：美式用二叉树（含提前行权），欧式直接用解析式，不建树。"""
    if not american:
        return AmericanOptionTreeEngine.price_european_black_scholes(spot, strike, years, rate, dividend_yield, volatility, is_call)
    return _ENGINE.price_crr_tree(AmericanOptionTreeInput(
        spot_price=spot, strike_price=strike, time_to_expiry_years=years, risk_free_rate=rate,
        implied_vol=volatility, dividend_yield=dividend_yield, is_call=is_call, steps=steps))["american_price"]


def _money(value: float, currency: str) -> str:
    return f"{CURRENCY_SYMBOLS.get(currency, '')}{value:,.2f}"


def _dividend(pack: FactPack, spot: float, today: date, cfg: dict) -> Tuple[float, List[str]]:
    """年股息率与说明。按最近一季的每股股息 × 4 折算常规股息（不含特别股息，能看到减派）；没有季度记录时用最近一个财年。

    最近一个财年报的数字与按季折算相差超过 dividend_mismatch_ratio 倍时，照常按季折算，
    另把财年口径与它对应的股息率写出来请用户核对，不静默二选一。
    """
    d = pack.dividend
    if d.state is FactState.MISSING:
        return 0.0, [NO_DIVIDEND_NOTE]
    if d.quarter_per_share is not None:
        per_share, end = d.quarter_per_share * 4, d.quarter_end
        basis = f"最近一季（截至 {end}）每股 {d.quarter_per_share:g} 的 4 倍"
    else:
        per_share, end = d.year_per_share, d.year_end
        basis = f"截至 {end} 的财年每股 {per_share:g}（没有季度记录）"
    age = (today - date.fromisoformat(end[:10])).days
    if age > cfg["dividend_stale_days"]:
        return 0.0, [f"最近一次每股股息记录截至 {end[:10]}，距今 {age} 天，按已停止分红计算"]
    q = per_share / spot
    if q > cfg["dividend_yield_max"]:
        raise OptionCheckError(f"按股价 {spot:g} 与{basis}折算，年股息率约 {percent(q, 0)}，高得不正常；"
                               "股价或股息记录有误，无法核算，请核对股价")
    notes = [f"股息按{basis}折算，年股息率约 {percent(q, 2)}（常规股息，不含特别股息）" if per_share > 0
             else f"{basis}，按不分红计算"]
    if d.split_note:
        notes.append(d.split_note)
    if d.quarter_per_share is not None and d.year_per_share is not None:
        small, large = sorted((per_share, d.year_per_share))
        if large > small * cfg["dividend_mismatch_ratio"]:
            notes.append(f"截至 {d.year_end} 的财年报的每股股息是 {d.year_per_share:g}（按它算年股息率约 "
                         f"{percent(d.year_per_share / spot, 2)}），与按季折算差得多：可能含特别股息、期间有减派或拆股，"
                         "或公司报的是每季派息额；请以公司公告的派息为准")
    return q, notes


def _implied_volatility(price_at, premium: float, exercise_value: Optional[float], currency: str,
                        cfg: dict) -> Tuple[Optional[float], str]:
    """从权利金反推波动；反推不出时给出原因（多半是权利金与股价不是同一时刻，或输入有误）。

    exercise_value 只对美式给出：美式随时能行权，权利金不会低于立即行权的价值。欧式不能提前行权，
    深度价内时合理价本来就可能低于立即行权的价值，下限交给紧随其后的理论下限（按最低波动定价）把关。
    """
    low, high = cfg["volatility_bounds"]
    if exercise_value is not None and premium < exercise_value:
        return None, f"权利金低于立即行权的价值 {_money(exercise_value, currency)}，反推不出波动；请核对权利金和股价是不是同一时刻的"
    floor, ceiling = price_at(low), price_at(high)
    if premium < floor:
        return None, f"权利金低于这张合约的理论下限 {_money(floor, currency)}，反推不出波动；请核对输入"
    if premium > ceiling:
        return None, f"权利金高于波动 {percent(high, 0)} 时的理论价 {_money(ceiling, currency)}，反推不出波动；请核对输入"
    return solve_increasing(price_at, premium, low, high, cfg["volatility_tolerance"]), ""


def _earnings_room(pack: FactPack, rules: RuleBook, implied: Optional[float], today: date, expiry: str,
                   days: int, reports: int) -> Optional[Dict[str, Any]]:
    """到期前有财报时：权利金给每次财报那两天留了多大的涨跌，对照过去几次财报前后两天的实际涨跌。
    没有财报、没有权利金里的波动、或过去完整的样本不够时为空（不显示这一段）。"""
    if not reports or not implied:
        return None
    summary = summarize_event_moves(pack, rules)
    if summary is None or summary.daily_now is None or len(summary.moves) < int(rules.event_moves["min_events"]):
        return None
    trading = trading_days_between(pack.identity.market, today, date.fromisoformat(expiry))
    room = implied_event_move(implied, days, trading, summary.daily_now, reports)
    past = f"过去 {len(summary.recent)} 次财报前后两天平均涨跌 {percent(summary.average)}"
    if room is None or room <= typical_two_days(summary.daily_now):
        text = (f"权利金里的波动不比现在的平时波动（两天约 {percent(typical_two_days(summary.daily_now))}）高，"
                f"等于没给到期前的财报额外留涨跌；{past}")
    else:
        ratio = room / summary.average if summary.average > 0 else math.inf  # 过去几次前后两天收盘价没变时，留多少都算偏大
        compare = "差不多" if 0.8 <= ratio <= 1.25 else ("偏大" if ratio > 1 else "偏小")
        text = f"权利金给每次财报那两天留的涨跌约 {percent(room)}，{past}，留得{compare}"
    return {"text": text, "room": room, "average": summary.average, "recent": len(summary.recent), "reports": reports,
            "daily_now": summary.daily_now, "trading_days": trading,
            "note": ("留的涨跌＝权利金里含的总波动，扣掉按现在平时波动算的其余交易日，余下的平摊到每次财报那两天，"
                     "折算成不分方向的平均涨跌幅；只是对照，不代表这次会涨跌这么多。详见“财报前后的涨跌”")}


def check_option(pack: FactPack, contract: OptionContract, rules: RuleBook) -> Dict[str, Any]:
    """一张合约的核算结果（页面直接显示；数值由前端统一格式化）。"""
    cfg, conv = rules.option_check, rules.convergence
    currency, is_call = pack.identity.currency, contract.kind == "call"
    today = date.fromisoformat(pack.generated_at[:10])
    days = (date.fromisoformat(contract.expiry) - today).days
    if not 1 <= days <= cfg["max_days"]:
        raise OptionCheckError(f"到期日要在 {today.isoformat()} 之后、{cfg['max_days']} 天以内")
    if contract.spot is not None:
        spot, spot_label = contract.spot, "你填写的股价"
    elif pack.quote.price is not None:
        spot, spot_label = pack.quote.price, pack.quote.label or "系统行情"
    else:
        raise OptionCheckError("系统里没有这只股票的行情，请填写看到权利金时的股价")

    strike, premium, years = contract.strike, contract.premium, days / 365.0
    notes: List[str] = [CHANCE_NOTE]
    if contract.spot is None:
        notes.append(f"股价用的是{spot_label}；权利金若是之后盘中看到的，两者时点不一致，反推出的波动会有偏差，"
                     "可在“看到权利金时的股价”里填当时的股价")
    rate = pack.risk_free.value
    if rate is None:
        rate = 0.0
        notes.append("缺无风险利率，按 0 计算")
    else:
        notes.append(f"利率用 10 年期国债收益率 {percent(rate, 2)}（{pack.risk_free.as_of or '日期不详'}）代替同期限利率，"
                     "一年内到期的合约受影响很小")
    dividend_yield, dividend_notes = _dividend(pack, spot, today, cfg)
    notes += dividend_notes
    american = pack.identity.market == "US"
    model = "美式期权（到期前可随时行权），二叉树定价" if american else "欧式期权（只在到期日行权），解析式定价"
    if american:
        notes.append("金额都按每股计；美股一张合约通常对应 100 股")

    intrinsic = max(0.0, spot - strike) if is_call else max(0.0, strike - spot)
    breakeven = strike + premium if is_call else strike - premium
    implied, implied_note = _implied_volatility(
        lambda v: option_price(is_call, spot, strike, years, rate, dividend_yield, v, american, int(cfg["tree_steps"])),
        premium, intrinsic if american else None, currency, cfg)
    window = int(conv["volatility_window"])
    historical = realized_volatility([b.close for b in pack.bars.bars], window, rules.thresholds["trading_days_per_year"])

    # 机会：同一情形分别按权利金里的波动、过去一年的波动计算，两列对照
    side = "高于" if is_call else "低于"
    situations = [(f"到期时股价{side}盈亏平衡价 {_money(breakeven, currency)}",
                   lambda v: finish_beyond_chance(spot, breakeven, v, days, is_call)),
                  (f"到期时股价{side}行权价 {_money(strike, currency)}（合约有内在价值）",
                   lambda v: finish_beyond_chance(spot, strike, v, days, is_call))]
    val = pack.valuation
    has_scenarios = val.state is not FactState.MISSING and None not in (val.low, val.base, val.high)
    if has_scenarios:
        # 到期前碰到中性情景价：按“回到合理价要多久”的几种快慢各算一行（乐观、悲观的速度是假设）
        situations += [(f"到期前碰到中性情景价 {_money(val.base, currency)}（{p['label']}：{p['assumption']}）",
                        lambda v, half=p["half_life_days"]: reach_chance(spot, val.base, v, days, half))
                       for p in conv["paces"]]
    chances = []
    for label, fn in situations:
        by_implied, by_history = (fn(implied) if implied else None), (fn(historical) if historical else None)
        chances.append({"label": label, "implied": by_implied, "historical": by_history,
                        "implied_text": chance_text(by_implied) if by_implied is not None else None,
                        "historical_text": chance_text(by_history) if by_history is not None else None})

    # 验证点只算今天及以后、到期日之前的；推算日已过的（应已发布、可能刚发布）照样列出，但不算进去
    schedule = report_schedule(pack.reports, today, conv)
    upcoming = [e for e in schedule if e["status"] == "upcoming"]
    checkpoints = [e for e in upcoming if e["date"] <= contract.expiry]
    next_after = next((e for e in upcoming if e["date"] > contract.expiry), None)
    if not schedule:
        dates_note = NO_SCHEDULE_NOTE
    elif checkpoints:
        dates_note = ""
    else:
        dates_note = "到期前没有财报" + (f"；到期后第一次是{next_after['label']}，约 {next_after['date']}" if next_after else "")

    # 到期前的其他事件（解禁、指数调整、议息、数据公布等），各自链接到知识卡片
    events = events_before(pack, contract.expiry)
    earnings = _earnings_room(pack, rules, implied, today, contract.expiry, days, len(checkpoints))

    def payoff(price: float) -> float:
        return (max(0.0, price - strike) if is_call else max(0.0, strike - price)) - premium

    scenarios = [{"label": "股价不变（现价）", "price": spot}]
    doubts: List[str] = []
    if has_scenarios:
        scenarios += [{"label": "保守情景价", "price": val.low}, {"label": "中性情景价", "price": val.base},
                      {"label": "乐观情景价", "price": val.high}]
        doubts = valuation_doubts(pack, spot, today, schedule, conv)
        notes += [SCENARIO_NOTE, _pace_note(conv)]
    scenarios = [{**s, "payoff": payoff(s["price"]), "multiple": payoff(s["price"]) / premium} for s in scenarios]

    move = breakeven / spot - 1.0
    parts = [f"盈亏平衡价 {_money(breakeven, currency)}，" + (
        f"股价要{'涨' if move > 0 else '跌'} {percent(abs(move))}" if (move > 0) == is_call and move != 0 else "现价已越过盈亏平衡价")]
    if implied:
        parts.append(f"权利金里含的波动约 {percent(implied, 0)}" + (f"，过去一年实际约 {percent(historical, 0)}" if historical else ""))
    parts += recent_report_parts(schedule)
    if checkpoints:
        parts.append(f"到期前有 {len(checkpoints)} 次财报（" + "、".join(f"{c['label']}约 {c['date']}" for c in checkpoints) + "）")
    elif next_after:
        parts.append(f"到期前没有财报，下一次是{next_after['label']}，约 {next_after['date']}")
    if earnings:
        parts.append(earnings["text"])
    if events["company"] or events["market"]:
        parts.append("到期前还有" + "、".join([f"{e['label']} {e['date']}" for e in events["company"]]
                                         + [f"{m['label']} {len(m['dates'])} 次" for m in events["market"]]))
    basis, vol = ("权利金里的波动", implied) if implied else ("过去一年的波动", historical)
    if vol:
        first = chances[0][("implied" if implied else "historical")]
        parts.append(f"到期时{side}盈亏平衡价的机会{about_chance(first)}（按{basis}）")

    return {
        "summary": "；".join(parts),
        "contract": {"kind": contract.kind, "kind_label": KIND_LABELS[contract.kind], "strike": strike,
                     "expiry": contract.expiry, "premium": premium, "days": days},
        "spot": {"price": spot, "label": spot_label, "user_given": contract.spot is not None},
        "breakeven": {"price": breakeven, "move": move, "note": f"股价要{side}它才赚"},
        "intrinsic": intrinsic, "time_value": max(0.0, premium - intrinsic),
        "volatility": {"implied": implied, "implied_note": implied_note, "historical": historical, "window": window},
        "model": model, "chances": chances,
        "report_dates": [e for e in schedule if e["status"] != "upcoming"] + checkpoints, "dates_note": dates_note,
        "events": events, "earnings_moves": earnings,
        "scenarios": scenarios, "doubts": doubts, "doubts_title": DOUBTS_TITLE, "notes": notes,
    }
