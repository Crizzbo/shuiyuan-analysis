"""组合在险价值与因子归因引擎 (Portfolio Risk, VaR & Factor Attribution Engine).

遵循 Google Python 编程风格指南与《SPEC-06 资产负债表健康度与信用风险规格书》:
1. 参数法与 Cornish-Fisher 修正 VaR / CVaR:
   - 标准参数法: VaR_alpha = - (mu - z_alpha * sigma) * W;
   - Cornish-Fisher 展开式: 依据样本偏度与超额峰度修正正态分位数 z_alpha，精确刻画厚尾与左偏极端损失风险;
   - 预期尾部损失 CVaR (Expected Shortfall): 度量击穿 VaR 后的平均下行亏损.
2. Ledoit-Wolf 收缩协方差矩阵估计:
   - 解决资产样本量不足或高度相关导致的样本协方差矩阵奇异性与过度拟合;
   - 将样本协方差矩阵向常量相关结构或对角目标阵最优收缩.
3. 组合边际与成分风险分解 (Marginal & Component VaR):
   - 边际风险贡献 (MRC_i = (Sigma @ w)_i / sigma_p);
   - 百分比风险贡献 (Percentage Risk Contribution, PRC_i = w_i * MRC_i / sigma_p)，满足 Euler 风险守恒;
   - 分散化比率 (Diversification Ratio) 与有效风险分散资产数量 (Effective N).
4. Fama-French 多因子归因与系统性/特异性风险剥离:
   - R_i - Rf = alpha + beta_MKT * MKT + beta_SMB * SMB + beta_HML * HML + ... + epsilon;
   - 计算纯 Alpha、因子 Beta 暴露度、t 检验统计量以及特异性风险占比.
5. 历史宏观极端情景压力测试 (Macro Stress Testing):
   - 2008 雷曼次贷危机、2020 新冠流动性挤兑、2022 美联储激进加息紧缩、2024 AI/半导体估值回调等.
"""

# 1. Python 标准库
from dataclasses import dataclass, field
import math
from typing import Any, Dict, List, Optional, Tuple

# 2. 第三方数学与科学计算库
import numpy as np

try:
    from scipy import stats

    _ = stats.kurtosis([1.0, 2.0, 3.0])
    _ = stats.skew([1.0, 2.0, 3.0])
    _ = stats.norm.ppf(0.05)
    _ = stats.t.cdf(2.0, df=10)
except (ImportError, ValueError, AttributeError):

    class _NormFallback:
        """标准正态分布概率密度与分位数函数高精度备用实现."""

        @staticmethod
        def pdf(x: float) -> float:
            return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)

        @staticmethod
        def cdf(x: float) -> float:
            return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

        @classmethod
        def ppf(cls, p: float) -> float:
            if p <= 0.0:
                return -float("inf")
            if p >= 1.0:
                return float("inf")
            if p == 0.5:
                return 0.0
            if p < 0.5:
                t = math.sqrt(-2.0 * math.log(p))
                c0, c1, c2 = 2.515517, 0.802853, 0.010328
                d1, d2, d3 = 1.432788, 0.189269, 0.001308
                x = -(
                    t
                    - ((c2 * t + c1) * t + c0)
                    / (((d3 * t + d2) * t + d1) * t + 1.0)
                )
            else:
                t = math.sqrt(-2.0 * math.log(1.0 - p))
                c0, c1, c2 = 2.515517, 0.802853, 0.010328
                d1, d2, d3 = 1.432788, 0.189269, 0.001308
                x = t - ((c2 * t + c1) * t + c0) / (
                    ((d3 * t + d2) * t + d1) * t + 1.0
                )
            for _ in range(3):
                err = cls.cdf(x) - p
                pdf = cls.pdf(x)
                if abs(pdf) > 1e-15:
                    x -= err / pdf
            return float(x)

    class _TFallback:
        """Student-t 分布累积分布函数高精度数值积分备用实现."""

        @staticmethod
        def pdf(u: float, df: float) -> float:
            coef = math.exp(
                math.lgamma((df + 1) / 2) - math.lgamma(df / 2)
            ) / math.sqrt(math.pi * df)
            return coef * ((1.0 + u * u / df) ** (-(df + 1) / 2))

        @classmethod
        def cdf(cls, t_val: float, df: float) -> float:
            if df <= 0:
                return 0.5
            if t_val == 0:
                return 0.5
            abs_t = abs(t_val)
            n = 200
            h = abs_t / n
            s = cls.pdf(0, df) + cls.pdf(abs_t, df)
            for i in range(1, n):
                w = 4 if i % 2 == 1 else 2
                s += w * cls.pdf(i * h, df)
            prob_half = (h / 3.0) * s
            prob = min(0.5 + prob_half, 1.0)
            return prob if t_val > 0 else (1.0 - prob)

    class _StatsKurtosisFallback:
        """项目原生纯净高精度统计分布备用引擎 (无外置 C 扩展依赖)."""

        norm = _NormFallback()
        t = _TFallback()

        @staticmethod
        def skew(arr: Any) -> float:
            a = np.asarray(arr, dtype=float)
            m = np.mean(a)
            s = np.std(a)
            if s <= 1e-12:
                return 0.0
            return float(np.mean(((a - m) / s) ** 3))

        @staticmethod
        def kurtosis(arr: Any, fisher: bool = True) -> float:
            a = np.asarray(arr, dtype=float)
            m = np.mean(a)
            s = np.std(a)
            if s <= 1e-12:
                return 0.0
            k = float(np.mean(((a - m) / s) ** 4))
            return (k - 3.0) if fisher else k

    stats = _StatsKurtosisFallback()


@dataclass(frozen=True)
class VaRResult:
    """组合或单资产在险价值与尾部风险度量结果数据契约.

    Attributes:
        confidence_level: 置信水平 (例如 0.95 或 0.99).
        time_horizon_days: 时间跨度 (天，如 1天、10天).
        portfolio_value: 组合总市值 / 本金.
        parametric_var: 标准正态分布参数法 VaR (金额).
        parametric_var_pct: 参数法 VaR 百分比.
        cornish_fisher_var: Cornish-Fisher 偏度峰度修正 VaR (金额).
        cornish_fisher_var_pct: 修正 VaR 百分比.
        historical_var: 历史模拟法 VaR (金额).
        historical_var_pct: 历史模拟法 VaR 百分比.
        expected_shortfall_cvar: 条件在险价值 CVaR / Expected Shortfall (金额).
        expected_shortfall_pct: CVaR 百分比.
        sample_skewness: 收益率样本偏度.
        sample_kurtosis: 收益率样本超额峰度 (Normal=0).
        risk_assessment_zh: 买方风险定性评级.
        narrative_zh: 买方通俗全息研报卡片 (去工程符号化).
        currency_symbol: 货币符号 ('$', '¥').
    """

    confidence_level: float
    time_horizon_days: int
    portfolio_value: float
    parametric_var: float
    parametric_var_pct: float
    cornish_fisher_var: float
    cornish_fisher_var_pct: float
    historical_var: Optional[float]
    historical_var_pct: Optional[float]
    expected_shortfall_cvar: float
    expected_shortfall_pct: float
    sample_skewness: float
    sample_kurtosis: float
    risk_assessment_zh: str
    narrative_zh: str = ""
    currency_symbol: str = "$"

    def to_dict(self) -> Dict[str, Any]:
        """序列化为买方可视化卡片字典."""
        return {
            "confidence_level": f"{self.confidence_level*100:.0f}%",
            "time_horizon_days": self.time_horizon_days,
            "portfolio_value": self.portfolio_value,
            "parametric_var": {
                "amount": self.parametric_var,
                "pct": f"{self.parametric_var_pct*100:.2f}%",
            },
            "cornish_fisher_var": {
                "amount": self.cornish_fisher_var,
                "pct": f"{self.cornish_fisher_var_pct*100:.2f}%",
            },
            "historical_var": {
                "amount": self.historical_var,
                "pct": (
                    f"{self.historical_var_pct*100:.2f}%"
                    if self.historical_var_pct is not None
                    else None
                ),
            },
            "expected_shortfall_cvar": {
                "amount": self.expected_shortfall_cvar,
                "pct": f"{self.expected_shortfall_pct*100:.2f}%",
            },
            "sample_skewness": self.sample_skewness,
            "sample_kurtosis": self.sample_kurtosis,
            "risk_assessment": self.risk_assessment_zh,
            "narrative_zh": self.narrative_zh or self.risk_assessment_zh,
            "currency_symbol": self.currency_symbol,
        }


@dataclass(frozen=True)
class RiskDecompositionResult:
    """组合风险分解与风险平价评估结果数据契约.

    Attributes:
        portfolio_volatility_annual: 组合年化总波动率.
        diversification_ratio: 分散化比率 (加权单资产波动率 / 组合波动率).
        effective_n_assets: 权重有效资产数 (1 / sum(w^2)).
        effective_n_risk: 风险平价有效资产数 (1 / sum(prc^2)).
        asset_names: 标的代码列表.
        weights: 资产权重向量.
        volatilities_annual: 单资产年化波动率.
        marginal_risk_contributions: 边际风险贡献 (MRC).
        percentage_risk_contributions: 风险贡献百分比 (PRC, sum=100%).
        is_risk_parity_balanced: 是否接近风险平价 (PRC 离散度 < 10%).
        narrative_zh: 买方通俗全息研报卡片 (去工程符号化).
    """

    portfolio_volatility_annual: float
    diversification_ratio: float
    effective_n_assets: float
    effective_n_risk: float
    asset_names: List[str]
    weights: List[float]
    volatilities_annual: List[float]
    marginal_risk_contributions: List[float]
    percentage_risk_contributions: List[float]
    is_risk_parity_balanced: bool
    narrative_zh: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """序列化为买方可视化卡片字典."""
        return {
            "portfolio_volatility_annual_pct": (
                f"{self.portfolio_volatility_annual*100:.2f}%"
            ),
            "diversification_ratio": self.diversification_ratio,
            "effective_n_assets": self.effective_n_assets,
            "effective_n_risk": self.effective_n_risk,
            "asset_breakdown": [
                {
                    "asset": self.asset_names[i],
                    "weight_pct": f"{self.weights[i]*100:.2f}%",
                    "volatility_annual_pct": f"{self.volatilities_annual[i]*100:.2f}%",
                    "mrc": self.marginal_risk_contributions[i],
                    "prc_pct": f"{self.percentage_risk_contributions[i]:.2f}%",
                }
                for i in range(len(self.asset_names))
            ],
            "is_risk_parity_balanced": self.is_risk_parity_balanced,
            "narrative_zh": self.narrative_zh,
        }


@dataclass(frozen=True)
class FactorAttributionResult:
    """多因子回归与风险收益归因结果数据契约.

    Attributes:
        alpha_annualized: 年化阿尔法超额收益 (对冲因子暴露后的纯 Alpha).
        alpha_t_stat: Alpha t 统计量.
        alpha_p_value: Alpha 显著性 p 值.
        factor_names: 因子名称列表 (MKT, SMB, HML, RMW, CMA 等).
        factor_betas: 各因子 Beta 暴露度字典.
        factor_t_stats: 因子 Beta 显著性 t 值字典.
        r_squared: 因子解释方差比 R^2.
        systematic_risk_pct: 系统性因子风险占比 (R^2 * 100).
        idiosyncratic_risk_pct: 个股特异性/残差风险占比 ((1 - R^2) * 100).
        attribution_summary_zh: 归因文字解读.
        narrative_zh: 买方通俗全息研报卡片 (去工程符号化).
    """

    alpha_annualized: float
    alpha_t_stat: float
    alpha_p_value: float
    factor_names: List[str]
    factor_betas: Dict[str, float]
    factor_t_stats: Dict[str, float]
    r_squared: float
    systematic_risk_pct: float
    idiosyncratic_risk_pct: float
    attribution_summary_zh: str
    narrative_zh: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """序列化为买方可视化卡片字典."""
        return {
            "alpha_annualized_pct": f"{self.alpha_annualized*100:+.2f}%",
            "alpha_t_stat": self.alpha_t_stat,
            "alpha_p_value": self.alpha_p_value,
            "factor_betas": self.factor_betas,
            "factor_t_stats": self.factor_t_stats,
            "r_squared": self.r_squared,
            "systematic_risk_pct": f"{self.systematic_risk_pct:.2f}%",
            "idiosyncratic_risk_pct": f"{self.idiosyncratic_risk_pct:.2f}%",
            "attribution_summary": self.attribution_summary_zh,
            "narrative_zh": self.narrative_zh or self.attribution_summary_zh,
        }


@dataclass(frozen=True)
class StressTestScenarioResult:
    """宏观历史极端压力测试情景输出数据契约.

    Attributes:
        scenario_name: 情景名称代号 (如 2008_Lehman, 2020_Covid).
        scenario_description_zh: 情景宏观历史背景说明.
        market_drawdown_pct: 宏观大盘假定跌幅 %.
        estimated_portfolio_drawdown_pct: 组合预估总跌幅 %.
        estimated_dollar_loss: 预估净损失金额.
        largest_contributor_loss: 承压最大亏损标的及金额说明.
        capital_preservation_score: 资本保全评分 (0-100).
        survival_verdict_zh: 承压生存判定.
        narrative_zh: 买方通俗全息研报卡片 (去工程符号化).
        scenario_name_zh: 情景自然中文名称 (去工程符号化).
        currency_symbol: 货币符号 ('$', '¥').
    """

    scenario_name: str
    scenario_description_zh: str
    market_drawdown_pct: float
    estimated_portfolio_drawdown_pct: float
    estimated_dollar_loss: float
    largest_contributor_loss: str
    capital_preservation_score: float
    survival_verdict_zh: str
    narrative_zh: str = ""
    scenario_name_zh: str = ""
    currency_symbol: str = "$"

    def to_dict(self) -> Dict[str, Any]:
        """序列化为买方可视化卡片字典."""
        return {
            "scenario_name": self.scenario_name,
            "scenario_name_zh": self.scenario_name_zh or self.scenario_name,
            "scenario_description": self.scenario_description_zh,
            "market_drawdown_pct": f"{self.market_drawdown_pct:+.2f}%",
            "estimated_portfolio_drawdown_pct": (
                f"{self.estimated_portfolio_drawdown_pct:+.2f}%"
            ),
            "estimated_dollar_loss": self.estimated_dollar_loss,
            "largest_contributor_loss": self.largest_contributor_loss,
            "capital_preservation_score": self.capital_preservation_score,
            "survival_verdict": self.survival_verdict_zh,
            "narrative_zh": self.narrative_zh or self.survival_verdict_zh,
            "currency_symbol": self.currency_symbol,
        }


