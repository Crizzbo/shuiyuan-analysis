# -*- coding: utf-8 -*-
"""攻防护航工具：Beneish M-Score 八维财务防造假排雷与吊灯移动止盈棘轮系统 (forensics_and_trailing_exit_engine.py).

遵循《AGENTS.md》与《CLAUDE.md》：
1. 底层纯净金融核心层：零逆向依赖，纯数学与统计推导；
2. 报表操纵风险筛查（贝尼什模型，八个分项）：全系统唯一实现为本文件的 beneish_m_score，
   出处 Messod D. Beneish, "The Detection of Earnings Manipulation", Financial Analysts Journal, 1999, 55(5)；
   系数、分项定义与警戒线 -1.78 均按原文。个股分析主干直接调用它；
   ForensicsAndTrailingExitEngine.compute_beneish_m_score 是保留给旧调用方的入口，内部转调同一实现；
3. Chandelier Exit 吊灯移动止盈系统 (买方浮盈锁定器)：
   - 基于 HighestHigh(22) - k * ATR(22) 构建动态移动离场基准；
   - 单向棘轮机制 (One-Way Ratchet Effect)：止盈线只升不降，锁定利润，回撤击穿即刻平仓；
4. 分母不是正数时不给分数并说明是哪一项，不做静默截断。
"""

from dataclasses import dataclass, asdict
import math
from typing import Any, Dict, List, Mapping, Optional, Tuple


# ------------------------------------------------------------ 报表操纵风险筛查（贝尼什模型）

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


# ------------------------------------------------------------ 旧调用方使用的结果契约


@dataclass
class BeneishMetrics:
    """Beneish 八维单项财务指标契约."""
    dsri: float   # 应收账款指数
    gmi: float    # 毛利率指数
    aqi: float    # 资产质量指数
    sgi: float    # 营业收入增长率指数
    depi: float   # 折旧率指数
    sgai: float   # 销售管理费用指数
    lvgi: float   # 资产负债率/杠杆指数
    tata: float   # 总应计利润与总资产之比

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def labeled(self) -> Dict[str, float]:
        """八个分项按旧版页面与 25 项指标使用的展示名给出。"""
        return {
            "DSRI_应收账款指数": self.dsri, "GMI_毛利率变动指数": self.gmi, "AQI_资产质量指数": self.aqi,
            "SGI_营业收入增长指数": self.sgi, "DEPI_折旧率变动指数": self.depi, "SGAI_销售管理费用指数": self.sgai,
            "LVGI_财务杠杆变动指数": self.lvgi, "TATA_总权责发生额比率": self.tata,
        }


@dataclass
class BeneishScoreResult:
    """Beneish 舞弊排雷研判契约."""
    m_score: float                # 综合 M 分数
    manipulation_probability_pct: float # 操纵概率百分比
    risk_rating: str              # "CLEAN" (安全), "WATCH" (观察), "MANIPULATOR_ALERT" (高危造假)
    is_manipulation_suspect: bool # 是否触发造假一票否决 (M > -1.78)
    metrics: BeneishMetrics
    flagged_dimensions: List[str] # 异常爆表科目清单

    def to_dict(self) -> Dict[str, Any]:
        return {
            "m_score": self.m_score,
            "manipulation_probability_pct": self.manipulation_probability_pct,
            "risk_rating": self.risk_rating,
            "is_manipulation_suspect": self.is_manipulation_suspect,
            "metrics": self.metrics.to_dict(),
            "flagged_dimensions": self.flagged_dimensions,
        }


@dataclass
class ChandelierExitResult:
    """吊灯移动止盈状态契约."""
    ticker: str
    as_of_date: str
    current_price: float
    highest_high_period: float    # 周期内最高点
    atr_period: float             # 周期 ATR
    raw_chandelier_exit: float    # 原始吊灯位 (HH - k * ATR)
    ratchet_stop_price: float     # 棘轮锁定止盈价 (只升不降)
    is_triggered: bool            # 是否击穿止盈离场线
    profit_cushion_pct: float     # 当前价格距离止盈线的缓冲垫垫厚度百分比
    action_verdict: str           # "HOLD_RIDE_TREND" (持仓守利), "TAKE_PROFIT_EXIT" (击穿止盈)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ForensicsAndTrailingExitEngine:
    """攻防护航中枢：Beneish 财务排雷与吊灯移动止盈引擎."""

    CRITICAL_M_THRESHOLD = BENEISH_WARNING_LINE
    WATCH_M_THRESHOLD = -2.00  # 旧版展示用的“观察”档下沿；不属于原文，随旧页面一并退役
    # 旧版展示用的分项提示线（分项代号, 提示线, 提示文字）；不属于原文
    FLAG_LINES = (
        ("dsri", 1.4, "应收账款增速异常远超营业收入(DSRI)"),
        ("gmi", 1.3, "毛利率严重恶化提示粉饰报表动机(GMI)"),
        ("aqi", 1.3, "非流动资产比例膨胀疑似成本资本化递延(AQI)"),
        ("depi", 1.2, "固定资产折旧率放缓虚增当期利润(DEPI)"),
        ("tata", 0.10, "净利润与经营现金流深度背离(应计利润过高TATA)"),
    )

    def __init__(
        self,
        chandelier_period: int = 22,    # 吊灯追溯周期 (通常为 22 个交易日，约 1 个月)
        chandelier_atr_mult: float = 3.0, # ATR 乘数 (通常 2.5~3.0)
    ):
        self.chandelier_period = chandelier_period
        self.chandelier_atr_mult = chandelier_atr_mult

    def compute_beneish_m_score(
        self,
        # 当期 (Period t) 核心财报科目 (金额口径一致)
        curr_sales: float,
        curr_cogs: float,
        curr_receivables: float,
        curr_current_assets: float,
        curr_ppe_net: float,
        curr_securities: float,
        curr_total_assets: float,
        curr_depreciation: float,
        curr_sga: float,
        curr_long_term_debt: float,
        curr_current_liabilities: float,
        curr_net_income: float,
        curr_cfo: float,
        # 基期 (Period t-1) 对应科目
        prev_sales: float,
        prev_cogs: float,
        prev_receivables: float,
        prev_current_assets: float,
        prev_ppe_net: float,
        prev_securities: float,
        prev_total_assets: float,
        prev_depreciation: float,
        prev_sga: float,
        prev_long_term_debt: float,
        prev_current_liabilities: float,
    ) -> BeneishScoreResult:
        """旧入口（deprecated）：把旧参数换算成 beneish_m_score 的输入后转调，结果换成旧契约。

        保留给每日研报、批量初筛与 25 项模型套件等旧调用方，使全系统只有一套系数与分项定义。
        两个有价证券参数不参与计算（原文的资产质量分项只扣流动资产与固定资产）。
        任一比率的分母不是正数时抛出 ValueError，说明是哪一项；不再用极小数顶替分母。
        操纵概率按原文的概率单位模型给出：标准正态分布在 M 处的累积概率。
        """
        result = beneish_m_score(
            {"revenue": curr_sales, "cost_of_revenue": curr_cogs, "accounts_receivable": curr_receivables,
             "current_assets": curr_current_assets, "ppe_net": curr_ppe_net, "total_assets": curr_total_assets,
             "depreciation": curr_depreciation, "sga_expense": curr_sga, "long_term_debt": curr_long_term_debt,
             "current_liabilities": curr_current_liabilities, "net_income": curr_net_income, "operating_cash_flow": curr_cfo},
            {"revenue": prev_sales, "cost_of_revenue": prev_cogs, "accounts_receivable": prev_receivables,
             "current_assets": prev_current_assets, "ppe_net": prev_ppe_net, "total_assets": prev_total_assets,
             "depreciation": prev_depreciation, "sga_expense": prev_sga, "long_term_debt": prev_long_term_debt,
             "current_liabilities": prev_current_liabilities},
        )
        if result.score is None:
            raise ValueError("报表操纵筛查无法计算：" + "、".join(result.undefined) + "不是正数")
        m_score = result.score
        is_suspect = m_score > self.CRITICAL_M_THRESHOLD
        rating = "MANIPULATOR_ALERT" if is_suspect else "WATCH" if m_score > self.WATCH_M_THRESHOLD else "CLEAN"
        return BeneishScoreResult(
            m_score=round(m_score, 3),
            manipulation_probability_pct=round(50.0 * (1.0 + math.erf(m_score / math.sqrt(2.0))), 2),
            risk_rating=rating,
            is_manipulation_suspect=is_suspect,
            metrics=BeneishMetrics(**{key: round(value, 3) for key, value in result.parts.items()}),
            flagged_dimensions=[text for key, line, text in self.FLAG_LINES if result.parts[key] > line],
        )

    def compute_chandelier_exit(
        self,
        ticker: str,
        as_of_date: str,
        high_series: List[float],
        low_series: List[float],
        close_series: List[float],
        prior_ratchet_stop: Optional[float] = None, # 前一日棘轮止盈位 (只升不降记忆)
    ) -> ChandelierExitResult:
        """计算吊灯移动止盈 (Chandelier Exit) 并应用单向棘轮机制."""
        P = self.chandelier_period
        if len(close_series) < P or len(high_series) < P or len(low_series) < P:
            raise ValueError(f"吊灯止盈计算需要至少 {P} 个交易日价位时序")

        current_close = close_series[-1]
        highest_high = max(high_series[-P:])

        # 计算真实波幅 ATR(P)
        tr_list = []
        for i in range(len(close_series) - P, len(close_series)):
            h = high_series[i]
            l = low_series[i]
            prev_c = close_series[i - 1] if i > 0 else close_series[i]
            tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
            tr_list.append(tr)

        atr = sum(tr_list) / len(tr_list)

        raw_chandelier = highest_high - self.chandelier_atr_mult * atr

        # 单向棘轮机制 (Ratchet Effect): 止盈价只能向上抬高锁利，绝不允许向下回撤
        if prior_ratchet_stop is not None and prior_ratchet_stop > 0.0:
            ratchet_stop = max(prior_ratchet_stop, raw_chandelier)
        else:
            ratchet_stop = raw_chandelier

        is_triggered = current_close < ratchet_stop
        cushion_pct = ((current_close - ratchet_stop) / max(current_close, 1e-6)) * 100.0

        if is_triggered:
            action = "TAKE_PROFIT_EXIT"
        else:
            action = "HOLD_RIDE_TREND"

        return ChandelierExitResult(
            ticker=ticker,
            as_of_date=as_of_date,
            current_price=round(current_close, 2),
            highest_high_period=round(highest_high, 2),
            atr_period=round(atr, 2),
            raw_chandelier_exit=round(raw_chandelier, 2),
            ratchet_stop_price=round(ratchet_stop, 2),
            is_triggered=is_triggered,
            profit_cushion_pct=round(cushion_pct, 2),
            action_verdict=action,
        )
