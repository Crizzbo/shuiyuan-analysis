# -*- coding: utf-8 -*-
"""个股分析主干自带的纯数学模型：只吃数字，不认识事实包与规则表。

已实现波动率：最近若干个交易日对数收益的样本标准差，折算成年化。
报表操纵风险筛查（贝尼什模型）的唯一实现在 engines/forensics_and_trailing_exit_engine.py。
"""

from __future__ import annotations

import math
from statistics import stdev
from typing import Optional, Sequence


def realized_volatility(closes: Sequence[float], window: int, days_per_year: float) -> Optional[float]:
    """最近 window 个交易日对数收益的年化波动率；日线不够返回 None。"""
    if len(closes) < window + 1:
        return None
    tail = closes[-(window + 1):]
    returns = [math.log(tail[i] / tail[i - 1]) for i in range(1, len(tail))]
    return stdev(returns) * math.sqrt(days_per_year)
