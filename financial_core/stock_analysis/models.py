# -*- coding: utf-8 -*-
"""个股分析主干自带的纯数学模型：只吃数字，不认识事实包与规则表。

1. 报表操纵风险筛查（贝尼什模型，八个分项）
   出处：Messod D. Beneish, "The Detection of Earnings Manipulation",
   Financial Analysts Journal, 1999, 55(5)。系数、分项定义与警戒线均按原文。
2. 已实现波动率：最近若干个交易日对数收益的样本标准差，折算成年化。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import stdev
from typing import Mapping, Optional, Sequence, Tuple

BENEISH_INTERCEPT = -4.84
BENEISH_WARNING_LINE = -1.78
# (分项代号, 中文名, 系数, 中性值)：分项等于中性值表示“两期没有变化”
BENEISH_PARTS: Tuple[Tuple[str, str, float, float], ...] = (
    ("dsri", "应收账款相对收入的变化", 0.920, 1.0),
    ("gmi", "毛利率的变化", 0.528, 1.0),
    ("aqi", "资产质量的变化", 0.404, 1.0),
    ("sgi", "收入增长", 0.892, 1.0),
    ("depi", "折旧率的变化", 0.115, 1.0),
    ("sgai", "销售与管理费用率的变化", -0.172, 1.0),
    ("tata", "利润中没有现金支撑的部分", 4.679, 0.0),
    ("lvgi", "杠杆的变化", -0.327, 1.0),
)


@dataclass(frozen=True)
class BeneishResult:
    score: Optional[float]            # 无法计算时为 None
    parts: Mapping[str, float]        # 八个分项的数值
    undefined: Tuple[str, ...]        # 分母不是正数、算不出来的比率（中文说明）

    def largest_push(self) -> str:
        """把分数推高最多的分项中文名。"""
        return max(BENEISH_PARTS, key=lambda p: p[2] * (self.parts[p[0]] - p[3]))[1]


def beneish_m_score(cur: Mapping[str, float], prev: Mapping[str, float]) -> BeneishResult:
    """按原文定义计算八个分项与总分。

    cur 需要：revenue, cost_of_revenue, accounts_receivable, current_assets, ppe_net, total_assets,
              depreciation, sga_expense, long_term_debt, current_liabilities, net_income, operating_cash_flow
    prev 需要：前九项加 long_term_debt 与 current_liabilities（不需要利润与现金流）。
    任何一个比率的分母不是正数时不给分数，由 undefined 说明是哪一个。
    """
    def asset_quality(d: Mapping[str, float]) -> float:
        # 流动资产与固定资产以外的资产占总资产的比例
        return 1.0 - (d["current_assets"] + d["ppe_net"]) / d["total_assets"]

    def ratios(d: Mapping[str, float]) -> dict:
        return {
            "应收账款占收入的比例": d["accounts_receivable"] / d["revenue"],
            "毛利率": (d["revenue"] - d["cost_of_revenue"]) / d["revenue"],
            "固定资产以外的长期资产占比": asset_quality(d),
            "折旧率": d["depreciation"] / (d["depreciation"] + d["ppe_net"]),
            "销售与管理费用率": d["sga_expense"] / d["revenue"],
            "负债率": (d["long_term_debt"] + d["current_liabilities"]) / d["total_assets"],
        }

    base_bad = [f"{period}{name}" for period, d in (("本期", cur), ("上一期", prev))
                for name, key in (("营业收入", "revenue"), ("总资产", "total_assets")) if d[key] <= 0]
    if base_bad or cur["depreciation"] + cur["ppe_net"] <= 0 or prev["depreciation"] + prev["ppe_net"] <= 0:
        return BeneishResult(None, {}, tuple(base_bad) or ("折旧与固定资产合计",))
    now, before = ratios(cur), ratios(prev)
    # 作为分母的六个比率：分子在本期的四项看上一期，分子在上一期的两项看本期
    denominators = {
        "上一期应收账款占收入的比例": before["应收账款占收入的比例"], "本期毛利率": now["毛利率"],
        "上一期固定资产以外的长期资产占比": before["固定资产以外的长期资产占比"], "本期折旧率": now["折旧率"],
        "上一期销售与管理费用率": before["销售与管理费用率"], "上一期负债率": before["负债率"],
    }
    undefined = tuple(name for name, value in denominators.items() if value <= 0)
    if undefined:
        return BeneishResult(None, {}, undefined)
    parts = {
        "dsri": now["应收账款占收入的比例"] / before["应收账款占收入的比例"],
        "gmi": before["毛利率"] / now["毛利率"],
        "aqi": now["固定资产以外的长期资产占比"] / before["固定资产以外的长期资产占比"],
        "sgi": cur["revenue"] / prev["revenue"],
        "depi": before["折旧率"] / now["折旧率"],
        "sgai": now["销售与管理费用率"] / before["销售与管理费用率"],
        "tata": (cur["net_income"] - cur["operating_cash_flow"]) / cur["total_assets"],
        "lvgi": now["负债率"] / before["负债率"],
    }
    score = BENEISH_INTERCEPT + sum(weight * parts[key] for key, _, weight, _ in BENEISH_PARTS)
    return BeneishResult(score, parts, ())


def realized_volatility(closes: Sequence[float], window: int, days_per_year: float) -> Optional[float]:
    """最近 window 个交易日对数收益的年化波动率；日线不够返回 None。"""
    if len(closes) < window + 1:
        return None
    tail = closes[-(window + 1):]
    returns = [math.log(tail[i] / tail[i - 1]) for i in range(1, len(tail))]
    return stdev(returns) * math.sqrt(days_per_year)
