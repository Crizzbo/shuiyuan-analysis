# -*- coding: utf-8 -*-
"""SEPA 趋势状态空间枚举与买点合约数据结构 (SSOT)."""

from dataclasses import dataclass, field
from enum import Enum
import math
from typing import Any, Dict, List, Optional, Tuple, Union

from .market_adaptive_params import SepaAdaptiveParams



class TrendStageState(str, Enum):
    """股票生命周期四大阶段状态 (4 态空间)."""

    STAGE_1_CONSOLIDATION = "Stage_1_Consolidation"   # 第一阶段：忽略筑底横盘期
    STAGE_2_MARKUP = "Stage_2_Markup"                 # 第二阶段：主升突围推进期 (唯一准入阶段)
    STAGE_3_DISTRIBUTION = "Stage_3_Distribution"     # 第三阶段：高位震荡派发期
    STAGE_4_CAPITULATION = "Stage_4_Capitulation"     # 第四阶段：破位衰退投降期


class VcpContractionStatus(str, Enum):
    """VCP 波动收缩形态收敛阶段状态 (4 态空间)."""

    NO_CONTRACTION = "No_Contraction"                 # 未形成收敛：宽幅发散震荡
    LOOSE_SHAPING = "Loose_Shaping"                   # 初步收敛中：回撤幅度偏大 (>15%)
    CONTRACTING = "Contracting"                       # 标准收敛推进：已完成 2T~3T 振幅递减
    TIGHT_PIVOT_READY = "Tight_Pivot_Ready"           # 极度紧密收敛：地量抽干，具备枢轴点突破蓄势


class BuySignalTier(str, Enum):
    """最终买入信号决策分级 (5 态空间)."""

    OUT_OF_TREND = "Out_Of_Trend"                     # 趋势一票否决：未满足第二阶段 8 大硬指标
    WATCHLIST_FORMING = "Watchlist_Forming"           # 重点自选跟踪：在第二阶段但形态收敛未完成
    PIVOT_TRIGGERED = "Pivot_Triggered"               # 立即买入触发：放量突破枢轴买点，胜率赔率最佳
    EXTENDED_OVERBOUGHT = "Extended_Overbought"       # 突破后超买脱轨：已脱离枢轴点 5% 以上，严禁追高
    SQUAT_REVERSAL_WATCH = "Squat_Reversal_Watch"     # 突破后深蹲洗盘：价格轻微回落买点下方但守住止损线与均线，等待逆转恢复


class ExecutionProfile(str, Enum):
    """资金属性与执行风格画像 (区分大机构稳健 vs 小资金高爆发)."""

    STANDARD_INSTITUTIONAL = "Standard_Institutional"  # 机构稳健模式 (7%宽止损, 3:1标准盈亏比, 分散化)
    AGGRESSIVE_SMALL_CAP = "Aggressive_Small_Cap"      # 小资金高爆发模式 (3.5%极限压紧止损, 6:1高盈亏比, 动能逃逸验证, 倒金字塔加仓)


@dataclass(frozen=True)
class SmallCapPyramidPlan:
    """小资金非对称爆发力执行契约 (倒金字塔顺势加仓与极速零成本白嫖机制).

    Attributes:
        initial_entry_allocation_pct: 突破触发点首次试探性建仓比例 (默认 50%).
        val_breakeven_trigger_price: 浮盈保本触发价 (浮盈达 1.5R 约 +5% 时强制止损移至买入成本价).
        val_first_pyramid_price: 首次顺势加仓触发价 (浮盈 +5% 突破次级整理加仓 30%).
        val_second_pyramid_price: 二次锁仓顺势加仓价 (浮盈 +10% 且趋势强化加仓 20%).
        pct_hard_stop_loss: 极限压紧硬止损百分比 (3.5%).
        pct_target_profit: 目标主升浪爆发靶心百分比 (21.0% ~ 28.0%).
        is_rocket_escape_confirmed: 是否达成物理动能逃逸速度 (过滤冲高回落假突破).
        kinetic_to_potential_ratio: 动能/势能比率 (E_k / E_p).
        directive_pyramid_zh: 小资金实战行动指令与仓位调度方案.
    """

    initial_entry_allocation_pct: float
    val_breakeven_trigger_price: float
    val_first_pyramid_price: float
    val_second_pyramid_price: float
    pct_hard_stop_loss: float
    pct_target_profit: float
    is_rocket_escape_confirmed: bool
    kinetic_to_potential_ratio: float
    directive_pyramid_zh: str

    def to_dict(self) -> Dict[str, Any]:
        """序列化为字典契约."""
        return {
            "initial_entry_allocation_pct": f"{self.initial_entry_allocation_pct:.1f}%",
            "breakeven_trigger_price": f"{self.val_breakeven_trigger_price:.2f}",
            "first_pyramid_price": f"{self.val_first_pyramid_price:.2f}",
            "second_pyramid_price": f"{self.val_second_pyramid_price:.2f}",
            "hard_stop_loss_pct": f"{self.pct_hard_stop_loss:.2f}%",
            "target_profit_pct": f"{self.pct_target_profit:.2f}%",
            "is_rocket_escape_confirmed": self.is_rocket_escape_confirmed,
            "kinetic_to_potential_ratio": round(self.kinetic_to_potential_ratio, 3),
            "directive_pyramid_zh": self.directive_pyramid_zh,
        }


# ==============================================================================
# 二、 单一事实来源状态元数据注册表 (SSOT)
# ==============================================================================

SEPA_SIGNAL_STATE_REGISTRY: Dict[str, Dict[str, Dict[str, Any]]] = {
    "trend_stage": {
        TrendStageState.STAGE_1_CONSOLIDATION.value: {
            "state_id": "TS_01",
            "state_name": "第一阶段忽略筑底期",
            "severity_level": 2,
            "business_intuition_zh": (
                "股价在 200 日线附近长时间横盘整理，机构资金尚未大规模入场，"
                "成交量低迷，死水微澜。"
            ),
            "action_directive_zh": (
                "绝不提前抄底！避免漫长的时间成本消耗，保持观望直至走出确立的上升趋势。"
            ),
        },
        TrendStageState.STAGE_2_MARKUP.value: {
            "state_id": "TS_02",
            "state_name": "第二阶段主升突围期",
            "severity_level": 1,
            "business_intuition_zh": (
                "低点不断抬高、高点不断创新高，长期均线拐头向上，机构吸筹推升，"
                "符合全部 8 项趋势模板硬指标。"
            ),
            "action_directive_zh": (
                "核心重点狙击池！唯一允许做多的主升浪阶段，在此阶段寻找 VCP 收缩与枢轴买点进场。"
            ),
        },
        TrendStageState.STAGE_3_DISTRIBUTION.value: {
            "state_id": "TS_03",
            "state_name": "第三阶段高位派发期",
            "severity_level": 4,
            "business_intuition_zh": (
                "日内与周度波动剧烈放大，成交量屡创巨量但价格滞涨，主力机构正在向散户快速派发出货。"
            ),
            "action_directive_zh": (
                "坚决禁止买入！已持仓者应分批果断止盈，并收紧移动止损保护既得利润。"
            ),
        },
        TrendStageState.STAGE_4_CAPITULATION.value: {
            "state_id": "TS_04",
            "state_name": "第四阶段破位衰退期",
            "severity_level": 5,
            "business_intuition_zh": (
                "均线呈空头排列向下倾斜，支撑位屡屡击穿，弱势资金不断割肉踩踏，处于长期下行通道。"
            ),
            "action_directive_zh": (
                "绝对红线禁区！严禁任何形式的抄底、补仓或摊平成本，反弹即是卖点。"
            ),
        },
    },
    "vcp_status": {
        VcpContractionStatus.NO_CONTRACTION.value: {
            "state_id": "VCP_01",
            "state_name": "宽幅发散未收敛",
            "severity_level": 4,
            "business_intuition_zh": "多空双方分歧巨大，价格大起大落，浮动筹码尚未被清洗沉淀。",
            "action_directive_zh": "不具备可操作性，等待形态自然整理与波动收紧。",
        },
        VcpContractionStatus.LOOSE_SHAPING.value: {
            "state_id": "VCP_02",
            "state_name": "初级宽幅收敛期",
            "severity_level": 3,
            "business_intuition_zh": (
                "价格开始尝试构筑基底，但回调深度依然偏大，解套盘与获利盘抛压仍未充分吸收。"
            ),
            "action_directive_zh": "列入观察池，继续等待第 2 次或第 3 次更浅深度的回撤收窄。",
        },
        VcpContractionStatus.CONTRACTING.value: {
            "state_id": "VCP_03",
            "state_name": "标准阶梯收敛期",
            "severity_level": 2,
            "business_intuition_zh": (
                "回撤幅度呈现标准对半递减，主力机构正在逐级消化供给，浮动筹码逐步被锁仓。"
            ),
            "action_directive_zh": (
                "进入一级准备状态，密切盯盘，锁定最后一次收缩的高点作为潜在枢轴买点。"
            ),
        },
        VcpContractionStatus.TIGHT_PIVOT_READY.value: {
            "state_id": "VCP_04",
            "state_name": "极度紧密地量临界点",
            "severity_level": 1,
            "business_intuition_zh": (
                "振幅收窄至极限（通常 ≤ 5%），成交量降至均量的一半以下出现极度地量，"
                "市面上可抛浮筹被彻底抽干！"
            ),
            "action_directive_zh": (
                "蓄势待发临界点！设置到价警报，一旦放量越过枢轴点即可瞬间开火买入。"
            ),
        },
    },
    "buy_signal": {
        BuySignalTier.OUT_OF_TREND.value: {
            "state_id": "SIG_01",
            "state_name": "趋势一票否决",
            "severity_level": 4,
            "business_intuition_zh": (
                "股票未处于第二阶段上升趋势中，违反趋势模板基本法，逆风交易胜率极低。"
            ),
            "action_directive_zh": "一票否决，移出交易计划，不执行买入动作。",
        },
        BuySignalTier.WATCHLIST_FORMING.value: {
            "state_id": "SIG_02",
            "state_name": "重点自选跟踪",
            "severity_level": 2,
            "business_intuition_zh": (
                "处于健康的第二阶段上升大趋势，正在经历基底整理，尚未出现阻力最小的击球点。"
            ),
            "action_directive_zh": (
                "保持耐心等待，绝不提前潜伏，让市场自行完成筹码换手与地量收敛。"
            ),
        },
        BuySignalTier.PIVOT_TRIGGERED.value: {
            "state_id": "SIG_03",
            "state_name": "枢轴买点立即触发",
            "severity_level": 1,
            "business_intuition_zh": (
                "第二阶段主升浪确立，VCP 经历多轮收敛吸收，地量抽干后主力大单放量突破最后的阻力线！"
            ),
            "action_directive_zh": (
                "果断击球买入！建立 30%~40% 试探性第一底仓，盘前强制挂好绝对止损单，浮盈前严禁加仓。"
            ),
        },
        BuySignalTier.EXTENDED_OVERBOUGHT.value: {
            "state_id": "SIG_04",
            "state_name": "突破后超买脱轨",
            "severity_level": 3,
            "business_intuition_zh": (
                "当前股价已脱离枢轴点超过 5%，追高将大幅恶化风险收益比，极易遭遇突破后的正常回踩洗盘。"
            ),
            "action_directive_zh": (
                "严禁追高！错过买点绝不心急，等待下一次缩量回踩 20 日/50 日线企稳或构筑新次级基底。"
            ),
        },
        BuySignalTier.SQUAT_REVERSAL_WATCH.value: {
            "state_id": "SIG_05",
            "state_name": "突破后深蹲洗盘观察",
            "severity_level": 2,
            "business_intuition_zh": (
                "放量尝试突破后受市场扰动轻微回踩买点下方，但坚决守在止损线和 20/50 日均线上方，"
                "且成交量显著萎缩，属于主力深蹲洗盘 (Squat)。"
            ),
            "action_directive_zh": (
                "【深蹲洗盘保护】给予 1~2 天耐心观察期，守住止损底线坚决不割肉！"
                "一旦成交量重新放大并逆转收复买点，可再次加仓。"
            ),
        },
    },
}


def get_sepa_state_metadata(domain_key: str, state_value: Union[str, Enum]) -> Dict[str, Any]:
    """统一查询 SEPA 状态元数据 (SSOT).

    Args:
        domain_key: 状态所属业务域 ('trend_stage', 'vcp_status', 'buy_signal').
        state_value: 具体的枚举值或字符串代号.

    Returns:
        包含 state_id, state_name, severity_level, business_intuition_zh,
        action_directive_zh 等全息字典.
    """
    raw_val = state_value.value if isinstance(state_value, Enum) else str(state_value)
    domain = SEPA_SIGNAL_STATE_REGISTRY.get(domain_key, {})
    meta = domain.get(raw_val)
    if meta:
        return {"domain_key": domain_key, "state_key": raw_val, **meta}
    return {
        "domain_key": domain_key,
        "state_key": raw_val,
        "state_id": "UNKNOWN",
        "state_name": "未收录状态",
        "severity_level": 0,
        "business_intuition_zh": "未定义状态",
        "action_directive_zh": "谨慎核对数据源",
    }


# ==============================================================================
# 三、 价格边界与输入契约 (Price Boundaries & Input Contracts)
# ==============================================================================

@dataclass(frozen=True)
class SepaPriceBoundaries:
    """价格解耦计算契约 (完全配置驱动，消除任何硬编码价格数字).

    Attributes:
        val_pivot_price: 枢轴买点价格基准 (美分级).
        val_stop_loss_price: 刚性最大不可逾越止损价 (美分级).
        val_recommended_stop_price: 建议常态精准止损价 (美分级).
        val_risk_unit_usd: 单股风险敞口 (R = pivot - stop_loss).
        val_breakeven_trigger_price: 移动保本止损触发价 (浮盈达 3R 时上调止损至买入成本价).
        val_extended_limit_price: 追高脱轨超买上限价 (突破点 + 5%).
        val_target_profit_price: 目标基准止盈靶心 (3:1 盈亏比对应目标价).
        pct_hard_stop_loss: 刚性硬止损百分比 (如 7.0%).
        pct_recommended_stop_loss: 推荐止损百分比 (如 5.0%).
        pct_current_to_pivot: 当前现价距枢轴买点溢价百分比.
        is_within_buy_range: 现价是否处于 [pivot_price, extended_limit_price] 黄金击球区间内.
        currency_symbol: 货币符号 ('$', '¥').
    """

    val_pivot_price: float
    val_stop_loss_price: float
    val_recommended_stop_price: float
    val_risk_unit_usd: float
    val_breakeven_trigger_price: float
    val_extended_limit_price: float
    val_target_profit_price: float
    pct_hard_stop_loss: float
    pct_recommended_stop_loss: float
    pct_current_to_pivot: float
    is_within_buy_range: bool
    currency_symbol: str = "$"

    def to_dict(self) -> Dict[str, Any]:
        """序列化为买方研报呈现字典."""
        curr = self.currency_symbol or "$"
        return {
            "pivot_price": f"{curr}{self.val_pivot_price:.2f}",
            "hard_stop_loss_price": f"{curr}{self.val_stop_loss_price:.2f}",
            "recommended_stop_price": f"{curr}{self.val_recommended_stop_price:.2f}",
            "risk_unit_usd": f"{curr}{self.val_risk_unit_usd:.2f}",
            "breakeven_trigger_price": f"{curr}{self.val_breakeven_trigger_price:.2f}",
            "extended_limit_price": f"{curr}{self.val_extended_limit_price:.2f}",
            "target_profit_price": f"{curr}{self.val_target_profit_price:.2f}",
            "hard_stop_loss_pct": f"{self.pct_hard_stop_loss:.2f}%",
            "recommended_stop_loss_pct": f"{self.pct_recommended_stop_loss:.2f}%",
            "current_to_pivot_pct": f"{self.pct_current_to_pivot:+.2f}%",
            "is_within_buy_range": self.is_within_buy_range,
            "currency_symbol": curr,
        }


@dataclass(frozen=True)
class SepaInputFacts:
    """SEPA 输入数据契约 (全息时效价量与微观财务事实).

    Attributes:
        ticker: 标的代码 (如 'NVDA', '7203.T').
        val_current_price: 最新核验现价.
        val_ma_50: 50 日移动平均线.
        val_ma_150: 150 日移动平均线.
        val_ma_200: 200 日移动平均线.
        val_ma_200_20d_ago: 20 个交易日前的 200 日线 (用于断言倾斜斜率).
        val_low_52w: 52 周最低价.
        val_high_52w: 52 周最高价.
        num_rs_rank: 相对强度评分 (0~100).
        val_pivot_price: 枢轴点价格 (最后一次收敛高点).
        pct_recent_contractions: 历次回撤幅度序列 (如 [28.0, 14.0, 6.0, 2.5]).
        days_base_duration: 基底整理持续总天数.
        num_current_volume: 今日当前成交量.
        num_avg_volume_50d: 50 日日均成交量.
        num_dryup_volume_min: 收敛整理期间最低单日成交量.
        is_eps_accelerating_3q: 连续 3 季度每股收益加速 (默认 True).
        is_sales_accelerating_3q: 连续 3 季度销售营收加速 (默认 True).
        has_positive_surprise: 业绩公布超分析师预期 (默认 True).
        market: 交易市场 ('US', 'JP', 'CN'，未指定时自适应推导).
        currency_symbol: 显式货币符号 (未指定时自适应推导).
    """

    ticker: str
    val_current_price: float
    val_ma_50: float
    val_ma_150: float
    val_ma_200: float
    val_ma_200_20d_ago: float
    val_low_52w: float
    val_high_52w: float
    num_rs_rank: float
    val_pivot_price: float

    # VCP 与成交量微观穿透
    pct_recent_contractions: List[float]
    days_base_duration: int
    num_current_volume: float
    num_avg_volume_50d: float
    num_dryup_volume_min: float

    # 基本面动能 (默认通过)
    is_eps_accelerating_3q: bool = True
    is_sales_accelerating_3q: bool = True
    has_positive_surprise: bool = True
    market: Optional[str] = None
    currency_symbol: Optional[str] = None


@dataclass(frozen=True)
class SepaBuySignalResult:
    """SEPA 买入信号与风控决策输出全息契约.

    Attributes:
        ticker: 标的代码.
        val_current_price: 最新基准现价.
        status_trend_stage: 趋势生命周期阶段代号.
        status_vcp_contraction: VCP 收缩状态代号.
        status_buy_signal: 顶层买入决策代号.
        is_trend_template_passed: 8 大趋势模板是否全票通过.
        trend_criteria_checks: 8 项指标具体核验布尔字典.
        technical_footprint_code: 米奈尔维尼经典记号 (例如: '8W 28/2 4T').
        cnt_contractions: 回撤收敛总轮数 T.
        is_volume_dryup_confirmed: 浮动筹码是否证实抽干.
        is_breakout_volume_confirmed: 突破成交量是否达标放量.
        is_squat_holding: 是否处于突破后深蹲回踩蓄势保护期 (Squat).
        price_boundaries: 价格边界契约对象.
        directive_action_zh: 投资决策建议指令.
        meta_trend_stage: 趋势阶段状态元数据.
        meta_vcp_status: VCP 状态元数据.
        meta_buy_signal: 买入信号状态元数据.
        narrative_zh: 买方通俗商业直觉全息研报卡片.
        status_trend_stage_zh: 趋势生命周期通俗中文语义.
        status_vcp_contraction_zh: VCP 收缩形态通俗中文语义.
        status_buy_signal_zh: 最终信号决策通俗中文语义.
        currency_symbol: 货币符号 ('$', '¥').
    """

    ticker: str
    val_current_price: float
    status_trend_stage: str
    status_vcp_contraction: str
    status_buy_signal: str
    is_trend_template_passed: bool
    trend_criteria_checks: Dict[str, bool]
    technical_footprint_code: str
    cnt_contractions: int
    is_volume_dryup_confirmed: bool
    is_breakout_volume_confirmed: bool
    is_squat_holding: bool
    price_boundaries: SepaPriceBoundaries
    directive_action_zh: str
    meta_trend_stage: Dict[str, Any]
    meta_vcp_status: Dict[str, Any]
    meta_buy_signal: Dict[str, Any]
    narrative_zh: str = ""
    status_trend_stage_zh: str = ""
    status_vcp_contraction_zh: str = ""
    status_buy_signal_zh: str = ""
    currency_symbol: str = "$"
    execution_profile: str = "Standard_Institutional"
    small_cap_plan: Optional[SmallCapPyramidPlan] = None

    def to_dict(self) -> Dict[str, Any]:
        """序列化输出契约."""
        curr = self.currency_symbol or "$"
        res = {
            "ticker": self.ticker,
            "current_price": f"{curr}{self.val_current_price:.2f}",
            "trend_stage": self.status_trend_stage,
            "trend_stage_zh": self.status_trend_stage_zh or self.status_trend_stage,
            "vcp_contraction": self.status_vcp_contraction,
            "vcp_contraction_zh": self.status_vcp_contraction_zh or self.status_vcp_contraction,
            "buy_signal": self.status_buy_signal,
            "buy_signal_zh": self.status_buy_signal_zh or self.status_buy_signal,
            "technical_footprint": self.technical_footprint_code,
            "contractions_count": self.cnt_contractions,
            "is_volume_dryup": self.is_volume_dryup_confirmed,
            "is_breakout_volume": self.is_breakout_volume_confirmed,
            "is_squat_holding": self.is_squat_holding,
            "price_boundaries": self.price_boundaries.to_dict(),
            "directive_action": self.directive_action_zh,
            "narrative_zh": self.narrative_zh,
            "currency_symbol": curr,
            "execution_profile": self.execution_profile,
        }
        if self.small_cap_plan:
            res["small_cap_plan"] = self.small_cap_plan.to_dict()
        return res


# ==============================================================================
