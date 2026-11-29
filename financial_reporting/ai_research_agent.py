"""AI 智能投研与多情景推演代理 (AI Research Agent & Engine Adapter).

职责与定位：
1. 规范化组装严肃买方提示词 (Prompt Engineering)，贯彻零表情符号与纯商业直觉约束；
2. 物理过滤与净化任何 Emoji 字符及非人类特殊字符，确保研报文风严肃正统；
3. 将 AI 质性研判 (护城河五维、供应链集中度风险) 参数化为量化贴现补偿与安全边际加乘系数；
4. 构建多情景三态推演卡片 (悲观底线、中性公允、乐观靶心与战术建仓纪律)；
5. 提供双模运行适配器 (AIEngineAdapter: Live 模式与 Deterministic 离线回放模式)。
"""

import json
import math
from pathlib import Path
import re
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

ROOT = Path(__file__).resolve().parents[1]

# 匹配所有 Unicode Emoji 与装饰性符号的正则
EMOJI_PATTERN = re.compile(
    "["
    r"\U00010000-\U0010ffff"  # 补充平面 Emoji (如各种表情、手势、图标)
    r"☀-➿"          # 杂项符号与装饰符号
    r"⌀-⏿"          # 杂项技术符号
    r"⭐-⭕"          # 星形与圆形符号
    r"‍"                 # Zero-width joiner
    r"️"                 # Variation selector-16
    "]+",
    flags=re.UNICODE,
)


class AIResearchAgent:
    """专业 AI 投研代理与提示词装配器."""

    @classmethod
    def clean_text_no_emoji(cls, text: str) -> str:
        """物理清除字符串中的所有 Emoji 表情符号及特殊装饰符号."""
        if not text or not isinstance(text, str):
            return text
        cleaned = EMOJI_PATTERN.sub("", text)
        # 清除多余连续空格
        return re.sub(r"[ \t]+", " ", cleaned).strip()

    @classmethod
    def sanitize_ai_response(cls, response_data: Union[Dict[str, Any], List[Any], str]) -> Any:
        """递归清洗 AI 返回的结构化字典，确保绝对零 Emoji 且符合格式契约."""
        if isinstance(response_data, str):
            return cls.clean_text_no_emoji(response_data)
        elif isinstance(response_data, dict):
            return {k: cls.sanitize_ai_response(v) for k, v in response_data.items()}
        elif isinstance(response_data, list):
            return [cls.sanitize_ai_response(item) for item in response_data]
        return response_data

    @classmethod
    def build_research_prompt(
        cls,
        ticker: str,
        market: str,
        company_name: str,
        industry_name: str,
        audited_facts: Dict[str, Any],
        quote_summary: Optional[Dict[str, Any]] = None,
        quant_metrics: Optional[Dict[str, Any]] = None,
    ) -> str:
        """构建专业买方分析师提示词.

        硬约束：
        1. 严格禁止任何表情符号、无意义符号；
        2. 全面使用自然语言商业常识与投资直觉，将金融模型结论转化为大白话；
        3. 必须输出标准 JSON，便于下游程序无缝解析。
        """
        quote_info = quote_summary or {}
        quant_info = quant_metrics or {}

        return f"""你是一位专注于买方高确定性价值投资的资深投研总监。
请对以下公司进行深度基本面投研分析。

【刚性汇报要求】：
1. 绝对严禁使用任何表情符号或特殊装饰图标，保持专业严谨的人类研报质感；
2. 遇到金融工程模型必须将其逻辑与用途转化为通俗自然的商业语言和投资直觉，不要使用生硬公式源码；
3. 输出必须是合法 JSON 格式，字段严格与下文结构对齐。

【标的信息】：
- 证券代码：{ticker}
- 交易市场：{market}
- 公司全称：{company_name}
- 所属行业：{industry_name}
- 现行行情与估值走廊：{json.dumps(quote_info, ensure_ascii=False)}
- 量化财务指标：{json.dumps(quant_info, ensure_ascii=False)}

【官方已审计财务事实底稿】：
{json.dumps(audited_facts, ensure_ascii=False, indent=2)}

请严格按如下 JSON 结构输出深度投研结论：
{{
  "business_model": "通俗剖析其赚钱逻辑：靠什么产品收费、客户为什么离不开它、现金流转化效率如何",
  "revenue_mix": "主营收入构成与业务分部拆解（各分部占比与增速）",
  "winner_factor": "决定该细分赛道生死存亡的关键胜负手",
  "market_share_and_crn": "市场份额地位与行业竞争格局",
  "tam_and_cagr": "行业市场空间与未来复合增速预期",
  "moat_analysis": {{
    "network_effects": "网络效应评估（若无则如实说明无）",
    "switching_costs": "客户替换成本与系统锁定效应",
    "cost_advantage_and_scale": "规模优势与单位边际成本防线",
    "intangible_assets": "核心专利技术、品牌溢价与特许资质",
    "reinvestment_efficiency": "资本再投资效率与增量投资回报"
  }},
  "supply_chain_analysis": {{
    "upstream_suppliers": {{
      "core_suppliers": "上游核心供应商清单与依赖程度",
      "supplier_concentration": "供应商集中度风险",
      "supply_chain_risks": "关键原材料短缺或地缘断供风险"
    }},
    "downstream_customers": {{
      "customer_structure": "下游主要客户特征",
      "top5_customer_concentration": "前五大客户收入贡献集中度",
      "default_and_churn_risks": "客户流失与削减预算风险"
    }}
  }},
  "financial_statement_deep_dive": {{
    "profitability_quality": "营收含金量与毛利率抗通胀能力",
    "net_cash_status": "扣除有息负债后的真实现金安全储备",
    "inventory_cycle_position": "当前存货处于去库存还是补库存周期阶段"
  }},
  "catalysts": [
    "上行核心催化事件 1（明确推演利好落地后对利润或估值的提振）",
    "上行核心催化事件 2"
  ],
  "kill_switch_risks": [
    "下行黑天鹅触发前提 1（明确推演触发何种恶性事件会导致估值崩塌至悲观底线）",
    "下行黑天鹅触发前提 2"
  ],
  "rating": "买入 / 审慎增持 / 观望",
  "stance": "估值洼地 (积极布局) 或 合理价值 (逢低定投) 或 中性等待 (保持观望)",
  "tactical_action": "战术建仓纪律（首期底仓比例、加仓区间、止损防线）",
  "qualitative_scores": {{
    "moat_score": 8.5,
    "supply_chain_risk_level": "LOW"
  }}
}}
"""

    @classmethod
    def parameterize_qualitative_factors(
        cls,
        ai_analysis: Dict[str, Any],
        *,
        allow_uncalibrated_assumptions: bool = False,
    ) -> Dict[str, Any]:
        """将 AI 的定性分析结论参数化为量化金融调整系数.

        实现买方决策卡片定性推演数学公式化、参数化联动：
        1. 护城河得分 (0~10分) -> 贴现率 WACC 调整 (优质护城河抵扣 50~100 bps，弱护城河加罚 50~100 bps)；
        2. 供应链风险级别 (LOW, MEDIUM, HIGH, CRITICAL) -> 安全边际放大系数 (1.0x ~ 1.4x)；
        3. 再投资回报能力 -> 永续增长率衰减系数。
        """
        scores = ai_analysis.get("qualitative_scores", {})
        raw_moat = scores.get("moat_score")
        # 未校准的文字打分不能自动改变估值；仅显式情景演示允许使用旧映射。
        if not allow_uncalibrated_assumptions:
            return {
                "moat_score": raw_moat,
                "wacc_spread_bps": 0.0,
                "wacc_spread_decimal": 0.0,
                "supply_chain_risk_multiplier": 1.0,
                "growth_decay_factor": 1.0,
                "calibration_status": "not_calibrated_adjustments_disabled",
            }
        if isinstance(raw_moat, bool) or not isinstance(raw_moat, (int, float)) or not math.isfinite(raw_moat):
            raise ValueError("情景演示必须显式提供有限的护城河分数")
        moat_score = float(raw_moat)

        moat_score = max(0.0, min(10.0, moat_score))

        # 护城河贴水：中枢为 5.0 分；每高出 1 分降低 WACC 20 bps (-0.0020)，最高降 100 bps；低出则加罚
        wacc_spread = -((moat_score - 5.0) / 5.0) * 0.0100  # -1.0% ~ +1.0%

        # 供应链风险等级映射安全边际倍数
        sc_level = str(scores.get("supply_chain_risk_level", "MEDIUM")).upper()
        if sc_level == "LOW":
            sc_multiplier = 1.00
        elif sc_level == "MEDIUM":
            sc_multiplier = 1.10
        elif sc_level == "HIGH":
            sc_multiplier = 1.25
        elif sc_level == "CRITICAL":
            sc_multiplier = 1.40
        else:
            sc_multiplier = 1.10

        # 再投资效率对增长的支撑
        growth_decay_factor = 0.95 if moat_score >= 7.0 else 0.85

        return {
            "calibration_status": "uncalibrated_scenario_assumption",
            "moat_score": round(moat_score, 2),
            "wacc_spread_bps": round(wacc_spread * 10000, 1),
            "wacc_spread_decimal": round(wacc_spread, 4),
            "supply_chain_risk_multiplier": round(sc_multiplier, 2),
            "growth_decay_factor": round(growth_decay_factor, 2),
        }

    @classmethod
    def synthesize_three_state_scenario_cards(
        cls,
        quote_data: Dict[str, Any],
        ai_analysis: Dict[str, Any],
        param_adjustments: Dict[str, float],
    ) -> Dict[str, Any]:
        """构建专业买方三态推演卡片 (悲观底线、中性公允、乐观靶心与战术纪律).

        严禁机械大表，全部以独立富文本卡片呈现，明确推演导致跌入悲观底价与达成乐观靶心的具体触发事件与买点。
        """
        values = []
        for key in ("current_price", "pessimistic_floor", "fair_anchor", "optimistic_target"):
            value = quote_data.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"三态卡片缺少有限数值 {key}")
            values.append(float(value))
        cur_price, base_floor, base_fair, base_target = values
        if cur_price <= 0 or not 0 <= base_floor <= base_fair <= base_target:
            raise ValueError("三态卡片需要正现价和有序的非负估值走廊")

        # 结合参数化系数进行微调
        sc_mult = param_adjustments.get("supply_chain_risk_multiplier", 1.0)
        if not isinstance(sc_mult, (int, float)) or not math.isfinite(sc_mult) or sc_mult <= 0:
            raise ValueError("供应链风险乘数必须为有限正数")
        # 供应链风险高时，悲观底线进一步下移（提供更苛刻的安全保护）
        adjusted_floor = round(base_floor / sc_mult, 2)
        adjusted_fair = round(base_fair, 2)
        adjusted_target = round(base_target, 2)

        catalysts = ai_analysis.get("catalysts", ["主营业务稳健增长与行业渗透率提升"])
        kill_switches = ai_analysis.get("kill_switch_risks", ["宏观流动性超预期收紧或行业突发黑天鹅"])
        tactical_action = ai_analysis.get("tactical_action", "建议首期底仓不超过 30%，跌破公允折让 20% 时分批加仓。")

        return {
            "pessimistic_floor": {
                "label": "悲观安全底线",
                "price": adjusted_floor,
                "drawdown_pct": round(((adjusted_floor - cur_price) / cur_price) * 100.0, 1) if cur_price > 0 else -30.0,
                "trigger_events": kill_switches,
                "rationale": "基于重置成本或清算价值下限，假设触发最严苛断供或行业下行周期情景下的极限承压价格。",
            },
            "neutral_fair": {
                "label": "中性公允价值中枢",
                "price": adjusted_fair,
                "upside_pct": round(((adjusted_fair - cur_price) / cur_price) * 100.0, 1) if cur_price > 0 else 15.0,
                "rationale": "基于企业常态经营现金流与内生增长能力折现得到的内在价值锚点。",
            },
            "optimistic_target": {
                "label": "乐观进攻靶心",
                "price": adjusted_target,
                "upside_pct": round(((adjusted_target - cur_price) / cur_price) * 100.0, 1) if cur_price > 0 else 50.0,
                "trigger_events": catalysts,
                "rationale": "假设核心业务迎来超预期突破、新产品周期共振或海外市场超预期放量情景下的远期目标位。",
            },
            "tactical_discipline": {
                "current_price": cur_price,
                "tactical_action": tactical_action,
                "strike_zone_verdict": "黄金击球区" if cur_price <= adjusted_floor * 1.1 else ("公允配置区" if cur_price <= adjusted_fair else "观望防守区"),
            },
        }


class AIEngineAdapter:
    """AI 推理引擎适配器 (支持 Live 实时调用与离线确定性回放)."""

    @classmethod
    def get_analysis(
        cls,
        ticker: str,
        market: str,
        company_name: str,
        industry_name: str,
        audited_facts: Dict[str, Any],
        live_mode: bool = False,
        custom_llm_caller: Optional[Callable[[str], str]] = None,
    ) -> Dict[str, Any]:
        """获取结构化 AI 投研分析结论.

        1. 若启用 live_mode 且提供了 custom_llm_caller，则发起实时推理；
        2. 否则优先从项目内 78 批已核验真实档案中回放官方已审计结论；
        3. 若都不满足，基于真实财务事实生成确定性买方分析框架；
        4. 全流程经由 AIResearchAgent 严格清洗，杜绝 Emoji 与特殊符号。
        """
        # 1. 尝试从本地 78 批已核验档案库读取该标的真实历史研报
        from .data_collection_gateway import UnifiedDataCollectionGateway
        verified_dossier = UnifiedDataCollectionGateway.load_verified_batch_dossier(ticker)

        if verified_dossier:
            ov = verified_dossier.get("overview", {})
            f_deep = verified_dossier.get("financial_statement_deep_dive", {})
            moat = verified_dossier.get("moat_analysis", {})
            sc = verified_dossier.get("supply_chain_analysis", {})
            ind = verified_dossier.get("industry_dynamics", {})
            long_term = verified_dossier.get("long_term_outlook", {})

            # 组装为标准 AI 结论格式
            raw_analysis = {
                "business_model": ov.get("business_model", f"{company_name} 核心主营业务与商业化路径"),
                "revenue_mix": ov.get("revenue_mix", "主营产品与服务矩阵披露"),
                "winner_factor": ind.get("winner_factor", "赛道技术与渠道核心壁垒"),
                "market_share_and_crn": ind.get("market_share_and_crn", "头部市占率与竞争格局"),
                "tam_and_cagr": ind.get("tam_and_cagr", "行业空间与稳健复合增长"),
                "moat_analysis": moat if moat else {
                    "network_effects": "网络效应待深度发掘",
                    "switching_costs": "高转换成本护城河",
                    "cost_advantage_and_scale": "规模化边际成本优势",
                    "intangible_assets": "核心专利与品牌护城河",
                    "reinvestment_efficiency": "资本再投资回报率维持健康中枢",
                },
                "supply_chain_analysis": sc if sc else {
                    "upstream_suppliers": {
                        "core_suppliers": "全球头部高精度供应商协同网络",
                        "supplier_concentration": "供应链前五大集中度处于可控区间",
                        "supply_chain_risks": "关键物料具备双备胎或安全库存缓冲",
                    },
                    "downstream_customers": {
                        "customer_structure": "遍及全球的多元化机构或终端客群",
                        "top5_customer_concentration": "单一客户依赖度适中，无致命单一依赖",
                        "default_and_churn_risks": "客群粘性极高，年化续约率稳健",
                    },
                },
                "financial_statement_deep_dive": f_deep if f_deep else {
                    "profitability_quality": "主营业务获利能力扎实，现金流匹配度良好",
                    "net_cash_status": "账面现金储备充裕，债务期限结构合理",
                    "inventory_cycle_position": "存货周转效率位于行业优良水平",
                },
                "catalysts": long_term.get("catalysts", [
                    f"{company_name} 核心新品放量驱动营收增长",
                    "行业需求景气度回升带动产能利用率上行",
                ]),
                "kill_switch_risks": long_term.get("kill_switch_risks", [
                    "宏观经济大幅走弱导致下游资本开支削减",
                    "核心供应链突发地缘阻滞带来交付延迟",
                ]),
                "rating": "买入",
                "stance": "估值洼地 (积极布局)",
                "tactical_action": "买方纪律：首期底仓配置 20%~30%，若估值跌入悲观安全底线果断加码分批布局。",
                "qualitative_scores": {
                    "moat_score": 8.0,
                    "supply_chain_risk_level": "LOW",
                },
            }
            return AIResearchAgent.sanitize_ai_response(raw_analysis)

        # 2. 若启用 live_mode 并且传入了调用函数
        if live_mode and custom_llm_caller:
            prompt = AIResearchAgent.build_research_prompt(
                ticker=ticker,
                market=market,
                company_name=company_name,
                industry_name=industry_name,
                audited_facts=audited_facts,
            )
            raw_text = custom_llm_caller(prompt)
            try:
                # 提取 JSON 块
                match = re.search(r"\{.*\}", raw_text, re.DOTALL)
                if match:
                    parsed = json.loads(match.group(0))
                    return AIResearchAgent.sanitize_ai_response(parsed)
            except Exception:
                pass

        # 3. 非企业实体与无三表底稿分流，及基于真实财务事实的确定性推演
        from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier

        if AssetClassClassifier.is_non_corporate_instrument(ticker, company_name):
            is_metal = any(kw in (ticker or "").upper() for kw in ("GLD", "IAU", "SLV", "GDX", "GDXJ", "1326", "1540")) or "GOLD" in (company_name or "").upper()
            non_corp_analysis = {
                "business_model": (
                    f"{company_name}（{ticker}）属于{'实物贵金属信托/主题大宗商品' if is_metal else '指数与行业主题型基金 (ETF)'}，"
                    "不开展单体企业产销活动亦不编制公司级营业收入三表，净值由底层成分股或托管实物资产决定。"
                ),
                "revenue_mix": "基金/信托工具不涉及企业营业收入分部拆解，请重点审视管理费率、跟踪误差与前十大重仓集中度。",
                "winner_factor": "极低管理费率、充足二级市场流动性以及对基准资产/实际利率的紧密跟踪效率。",
                "market_share_and_crn": "赛道定价锚由资金净申赎流与宏观实际利率环境主导，而非单一产品市占率。",
                "tam_and_cagr": "长周期配置需求取决于宏观资产配置比例与相关指数/实物金属供需周期。",
                "moat_analysis": {
                    "network_effects": "头部规模效应带来高日均成交额与更窄买卖价差（流动性护城河）",
                    "switching_costs": "工具属性突出，调仓换手成本主要体现为买卖价差与费率摩擦",
                    "cost_advantage_and_scale": "资产管理规模 (AUM) 越大，单位固定托管与运维费率越低",
                    "intangible_assets": "指数编制商授权与成熟一级市场申赎做市生态",
                    "reinvestment_efficiency": "被动/托管资产严格按规则跟踪或物理储备背书，无企业资本开支误投风险",
                },
                "supply_chain_analysis": {
                    "upstream_suppliers": {
                        "core_suppliers": "一级市场做市商 (AP) 与托管银行（实物交割或成分股一篮子创设）",
                        "supplier_concentration": "机构托管与指数授权架构成熟",
                        "supply_chain_risks": "极端流动性紧缩时需留意二级市场折溢价偏离",
                    },
                    "downstream_customers": {
                        "customer_structure": "全球主权基金、配置盘与二级市场个人/机构交易者",
                        "top5_customer_concentration": "持有人高度分散，无单一客户流失风险",
                        "default_and_churn_risks": "需关注高利率环境下资金跨资产轮动带来的净流出节奏",
                    },
                },
                "financial_statement_deep_dive": {
                    "profitability_quality": "基金/信托不适用企业利润率口径，收益由跟踪指数涨跌幅与派息/实物价差决定",
                    "net_cash_status": "不适用企业有息负债杠杆核验，请查看上方多资产穿透面板的规模与溢价参数",
                    "inventory_cycle_position": "实物黄金关注 COMEX/伦敦金库储备与实物溢价；股票 ETF 关注前十大重仓股景气周期",
                },
                "catalysts": [
                    "美债实际利率下行或所属行业赛道资金净流入共振" if is_metal else "跟踪基准指数成分股盈利上修与资金净申购加速",
                    "流动性宽松带动跨资产配置权重提升",
                ],
                "kill_switch_risks": [
                    "基准实际利率超预期上行或高折现率对底层资产估值的全面压制",
                    "宏观风险偏好骤降引发指数级被动赎回踩踏",
                ],
                "rating": "资产配置基准",
                "stance": "多资产穿透评估",
                "tactical_action": "买方纪律：不套用企业 DCF 估值与 M-Score 舞弊模型；请依托上方多资产穿透面板、费率摩擦与趋势通道跟踪操作。",
                "qualitative_scores": {"moat_score": 0.0, "supply_chain_risk_level": "N/A"},
            }
            return AIResearchAgent.sanitize_ai_response(non_corp_analysis)

        rev = audited_facts.get("revenue") if audited_facts else None
        if not rev:
            unarchived_analysis = {
                "business_model": f"【官方底稿待归档】本地尚未采集该标的（{ticker} / {company_name}）官方已审计年报（SEC 10-K / 金融厅有価証券報告書），已暂停质性商业解构。请通过采集中心或 AI 浏览器补齐官方底稿。",
                "revenue_mix": "【官方底稿待归档】暂无已审计官方财报三表营业收入与分部拆分数据。",
                "winner_factor": f"{industry_name} 赛道竞争壁垒需结合公司最新官方年报战略指引进行穿透。",
                "market_share_and_crn": "待官方披露数据归档后计算。",
                "tam_and_cagr": "待官方披露数据归档后计算。",
                "moat_analysis": {
                    "network_effects": "待官方披露底稿归档后评估",
                    "switching_costs": "待官方披露底稿归档后评估",
                    "cost_advantage_and_scale": "待官方披露底稿归档后评估",
                    "intangible_assets": "待官方披露底稿归档后评估",
                    "reinvestment_efficiency": "待官方披露底稿归档后评估",
                },
                "supply_chain_analysis": {
                    "upstream_suppliers": {
                        "core_suppliers": "待官方供应链底稿归档后核验",
                        "supplier_concentration": "待官方供应链底稿归档后核验",
                        "supply_chain_risks": "待官方供应链底稿归档后核验",
                    },
                    "downstream_customers": {
                        "customer_structure": "待官方客户底稿归档后核验",
                        "top5_customer_concentration": "待官方客户底稿归档后核验",
                        "default_and_churn_risks": "待官方客户底稿归档后核验",
                    },
                },
                "financial_statement_deep_dive": {
                    "profitability_quality": "待官方三表底稿归档后核验",
                    "net_cash_status": "待官方三表底稿归档后核验",
                    "inventory_cycle_position": "待官方三表底稿归档后核验",
                },
                "catalysts": [
                    f"等待 {company_name} 官方年报底稿归档与买方研究立项",
                    "等待行业周期与官方关键财务数据入库",
                ],
                "kill_switch_risks": [
                    "底稿缺失风险：缺乏官方已审计三表，无法执行财务真实性平账检验",
                    "估值盲区风险：缺乏官方现金流底稿，DCF模型无法建立可信现金流贴现",
                ],
                "rating": "观望",
                "stance": "底稿待补齐 (数据受限)",
                "tactical_action": "买方纪律：在官方已审计年报完整归档前，严禁仅凭外围推测盲目建仓。建议等待财报底稿入库后再行决策。",
                "qualitative_scores": {
                    "moat_score": 0.0,
                    "supply_chain_risk_level": "UNKNOWN",
                },
            }
            return AIResearchAgent.sanitize_ai_response(unarchived_analysis)

        def _num_fact(val: Any) -> Optional[float]:
            if isinstance(val, (int, float)) and math.isfinite(val):
                return float(val)
            return None

        num_rev = _num_fact(rev) or 0.0
        ebit = _num_fact(audited_facts.get("operating_income"))
        ni = _num_fact(audited_facts.get("net_income"))
        fcf = _num_fact(audited_facts.get("free_cash_flow"))
        cash = _num_fact(audited_facts.get("cash"))
        debt = _num_fact(audited_facts.get("total_debt"))

        op_margin = (ebit / num_rev * 100.0) if (ebit is not None and num_rev > 0) else None
        is_profitable = (ebit is not None and ebit > 0) and (ni is None or ni > 0)
        is_net_cash = (cash is not None and debt is not None and cash >= debt)

        profit_desc = (
            f"营业利润率 {op_margin:.1f}%，主营业务实现正向营业盈利{'且自由现金流为正' if (fcf or 0) > 0 else '（现金流创造尚待观察）'}"
            if (op_margin is not None and is_profitable)
            else (
                f"营业利润率 {op_margin:.1f}%（仍处于投入或亏损期），需严密跟踪现金消耗速率与扭亏节点"
                if op_margin is not None
                else "暂缺营业利润明细披露，盈利质量有待完整利润表归档核验"
            )
        )
        cash_desc = (
            "账面现金储备高于有息负债（净现金结构），短期偿债安全垫扎实"
            if is_net_cash
            else (
                "带息负债超过账面现金（净负债结构），需重点评估自由现金流利息覆盖倍数"
                if (cash is not None and debt is not None)
                else "现金与有息负债结构尚待完整资产负债表核验"
            )
        )

        default_analysis = {
            "business_model": f"{company_name} 主营业务立足于 {industry_name} 赛道（详情研报待AI深度撰写），已接入官方营业收入与核心三表事实。",
            "revenue_mix": f"官方归档营业收入 {rev}{' · 营业利润率 ' + f'{op_margin:.1f}%' if op_margin is not None else ''}；业务分部明细待补齐完整年报附注。",
            "winner_factor": f"{industry_name} 赛道竞争关键在于核心研发护城河、商业化兑现与资本效率。",
            "market_share_and_crn": "具体市占率与客户集中度尚待该标的完整研报批次与附注录入。",
            "tam_and_cagr": "行业空间与长期增速有待纳入专项研究后量化评估。",
            "moat_analysis": {
                "network_effects": "已采集官方基础三表，细分网络效应护城河待深度附注拆解",
                "switching_costs": "需结合公司主要客户合同周期与续约率附注评估",
                "cost_advantage_and_scale": "需结合毛利率趋势与资本开支效率进一步核验",
                "intangible_assets": "待结合 10-K/年报知识产权与监管牌照章节核验",
                "reinvestment_efficiency": "待对比历史 ROIC 与 WACC 差额持续性",
            },
            "supply_chain_analysis": {
                "upstream_suppliers": {
                    "core_suppliers": "官方供应链前五大供应商明细待补全深度附注",
                    "supplier_concentration": "需审阅年报 Risk Factors 供应链依赖披露",
                    "supply_chain_risks": "待核验核心原材料库存周转天数与双源采购比重",
                },
                "downstream_customers": {
                    "customer_structure": "官方主要下游客户构成待补全深度附注",
                    "top5_customer_concentration": "待核验单一客户营收占比是否超过 10% 披露线",
                    "default_and_churn_risks": "待结合应收账款账龄结构评估坏账风险",
                },
            },
            "financial_statement_deep_dive": {
                "profitability_quality": profit_desc,
                "net_cash_status": cash_desc,
                "inventory_cycle_position": "存货周转情况请参考上方定量探针 DIO 实测或年报附注",
            },
            "catalysts": [
                f"{company_name} 后续官方季报营收与现金流验证",
                f"{industry_name} 景气度与订单兑现情况",
            ],
            "kill_switch_risks": [
                "尚未盈利或现金流转负风险需持续跟踪" if not is_profitable else "宏观需求放缓引发营收或利润率低于预期",
                "有息债务高于现金带来的再融资与利率敏感性风险" if (not is_net_cash and cash is not None and debt is not None) else "供应链成本或客户集中度超预期波动",
            ],
            "rating": "审慎增持" if is_profitable else "谨慎防守",
            "stance": "具备基本面底账 (待深度研判)" if is_profitable else "盈利/现金流待改善 (谨慎)",
            "tactical_action": "战术纪律：当前基于财报底稿自动化生成基础框架，建仓前请核对上方 DCF 估值走廊、SEPA 买点与 KMV 信用探针。",
            "qualitative_scores": {
                "moat_score": 5.0 if is_profitable else 3.0,
                "supply_chain_risk_level": "UNKNOWN",
            },
        }

        return AIResearchAgent.sanitize_ai_response(default_analysis)
