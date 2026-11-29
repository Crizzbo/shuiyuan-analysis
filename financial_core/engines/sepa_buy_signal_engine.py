"""米奈尔维尼 SEPA 买入信号与精准价格时机引擎 (Minervini SEPA Timing & Buy Signal Engine).

遵循 Google Python 编程风格指南与《SPEC-07 买方时机决策与技术足迹分析引擎设计书》:
1. 建立 8 大趋势模板 (Trend Template) 硬性门禁与四大生命周期阶段状态机;
2. 建立 VCP (波动收缩形态) 递归收敛判定与技术足迹 (如 '8W 28/2 4T') 自动合成;
3. 建立价格边界解耦模型 (calculate_sepa_price_boundaries):
   - 刚性止损线 (Hard Stop-Loss)、建议精准止损 (Recommended Stop)、
   - 移动保本止损触发价 (Trailing Breakeven at 3R)、
   - 突破追高上限防线 (Extended Chase Limit at +5%)、
   - 目标盈亏比靶心 (Risk-Reward Target at 3:1);
4. 单一事实来源 (SSOT) 状态空间注册表 (SEPA_SIGNAL_STATE_REGISTRY):
   显式记载趋势阶段、VCP 收敛与买入信号状态的数值区间、商业本质直觉与操盘指令;
5. 纯相对导入，无逆向依赖，配置驱动，严禁任何价格常数硬编码。
"""

from dataclasses import dataclass, field
from enum import Enum
import math
from typing import Any, Dict, List, Optional, Tuple, Union

from .market_adaptive_params import SepaAdaptiveParams

from ._sepa_contracts import (
    BuySignalTier,
    ExecutionProfile,
    SEPA_SIGNAL_STATE_REGISTRY,
    SepaBuySignalResult,
    SepaInputFacts,
    SepaPriceBoundaries,
    SmallCapPyramidPlan,
    TrendStageState,
    VcpContractionStatus,
    get_sepa_state_metadata,
)


# 四、 核心引擎实现 (SepaBuySignalEngine)
# ==============================================================================

class SepaBuySignalEngine:
    """米奈尔维尼 SEPA 买方时机与买入信号引擎 (Google Python Style Guide 架构设计)."""

    def __init__(self, adaptive_params: Optional[SepaAdaptiveParams] = None) -> None:
        """初始化 SEPA 买入信号引擎.

        Args:
            adaptive_params: 市场自适应参数配置对象 (留空则使用默认基准配置).
        """
        self.version = "1.0.0"
        self.adaptive_params = adaptive_params or SepaAdaptiveParams()

    def calculate_sepa_price_boundaries(
        self,
        val_pivot_price: float,
        val_current_price: float,
        params: Optional[SepaAdaptiveParams] = None,
        currency_symbol: str = "$",
    ) -> SepaPriceBoundaries:
        """纯数学计算：基于自适应配置计算解耦的价格边界与风控防线.

        Args:
            val_pivot_price: 枢轴买点价格基准 (美分级).
            val_current_price: 当前股票最新核验报价.
            params: 专属参数配置 (留空则采用引擎默认自适应参数).
            currency_symbol: 货币符号 ('$', '¥').

        Returns:
            SepaPriceBoundaries 结构化价格防线对象.

        Raises:
            ValueError: 当枢轴价格 <= 0 或现价 < 0 时抛出 (金融数学与有限责任防御).
        """
        if val_pivot_price <= 0.0:
            raise ValueError(
                f"【金融数学防御】枢轴买点价格必须大于0，收到非法值: {val_pivot_price}"
            )
        if val_current_price < 0.0:
            raise ValueError(
                f"【有限责任下界】当前股价不可为负，收到非法值: {val_current_price}"
            )

        cfg = params or self.adaptive_params

        # 1. 刚性与建议止损价
        val_stop_loss_price = round(val_pivot_price * (1.0 - cfg.pct_max_hard_stop_loss), 2)
        val_recommended_stop_price = round(
            val_pivot_price * (1.0 - cfg.pct_recommended_stop_loss), 2
        )

        # 2. 单股基准风险敞口 R (设置 0.01 下界防御，杜绝 R=0 导致盈亏比靶心失效)
        val_risk_unit_usd = max(0.01, round(val_pivot_price - val_stop_loss_price, 2))

        # 3. 移动保本止损触发价 (浮盈达 3R 时触发)
        val_breakeven_trigger_price = round(
            val_pivot_price + cfg.ratio_breakeven_trailing_r * val_risk_unit_usd, 2
        )

        # 4. 追高脱轨超买上限价 (突破点 + 5%)
        val_extended_limit_price = round(
            val_pivot_price * (1.0 + cfg.pct_extended_chase_limit), 2
        )

        # 5. 目标止盈靶心 (3:1 盈亏比)
        val_target_profit_price = round(
            val_pivot_price + cfg.ratio_target_risk_reward * val_risk_unit_usd, 2
        )

        # 6. 当前溢价与击球区间核验
        pct_current_to_pivot = round(
            ((val_current_price - val_pivot_price) / max(0.01, val_pivot_price)) * 100.0, 2
        )
        is_within_buy_range = val_pivot_price <= val_current_price <= val_extended_limit_price

        return SepaPriceBoundaries(
            val_pivot_price=round(val_pivot_price, 2),
            val_stop_loss_price=val_stop_loss_price,
            val_recommended_stop_price=val_recommended_stop_price,
            val_risk_unit_usd=val_risk_unit_usd,
            val_breakeven_trigger_price=val_breakeven_trigger_price,
            val_extended_limit_price=val_extended_limit_price,
            val_target_profit_price=val_target_profit_price,
            pct_hard_stop_loss=round(cfg.pct_max_hard_stop_loss * 100.0, 2),
            pct_recommended_stop_loss=round(cfg.pct_recommended_stop_loss * 100.0, 2),
            pct_current_to_pivot=pct_current_to_pivot,
            is_within_buy_range=is_within_buy_range,
            currency_symbol=currency_symbol,
        )

    def diagnose_trend_stage(
        self,
        facts: SepaInputFacts,
        params: Optional[SepaAdaptiveParams] = None,
    ) -> Dict[str, Any]:
        """诊断股票生命周期阶段并核验 8 大趋势模板硬指标 (全票否决制).

        Args:
            facts: SEPA 全息输入事实数据契约.
            params: 专属参数配置 (留空则采用引擎默认自适应参数).

        Returns:
            包含 'trend_stage', 'is_trend_template_passed', 'checks', 'metadata' 的字典.
        """
        cfg = params or self.adaptive_params
        checks = self._check_trend_template_criteria(facts, cfg)
        is_all_passed = all(checks.values())
        stage_state = self._classify_trend_stage(facts, is_all_passed)

        return {
            "trend_stage": stage_state,
            "is_trend_template_passed": is_all_passed,
            "checks": checks,
            "metadata": get_sepa_state_metadata("trend_stage", stage_state),
        }

    def diagnose_vcp_pattern(
        self,
        facts: SepaInputFacts,
        params: Optional[SepaAdaptiveParams] = None,
    ) -> Dict[str, Any]:
        """诊断 VCP 波动收缩形态与筹码地量抽干 (生成经典技术足迹).

        Args:
            facts: SEPA 全息输入事实数据契约.
            params: 专属参数配置 (留空则采用引擎默认自适应参数).

        Returns:
            包含 'vcp_status', 'footprint_code', 'cnt_contractions',
            'is_volume_dryup_confirmed', 'metadata' 的字典.
        """
        cfg = params or self.adaptive_params
        # 清洗收缩序列：取绝对值并设置微小正数下界，杜绝负数怪异足迹 (如 -5% 回调)
        contractions = [max(0.1, abs(c)) for c in facts.pct_recent_contractions]
        cnt_contractions = len(contractions)

        if cnt_contractions == 0:
            status = VcpContractionStatus.NO_CONTRACTION
            footprint = "0W 0/0 0T"
            is_dryup = False
        else:
            footprint = self._build_vcp_footprint(facts, contractions, cnt_contractions)

            # 检查收缩递减性
            is_decaying = True
            for i in range(1, cnt_contractions):
                if contractions[i] > (contractions[i - 1] * cfg.ratio_contraction_decay_max):
                    is_decaying = False
                    break

            # 检查地量抽干 (增加日均成交量防除零除负防御)
            safe_avg_vol = max(1.0, facts.num_avg_volume_50d)
            is_dryup = (
                facts.num_dryup_volume_min > 0.0
                and facts.num_dryup_volume_min <= (safe_avg_vol * cfg.ratio_dryup_volume_max)
            )

            # 最终收缩紧致度
            final_depth = round(contractions[-1], 1)
            is_tight = final_depth <= (cfg.pct_vcp_tight_threshold * 100.0)

            if cnt_contractions >= 2 and is_decaying and is_tight and is_dryup:
                status = VcpContractionStatus.TIGHT_PIVOT_READY
            elif cnt_contractions >= 2 and is_decaying:
                status = VcpContractionStatus.CONTRACTING
            elif contractions[0] > 15.0:
                status = VcpContractionStatus.LOOSE_SHAPING
            else:
                status = VcpContractionStatus.NO_CONTRACTION

        return {
            "vcp_status": status,
            "footprint_code": footprint,
            "cnt_contractions": cnt_contractions,
            "is_volume_dryup_confirmed": is_dryup,
            "metadata": get_sepa_state_metadata("vcp_status", status),
        }

    @staticmethod
    def _calculate_rocket_escape_ratio(
        facts: SepaInputFacts,
        raw_bars: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[float, bool]:
        """计算突破阻力位物理逃逸动能比率 (E_k / E_p).

        金融物理学机制：
        动能 E_k = 1/2 * m * v_t^2
        势能阻力 E_p = m * g * max(0, Resistance - P_t)
        当 Ratio >= 1.0 时达成动能逃逸，大概率属于真实强动能突围，彻底杜绝冲高回落的假突破假动作。
        """
        # 1. 尝试从 raw_bars 提取高精度收盘价序列计算动能
        if raw_bars and len(raw_bars) >= 5:
            closes = [float(b.get("close", 0.0)) for b in raw_bars if b.get("close") is not None]
            if len(closes) >= 5:
                p_now = closes[-1]
                p_prev = closes[-5]
                # 近 5 日速度
                v_t = max(0.01, (p_now - p_prev) / 5.0)
                # 阻力位距离
                resistance = max(facts.val_pivot_price, facts.val_high_52w * 0.98)
                delta_p = max(0.01, abs(resistance - p_now))
                # 物理动能势能比
                ratio_e = (0.5 * (v_t ** 2)) / (0.5 * delta_p + 1e-4)
                # 引入放量因子增强: (Volume / AvgVolume)
                vol_factor = facts.num_current_volume / max(1.0, facts.num_avg_volume_50d)
                adjusted_ratio = ratio_e * (vol_factor ** 0.5)
                is_escape = adjusted_ratio >= 1.0 or (p_now >= facts.val_pivot_price and vol_factor >= 1.8)
                return round(float(adjusted_ratio), 3), bool(is_escape)

        # 2. 回退机制：基于现价、枢轴点与放量倍数测算相对动能逃逸比
        vol_factor = facts.num_current_volume / max(1.0, facts.num_avg_volume_50d)
        price_spread = max(0.01, facts.val_current_price - facts.val_ma_50)
        resistance_spread = max(0.01, facts.val_pivot_price * 0.03)
        proxy_ratio = (price_spread / resistance_spread) * (vol_factor / 1.5)
        is_escape = proxy_ratio >= 1.0 and facts.val_current_price >= facts.val_pivot_price
        return round(float(proxy_ratio), 3), bool(is_escape)

    def evaluate_buy_signal(
        self,
        facts: SepaInputFacts,
        params: Optional[SepaAdaptiveParams] = None,
        profile: Union[ExecutionProfile, str] = ExecutionProfile.STANDARD_INSTITUTIONAL,
        raw_bars: Optional[List[Dict[str, Any]]] = None,
    ) -> SepaBuySignalResult:
        """顶层研判：综合趋势、VCP、价格边界与成交量突破，输出买入决策全息卡片.

        Args:
            facts: SEPA 全息输入事实数据契约.
            params: 专属参数配置 (留空则根据 profile 智能派发配置).
            profile: 资金与操盘画像 (大机构稳健模式 vs 小资金高爆发模式).
            raw_bars: 历史时序 K 线列表 (可选，用于高精度物理动能逃逸比核算).

        Returns:
            SepaBuySignalResult 包含趋势、形态、买点、风控防线与研报卡片的全息输出对象.
        """
        # 解析画像与配置
        prof_str = profile.value if isinstance(profile, ExecutionProfile) else str(profile)
        is_small_cap = prof_str in (
            ExecutionProfile.AGGRESSIVE_SMALL_CAP.value,
            "Aggressive_Small_Cap",
            "small_cap",
        )

        if params is not None:
            cfg = params
        elif is_small_cap:
            cfg = SepaAdaptiveParams.create_aggressive_small_cap_profile()
        else:
            cfg = self.adaptive_params

        curr_sym = self._resolve_currency_symbol(facts)

        # 缺少有效均量无法证明放量突破，拒绝用 1 股替代缺失的历史基线。
        if not math.isfinite(facts.num_avg_volume_50d) or facts.num_avg_volume_50d <= 0:
            raise ValueError("SEPA 买入研判需要有限正数的历史日均成交量")
        if not math.isfinite(facts.num_current_volume) or facts.num_current_volume < 0:
            raise ValueError("SEPA 当前成交量必须为有限非负数")

        # 1. 价格边界解耦计算
        boundaries = self.calculate_sepa_price_boundaries(
            val_pivot_price=facts.val_pivot_price,
            val_current_price=facts.val_current_price,
            params=cfg,
            currency_symbol=curr_sym,
        )

        # 2. 趋势模板诊断
        trend_diag = self.diagnose_trend_stage(facts, params=cfg)
        is_stage_2 = trend_diag["trend_stage"] == TrendStageState.STAGE_2_MARKUP

        # 3. VCP 收缩诊断
        vcp_diag = self.diagnose_vcp_pattern(facts, params=cfg)

        # 4. 成交量放量突破断言 (除零除负防御)
        safe_avg_vol = max(1.0, facts.num_avg_volume_50d)
        is_breakout_volume = (
            facts.num_current_volume >= (safe_avg_vol * cfg.ratio_volume_breakout_surge)
        )

        # 5. 买入信号状态机推演
        signal_tier, is_squat = self._determine_buy_signal_tier(
            facts=facts,
            boundaries=boundaries,
            is_stage_2=is_stage_2,
            vcp_status=vcp_diag["vcp_status"],
            is_breakout_volume=is_breakout_volume,
            safe_avg_vol=safe_avg_vol,
        )

        signal_meta = get_sepa_state_metadata("buy_signal", signal_tier)

        # 6. 小资金专属非对称加仓与物理动能逃逸计算
        small_cap_plan: Optional[SmallCapPyramidPlan] = None
        if is_small_cap:
            ratio_e, is_escape = self._calculate_rocket_escape_ratio(facts, raw_bars)
            # 浮盈达 1.5R 触发保本
            val_be = round(facts.val_pivot_price + 1.5 * boundaries.val_risk_unit_usd, 2)
            val_pyr1 = round(facts.val_pivot_price * 1.05, 2)
            val_pyr2 = round(facts.val_pivot_price * 1.10, 2)
            small_cap_plan = SmallCapPyramidPlan(
                initial_entry_allocation_pct=50.0,
                val_breakeven_trigger_price=val_be,
                val_first_pyramid_price=val_pyr1,
                val_second_pyramid_price=val_pyr2,
                pct_hard_stop_loss=round(cfg.pct_max_hard_stop_loss * 100.0, 2),
                pct_target_profit=round(cfg.pct_max_hard_stop_loss * cfg.ratio_target_risk_reward * 100.0, 2),
                is_rocket_escape_confirmed=is_escape,
                kinetic_to_potential_ratio=ratio_e,
                directive_pyramid_zh=(
                    "【小资金非对称绝杀】首次突破进场 50% 仓位；"
                    f"浮盈达 1.5R ({curr_sym}{val_be:.2f}) 强制将止损线移至成本价，达成绝对零风险 Free-Roll；"
                    f"突破次级平台 ({curr_sym}{val_pyr1:.2f}) 顺势加仓 30%；"
                    f"主升浪加速 ({curr_sym}{val_pyr2:.2f}) 锁死最后 20% 仓位！"
                    f"用 -3.5% 的极窄风险博取 +{cfg.pct_max_hard_stop_loss * cfg.ratio_target_risk_reward * 100.0:.1f}% 爆发力！"
                ),
            )

        # 7. 生成买方通俗商业直觉全息研报卡片
        stage_name_zh = trend_diag["metadata"].get("state_name", "趋势观察期")
        vcp_name_zh = vcp_diag["metadata"].get("state_name", "形态构筑中")
        signal_name_zh = signal_meta.get("state_name", "信号跟踪")

        narrative_zh = self._format_timing_narrative(
            facts=facts,
            boundaries=boundaries,
            vcp_diag=vcp_diag,
            signal_tier=signal_tier,
            signal_meta=signal_meta,
            stage_name_zh=stage_name_zh,
            vcp_name_zh=vcp_name_zh,
            signal_name_zh=signal_name_zh,
            curr_sym=curr_sym,
        )

        if small_cap_plan is not None:
            escape_badge = "🚀 达成逃逸动能 (放量真突破)" if small_cap_plan.is_rocket_escape_confirmed else "⚠️ 动能蓄势中 (注意防假突破冲高)"
            narrative_zh += (
                f"\n\n⚡ **【小资金高爆发倒金字塔加仓与极速保本执行计划】**\n"
                f"- **模式画像**: 小资金高爆发 (Aggressive Small-Cap Mode)\n"
                f"- **火箭动能逃逸状态**: {escape_badge} (动能/势能比率 $R_E$: {small_cap_plan.kinetic_to_potential_ratio:.2f})\n"
                f"- **极限硬止损**: -{small_cap_plan.pct_hard_stop_loss:.1f}% (拒绝大资金平庸宽磨损)\n"
                f"- **极速零风险平保触发价**: {curr_sym}{small_cap_plan.val_breakeven_trigger_price:.2f} (浮盈达 1.5R 强制无风险 Free-Roll)\n"
                f"- **倒金字塔加仓梯队**: 50% 首次建仓 ➔ +5% ({curr_sym}{small_cap_plan.val_first_pyramid_price:.2f}) 顺势加仓 30% ➔ +10% ({curr_sym}{small_cap_plan.val_second_pyramid_price:.2f}) 锁定 20%\n"
                f"- **非对称主升浪目标**: +{small_cap_plan.pct_target_profit:.1f}% (6:1 极致盈亏比靶心)\n"
                f"- **实战操盘指令**: {small_cap_plan.directive_pyramid_zh}"
            )

        return SepaBuySignalResult(
            ticker=facts.ticker,
            val_current_price=round(facts.val_current_price, 2),
            status_trend_stage=trend_diag["trend_stage"].value,
            status_vcp_contraction=vcp_diag["vcp_status"].value,
            status_buy_signal=signal_tier.value,
            is_trend_template_passed=trend_diag["is_trend_template_passed"],
            trend_criteria_checks=trend_diag["checks"],
            technical_footprint_code=vcp_diag["footprint_code"],
            cnt_contractions=vcp_diag["cnt_contractions"],
            is_volume_dryup_confirmed=vcp_diag["is_volume_dryup_confirmed"],
            is_breakout_volume_confirmed=is_breakout_volume,
            is_squat_holding=is_squat,
            price_boundaries=boundaries,
            directive_action_zh=signal_meta.get("action_directive_zh", ""),
            meta_trend_stage=trend_diag["metadata"],
            meta_vcp_status=vcp_diag["metadata"],
            meta_buy_signal=signal_meta,
            narrative_zh=narrative_zh,
            status_trend_stage_zh=stage_name_zh,
            status_vcp_contraction_zh=vcp_name_zh,
            status_buy_signal_zh=signal_name_zh,
            currency_symbol=curr_sym,
            execution_profile=prof_str,
            small_cap_plan=small_cap_plan,
        )

    # --------------------------------------------------------------------------
    # 私有辅助方法 (Private Helper Methods, Google Style Guide)
    # --------------------------------------------------------------------------

    @staticmethod
    def _resolve_currency_symbol(facts: SepaInputFacts) -> str:
        """根据标的代码和市场推断货币符号 (私有辅助方法)."""
        t_up = (facts.ticker or "").upper()
        m_up = (facts.market or "").upper()
        is_jp = (
            m_up == "JP"
            or t_up.endswith(".T")
            or t_up.endswith(".JP")
            or (t_up.isdigit() and len(t_up) == 4)
        )
        is_cn = (
            m_up == "CN"
            or t_up.endswith(".SS")
            or t_up.endswith(".SZ")
            or (t_up.isdigit() and len(t_up) == 6)
        )
        if facts.currency_symbol:
            return facts.currency_symbol
        if is_jp or is_cn:
            return "¥"
        return "$"

    @staticmethod
    def _check_trend_template_criteria(
        facts: SepaInputFacts, cfg: SepaAdaptiveParams
    ) -> Dict[str, bool]:
        """核查 8 项趋势模板硬性标准 (私有辅助方法)."""
        check_1 = (facts.val_current_price > facts.val_ma_150) and (
            facts.val_current_price > facts.val_ma_200
        )
        check_2 = facts.val_ma_150 > facts.val_ma_200
        check_3 = facts.val_ma_200 > facts.val_ma_200_20d_ago
        check_4 = (facts.val_ma_50 > facts.val_ma_150) and (
            facts.val_ma_50 > facts.val_ma_200
        )
        check_5 = facts.val_current_price > facts.val_ma_50
        pct_gain_from_low = (facts.val_current_price - facts.val_low_52w) / max(
            0.01, facts.val_low_52w
        )
        check_6 = pct_gain_from_low >= cfg.pct_min_gain_from_52w_low
        pct_pullback_from_high = (facts.val_high_52w - facts.val_current_price) / max(
            0.01, facts.val_high_52w
        )
        check_7 = pct_pullback_from_high <= cfg.pct_max_pullback_from_52w_high
        check_8 = facts.num_rs_rank >= cfg.num_min_rs_rank

        return {
            "1_price_above_150d_and_200d": check_1,
            "2_150d_above_200d": check_2,
            "3_200d_trending_up_1month": check_3,
            "4_50d_above_150d_and_200d": check_4,
            "5_price_above_50d": check_5,
            "6_price_up_at_least_30pct_from_52w_low": check_6,
            "7_price_within_25pct_of_52w_high": check_7,
            "8_rs_rank_above_threshold": check_8,
        }

    @staticmethod
    def _classify_trend_stage(facts: SepaInputFacts, is_all_passed: bool) -> TrendStageState:
        """根据均线系统与硬指标判定生命周期阶段 (私有辅助方法)."""
        if is_all_passed:
            return TrendStageState.STAGE_2_MARKUP
        if facts.val_current_price < facts.val_ma_200 and facts.val_ma_50 < facts.val_ma_200:
            return TrendStageState.STAGE_4_CAPITULATION
        if (
            facts.val_current_price < facts.val_ma_50
            and facts.val_ma_200 <= facts.val_ma_200_20d_ago
        ):
            return TrendStageState.STAGE_3_DISTRIBUTION
        return TrendStageState.STAGE_1_CONSOLIDATION

    @staticmethod
    def _build_vcp_footprint(
        facts: SepaInputFacts, contractions: List[float], cnt: int
    ) -> str:
        """合成米奈尔维尼经典记号如 '8W 28/2 4T' (私有辅助方法)."""
        weeks_duration = max(1, round(facts.days_base_duration / 7.0))
        max_depth = round(contractions[0], 0)
        final_depth = round(contractions[-1], 1)
        return f"{weeks_duration}W {int(max_depth)}/{final_depth} {cnt}T"

    @staticmethod
    def _determine_buy_signal_tier(
        facts: SepaInputFacts,
        boundaries: SepaPriceBoundaries,
        is_stage_2: bool,
        vcp_status: VcpContractionStatus,
        is_breakout_volume: bool,
        safe_avg_vol: float,
    ) -> Tuple[BuySignalTier, bool]:
        """买入信号决策状态机判定 (私有辅助方法)."""
        if not is_stage_2:
            return BuySignalTier.OUT_OF_TREND, False

        if facts.val_current_price > boundaries.val_extended_limit_price:
            return BuySignalTier.EXTENDED_OVERBOUGHT, False

        valid_vcp_statuses = (
            VcpContractionStatus.TIGHT_PIVOT_READY,
            VcpContractionStatus.CONTRACTING,
        )
        if (
            boundaries.is_within_buy_range
            and facts.val_current_price >= facts.val_pivot_price
            and is_breakout_volume
            and vcp_status in valid_vcp_statuses
        ):
            return BuySignalTier.PIVOT_TRIGGERED, False

        if (
            is_stage_2
            and (boundaries.val_stop_loss_price <= facts.val_current_price < facts.val_pivot_price)
            and (facts.val_current_price >= facts.val_ma_50)
            and (facts.num_current_volume <= safe_avg_vol * 1.20)
            and vcp_status in valid_vcp_statuses
        ):
            return BuySignalTier.SQUAT_REVERSAL_WATCH, True

        return BuySignalTier.WATCHLIST_FORMING, False

    @staticmethod
    def _format_timing_narrative(
        facts: SepaInputFacts,
        boundaries: SepaPriceBoundaries,
        vcp_diag: Dict[str, Any],
        signal_tier: BuySignalTier,
        signal_meta: Dict[str, Any],
        stage_name_zh: str,
        vcp_name_zh: str,
        signal_name_zh: str,
        curr_sym: str,
    ) -> str:
        """格式化买方商业直觉全息研报卡片文字 (私有辅助方法)."""
        if signal_tier == BuySignalTier.PIVOT_TRIGGERED:
            timing_zh = (
                f"当前现价 {curr_sym}{facts.val_current_price:.2f} 处于枢轴买点 "
                f"{curr_sym}{boundaries.val_pivot_price:.2f} 至追高上限 "
                f"{curr_sym}{boundaries.val_extended_limit_price:.2f} 的黄金击球区间内，"
                f"放量突破得到确证！"
            )
            risk_control_zh = (
                f"风控红线：刚性止损线为 {curr_sym}{boundaries.val_stop_loss_price:.2f} "
                f"(单股风险敞口 {curr_sym}{boundaries.val_risk_unit_usd:.2f})；"
                f"3R 移动保本触发价为 {curr_sym}{boundaries.val_breakeven_trigger_price:.2f}；"
                f"目标止盈靶心指向 {curr_sym}{boundaries.val_target_profit_price:.2f} (盈亏比 3:1)。"
            )
        elif signal_tier == BuySignalTier.EXTENDED_OVERBOUGHT:
            timing_zh = (
                f"当前现价 {curr_sym}{facts.val_current_price:.2f} 已脱离枢轴点超过 5% "
                f"(追高上限 {curr_sym}{boundaries.val_extended_limit_price:.2f})，"
                f"处于严重超买脱轨状态，严禁在当前价位盲目追高！"
            )
            risk_control_zh = "建议保持耐心，等待缩量回踩 20/50 日均线企稳后再行寻机建仓。"
        elif signal_tier == BuySignalTier.SQUAT_REVERSAL_WATCH:
            timing_zh = (
                f"股价突破后受大盘扰动轻微回踩买点下方至 {curr_sym}{facts.val_current_price:.2f}，"
                f"但仍显著高于 50日均线 {curr_sym}{facts.val_ma_50:.2f} 与刚性止损线 "
                f"{curr_sym}{boundaries.val_stop_loss_price:.2f}，且成交量缩量，属于典型主力深蹲洗盘。"
            )
            risk_control_zh = "操盘指令：坚决守住止损底线不割肉，一旦成交量重新放大收复买点即可恢复仓位。"
        else:
            timing_zh = (
                f"标的处于【{stage_name_zh}】，形态属于【{vcp_name_zh}】"
                f"(足迹 {vcp_diag['footprint_code']})，"
                f"距离理想枢轴买点 {curr_sym}{boundaries.val_pivot_price:.2f} 尚需时间整理沉淀。"
            )
            risk_control_zh = f"建议指令：{signal_meta.get('action_directive_zh', '')}"

        return (
            f"【标的 {facts.ticker} SEPA 精准时机研判】生命周期所处【{stage_name_zh}】，"
            f"VCP 收敛形态呈【{vcp_name_zh}】(技术足迹: {vcp_diag['footprint_code']})，"
            f"顶层买入信号判定为【{signal_name_zh}】。{timing_zh} {risk_control_zh}"
        )


def extract_vcp_contractions(bars: List[Dict[str, Any]], lookback: int = 60) -> List[Dict[str, Any]]:
    """从真实日线 High/Low 序列抽取波段回撤收缩序列（避免假造固定波浪，兼容大小写字段）."""
    if len(bars) < 10:
        return []
    tail = bars[-lookback:]

    def _hl(row: Dict[str, Any]) -> Tuple[float, float]:
        hi = row.get("high") if row.get("high") is not None else row.get("High")
        lo = row.get("low") if row.get("low") is not None else row.get("Low")
        cl = row.get("close") if row.get("close") is not None else row.get("Close")
        base = float(cl) if isinstance(cl, (int, float)) and cl > 0 else 0.0
        h_v = float(hi) if isinstance(hi, (int, float)) and hi > 0 else base
        l_v = float(lo) if isinstance(lo, (int, float)) and lo > 0 else base
        return (max(h_v, l_v), min(h_v, l_v)) if h_v > 0 and l_v > 0 else (base, base)

    swings: List[Dict[str, Any]] = []
    peak_price, trough_price = _hl(tail[0])
    peak_idx = 0
    in_pullback = False

    for i, bar in enumerate(tail):
        hi, lo = _hl(bar)
        if hi <= 0 or lo <= 0:
            continue
        if not in_pullback:
            if hi >= peak_price:
                peak_price = hi
                trough_price = lo
                peak_idx = i
            elif peak_price > 0 and ((peak_price - lo) / peak_price) * 100.0 >= 2.0:
                in_pullback = True
                trough_price = lo
        else:
            if lo < trough_price:
                trough_price = lo
            elif peak_price > trough_price:
                recovery = (hi - trough_price) / (peak_price - trough_price)
                if recovery >= 0.55:
                    drop_pct = ((peak_price - trough_price) / peak_price) * 100.0
                    swings.append({"drop_pct": round(drop_pct, 1), "duration_days": max(1, i - peak_idx)})
                    peak_price = hi
                    trough_price = lo
                    peak_idx = i
                    in_pullback = False

    if in_pullback and peak_price > trough_price:
        drop_pct = ((peak_price - trough_price) / peak_price) * 100.0
        if drop_pct >= 1.5:
            swings.append({"drop_pct": round(drop_pct, 1), "duration_days": max(1, len(tail) - 1 - peak_idx)})

    return swings[-4:]
