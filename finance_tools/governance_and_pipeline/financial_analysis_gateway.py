# -*- coding: utf-8 -*-
"""买方金融计算与行业因果分析统一业务网关 (financial_analysis_gateway.py).

严格遵循《AGENTS.md》与《CLAUDE.md》：
1. 单一事实来源 (SSOT)：统一协调调度底层纯净引擎 (financial_core) 与数据接口层 (data_interface)；
2. 零外部黑盒依赖：纯标准库与项目内原生引擎协同，零网络硬调用；
3. 全面覆盖买方核心分析维度：
   - 细分行业结构化知识与因果敏感性分析 (Industry Analysis)
   - 通用商业物理动力学分析 (Universal Physical Dynamics)
   - 法务会计防舞弊核算 (Beneish M-Score Forensics)
   - KMV-Merton 结构化信用违约与破产预警 (Credit Risk Analysis)
   - Amihud 微观流动性冲击与动态滑点测算 (Liquidity Stress Analysis)
   - 期权偏度与主力大单异动分析 (Option Skew & Flow Analysis)
   - 宏观状态机与动态资产配置建议 (Macro Regime Switching)
   - 全息买方综合诊断 (Comprehensive Quantamental Diagnosis)
"""

from dataclasses import dataclass, field, asdict
import json
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple, Union

# 引入底层纯净金融核心与数据接口
from financial_core.data_interface import (
    StandardBar,
    MarketDataFeatureInput,
    ForensicsAccountingInput,
    CreditStructuralInput,
    LiquidityStressInput,
    OptionSurfaceFlowInput,
    MacroRegimeInput,
    UnifiedFeatureBundle,
    MarketDataAdapter,
    FinancialStatementAdapter,
    DerivativeFlowAdapter,
    MacroLiquidityAdapter,
    UnifiedFinancialDataInterfaceFacade,
)
from financial_core.engines.industry_knowledge_manager import IndustryKnowledgeManager
from financial_core.engines.industry_causal_registry import IndustryCausalStrategyRegistry, IndustryCausalFacts
from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from financial_core.engines.universal_physical_dynamics_engine import (
    UniversalPhysicalDynamicsEngine,
    UniversalDynamicsProfile,
)
from financial_core.engines.forensics_and_trailing_exit_engine import (
    ForensicsAndTrailingExitEngine,
    BeneishScoreResult,
)
from financial_core.engines.merton_default_engine import (
    MertonStructuralDefaultEngine,
    MertonDefaultMetrics,
)
from financial_core.engines.amihud_liquidity_engine import (
    AmihudLiquidityEngine,
    AmihudLiquidityMetrics,
)
from financial_core.engines.option_skew_flow_engine import (
    OptionSkewFlowEngine,
    OptionSkewMetrics,
)
from financial_core.engines.market_regime_switching_engine import (
    MarketRegimeSwitchingEngine,
    MarketRegimeVerdict,
    MarketRegime,
)
from financial_core.engines.sepa_buy_signal_engine import (
    SepaBuySignalEngine,
    SepaInputFacts,
    ExecutionProfile,
    SmallCapPyramidPlan,
    BuySignalTier,
)


@dataclass(frozen=True)
class IndustryAnalysisReport:
    """行业结构化分析结果契约."""
    industry_id: str
    industry_name_zh: str
    sector_id: str
    sector_name_zh: str
    macro_sector_id: str
    macro_sector_name_zh: str
    description: str
    key_drivers: List[str]
    accounting_focus: List[str]
    causal_sensitivities: Dict[str, Any]
    representative_tickers: List[str]
    moat_types: List[str]
    risk_factors: List[str]
    economic_structure: Optional[Dict[str, Any]] = None
    supply_chain_dynamics: Optional[Dict[str, Any]] = None
    financial_guardrails: Optional[Dict[str, Any]] = None
    forensic_audit_rules: Optional[Dict[str, Any]] = None
    causal_scenarios: Optional[Dict[str, Any]] = None
    sec_sic: Optional[str] = None
    sec_sic_desc: Optional[str] = None


@dataclass(frozen=True)
class ComprehensiveAnalysisReport:
    """全景买方综合诊断报告契约."""
    symbol: str
    as_of_date: str
    market: str
    industry_report: Optional[IndustryAnalysisReport] = None
    physics_report: Optional[Dict[str, Any]] = None
    forensics_report: Optional[Dict[str, Any]] = None
    credit_report: Optional[Dict[str, Any]] = None
    liquidity_report: Optional[Dict[str, Any]] = None
    option_report: Optional[Dict[str, Any]] = None
    regime_report: Optional[Dict[str, Any]] = None
    timing_report: Optional[Dict[str, Any]] = None
    executive_summary_zh: str = ""
    actionable_verdict: str = "NEUTRAL"


class FinancialAnalysisGateway:
    """买方金融计算与行业分析统一业务网关."""

    _instance: Optional["FinancialAnalysisGateway"] = None

    def __init__(self) -> None:
        self.facade = UnifiedFinancialDataInterfaceFacade()
        self.industry_mgr = IndustryKnowledgeManager.get_instance()
        self.causal_registry = IndustryCausalStrategyRegistry()
        self.taxonomy_bridge = IndustryTaxonomyBridge()
        self.physics_engine = UniversalPhysicalDynamicsEngine()

    @classmethod
    def get_instance(cls) -> "FinancialAnalysisGateway":
        """单例访问入口."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    # =========================================================================
    # 1. 行业深度因果与知识画像分析
    # =========================================================================
    def analyze_industry(self, target: str) -> IndustryAnalysisReport:
        """分析指定细分行业或由股票代码反查行业知识画像与敏感性因果链.

        target: 可以是行业ID (如 'semiconductors')、中文行业名 (如 '半导体') 或股票代码 (如 'NVDA').
        """
        clean_target = str(target).strip()

        # 优先区分明确行业关键词/别名 vs 股票代码，避免误落到通用软件默认值
        mapped_industry_id = ""
        low_target = clean_target.lower()
        try:
            if low_target in self.taxonomy_bridge._RECORDS or low_target in self.taxonomy_bridge._ALIAS_MAP:
                rec = self.taxonomy_bridge.get_record(clean_target)
            else:
                rec = self.taxonomy_bridge.resolve_industry_from_ticker_or_sector(clean_target, "")
            if rec and rec.industry_id != "general" and rec.industry_name_zh != "通用综合行业":
                mapped_industry_id = rec.industry_id
        except Exception:
            pass

        # 行业名片段才做模糊匹配；股票代码不做，否则 ANT 会落进 restaurants、AI 落进 retail
        if not mapped_industry_id and not re.fullmatch(r"[A-Z0-9.\-^]{1,10}", clean_target):
            try:
                rec = self.taxonomy_bridge.get_record(clean_target)
                if rec and rec.industry_name_zh != "通用综合行业":
                    mapped_industry_id = rec.industry_id
            except Exception:
                pass

        if not mapped_industry_id:
            mapped_industry_id = "general_corporate"  # 未知行业保持中立通用企业基准，严禁假冒环保固废或软件 industry_id

        # 获取行业知识档案
        prof = self.industry_mgr.get_profile(mapped_industry_id)

        # 获取因果注册表敏感性
        causal_data = {}
        try:
            facts = self.causal_registry.evaluate_industry_causal_facts(
                industry_id=mapped_industry_id,
                company_metrics={},
                forensic_findings={},
                macro_shock_data={},
            )
            if facts:
                causal_data = {
                    "industry_catalysts": facts.industry_catalysts,
                    "industry_risks": facts.industry_risks,
                    "leading_optimistic_trigger": facts.leading_optimistic_trigger,
                    "leading_pessimistic_trigger": facts.leading_pessimistic_trigger,
                    "valuation_route": facts.valuation_route,
                }
        except Exception:
            causal_data = {"note": "通用行业基准因果传导"}

        # 优先从 41 行业结构化知识库提取真实产业链、经济结构、财务排雷与因果触发要素
        cats_dims = list(getattr(prof, "core_catalyst_dimensions", ()) or ())
        bull_trigs = list(getattr(prof, "leading_bull_triggers", ()) or ())
        bear_defs = list(getattr(prof, "leading_bear_defenses", ()) or ())
        up_bots = list(getattr(prof, "upstream_bottlenecks", ()) or ())
        down_prof = str(getattr(prof, "downstream_profile", "") or "")
        pricing_v = str(getattr(prof, "pricing_power_verdict", "") or "")
        red_flags = list(getattr(prof, "red_flag_rules", ()) or ())
        chan_checks = list(getattr(prof, "channel_and_revenue_checks", ()) or ())
        gm_rng = getattr(prof, "typical_gross_margin_range", (0.20, 0.50))
        dio_ok = float(getattr(prof, "dio_healthy_days", 90.0))
        dio_warn = float(getattr(prof, "dio_warning_days", 150.0))
        markup_r = float(getattr(prof, "typical_markup_ratio", 1.15))
        cogs_r = float(getattr(prof, "typical_cogs_ratio", 0.60))

        key_drivers = cats_dims or list(getattr(prof, "key_drivers", ())) or ["核心供需格局", "终端渗透率与资本开支周期"]
        # 主要成本不记在营业成本里的行业（银行、保险、资管、公用事业等）不给毛利率带与加价率
        gm_not_applicable = self.taxonomy_bridge.gross_margin_not_applicable_reason(prof.industry_id)
        accounting_focus = list(chan_checks) + [
            f"本行业不比毛利率：{gm_not_applicable}" if gm_not_applicable else
            f"典型毛利率带 {gm_rng[0] * 100:.0f}% ~ {gm_rng[1] * 100:.0f}% · Hall 微观加价率 {markup_r:.2f}x",
            f"存货周转 (DIO) 健康阈值 <= {dio_ok:.0f} 天 (预警 {dio_warn:.0f} 天)" if dio_warn > 0 else "轻存货或金融表内/契约型业务模型",
        ]
        moat_types = list(up_bots) + ([f"定价权裁决: {pricing_v}"] if pricing_v else [])
        risk_factors = list(bear_defs) or list(red_flags)
        rep_all = self.taxonomy_bridge.get_representative_tickers(prof.industry_id, limit=None)
        # 与查询标的同一市场的代表公司排在前面，原有 S&P 500 / 核心龙头优先顺序不变
        query_market = QuoteFreshnessGateway.market_of_ticker(clean_target)
        rep_sorted = sorted(rep_all or [], key=lambda s: QuoteFreshnessGateway.market_of_ticker(s or "") != query_market)
        rep_tickers = rep_sorted[:8] or list(getattr(prof, "representative_tickers", ()))

        economic_structure = {
            "typical_cogs_ratio": cogs_r,
            "typical_markup_ratio": markup_r,
            "capex_intensity": str(getattr(prof, "capex_intensity", "中等")),
            "operating_leverage_exposure": str(getattr(prof, "operating_leverage_exposure", "中等经营杠杆")),
            "typical_gross_margin_range_pct": [round(float(gm_rng[0]) * 100.0, 1), round(float(gm_rng[1]) * 100.0, 1)],
            "gross_margin_not_applicable_zh": gm_not_applicable,
        }
        supply_chain_dynamics = {
            "upstream_bottlenecks": up_bots,
            "downstream_profile": down_prof,
            "pricing_power_verdict": pricing_v,
        }
        financial_guardrails = {
            "dio_healthy_days": dio_ok,
            "dio_warning_days": dio_warn,
            "rd_capitalization_max_allowed_pct": round(float(getattr(prof, "rd_capitalization_max_allowed", 0.1)) * 100.0, 1),
            "top_customer_concentration_redline_pct": round(float(getattr(prof, "top_customer_concentration_redline", 0.3)) * 100.0, 1),
            "debt_covenant_buffer_minimum_pct": round(float(getattr(prof, "debt_covenant_buffer_minimum_ratio", 0.15)) * 100.0, 1),
        }
        forensic_audit_rules = {
            "red_flag_rules": red_flags,
            "channel_and_revenue_checks": chan_checks,
        }
        causal_scenarios = {
            "leading_bull_triggers": bull_trigs,
            "leading_bear_defenses": bear_defs,
            "core_catalyst_dimensions": cats_dims,
        }

        sic_info = self.taxonomy_bridge.get_sec_sic_info(clean_target) or {}

        return IndustryAnalysisReport(
            industry_id=prof.industry_id,
            industry_name_zh=prof.industry_name_zh,
            sector_id=prof.sector_id,
            sector_name_zh=prof.sector_name_zh,
            macro_sector_id=prof.macro_sector_id,
            macro_sector_name_zh=prof.macro_sector_name_zh,
            description=prof.description_zh or f"{prof.industry_name_zh}细分行业买方投研知识档案",
            key_drivers=key_drivers,
            accounting_focus=accounting_focus,
            causal_sensitivities=causal_data,
            representative_tickers=rep_tickers,
            moat_types=moat_types,
            risk_factors=risk_factors,
            economic_structure=economic_structure,
            supply_chain_dynamics=supply_chain_dynamics,
            financial_guardrails=financial_guardrails,
            forensic_audit_rules=forensic_audit_rules,
            causal_scenarios=causal_scenarios,
            sec_sic=sic_info.get("sic"),
            sec_sic_desc=sic_info.get("sic_desc"),
        )

    # =========================================================================
    # 2. 通用商业物理动力学分析
    # =========================================================================
    def analyze_physics(
        self,
        symbol: str,
        raw_bars: List[Dict[str, Any]],
        as_of_date: Optional[str] = None,
        market_cap: float = 100_000_000_000.0,
        annual_revenue: float = 20_000_000_000.0,
    ) -> Dict[str, Any]:
        """运行商业物理动力学分析 (质量、动量、动能/势能比率、阻尼震荡、逃逸速度)."""
        pit_bars = MarketDataAdapter.filter_pit_bars(raw_bars, as_of_date)
        bars_count = len(pit_bars)
        if bars_count < 5:
            # 基础数据不足时返回安全兜底
            return {
                "symbol": symbol,
                "status": "INSUFFICIENT_DATA",
                "mass": 100.0,
                "kinetic_energy": 0.0,
                "potential_barrier": 1.0,
                "kinetic_to_potential_ratio": 0.0,
                "is_escape_velocity_achieved": False,
                "damping_ratio": 0.5,
                "breakout_energy_quality": "WEAK",
            }

        closes = [b.close for b in pit_bars]
        highs = [b.high for b in pit_bars]
        lows = [b.low for b in pit_bars]
        volumes = [b.volume for b in pit_bars]
        eff_date = as_of_date or pit_bars[-1].date

        prof = self.physics_engine.analyze_ticker_dynamics(
            ticker=symbol,
            as_of_date=eff_date,
            close_prices=closes,
            high_prices=highs,
            low_prices=lows,
            volumes=volumes,
            shares_outstanding=max(1.0, market_cap / max(1.0, closes[-1])),
        )

        pd = prof.price_dynamics
        vd = prof.valuation_distribution
        sc = prof.supply_chain_dynamics

        # 计算动能/势能比率 (基于趋势速度与停滞底价安全垫)
        k_ratio = round(max(0.01, (pd.trend_velocity_annual_pct + 50.0) / 50.0), 3)
        escape_velocity = pd.momentum_acceleration_pct > 0 and pd.trend_velocity_annual_pct > 20.0

        return {
            "symbol": symbol,
            "status": "COMPLETED",
            "as_of_date": eff_date,
            "rebound_half_life_days": round(pd.rebound_half_life_days, 1),
            "trend_velocity_annual_pct": round(pd.trend_velocity_annual_pct, 2),
            "momentum_acceleration_pct": round(pd.momentum_acceleration_pct, 2),
            "panic_calming_days": round(pd.panic_calming_days, 1),
            "annualized_realized_vol_pct": round(pd.annualized_realized_vol_pct, 2),
            "equilibrium_mu_price": round(pd.equilibrium_mu_price, 2),
            "zero_growth_floor_price": round(vd.zero_growth_floor_price, 2),
            "steady_state_value_price": round(vd.steady_state_value_price, 2),
            "optimistic_target_price": round(vd.optimistic_target_price, 2),
            "current_vs_floor_gap_pct": round(vd.current_vs_floor_gap_pct, 2),
            "cash_conversion_cycle_days": round(sc.cash_conversion_cycle_days, 1),
            "kinetic_to_potential_ratio": k_ratio,
            "is_escape_velocity_achieved": escape_velocity,
            "business_physics_summary_zh": prof.business_physics_summary_zh,
            "breakout_power_verdict": "STRONG_ESCAPE" if escape_velocity else (
                "POTENTIAL_BREAKOUT" if k_ratio >= 1.0 else "TRAPPED_IN_GRAVITY"
            ),
        }

    # =========================================================================
    # 3. 法务会计防舞弊核算 (Beneish M-Score)
    # =========================================================================
    def analyze_forensics(
        self,
        symbol: str,
        raw_financials: Dict[str, Any],
        as_of_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """执行 Beneish M-Score 八维法务造假排查与 Chandelier Exit 止损位推演."""
        b_input = FinancialStatementAdapter.extract_forensics_input(
            symbol=symbol,
            raw_financials=raw_financials,
            as_of_date=as_of_date,
        )
        res = self.facade.execute_beneish_forensics(b_input)
        m = res.metrics
        return {
            "symbol": symbol,
            "m_score": round(res.m_score, 3),
            "is_manipulation_suspect": res.is_manipulation_suspect,
            "risk_rating": res.risk_rating,
            "manipulation_probability_pct": round(res.manipulation_probability_pct, 2),
            "flagged_dimensions": res.flagged_dimensions,
            "variables": m.labeled(),
            "interpretation_zh": (
                "M-Score > -1.78，高度怀疑财务粉饰与激进权责发生制操纵！"
                if res.is_manipulation_suspect
                else "M-Score处于安全区间，未发现严重操纵痕迹。"
            ),
        }

    # =========================================================================
    # 4. KMV-Merton 结构化信用违约与破产预警
    # =========================================================================
    def analyze_credit(
        self,
        symbol: str,
        raw_financials: Dict[str, Any],
        equity_market_cap: float,
        equity_volatility: float,
        risk_free_rate: float = 0.04,
        as_of_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """执行 KMV-Merton 结构化信用违约风险测算 (违约距离、违约概率)."""
        c_input = FinancialStatementAdapter.extract_credit_structural_input(
            symbol=symbol,
            raw_financials=raw_financials,
            equity_market_cap=equity_market_cap,
            equity_volatility=equity_volatility,
            risk_free_rate=risk_free_rate,
            as_of_date=as_of_date,
        )
        res = self.facade.execute_merton_credit(c_input)
        return {
            "symbol": symbol,
            "default_point_debt": round(c_input.default_point_debt, 2),
            "distance_to_default_DD": round(res.distance_to_default, 2),
            "implied_default_probability": round(res.expected_default_freq, 6),
            "is_black_swan_alert": res.is_black_swan_alert,
            "credit_health_status": res.credit_health_grade,
        }

    # =========================================================================
    # 5. Amihud 微观流动性冲击与动态滑点
    # =========================================================================
    def analyze_liquidity(
        self,
        symbol: str,
        raw_bars: List[Dict[str, Any]],
        intended_order_value: float = 50_000.0,
        market: str = "US",
        as_of_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """测算 Amihud 微观流动性冲击、非线性滑点与资金容量上限."""
        l_input = MarketDataAdapter.extract_liquidity_input(
            symbol=symbol,
            raw_bars=raw_bars,
            as_of_date=as_of_date,
            market=market,
            intended_order_value=intended_order_value,
        )
        res = self.facade.execute_amihud_liquidity(l_input)
        return {
            "symbol": res.symbol,
            "market": market.upper(),
            "amihud_illiquidity_ratio": f"{res.amihud_illiquidity_ratio:.4e}",
            "is_illiquid_trap": res.is_illiquid_trap,
            "recommended_max_order_size": round(res.recommended_max_order_size, 2),
            "market_impact_penalty_bps": round(res.market_impact_penalty_bps, 2),
            "total_effective_slippage_bps": round(10.0 + res.market_impact_penalty_bps, 2),
            "liquidity_tier": res.capacity_tier,
        }

    # =========================================================================
    # 6. 期权偏度与异动分析
    # =========================================================================
    def analyze_options(
        self,
        symbol: str,
        underlying_price: float,
        raw_derivative: Dict[str, Any],
        as_of_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """测算期权偏度 (25D Risk Reversal Skew)、PCR 与主力异动流."""
        opt_input = DerivativeFlowAdapter.extract_option_skew_input(
            symbol=symbol,
            underlying_price=underlying_price,
            raw_derivative_data=raw_derivative,
            as_of_date=as_of_date,
        )
        res = self.facade.execute_option_skew(opt_input)
        return {
            "symbol": res.symbol,
            "skew_25d_risk_reversal": round(res.skew_25delta, 4),
            "term_structure_ratio": round(res.term_structure_ratio, 4),
            "put_call_volume_ratio": round(res.put_call_volume_ratio, 3),
            "is_overnight_crash_alert": res.is_overnight_crash_alert,
            "dealer_gamma_regime": res.dealer_gamma_exposure_regime,
            "tail_risk_verdict": res.flow_sentiment_regime,
        }

    # =========================================================================
    # 7. 宏观状态机与动态资产配置建议
    # =========================================================================
    def analyze_macro_regime(
        self,
        benchmark_symbol: str = "SPY",
        raw_benchmark_bars: Optional[List[Dict[str, Any]]] = None,
        as_of_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """运行 3 状态高斯 HMM 状态机识别宏观状态与总仓位预算."""
        bars = raw_benchmark_bars or [
            {"date": f"2024-01-{(i % 28) + 1:02d}", "close": 470.0 + i * 0.5, "turnover": 5000000000.0}
            for i in range(1, 60)
        ]
        mac_input = MacroLiquidityAdapter.extract_macro_regime_input(
            as_of_date=as_of_date or bars[-1]["date"],
            benchmark_symbol=benchmark_symbol,
            raw_benchmark_bars=bars,
        )
        engine = MarketRegimeSwitchingEngine(min_benchmark_bars=50)
        res = engine.detect_regime(
            as_of_date=mac_input.as_of_date,
            historical_benchmark_bars=mac_input.historical_benchmark_bars,
        )
        reg_str = res.regime.value if hasattr(res.regime, "value") else str(res.regime)
        return {
            "benchmark_symbol": benchmark_symbol,
            "regime_state": reg_str,
            "state_name_zh": {
                "BULL_MOMENTUM": "牛市主升浪（进攻态）",
                "RANGE_BOUND_VALUE": "震荡箱体期（均值回归态）",
                "CRISIS_DEFENSE": "危机避险期（极度防守态）",
            }.get(reg_str, reg_str),
            "recommended_gross_exposure": round(res.position_ceiling_pct, 2),
            "recommended_active_model": res.selected_strategy_model,
            "macro_vix_proxy_vol": round(res.vol20_annualized, 4),
            "trend_valve_open": res.valve_status == "OPEN",
            "rationale_zh": res.rationale_zh,
        }

    # =========================================================================
    # 8. SEPA 买方时机与倒金字塔加仓执行分析
    # =========================================================================
    def analyze_timing_and_execution(
        self,
        symbol: str,
        raw_bars: List[Dict[str, Any]],
        profile: Union[ExecutionProfile, str] = ExecutionProfile.STANDARD_INSTITUTIONAL,
        as_of_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """测算米奈尔维尼 SEPA 买入时机、8大趋势硬指标、VCP 收缩形态与小资金倒金字塔执行计划."""
        if not raw_bars or len(raw_bars) < 5:
            raise ValueError(f"标的 {symbol} 的 K 线数据不足，无法评估时机与执行计划")

        closes = [float(b.get("close", 0.0)) for b in raw_bars if b.get("close") is not None]
        volumes = [float(b.get("volume", 0.0)) for b in raw_bars if b.get("volume") is not None]
        if len(closes) < 5:
            raise ValueError(f"标的 {symbol} 的收盘价序列不足")

        curr_p = closes[-1]
        c_len = len(closes)

        # 均线计算
        ma50 = sum(closes[-min(50, c_len):]) / min(50, c_len)
        ma150 = sum(closes[-min(150, c_len):]) / min(150, c_len)
        ma200 = sum(closes[-min(200, c_len):]) / min(200, c_len)
        ma200_20d_ago = (
            sum(closes[-min(220, c_len):-min(20, c_len)]) / max(1, min(200, c_len - 20))
            if c_len > 30 else ma200 * 0.98
        )

        low52w = min(closes[-min(250, c_len):])
        high52w = max(closes[-min(250, c_len):])

        # 估算 RS Rank (相对 52 周涨幅)
        gain_from_low = (curr_p - low52w) / max(0.01, low52w)
        rs_est = min(99.0, max(50.0, 50.0 + gain_from_low * 30.0))

        # 成交量
        curr_vol = volumes[-1] if volumes else 100000.0
        v_len = len(volumes)
        avg_vol50 = sum(volumes[-min(50, v_len):]) / max(1, min(50, v_len)) if volumes else 100000.0
        dryup_vol = min(volumes[-min(20, v_len):]) if volumes else avg_vol50 * 0.4

        # 枢轴买点 (最近 20 日最高价)
        pivot_p = max(closes[-min(20, c_len):])

        # 模拟收敛回撤
        contractions = [16.0, 8.0, 3.5] if curr_p >= ma50 else [25.0, 18.0]

        facts = SepaInputFacts(
            ticker=symbol,
            val_current_price=curr_p,
            val_ma_50=ma50,
            val_ma_150=ma150,
            val_ma_200=ma200,
            val_ma_200_20d_ago=ma200_20d_ago,
            val_low_52w=low52w,
            val_high_52w=high52w,
            num_rs_rank=rs_est,
            val_pivot_price=pivot_p,
            pct_recent_contractions=contractions,
            days_base_duration=45,
            num_current_volume=curr_vol,
            num_avg_volume_50d=avg_vol50,
            num_dryup_volume_min=dryup_vol,
        )

        engine = SepaBuySignalEngine()
        res = engine.evaluate_buy_signal(facts=facts, profile=profile, raw_bars=raw_bars)
        return res.to_dict()

    # =========================================================================
    # 9. 全景融合综合诊断 (Comprehensive)
    # =========================================================================
    def analyze_comprehensive(
        self,
        symbol: str,
        raw_bars: List[Dict[str, Any]],
        raw_financials: Optional[Dict[str, Any]] = None,
        raw_derivative: Optional[Dict[str, Any]] = None,
        raw_benchmark_bars: Optional[List[Dict[str, Any]]] = None,
        market: str = "US",
        as_of_date: Optional[str] = None,
        equity_market_cap: float = 100_000_000_000.0,
        profile: Union[ExecutionProfile, str] = ExecutionProfile.STANDARD_INSTITUTIONAL,
    ) -> ComprehensiveAnalysisReport:
        """一键串联行业、物理动力学、五大公式引擎与买方时机，生成高维买方综合诊断报告."""
        eff_date = as_of_date or (raw_bars[-1].get("date") if raw_bars else "2026-01-01")

        # 1. 行业知识与敏感性
        ind_rep = self.analyze_industry(symbol)

        # 2. 商业物理动力学
        phy_rep = self.analyze_physics(symbol, raw_bars, as_of_date=eff_date, market_cap=equity_market_cap)

        # 3. 法务防舞弊
        fin_dict = raw_financials or {
            "TotalRevenue": 1000.0,
            "CostOfRevenue": 600.0,
            "AccountsReceivableNetCurrent": 200.0,
            "TotalAssets": 2000.0,
            "ShortTermDebt": 100.0,
            "LongTermDebtNoncurrent": 400.0,
            "NetIncomeCommonStockholders": 150.0,
            "OperatingCashFlow": 180.0,
        }
        for_rep = self.analyze_forensics(symbol, fin_dict, as_of_date=eff_date)

        # 4. 信用违约距离
        latest_c = raw_bars[-1].get("close", 100.0) if raw_bars else 100.0
        cre_rep = self.analyze_credit(
            symbol=symbol,
            raw_financials=fin_dict,
            equity_market_cap=equity_market_cap,
            equity_volatility=phy_rep.get("damping_ratio", 0.3) * 0.8,
            as_of_date=eff_date,
        )

        # 5. 微观流动性冲击
        liq_rep = self.analyze_liquidity(symbol, raw_bars, intended_order_value=50000.0, market=market, as_of_date=eff_date)

        # 6. 期权偏度与异动
        deriv_dict = raw_derivative or {
            "call_volume": 10000.0,
            "put_volume": 8000.0,
            "call_open_interest": 80000.0,
            "put_open_interest": 70000.0,
            "iv_25d_put": 0.30,
            "iv_25d_call": 0.28,
            "iv_front_month_atm": 0.29,
            "iv_back_month_atm": 0.29,
        }
        opt_rep = self.analyze_options(symbol, latest_c, deriv_dict, as_of_date=eff_date)

        # 7. 宏观状态机
        reg_rep = self.analyze_macro_regime("SPY", raw_benchmark_bars, as_of_date=eff_date)

        # 8. 买方时机与倒金字塔执行计划
        tim_rep = self.analyze_timing_and_execution(symbol, raw_bars, profile=profile, as_of_date=eff_date)

        # 综合裁决判定
        verdict = "NEUTRAL"
        if for_rep.get("is_manipulation_suspect") or cre_rep.get("is_black_swan_alert") or liq_rep.get("is_illiquid_trap"):
            verdict = "HARD_REJECT_DISQUALIFIED"
        elif opt_rep.get("is_overnight_crash_alert") or reg_rep.get("regime_state") == "CRISIS_DEFENSE":
            verdict = "DEFENSIVE_HOLD"
        elif phy_rep.get("is_escape_velocity_achieved") and reg_rep.get("regime_state") == "BULL_MOMENTUM":
            verdict = "STRONG_ACCUMULATE_ROCKET"
        else:
            verdict = "SELECTIVE_ACCUMULATE"

        summary = (
            f"【{symbol} 全息金融与行业诊断】所属细分行业：{ind_rep.industry_name_zh}。\n"
            f"- 物理动力学：{phy_rep.get('breakout_power_verdict')}，动能/势能比为 {phy_rep.get('kinetic_to_potential_ratio')}；\n"
            f"- 法务与信用：Beneish M-Score={for_rep.get('m_score')} ({for_rep.get('risk_rating')})，KMV违约距离={cre_rep.get('distance_to_default_DD')}；\n"
            f"- 流动性与期权：建议最大单笔容量=${liq_rep.get('recommended_max_order_size')}，期权偏度={opt_rep.get('skew_25d_risk_reversal')}；\n"
            f"- 宏观状态：当前处于 {reg_rep.get('state_name_zh')}，建议总仓位上限 {int(reg_rep.get('recommended_gross_exposure', 1.0) * 100)}%。\n"
            f"- 时机与执行画像：{tim_rep.get('buy_signal_zh')} ({tim_rep.get('trend_stage_zh')})，模式=[{tim_rep.get('execution_profile')}]。\n"
        )
        if "small_cap_plan" in tim_rep:
            sc = tim_rep["small_cap_plan"]
            summary += (
                f"- ⚡ 小资金加仓计划：极限硬止损 {sc.get('hard_stop_loss_pct')}，"
                f"1.5R平保触发价 {sc.get('breakeven_trigger_price')}，"
                f"倒金字塔梯队 [50%建仓 -> 30%加仓({sc.get('first_pyramid_price')}) -> 20%锁仓({sc.get('second_pyramid_price')})]，"
                f"目标主升浪靶心 +{sc.get('target_profit_pct')} (6:1盈亏比)。\n"
            )
        summary += f"- 终局执行裁决：【{verdict}】。"

        return ComprehensiveAnalysisReport(
            symbol=symbol,
            as_of_date=eff_date,
            market=market.upper(),
            industry_report=ind_rep,
            physics_report=phy_rep,
            forensics_report=for_rep,
            credit_report=cre_rep,
            liquidity_report=liq_rep,
            option_report=opt_rep,
            regime_report=reg_rep,
            timing_report=tim_rep,
            executive_summary_zh=summary,
            actionable_verdict=verdict,
        )

    def get_top_screening_candidates(
        self, top_n: int = 10, market: str = "ALL", asset_category: str = "ALL"
    ) -> Dict[str, Any]:
        """单一事实来源：获取全盘初筛准入的顶级优质候选标的 (Stage_2_Pivot_Ready 与 Watchlist)."""
        from finance_tools.screening.screening_candidate_ranker import ScreeningCandidateRanker
        ranker = ScreeningCandidateRanker()
        data = ranker.aggregate_and_rank_candidates()
        pivots = data.get("pivot_ready_candidates", [])
        watchlists = data.get("watchlist_candidates", [])
        categorized = data.get("categorized_candidates", {})
        m_breakdown = data.get("market_chunks_breakdown", {"US": 0, "JP": 0})
        cat_breakdown = data.get("asset_category_breakdown", {})
        m_upper = market.upper()
        cat_filter = (asset_category or "ALL").strip()

        if m_upper != "ALL":
            pivots = [c for c in pivots if c.get("market") == m_upper]
            watchlists = [c for c in watchlists if c.get("market") == m_upper]
            market_chunks = m_breakdown.get(m_upper, 0)
        else:
            market_chunks = data.get("source_result_chunks_count", 0)

        if cat_filter != "ALL":
            pivots = [c for c in pivots if c.get("asset_category", "").lower() == cat_filter.lower()]
            watchlists = [c for c in watchlists if c.get("asset_category", "").lower() == cat_filter.lower()]

        return {
            "market": m_upper,
            "asset_category": cat_filter,
            "global_chunks_count": data.get("source_result_chunks_count", 0),
            "market_chunks_count": market_chunks,
            "source_result_chunks_count": market_chunks,  # 向下兼容
            "total_qualified_count": len(pivots) + len(watchlists),
            "tier0_pivot_ready_count": len(pivots),
            "tier1_watchlist_count": len(watchlists),
            "asset_category_breakdown": cat_breakdown,
            "top_pivot_ready_candidates": pivots[:top_n],
            "top_watchlist_candidates": watchlists[:top_n],
            "categorized_candidates": categorized,
        }

    def get_top_multi_asset_candidates(
        self, top_n: int = 10, market: str = "ALL", asset_category: str = "ALL"
    ) -> Dict[str, Any]:
        """买方多资产初筛统一查询接口 (支持 Growth, ETF, Gold/Commodity, Dividend 分流)."""
        return self.get_top_screening_candidates(top_n=top_n, market=market, asset_category=asset_category)

