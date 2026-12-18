# -*- coding: utf-8 -*-
"""核算一张期权合约：用户给出合约条款与每股权利金，结合事实包回答——
盈亏平衡价在哪、权利金里含多大的波动（与过去一年的实际波动对照）、到期前有哪些验证点、
到期时股价落在现价与三种情景价各赚亏多少；另给出不含涨跌方向判断的机会。

只做核算与机会计算，不给买卖建议。美股个股期权按美式（到期前可随时行权）定价，其余市场按欧式。
定价与提前行权的唯一实现在 engines/american_option_tree_engine.py；机会的模型与“回到合理价要多久”相同。
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from ..engines.american_option_tree_engine import AmericanOptionTreeEngine, AmericanOptionTreeInput
from .contracts import FactPack, FactState, OptionContract
from .models import finish_beyond_chance, realized_volatility, solve_increasing, touch_chance
from .readings import chance_text, percent, report_schedule, valuation_doubts
from .rules import RuleBook

KIND_LABELS = {"call": "认购", "put": "认沽"}
CURRENCY_SYMBOLS = {"USD": "$", "JPY": "¥"}
_ENGINE = AmericanOptionTreeEngine()

CHANCE_NOTE = ("机会按没有涨跌方向的随机波动计算，只说明波动够不够大；"
               "系统还没有历史样本核对这些机会准不准，只作参考")
SCENARIO_NOTE = "情景价是公司长期价值的测算，不是到期那天的股价预测；股价何时向情景价靠拢，要看验证点前后的事实"


class OptionCheckError(ValueError):
    """合约条款无法核算（到期日超出范围、没有股价等）；信息是给用户看的中文原因。"""


def option_price(is_call: bool, spot: float, strike: float, years: float, rate: float, dividend_yield: float,
                 volatility: float, american: bool, steps: int) -> float:
    """按给定波动率算一张合约的每股理论价：美式用二叉树（含提前行权），欧式用解析解。"""
    out = _ENGINE.price_crr_tree(AmericanOptionTreeInput(
        spot_price=spot, strike_price=strike, time_to_expiry_years=years, risk_free_rate=rate,
        implied_vol=volatility, dividend_yield=dividend_yield, is_call=is_call, steps=steps))
    return out["american_price"] if american else out["european_price"]


def _money(value: float, currency: str) -> str:
    return f"{CURRENCY_SYMBOLS.get(currency, '')}{value:,.2f}"


def _dividend(pack: FactPack, spot: float, today: date, cfg: dict) -> Tuple[float, str]:
    """年股息率与说明：取最近一个完整财年的每股股息；没有记录或记录太旧时按不分红计算。"""
    d = pack.dividend
    if d.state is FactState.MISSING or d.per_share is None or not d.period_end:
        return 0.0, "没有可用的每股股息记录，按不分红计算；若这家公司分红，认购反推出的波动会偏低、认沽会偏高"
    age = (today - date.fromisoformat(d.period_end[:10])).days
    if age > cfg["dividend_stale_days"]:
        return 0.0, f"最近一次每股股息记录截至 {d.period_end[:10]}，距今 {age} 天，按已停止分红计算"
    if d.per_share <= 0:
        return 0.0, f"截至 {d.period_end[:10]} 的财年没有分红"
    q = d.per_share / spot
    return q, f"股息按截至 {d.period_end[:10]} 的财年每股 {d.per_share:g} 折算，年股息率约 {percent(q, 2)}"


def _implied_volatility(price_at, premium: float, intrinsic: float, currency: str, cfg: dict) -> Tuple[Optional[float], str]:
    """从权利金反推波动；反推不出时给出原因（多半是权利金与股价不是同一时刻，或输入有误）。"""
    low, high = cfg["volatility_bounds"]
    if premium < intrinsic:
        return None, f"权利金低于立即行权的价值 {_money(intrinsic, currency)}，反推不出波动；请核对权利金和股价是不是同一时刻的"
    floor, ceiling = price_at(low), price_at(high)
    if premium < floor:
        return None, f"权利金低于这张合约的理论下限 {_money(floor, currency)}，反推不出波动；请核对输入"
    if premium > ceiling:
        return None, f"权利金高于波动 {percent(high, 0)} 时的理论价 {_money(ceiling, currency)}，反推不出波动；请核对输入"
    return solve_increasing(price_at, premium, low, high, cfg["volatility_tolerance"]), ""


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
    dividend_yield, dividend_note = _dividend(pack, spot, today, cfg)
    notes.append(dividend_note)
    american = pack.identity.market == "US"
    model = "美式期权（到期前可随时行权），二叉树定价" if american else "欧式期权（只在到期日行权），解析式定价"
    if american:
        notes.append("金额都按每股计；美股一张合约通常对应 100 股")

    intrinsic = max(0.0, spot - strike) if is_call else max(0.0, strike - spot)
    breakeven = strike + premium if is_call else strike - premium
    implied, implied_note = _implied_volatility(
        lambda v: option_price(is_call, spot, strike, years, rate, dividend_yield, v, american, int(cfg["tree_steps"])),
        premium, intrinsic, currency, cfg)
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
        situations.append((f"到期前碰到中性情景价 {_money(val.base, currency)}", lambda v: touch_chance(spot, val.base, v, days)))
    chances = [{"label": label, "implied": fn(implied) if implied else None, "historical": fn(historical) if historical else None}
               for label, fn in situations]

    overdue, upcoming = report_schedule(pack.reports, today, conv)
    checkpoints = [c for c in upcoming if c["date"] <= contract.expiry]
    next_after = next((c for c in upcoming if c["date"] > contract.expiry), None)

    def payoff(price: float) -> float:
        return (max(0.0, price - strike) if is_call else max(0.0, strike - price)) - premium

    scenarios = [{"label": "股价不变（现价）", "price": spot}]
    doubts: List[str] = []
    if has_scenarios:
        scenarios += [{"label": "保守情景价", "price": val.low}, {"label": "中性情景价", "price": val.base},
                      {"label": "乐观情景价", "price": val.high}]
        doubts = valuation_doubts(pack, spot, today, overdue, conv)
        notes.append(SCENARIO_NOTE)
    scenarios = [{**s, "payoff": payoff(s["price"]), "multiple": payoff(s["price"]) / premium} for s in scenarios]

    move = breakeven / spot - 1.0
    parts = [f"盈亏平衡价 {_money(breakeven, currency)}，" + (
        f"股价要{'涨' if move > 0 else '跌'} {percent(abs(move))}" if (move > 0) == is_call and move != 0 else "现价已越过盈亏平衡价")]
    if implied:
        parts.append(f"权利金里含的波动约 {percent(implied, 0)}" + (f"，过去一年实际约 {percent(historical, 0)}" if historical else ""))
    if checkpoints:
        parts.append(f"到期前有 {len(checkpoints)} 次财报（" + "、".join(f"{c['label']}约 {c['date']}" for c in checkpoints) + "）")
    elif next_after:
        parts.append(f"到期前没有财报，下一次是{next_after['label']}，约 {next_after['date']}")
    basis, vol = ("权利金里的波动", implied) if implied else ("过去一年的波动", historical)
    if vol:
        first = chances[0][("implied" if implied else "historical")]
        parts.append(f"到期时{side}盈亏平衡价的机会{'' if first < 0.005 else '约 '}{chance_text(first)}（按{basis}）")

    return {
        "summary": "；".join(parts),
        "contract": {"kind": contract.kind, "kind_label": KIND_LABELS[contract.kind], "strike": strike,
                     "expiry": contract.expiry, "premium": premium, "days": days},
        "spot": {"price": spot, "label": spot_label, "user_given": contract.spot is not None},
        "breakeven": {"price": breakeven, "move": move},
        "intrinsic": intrinsic, "time_value": max(0.0, premium - intrinsic),
        "volatility": {"implied": implied, "implied_note": implied_note, "historical": historical, "window": window},
        "model": model, "chances": chances,
        "checkpoints": checkpoints, "overdue": overdue, "next_after_expiry": next_after,
        "scenarios": scenarios, "doubts": doubts, "notes": notes,
    }
