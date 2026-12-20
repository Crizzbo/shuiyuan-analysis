"""历史规律路径：按同类公司之后的实际表现，给出预测期营收增速与现金转化率的逐年路径。

表来源：config/valuation_base_rates.json，由 scripts/calibrate_growth_base_rates.py 从 SEC 官方年报统计生成。
估值现金流 = 营收 × 税后营业利润率（保持当年水平）× 现金转化率；
折成现金流折现计算器需要的逐年现金流增速：(1 + 营收增速) × (本年转化率 ÷ 上年转化率) − 1。
三种情景取同一分布的不同分位：保守 25%、中性 50%、乐观 75%。
"""

from __future__ import annotations

from bisect import bisect_right
from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Union

BASE_RATES_PATH = Path(__file__).resolve().parents[2] / "config" / "valuation_base_rates.json"
SCENARIO_QUANTILE = {"conservative": "p25", "base": "p50", "optimistic": "p75"}
EXPLICIT_YEARS = 5  # 前 5 年用统计增速，之后直线过渡到永续增速（或 fade_end）


@lru_cache(maxsize=1)
def load_base_rates() -> Dict[str, Any]:
    table = json.loads(BASE_RATES_PATH.read_text(encoding="utf-8"))
    if not str(table.get("version") or "").strip():
        raise ValueError("历史规律表缺少版本号 version")
    return table


def base_rates_version() -> str:
    return load_base_rates()["version"]


def _interp(x: float, xs: Sequence[float], ys: Sequence[float]) -> float:
    """分段线性插值，超出两端取端点值。"""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect_right(xs, x)
    x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def _growth_at(trailing_cagr: float, quantile: str, operating_margin: Optional[float]) -> float:
    """之后 5 年营收增速的分位。给出营业利润率且表里有分档一节时，档内按近 3 年增速插值、档间按利润率插值
    （与 scripts/calibrate_growth_base_rates.py 的 predict_by_margin 同一算法）；否则用不分档的表。"""
    table = load_base_rates()
    section = table.get("revenue_growth_by_margin") if operating_margin is not None else None
    if not section:
        rows = table["revenue_growth"]["next_5y_cagr"]
        return _interp(trailing_cagr, [r["trailing"] for r in rows], [r[quantile] for r in rows])
    tiers = section["tiers"]
    values = [
        _interp(trailing_cagr, [r["trailing"] for r in t["next_5y_cagr"]], [r[quantile] for r in t["next_5y_cagr"]])
        for t in tiers
    ]
    return _interp(operating_margin, [t["margin"] for t in tiers], values)


def margin_tier_label(operating_margin: float) -> str:
    """营业利润率所在的档（低/中/高），边界见历史规律表 revenue_growth_by_margin.margin_edges。"""
    edges = (load_base_rates().get("revenue_growth_by_margin") or {}).get("margin_edges") or [0.10, 0.20]
    return ("低", "中", "高")[min(2, bisect_right(edges, operating_margin))]


def revenue_growth_path(
    trailing_cagr: float, quantile: Union[str, Mapping[str, float]], terminal_growth: float, horizon: int,
    operating_margin: Optional[float] = None, fade_end: Optional[float] = None, growth_shift: float = 0.0,
    fade_not_above_start: bool = False,
) -> List[float]:
    """第 1–5 年：同类公司之后 5 年实际营收增速的分位（在相邻分组间按近 3 年增速插值）；
    第 6 年起直线过渡，最后一年等于永续增速。quantile 可为单个分位，或 {分位: 权重} 的加权组合。
    operating_margin 给出时按营业利润率分档的表查（valuation_params.growth.revenue_growth_by_margin）。
    fade_end 给出时第 6–10 年改为直线过渡到 fade_end（valuation_params.growth.fade_end_over_terminal），永续期仍按永续增速。
    growth_shift：第 1–5 年增速整体下调的幅度（valuation_params.growth.own_trailing_growth，按公司自身近 3 年增速出发）。
    fade_not_above_start：fade_end 不高于第 1–5 年增速（但不低于永续增速），第 6–10 年不再比前五年快
    （valuation_params.growth.fade_end_not_above_explicit）。"""
    weights = {quantile: 1.0} if isinstance(quantile, str) else dict(quantile)
    g = sum(w * _growth_at(trailing_cagr, q, operating_margin) for q, w in weights.items()) / sum(weights.values()) - growth_shift
    explicit = min(EXPLICIT_YEARS, horizon)
    remaining = horizon - explicit
    target = terminal_growth if fade_end is None else fade_end
    if fade_not_above_start and fade_end is not None:
        target = max(terminal_growth, min(fade_end, g))
    return [g] * explicit + [g + (target - g) * k / remaining for k in range(1, remaining + 1)]


def conversion_path(start_conversion: float, quantile: str, horizon: int) -> List[float]:
    """第 1..horizon 年的现金转化率：从当年值出发，按同段公司之后各期间的分位逐年过渡，最后一个期间后保持。"""
    table = load_base_rates()["fcf_conversion"]
    lo, hi = table["start_clip"]
    lookup = min(hi, max(lo, start_conversion))
    paths = table["paths"]
    starts = [p["start"] for p in paths]
    targets = [_interp(lookup, starts, [p[quantile][j] for p in paths]) for j in range(len(table["block_mid_years"]))]
    times = [0.0, *table["block_mid_years"]]
    return [_interp(float(t), times, [start_conversion, *targets]) for t in range(1, horizon + 1)]


def cash_flow_growth_rates(revenue_growth: Sequence[float], conversions: Optional[Sequence[float]], start_conversion: Optional[float]) -> List[float]:
    """逐年现金流增速；不做转化率回归时（conversions 为 None）现金流随营收增长。"""
    if conversions is None:
        return [round(g, 4) for g in revenue_growth]
    previous = start_conversion
    out = []
    for g, c in zip(revenue_growth, conversions):
        out.append(round((1.0 + g) * (c / previous) - 1.0, 4))
        previous = c
    return out


def borrowed_dispersion_paths(
    base_growth: Sequence[float], lookup_cagr: float, start_conversion: Optional[float]
) -> Dict[str, List[float]]:
    """没有统计情景的增长路径（日股、缺营收增速、用户自定义）借用美股历史规律的“好坏幅度”。

    中性路径不变；保守/乐观在中性路径上加同类美股公司之后 5 年营收增速 25%/75% 分位与中位的差
    （按 lookup_cagr 查表），第 6 年起该差值直线收敛到 0；当年现金转化率可用时，再乘上转化率
    25%/75% 分位相对中位的比值变化。返回 {"conservative": [...], "optimistic": [...]} 逐年现金流增速。
    """
    rows = load_base_rates()["revenue_growth"]["next_5y_cagr"]
    xs = [r["trailing"] for r in rows]
    median = _interp(lookup_cagr, xs, [r["p50"] for r in rows])
    horizon = len(base_growth)
    explicit = min(EXPLICIT_YEARS, horizon)
    remaining = horizon - explicit
    fade = [1.0] * explicit + [(remaining - k) / remaining for k in range(1, remaining + 1)]
    out: Dict[str, List[float]] = {}
    for scenario in ("conservative", "optimistic"):
        quantile = SCENARIO_QUANTILE[scenario]
        spread = _interp(lookup_cagr, xs, [r[quantile] for r in rows]) - median
        revenue_like = [g + spread * w for g, w in zip(base_growth, fade)]
        ratio = None
        if start_conversion is not None:
            mid = conversion_path(start_conversion, "p50", horizon)
            ratio = [q / m for q, m in zip(conversion_path(start_conversion, quantile, horizon), mid)]
        growth = cash_flow_growth_rates(revenue_like, ratio, 1.0 if ratio else None)
        if ratio is not None and any(not -0.95 < g < 0.95 for g in growth):
            growth = cash_flow_growth_rates(revenue_like, None, None)
        out[scenario] = growth
    return out


def nopat_conversion(free_cash_flow: Optional[float], operating_income: Optional[float], revenue: Optional[float]) -> Optional[float]:
    """当年现金转化率（与统计同口径：法定税率换算税后营业利润）；不适用时返回 None。"""
    table = load_base_rates()["fcf_conversion"]
    if not free_cash_flow or not operating_income or not revenue or revenue <= 0 or free_cash_flow <= 0:
        return None
    if operating_income / revenue <= table["min_operating_margin"]:
        return None
    value = free_cash_flow / (operating_income * (1.0 - table["nopat_tax_rate"]))
    return value if value >= table["min_start_conversion"] else None
