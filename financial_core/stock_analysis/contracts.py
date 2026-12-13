# -*- coding: utf-8 -*-
"""个股分析主干的数据契约：事实包（输入）与读数（输出）。

事实包里的每一类事实都带三样东西：状态（有 / 过期 / 缺）、数据日期、来源。
没有的数据就是“缺”，本层不放任何默认值；读数缺输入时写明缺什么，不用零或常数顶替。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping, Optional, Tuple


class FactState(str, Enum):
    """一类事实的可用状态。"""

    AVAILABLE = "AVAILABLE"  # 有
    STALE = "STALE"          # 有，但已过期
    MISSING = "MISSING"      # 缺


class StatementGrade(str, Enum):
    """财报的可信等级。"""

    OFFICIAL = "OFFICIAL"      # 官方底账
    UNVERIFIED = "UNVERIFIED"  # 人工整理，未与官方原件核对
    NONE = "NONE"              # 没有财报


class ReadingState(str, Enum):
    """一项读数的计算状态。"""

    COMPUTED = "COMPUTED"              # 已计算
    MISSING_INPUT = "MISSING_INPUT"    # 缺少输入
    NOT_APPLICABLE = "NOT_APPLICABLE"  # 不适用


class Verdict(str, Enum):
    """一项读数的判断；每项读数只出一个。"""

    GOOD = "GOOD"        # 正面
    NEUTRAL = "NEUTRAL"  # 中性
    WATCH = "WATCH"      # 需关注
    ALERT = "ALERT"      # 预警
    NONE = "NONE"        # 不下判断


@dataclass(frozen=True)
class Identity:
    """标的身份：名称、市场、币种、资产类别。"""

    ticker: str
    market: str
    currency: str
    display_name: str
    official_name: str
    asset_class: str
    is_company: bool  # 是否经营性公司（基金、票据、商品信托为 False）
    known: bool       # 名称表、登记名单、行情、财报里至少一处查得到


@dataclass(frozen=True)
class QuoteFact:
    state: FactState
    price: Optional[float] = None
    previous_close: Optional[float] = None
    change_percent: Optional[float] = None
    as_of: Optional[str] = None      # 行情所属交易日（市场当地日期）
    label: str = ""                  # 时效标签整句，如“前收盘基准 · 2026-12-11”
    source: str = ""


@dataclass(frozen=True)
class Bar:
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True)
class BarsFact:
    state: FactState
    bars: Tuple[Bar, ...] = ()
    as_of: Optional[str] = None  # 最后一根日线的日期
    source: str = ""


@dataclass(frozen=True)
class StatementsFact:
    """最近一期与上一期的财报科目；键名见规则表 statement_items，缺的科目值为 None。"""

    state: FactState
    grade: StatementGrade = StatementGrade.NONE
    period_end: Optional[str] = None
    source: str = ""
    balanced: Optional[bool] = None  # 资产是否等于负债加权益
    current: Mapping[str, Optional[float]] = field(default_factory=dict)
    prior: Mapping[str, Optional[float]] = field(default_factory=dict)
    note: str = ""


@dataclass(frozen=True)
class EventItem:
    event_id: str
    title: str
    published_date: str
    source_name: str
    source_kind: str    # 来源类别中文名，如“公司官方发布”
    importance: str     # 重要性中文名
    verification: str   # 核验状态中文名
    url: str = ""


@dataclass(frozen=True)
class EventsFact:
    state: FactState
    total: int = 0
    items: Tuple[EventItem, ...] = ()
    as_of: Optional[str] = None  # 最近一条的发布日期


@dataclass(frozen=True)
class RateFact:
    """无风险利率（10 年期国债收益率）；value 为小数，如 0.0412。"""

    value: Optional[float] = None
    as_of: Optional[str] = None
    source: str = ""


@dataclass(frozen=True)
class ValuationFact:
    """现金流折现估值。打样阶段沿用现有估值模块的结果，主干只负责准入与判断。"""

    state: FactState
    low: Optional[float] = None    # 保守情景每股价值
    base: Optional[float] = None   # 中性情景每股价值
    high: Optional[float] = None   # 乐观情景每股价值
    discount_rate: Optional[float] = None
    terminal_growth: Optional[float] = None
    implied_growth: Optional[float] = None  # 现价隐含的未来 5 年自由现金流年增速
    as_of: Optional[str] = None
    source: str = ""
    notes: Tuple[str, ...] = ()
    blocked_reason: str = ""


@dataclass(frozen=True)
class IndustryRef:
    """公司所属行业及其档案里的可比口径；mapped 为 False 表示未归入具体行业。"""

    mapped: bool
    industry_id: str = ""
    name: str = ""
    sector_name: str = ""
    gross_margin_range: Optional[Tuple[float, float]] = None
    inventory_healthy_days: Optional[float] = None
    inventory_warning_days: Optional[float] = None
    customer_concentration_redline: Optional[float] = None
    rd_capitalization_max: Optional[float] = None
    # 以下为行业通用描述，不是这家公司的专属结论
    catalysts: Tuple[str, ...] = ()
    bull_triggers: Tuple[str, ...] = ()
    bear_triggers: Tuple[str, ...] = ()
    red_flags: Tuple[str, ...] = ()
    pricing_power: str = ""


@dataclass(frozen=True)
class FactPack:
    """一只股票的事实包：主干的唯一输入。"""

    identity: Identity
    quote: QuoteFact
    bars: BarsFact
    statements: StatementsFact
    events: EventsFact
    risk_free: RateFact
    valuation: ValuationFact
    industry: IndustryRef
    generated_at: str


@dataclass(frozen=True)
class InputUsed:
    """读数用到的一项输入，页面展开后可核对。"""

    label: str
    value: Optional[float]
    unit: str
    as_of: Optional[str] = None
    source: str = ""


@dataclass(frozen=True)
class Reading:
    """一项读数：数值、判断、依据。"""

    id: str
    group: str
    label: str
    unit: str
    state: ReadingState
    value: Optional[float] = None
    verdict: Verdict = Verdict.NONE
    verdict_text: str = ""   # 判断的一句话
    explanation: str = ""    # 怎么算的、参照什么
    reference: str = ""      # 对照口径，如行业典型区间
    caveat: str = ""         # 使用限制，如“财报未与原件核对”
    as_of: Optional[str] = None
    inputs: Tuple[InputUsed, ...] = ()
    missing: Tuple[str, ...] = ()
    detail: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Conclusion:
    """结论：按读数归纳，不打综合分。"""

    strengths: Tuple[str, ...]
    concerns: Tuple[str, ...]
    unknowns: Tuple[str, ...]   # 无法判断的项及原因
    to_collect: Tuple[str, ...]  # 需要补的数据


@dataclass(frozen=True)
class StockAnalysis:
    pack: FactPack
    readings: Tuple[Reading, ...]
    conclusion: Conclusion
    rules_version: str
