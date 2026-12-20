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
    splits: Tuple[str, ...] = ()  # 这段日线里登记过的拆股生效日；日线未必已复权，统计涨跌时跳过跨这些日子的涨跌


@dataclass(frozen=True)
class BalanceSnapshot:
    """比年报更新的一期资产负债表时点数（最近一个季度末）。只含确实取自该日期的科目，键名同财报科目。"""

    period_end: str
    source: str
    items: Mapping[str, float]
    debt_basis: str = ""  # 该日期有息负债合计的得出方式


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
    debt_basis: str = ""  # 有息负债合计的得出方式（财报摘录给出）；来源没有说明时为空
    latest: Optional[BalanceSnapshot] = None  # 年报之后最近一个季度末的时点数；没有更新的季报时为空


@dataclass(frozen=True)
class EventItem:
    """与这家公司相关的一条消息。来源类别与能否当事实用，由消息来源登记表判定后写入。"""

    event_id: str
    title: str
    published_date: str  # 发布日期（YYYY-MM-DD）；原文日期无法解析时为空
    source_name: str     # 发布方中文名
    source_kind: str     # 来源类别中文名，如“监管披露”“公司自家发布”
    importance: str      # 重要性中文名
    verification: str    # 核实状态中文名
    url: str = ""
    kind_id: str = ""             # 来源类别标识
    counts_as_fact: bool = False  # 内容能否当事实用
    own_filing: bool = False      # 是不是这家公司自己提交的监管申报
    filing_form: str = ""         # 申报的表格类型，如 8-K
    disclosures: Tuple[Tuple[str, str], ...] = ()  # 申报披露的事项：（事项名称, 看法）；看法为 alert / watch / neutral


@dataclass(frozen=True)
class EventsFact:
    state: FactState
    total: int = 0
    items: Tuple[EventItem, ...] = ()  # 新的在前
    as_of: Optional[str] = None        # 最近一条的发布日期
    by_kind: Tuple[Tuple[str, int], ...] = ()  # 各来源类别的条数：（类别中文名, 条数）


@dataclass(frozen=True)
class RateFact:
    """无风险利率（10 年期国债收益率）；value 为小数，如 0.0412。"""

    value: Optional[float] = None
    as_of: Optional[str] = None
    source: str = ""


@dataclass(frozen=True)
class ValuationFact:
    """现金流折现估值。数字全部取自估值模块的同一份结果（含它使用的财报口径、净负债与股数），主干只负责准入与判断。"""

    state: FactState
    low: Optional[float] = None    # 保守情景每股价值
    base: Optional[float] = None   # 中性情景每股价值
    high: Optional[float] = None   # 乐观情景每股价值
    discount_rate: Optional[float] = None
    terminal_growth: Optional[float] = None
    implied_growth: Optional[float] = None  # 现价隐含的未来 5 年自由现金流年增速（估值模块按同一口径反推）
    as_of: Optional[str] = None
    source: str = ""
    notes: Tuple[str, ...] = ()
    blocked_reason: str = ""
    basis: str = ""                         # 估值所用财报口径，如“最近四个季度（截至 2026-07-26）”
    period_end: Optional[str] = None        # 估值所用财报的截止日
    price: Optional[float] = None           # 估值所用股价
    free_cash_flow: Optional[float] = None  # 起点自由现金流
    net_debt: Optional[float] = None        # 有息负债减现金；负数表示净现金
    shares: Optional[float] = None          # 稀释后股数
    enterprise_value: Optional[float] = None  # 中性情景企业价值
    equity_value: Optional[float] = None      # 中性情景股权价值 = 企业价值 − 净负债
    implied_growth_note: str = ""           # 估值模块对隐含增速的说明：与三种情景的对照；解不出来时是原因


@dataclass(frozen=True)
class IndustryRef:
    """公司所属行业及其档案里的可比口径；mapped 为 False 表示未归入具体行业。"""

    mapped: bool
    industry_id: str = ""
    name: str = ""
    sector_name: str = ""
    gross_margin_range: Optional[Tuple[float, float]] = None
    # 本行业不比毛利率的原因（config/industry_peer_exclusions.json 的 gross_margin_not_applicable 节）
    gross_margin_not_applicable_reason: Optional[str] = None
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
class ReportFiling:
    """一次定期财报申报（季报或年报），取自官方财报底账里各科目的申报记录。"""

    filed: str          # 申报日（YYYY-MM-DD）
    form: str           # 表格类型，如 10-Q、10-K、20-F
    fiscal_period: str  # 财年内的期别：Q1 / Q2 / Q3 / FY


@dataclass(frozen=True)
class ReportsFact:
    """这家公司历次定期财报的申报日，旧的在前；用来推算下一次财报大约哪天发布。"""

    state: FactState
    items: Tuple[ReportFiling, ...] = ()
    source: str = ""


@dataclass(frozen=True)
class DividendFact:
    """官方财报底账里的每股股息（美国公司 10-K、10-Q 里以美元计的记录）；没有可用记录时 state 为 MISSING。

    同一期间取最近一次申报的数字：公司拆股后，新财报会把往期数字改成拆股后口径。
    登记过的拆股在申报之后才生效的，取数边界已按比例换算，并在 split_note 里说明。
    """

    state: FactState
    quarter_per_share: Optional[float] = None  # 最近一个季度（约 3 个月）的每股股息
    quarter_end: Optional[str] = None
    year_per_share: Optional[float] = None     # 最近一个完整财年报的每股股息（可能含特别股息，也有公司报的是每季派息额）
    year_end: Optional[str] = None
    split_note: str = ""
    source: str = ""


@dataclass(frozen=True)
class OptionContract:
    """用户填写的一张期权合约。格式在取数边界校验一次，主干内部直接信任。"""

    kind: str                     # "call" 认购 / "put" 认沽
    strike: float                 # 行权价
    expiry: str                   # 到期日（YYYY-MM-DD）
    premium: float                # 每股权利金
    spot: Optional[float] = None  # 看到权利金时的股价；不填时用系统行情


@dataclass(frozen=True)
class CalendarEvent:
    """事件日历里的一项：今后可能让股价跳一下的日子。日期随某件事而定的（如业绩发布后第二个交易日）date 为空，when 写触发条件。"""

    kind: str               # 事件类别标识（事件日历登记表的 kinds）
    label: str              # 类别中文名，如“限售股解禁”
    title: str              # 这一项说的是什么
    date: Optional[str]     # YYYY-MM-DD；日期未定时为空
    company: bool           # 这家公司自己的事件；否则是全市场的日程
    when: str = ""          # 时刻或触发条件
    hint: str = ""          # 可能怎么影响股价（一句）
    knowledge_id: str = ""  # 对应的“交易机制与事件”知识卡片
    source_name: str = ""   # 原文发布方；按规则推算的日子为空
    source_title: str = ""
    source_url: str = ""
    source_date: str = ""


@dataclass(frozen=True)
class CalendarFact:
    """今天起登记的事件：日期已定的按日期排好，日期未定的在最后。"""

    state: FactState
    items: Tuple[CalendarEvent, ...] = ()
    checked_on: Optional[str] = None     # 登记表最近一次核对原文的日期
    covered_until: Optional[str] = None  # 全市场日程录到哪天为止，之后的未录入
    market_days: int = 0                 # 个股页列出今后多少天内的全市场事件
    note: str = ""                       # 这家公司事件的说明（来源、利益关系）


@dataclass(frozen=True)
class ReleasesFact:
    """登记过的例行业绩发布日（官方临时报告里“经营业绩”一项的申报日），旧的在前；只用于统计财报前后的涨跌。
    业绩预告、预期修正等非例行发布另列，不算进去。没登记的公司改用定期报告的申报日。"""

    state: FactState
    dates: Tuple[str, ...] = ()
    source: str = ""       # 来源说明，如“美国证监会 EDGAR：……”
    url: str = ""          # 原文列表地址
    off_cycle: int = 0     # 非例行发布的次数（已排除）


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
    reports: ReportsFact = ReportsFact(FactState.MISSING)
    dividend: DividendFact = DividendFact(FactState.MISSING)
    calendar: CalendarFact = CalendarFact(FactState.MISSING)
    history: BarsFact = BarsFact(FactState.MISSING)  # 更早的多年日线，只用于统计历次财报前后的涨跌
    releases: ReleasesFact = ReleasesFact(FactState.MISSING)  # 登记过的例行业绩发布日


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
