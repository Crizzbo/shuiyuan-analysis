"""市场校准的纯计算：贝塔向行业收缩、全市场隐含回报率反推。

1. 贝塔收缩（Vasicek 贝叶斯收缩）：单只股票一年日线回归出的贝塔噪声很大，
   按“个股估计的可信度”与“行业内真实差异”加权，向行业平均贝塔靠拢。
   个股估计越不确定（回归标准误越大），越靠近行业值。
2. 隐含回报率：已知全市场（成分股合计）的未来现金流预测与当前企业价值，
   求一个统一的折现率，使现金流现值之和恰好等于市场价格——即“市场整体正在要求的回报”。

本模块只做数学，不读文件、不依赖外层模块。
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class BetaEstimate:
    """单只股票的回归贝塔及其标准误（标准误衡量这个估计有多不确定）。"""

    raw: float
    standard_error: float
    observations: int


@dataclass(frozen=True)
class BetaPrior:
    """收缩目标：行业（或全市场）平均贝塔与行业内真实差异的方差。"""

    mean: float
    variance: float
    members: int
    scope: str  # "INDUSTRY" 或 "MARKET"
    # 行业成员有息负债/市值的中位数：行业平均贝塔是在这个负债水平下测出来的（2026-12-14.5 起用于重新加杠杆）
    debt_to_equity: Optional[float] = None


def ols_beta(asset_returns: Sequence[float], market_returns: Sequence[float]) -> Optional[BetaEstimate]:
    """普通最小二乘回归贝塔与标准误；样本不足 30 或大盘无波动时返回 None。"""
    n = len(asset_returns)
    if n != len(market_returns) or n < 30:
        return None
    mean_a = sum(asset_returns) / n
    mean_m = sum(market_returns) / n
    var_m = sum((m - mean_m) ** 2 for m in market_returns)
    if var_m <= 1e-12:
        return None
    cov = sum((a - mean_a) * (m - mean_m) for a, m in zip(asset_returns, market_returns))
    raw = cov / var_m
    alpha = mean_a - raw * mean_m
    residual_var = sum((a - alpha - raw * m) ** 2 for a, m in zip(asset_returns, market_returns)) / (n - 2)
    se = math.sqrt(residual_var / var_m)
    if not (math.isfinite(raw) and math.isfinite(se)):
        return None
    return BetaEstimate(raw=raw, standard_error=se, observations=n)


def shrink_beta(
    estimate: Optional[BetaEstimate], prior: BetaPrior, *, mean_reversion: float = 0.0, reversion_target: float = 1.0,
) -> Tuple[float, float]:
    """返回 (收缩后贝塔, 个股估计所占权重)。没有个股估计时完全取行业值（权重 0）。

    mean_reversion：收缩后再向 1 回归的比例（Blume 调整），处理“一年期行情结构”
    带来的系统性偏离——这种偏离整个行业一起发生，行业收缩消除不了。
    reversion_target：回归的目标，缺省 1；按本公司负债重新加杠杆时传入换算后的值。
    """
    if estimate is None:
        shrunk, weight = prior.mean, 0.0
    else:
        se2 = estimate.standard_error ** 2
        weight = prior.variance / (prior.variance + se2) if (prior.variance + se2) > 0 else 0.0
        shrunk = weight * estimate.raw + (1.0 - weight) * prior.mean
    return (1.0 - mean_reversion) * shrunk + mean_reversion * reversion_target, weight


def relever_beta(beta: float, *, from_debt_to_equity: float, to_debt_to_equity: float, tax_rate: float) -> float:
    """Hamada：把在 from 负债水平下测得的贝塔换算到 to 负债水平。

    βL = βU × (1 + (1 − 税率) × 有息负债/市值)；先按 from 去杠杆，再按 to 加杠杆。负债越重，股东承担的波动越大。
    """
    unlevered = beta / (1.0 + (1.0 - tax_rate) * max(0.0, from_debt_to_equity))
    return unlevered * (1.0 + (1.0 - tax_rate) * max(0.0, to_debt_to_equity))


def build_beta_priors(
    estimates_by_group: Dict[str, List[BetaEstimate]],
    *,
    min_members: int,
    market_mean: float,
    min_variance: float,
    debt_to_equity_by_group: Optional[Dict[str, List[float]]] = None,
) -> Tuple[Dict[str, BetaPrior], BetaPrior]:
    """由各行业成分股的回归贝塔得到行业收缩目标与全市场收缩目标。

    行业平均取中位数（抗极端值）；行业内真实差异 = 回归贝塔的离散程度扣除平均估计噪声，
    不低于 min_variance。成员不足 min_members 的行业不单独设目标，改用全市场目标。
    全市场目标的平均值固定为 market_mean（市场整体贝塔按定义为 1）。
    """

    def true_variance(items: List[BetaEstimate]) -> float:
        raws = [e.raw for e in items]
        mean = sum(raws) / len(raws)
        dispersion = sum((r - mean) ** 2 for r in raws) / max(1, len(raws) - 1)
        noise = sum(e.standard_error ** 2 for e in items) / len(items)
        return max(min_variance, dispersion - noise)

    de_by_group = debt_to_equity_by_group or {}
    everyone = [e for items in estimates_by_group.values() for e in items]
    market = BetaPrior(
        mean=market_mean,
        variance=true_variance(everyone) if len(everyone) >= 2 else min_variance,
        members=len(everyone),
        scope="MARKET",
    )
    priors = {
        group: BetaPrior(
            mean=median(e.raw for e in items), variance=true_variance(items), members=len(items), scope="INDUSTRY",
            debt_to_equity=median(de_by_group[group]) if de_by_group.get(group) else None,
        )
        for group, items in estimates_by_group.items()
        if len(items) >= min_members
    }
    return priors, market


@dataclass(frozen=True)
class CashFlowStream:
    """一家公司的预测期现金流、永续增速与当前企业价值（市值 + 净负债）。

    final_year_nopat 不为 None 时按个股估值同一规则设永续期再投资上限：终值现金流不高于
    末年税后营业利润 ×（1 − 永续增速 ÷ 新增投资回报率），新增投资回报率取当前试算折现率与
    return_on_capital（公司现有投入资本回报率，可为 None）中较高者。
    """

    cash_flows: Tuple[float, ...]
    terminal_growth: float
    enterprise_value: float
    final_year_nopat: Optional[float] = None
    return_on_capital: Optional[float] = None


def terminal_cash_flow(stream: CashFlowStream, rate: float) -> float:
    """终值所用现金流：末年现金流，设了再投资上限时取两者较低者（上限随折现率变化）。"""
    last = stream.cash_flows[-1]
    if stream.final_year_nopat is None or stream.final_year_nopat <= 0:
        return last
    ronic = rate if stream.return_on_capital is None else max(rate, stream.return_on_capital)
    return min(last, stream.final_year_nopat * (1.0 - stream.terminal_growth / ronic))


def present_value(stream: CashFlowStream, rate: float) -> float:
    """按统一折现率计算一家公司预测期现金流与终值的现值。"""
    pv = sum(cf / (1.0 + rate) ** (t + 1) for t, cf in enumerate(stream.cash_flows))
    last = terminal_cash_flow(stream, rate)
    terminal = last * (1.0 + stream.terminal_growth) / (rate - stream.terminal_growth)
    return pv + terminal / (1.0 + rate) ** len(stream.cash_flows)


def aggregate_value(streams: Iterable[CashFlowStream], rate: float) -> float:
    return sum(present_value(s, rate) for s in streams)


def solve_implied_return(streams: Sequence[CashFlowStream], *, lower: float, upper: float, tolerance: float = 1e-7) -> Optional[float]:
    """二分法求使“全部现金流现值之和 = 全部企业价值之和”的统一折现率。

    现值随折现率单调递减；若在 [lower, upper] 区间内无解（市场价格高于下限时的现值，
    或低于上限时的现值）返回 None，由调用方明示“无法反推”。
    lower 必须高于所有公司的永续增速。
    """
    if not streams or lower <= max(s.terminal_growth for s in streams):
        return None
    target = sum(s.enterprise_value for s in streams)
    if not (aggregate_value(streams, lower) >= target >= aggregate_value(streams, upper)):
        return None
    lo, hi = lower, upper
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if aggregate_value(streams, mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < tolerance:
            break
    return (lo + hi) / 2.0


@dataclass(frozen=True)
class CapitalLeg:
    """一家公司估值时资本成本用的权重口径：市值、有息负债（毛额）与税后债务成本。"""

    market_equity: float
    market_debt: float
    after_tax_cost_of_debt: float


def equity_return_from_enterprise_return(enterprise_return: float, legs: Sequence[CapitalLeg]) -> Optional[float]:
    """把反推出的“整家公司”回报换成股东要求的回报。

    反推解的是让预测自由现金流（属于股东和债权人）的现值等于企业价值的折现率，相当于市场整体的
    加权资本成本。个股估值的加权资本成本 = 市值权重 × 股东回报 + 负债权重 × 税后债务成本，
    所以按同一口径反过来求：股东回报 = (回报 × (市值 + 负债) − 负债 × 税后债务成本) ÷ 市值。
    市场整体贝塔按 1 计，股东回报减无风险利率即风险溢价。
    """
    equity = sum(leg.market_equity for leg in legs)
    if not legs or equity <= 0:
        return None
    capital = sum(leg.market_equity + leg.market_debt for leg in legs)
    debt_cost = sum(leg.market_debt * leg.after_tax_cost_of_debt for leg in legs)
    return (enterprise_return * capital - debt_cost) / equity


def enterprise_return_from_equity_return(equity_return: float, legs: Sequence[CapitalLeg]) -> Optional[float]:
    """反方向：给定股东回报，按同一组权重求整家公司的回报（用于按长期常规溢价折现全市场）。"""
    capital = sum(leg.market_equity + leg.market_debt for leg in legs)
    if not legs or capital <= 0:
        return None
    equity = sum(leg.market_equity for leg in legs)
    debt_cost = sum(leg.market_debt * leg.after_tax_cost_of_debt for leg in legs)
    return (equity_return * equity + debt_cost) / capital
