# -*- coding: utf-8 -*-
"""个股分析主干自带的纯数学模型：只吃数字，不认识事实包与规则表。

已实现波动率：最近若干个交易日对数收益的样本标准差，折算成年化。
碰到目标价的机会：假设没有任何新消息，股价只按过去的波动幅度随机涨跌，若干天内至少碰到一次目标价的机会。
到期时越过某价位的机会：同一假设下，到期那天股价在某价位之上（或之下）的机会。
单调函数反解：期权价格随波动率单调上升，用二分法从权利金反推波动率。
报表操纵风险筛查（贝尼什模型）的唯一实现在 engines/forensics_and_trailing_exit_engine.py。
"""

from __future__ import annotations

import math
from statistics import NormalDist, stdev
from typing import Callable, Optional, Sequence


def realized_volatility(closes: Sequence[float], window: int, days_per_year: float) -> Optional[float]:
    """最近 window 个交易日对数收益的年化波动率；日线不够返回 None。"""
    if len(closes) < window + 1:
        return None
    tail = closes[-(window + 1):]
    returns = [math.log(tail[i] / tail[i - 1]) for i in range(1, len(tail))]
    return stdev(returns) * math.sqrt(days_per_year)


def touch_chance(price: float, target: float, annual_volatility: float, days: float) -> float:
    """days 个日历日内，股价至少碰到一次 target 的机会（0 到 1）。

    模型：对数股价是没有方向偏好的随机游走，年化波动率为 annual_volatility。
    碰到某个价位的机会按反射原理计算：机会 = 2 ×（1 − 标准正态分布在 z 处的累积值），
    z = 目标价与现价之比的对数绝对值 ÷（年化波动率 × 期限年数的平方根）。
    只反映“波动有多大”，不含任何涨跌方向的判断；调用方保证价格与波动率为正。
    """
    if target == price:
        return 1.0
    spread = annual_volatility * math.sqrt(days / 365.0)
    z = abs(math.log(target / price)) / spread
    return min(1.0, 2.0 * (1.0 - NormalDist().cdf(z)))


def finish_beyond_chance(price: float, level: float, annual_volatility: float, days: float, above: bool) -> float:
    """days 个日历日后（到期那天），股价高于 level（above 为 True）或低于 level 的机会（0 到 1）。

    与 touch_chance 同一个模型：对数股价没有方向偏好，到期时的对数涨跌服从均值为 0、
    标准差为“年化波动率 × 期限年数的平方根”的正态分布。调用方保证价格、价位与波动率为正。
    """
    spread = annual_volatility * math.sqrt(days / 365.0)
    beyond_above = 1.0 - NormalDist().cdf(math.log(level / price) / spread)
    return beyond_above if above else 1.0 - beyond_above


def solve_increasing(fn: Callable[[float], float], target: float, low: float, high: float, tolerance: float) -> float:
    """单调上升函数的反解：在 [low, high] 里找 x 使 fn(x) = target，误差小于 tolerance。

    调用方保证 fn(low) ≤ target ≤ fn(high)；二分法每步把区间减半，不依赖导数。
    """
    while high - low > tolerance:
        middle = (low + high) / 2.0
        if fn(middle) < target:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0

