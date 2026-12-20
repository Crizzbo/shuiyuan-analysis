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

    # 研判档位规则版本：fact_based_verdict 或回放取档方式改动时更新；列表页估值索引里旧版本算出的档位不再展示
    VERDICT_RULES_VERSION = "2026-12-17"

    @staticmethod
    def _resolve_industry_profile(
        industry_id: Optional[str],
        industry_name: str,
        ticker: str,
        company_name: str,
        market: str,
    ) -> Any:
        """从核心知识图谱获取匹配度最高的行业经济与产业链画像."""
        try:
            from financial_core.engines.industry_knowledge_manager import IndustryKnowledgeManager
            from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge

            resolved_id = industry_id
            if not resolved_id:
                rec = IndustryTaxonomyBridge().resolve_industry_from_ticker_or_sector(
                    ticker=ticker,
                    sector=industry_name,
                    raw_industry=company_name,
                )
                resolved_id = rec.industry_id
            return IndustryKnowledgeManager.get_instance().get_profile(resolved_id)
        except Exception:
            return None

    @staticmethod
    def _format_compact_currency(val: Optional[float], currency: str = "USD") -> str:
        """将绝对金额紧凑格式化为 Billion/Million 文本，杜绝科学计数法噪点."""
        if val is None or not math.isfinite(val):
            return "—"
        sym = "¥" if str(currency).upper() == "JPY" else "$"
        sign = "-" if val < 0 else ""
        abs_v = abs(val)
        if abs_v >= 1e9:
            return f"{sign}{sym}{abs_v / 1e9:.2f}B"
        if abs_v >= 1e6:
            return f"{sign}{sym}{abs_v / 1e6:.1f}M"
        return f"{sign}{sym}{abs_v:,.0f}"

    _CITED_FY_PATTERN = re.compile(r"FY\s*(20\d{2})", re.IGNORECASE)

    @classmethod
    def fact_based_verdict(cls, audited_facts: Dict[str, Any], industry_name: str) -> Dict[str, str]:
        """按最新三表事实给出研判档位、口径与操作纪律；人工档案回放与三表合成共用这一条规则.

        audited_facts 的 filing_verified 为真才写“SEC/官方三表已平账”，否则写明是人工整理三表。
        利润数据全缺时不定档（观望），不替公司下结论。
        """
        def _f(key: str) -> Optional[float]:
            v = (audited_facts or {}).get(key)
            return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None

        verified = bool((audited_facts or {}).get("filing_verified"))
        basis = "SEC/官方三表已平账" if verified else "人工整理三表（未与原件核对）"
        source_filing = str((audited_facts or {}).get("source_filing") or ("官方已审计三表底账" if verified else "人工整理档案"))
        ebit, ni, fcf = _f("operating_income"), _f("net_income"), _f("free_cash_flow")
        if ebit is None and ni is None:
            return {
                "rating": "观望",
                "stance": f"{basis} · 缺利润数据暂不定档",
                "tactical_action": "买方纪律：三表缺营业利润与净利润，暂不给研判档位；补齐财报后再行决策。",
            }
        cash, debt, rev_cagr_3y = _f("cash"), _f("total_debt"), _f("revenue_cagr_3y")
        is_profitable = (ebit is not None and ebit > 0) and (ni is None or ni > 0)
        is_fcf_pos = fcf is not None and fcf > 0
        is_rev_contracting = rev_cagr_3y is not None and rev_cagr_3y < -0.02
        if is_profitable and is_rev_contracting:
            rating = "中性观察"
            stance = f"{basis} · 营收承压收缩 ({rev_cagr_3y * 100:.1f}% CAGR)"
        elif is_profitable and (fcf is None or is_fcf_pos):
            rating = "审慎增持"
            stance = f"{basis} · {industry_name}正向现金流标的" if is_fcf_pos else f"{basis} · 具备盈利基础"
        elif is_profitable:
            rating = "中性观察"
            stance = f"{basis} · 具备盈利基础"
        else:
            rating = "谨慎防守"
            stance = f"{basis} · 亏损/现金流承压防守"
        strain = (audited_facts or {}).get("debt_strain")
        if strain:  # 偿债吃紧（financial_core/engines/debt_strain.py）：不给买入类档位，更低的档位不上调
            rating = "中性观察" if rating == "审慎增持" else rating
            stance = f"{basis} · {strain['note_zh']}"
        return {
            "rating": rating,
            "stance": stance,
            "tactical_action": (
                f"买方纪律：本研判由【{source_filing}】财报与【{industry_name}】产业图谱联合生成；"
                "建仓前请交叉核对上方 DCF 估值边际、SEPA 第二阶段突破枢轴及 KMV 信用安全边际。"
            ),
        }

    @classmethod
    def narrative_basis_notice(cls, analysis: Dict[str, Any], audited_facts: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """精选档案文字引用的最新财年早于最新已审计年报时，返回明确的“撰写口径”提示；否则返回 None.

        只比较文字里明写的 FYxxxx 与 SEC 给出的最新年报财年，不猜、不改写原文数字。
        """
        latest_fy = (audited_facts or {}).get("fiscal_year")
        if not isinstance(latest_fy, int):
            return None
        cited = [int(m) for m in cls._CITED_FY_PATTERN.findall(json.dumps(analysis, ensure_ascii=False))]
        if not cited or max(cited) >= latest_fy:
            return None
        period = (audited_facts or {}).get("period")
        period_txt = f"（截至 {period}）" if period else ""
        return {
            "cited_fiscal_year": max(cited),
            "latest_fiscal_year": latest_fy,
            "latest_period_end": period,
            "text": (
                f"以下业务与财务描述引用的最近财年为 FY{max(cited)}，最新已审计年报为 FY{latest_fy}{period_txt}；"
                "文中数字未随最新年报更新，金额与比例请以上方官方三表为准。"
            ),
        }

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
        industry_id: Optional[str] = None,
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

        # 仅当存在真实撰写的商业/护城河/供应链深度研报内容时走精选档案回放；
        # 批处理空壳档案（仅有 overview 基础元数据与财务表）自动下沉至官方三表+行业图谱合成链路。
        has_bespoke_qualitative = bool(
            verified_dossier
            and (
                verified_dossier.get("moat_analysis")
                or verified_dossier.get("supply_chain_analysis")
                or (verified_dossier.get("overview") or {}).get("business_model")
            )
        )

        if has_bespoke_qualitative:
            ov = verified_dossier.get("overview", {})
            f_deep = verified_dossier.get("financial_statement_deep_dive", {})
            moat = verified_dossier.get("moat_analysis", {})
            sc = verified_dossier.get("supply_chain_analysis", {})
            ind = verified_dossier.get("industry_dynamics", {})
            long_term = verified_dossier.get("long_term_outlook", {})

            # 档案是人工整理资料：文字只用档案原文，缺项留空由页面写“未覆盖”，不代写结论；
            # 研判档位与其余公司共用 fact_based_verdict，按最新三表事实给出（此前写死“买入”）。
            raw_analysis = {
                "business_model": ov.get("business_model"),
                "revenue_mix": ov.get("revenue_mix"),
                "winner_factor": ind.get("winner_factor"),
                "market_share_and_crn": ind.get("market_share_and_crn"),
                "tam_and_cagr": ind.get("tam_and_cagr"),
                "moat_analysis": dict(moat or {}),
                "supply_chain_analysis": dict(sc or {}),
                "financial_statement_deep_dive": dict(f_deep or {}),
                "catalysts": list(long_term.get("catalysts") or []),
                "kill_switch_risks": list(long_term.get("kill_switch_risks") or []),
                **cls.fact_based_verdict(audited_facts, industry_name),
                "source_notice": UnifiedDataCollectionGateway.manual_dossier_notice(ticker),
            }
            # 最新财报与档案文字交叉校验：最新年报出现营业亏损/净亏损或净债务过高时，补充写明（评级已由事实规则给出）
            def _opt_f(k: str) -> Optional[float]:
                v = (audited_facts or {}).get(k)
                return float(v) if isinstance(v, (int, float)) and math.isfinite(v) else None

            cur_ebit = _opt_f("operating_income")
            cur_ni = _opt_f("net_income")
            cur_cash = _opt_f("cash")
            cur_debt = _opt_f("total_debt")
            cur_ccy = str((audited_facts or {}).get("currency") or ("JPY" if str(market).upper() == "JP" else "USD"))
            cur_period = str((audited_facts or {}).get("period") or "最新完整财年")
            if (cur_ebit is not None and cur_ebit < 0) or (cur_ni is not None and cur_ni < 0):
                prof_txt = raw_analysis["financial_statement_deep_dive"].get("profitability_quality", "")
                raw_analysis["financial_statement_deep_dive"]["profitability_quality"] = (
                    f"【最新年报纠偏 ({cur_period})】实证录得营业利润 {cls._format_compact_currency(cur_ebit, cur_ccy)} / 净利润 {cls._format_compact_currency(cur_ni, cur_ccy)}，"
                    f"与早期档案存在景气度背离，需严格审视减值与成本拐点。{prof_txt}"
                )
                raw_analysis["kill_switch_risks"] = [
                    f"最新已审计年报 ({cur_period}) 录得会计亏损，若营收延续下滑将侵蚀长期假设"
                ] + list(raw_analysis.get("kill_switch_risks") or [])
            if cur_debt is not None and cur_cash is not None and cur_debt > cur_cash * 2.0:
                raw_analysis["financial_statement_deep_dive"]["net_cash_status"] = (
                    f"最新实证现金 {cls._format_compact_currency(cur_cash, cur_ccy)} vs 有息负债 {cls._format_compact_currency(cur_debt, cur_ccy)}（净负债结构），"
                    "需跟踪去杠杆进度与再融资利息成本。"
                )
            basis_notice = cls.narrative_basis_notice(raw_analysis, audited_facts)
            if basis_notice:
                raw_analysis["basis_notice"] = basis_notice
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
        from financial_core.engines.multi_asset_screening_engine import AssetCategory, AssetClassClassifier

        if AssetClassClassifier.is_non_corporate_instrument(ticker, company_name):
            # 是否贵金属基金与资产类别同一判断（代码清单 + config/asset_class_name_rules.json）
            is_metal = AssetClassClassifier.classify(ticker, company_name) is AssetCategory.GOLD_AND_COMMODITY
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
        gp = _num_fact(audited_facts.get("gross_profit"))
        ebit = _num_fact(audited_facts.get("operating_income"))
        ni = _num_fact(audited_facts.get("net_income"))
        fcf = _num_fact(audited_facts.get("free_cash_flow"))
        cash = _num_fact(audited_facts.get("cash"))
        debt = _num_fact(audited_facts.get("total_debt"))
        roe_pct = _num_fact(audited_facts.get("roe_pct"))
        fcf_conv = _num_fact(audited_facts.get("fcf_conversion_pct"))
        currency = str(audited_facts.get("currency") or ("JPY" if str(market).upper() == "JP" else "USD"))
        source_filing = str(audited_facts.get("source_filing") or "官方已审计三表底账")
        period_str = str(audited_facts.get("period") or "最新完整财年")

        gm_pct = _num_fact(audited_facts.get("gross_margin_pct"))
        if gm_pct is None and gp is not None and num_rev > 0:
            gm_pct = (gp / num_rev) * 100.0
        op_margin = (ebit / num_rev * 100.0) if (ebit is not None and num_rev > 0) else None
        is_profitable = (ebit is not None and ebit > 0) and (ni is None or ni > 0)
        is_fcf_pos = fcf is not None and fcf > 0
        rev_cagr_3y = _num_fact(audited_facts.get("revenue_cagr_3y"))
        is_rev_contracting = rev_cagr_3y is not None and rev_cagr_3y < -0.02
        is_net_cash = (cash is not None and debt is not None and cash >= debt)

        rev_str = cls._format_compact_currency(num_rev, currency)
        fcf_str = cls._format_compact_currency(fcf, currency)
        cash_str = cls._format_compact_currency(cash, currency)
        debt_str = cls._format_compact_currency(debt, currency)
        prof = cls._resolve_industry_profile(industry_id, industry_name, ticker, company_name, market)

        gm_range = getattr(prof, "typical_gross_margin_range", None) if prof else None
        gm_benchmark_note = ""
        from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge
        gm_not_applicable = IndustryTaxonomyBridge.gross_margin_not_applicable_reason(getattr(prof, "industry_id", "") or "") if prof else None
        if gm_pct is not None and gm_not_applicable:
            gm_benchmark_note = f"实测毛利率 {gm_pct:.1f}%（本行业不比毛利率：{gm_not_applicable}）"
        elif gm_pct is not None and isinstance(gm_range, (tuple, list)) and len(gm_range) == 2:
            lo_pct, hi_pct = float(gm_range[0]) * 100.0, float(gm_range[1]) * 100.0
            if gm_pct > hi_pct:
                gm_benchmark_note = f"实测毛利率 {gm_pct:.1f}% 显著优于 {industry_name} 参考中枢 ({lo_pct:.0f}%~{hi_pct:.0f}%)，具备高毛利定价溢价特征"
            elif gm_pct >= lo_pct:
                gm_benchmark_note = f"实测毛利率 {gm_pct:.1f}% 处于 {industry_name} 合意区间 ({lo_pct:.0f}%~{hi_pct:.0f}%)"
            else:
                gm_benchmark_note = f"实测毛利率 {gm_pct:.1f}% 低于行业中枢下沿 ({lo_pct:.0f}%)，需核查成本端承压或商业化规模爬坡进度"
        elif gm_pct is not None:
            gm_benchmark_note = f"实测毛利率 {gm_pct:.1f}%"

        upstream_items = list(getattr(prof, "upstream_bottlenecks", ()) or ()) if prof else []
        upstream_text = " · ".join(str(x) for x in upstream_items[:3]) if upstream_items else f"{industry_name} 核心设备、原材料或技术授权供给"
        downstream_text = str(getattr(prof, "downstream_profile", "") or f"{industry_name} 下游企业级或终端消费客户")
        pricing_verdict = str(getattr(prof, "pricing_power_verdict", "") or f"定价权取决于 {industry_name} 供需格局与产品差异化程度")
        markup_ratio = getattr(prof, "typical_markup_ratio", None) if prof else None
        capex_lvl = getattr(prof, "capex_intensity", "中等") if prof else "中等"
        op_lev = getattr(prof, "operating_leverage_exposure", "中等经营杠杆") if prof else "中等经营杠杆"
        dio_healthy = getattr(prof, "dio_healthy_days", None) if prof else None
        dio_warn = getattr(prof, "dio_warning_days", None) if prof else None
        conc_redline = getattr(prof, "top_customer_concentration_redline", None) if prof else None
        bull_triggers = list(getattr(prof, "leading_bull_triggers", ()) or ()) if prof else []
        bear_defenses = list(getattr(prof, "leading_bear_defenses", ()) or ()) if prof else []
        red_flags = list(getattr(prof, "red_flag_rules", ()) or ()) if prof else []

        profit_desc = (
            f"{gm_benchmark_note + '；' if gm_benchmark_note else ''}"
            f"营业利润率 {op_margin:.1f}%，实现正向主营盈利"
            f"{f'且自由现金流 {fcf_str}' if fcf is not None else ''}"
            f"{f' (现金转化率 {fcf_conv:.1f}%)' if fcf_conv is not None else ''}"
            if (op_margin is not None and is_profitable)
            else (
                f"{gm_benchmark_note + '；' if gm_benchmark_note else ''}"
                f"营业利润率 {op_margin:.1f}%（当前仍处亏损或战略投入期，FCF {fcf_str}），需严密跟踪费效比收敛与盈利拐点"
                if op_margin is not None
                else f"{gm_benchmark_note + '；' if gm_benchmark_note else ''}暂缺营业利润细项披露，盈利质量需结合完整利润表附注核验"
            )
        )
        net_cash_val = (cash - debt) if (cash is not None and debt is not None) else None
        cash_desc = (
            f"账面现金 {cash_str} 高于有息负债 {debt_str}（净现金 {cls._format_compact_currency(net_cash_val, currency)}），偿债与再投资安全垫扎实"
            if is_net_cash
            else (
                f"有息负债 {debt_str} 超过账面现金 {cash_str}（净负债 {cls._format_compact_currency(abs(net_cash_val or 0.0), currency)}），需密切评估自由现金流利息覆盖能力"
                if (cash is not None and debt is not None)
                else "现金与有息债务净额尚待完整资产负债表附注核验"
            )
        )
        dio_guide = (
            f"行业基准健康周转 <= {dio_healthy:.0f} 天（警戒线 {dio_warn:.0f} 天）"
            if (dio_healthy and dio_warn and dio_healthy > 0)
            else "轻存货或金融/无实物库存商业模式"
        )
        moat_score = 6.5 if (is_profitable and is_fcf_pos and gm_pct is not None and isinstance(gm_range, (tuple, list)) and len(gm_range) == 2 and gm_pct >= float(gm_range[0]) * 100.0) else (5.0 if is_profitable else 3.5)

        default_analysis = {
            "business_model": (
                f"{company_name} 立足于【{industry_name}】赛道。已核验 {source_filing}（{period_str}）官方三表底账："
                f"年营业收入 {rev_str}，自由现金流 {fcf_str}。{getattr(prof, 'description_zh', '') or ''}"
            ).strip(),
            "revenue_mix": (
                f"官方平账营业收入 {rev_str}"
                f"{f' · 毛利率 {gm_pct:.1f}%' if gm_pct is not None else ''}"
                f"{f' · 营业利润率 {op_margin:.1f}%' if op_margin is not None else ''}"
                f"{f' · ROE {roe_pct:.1f}%' if roe_pct is not None else ''}；"
                "具体分产品线与区域营收占比尚待 10-K/年报附注人工精读补全（严禁推测未披露比例）。"
            ),
            "winner_factor": (
                f"【{industry_name}胜负手】{pricing_verdict}"
                f"{f'（行业典型 Hall 加价倍数约 {markup_ratio:.2f}x · 资本开支强度：{capex_lvl} · {op_lev}）' if markup_ratio else ''}。"
            ),
            "market_share_and_crn": (
                f"单公司实证体量营收 {rev_str}（对应行业基准毛利率中枢 "
                f"{f'{float(gm_range[0])*100:.0f}%~{float(gm_range[1])*100:.0f}%' if isinstance(gm_range, (tuple, list)) and len(gm_range) == 2 else '—'}）；"
                "精确行业 CRn 与市占率排位需配合第三方行业格局报告上传后量化对账。"
            ),
            "tam_and_cagr": (
                f"所处 {industry_name} 赛道的资本开支属性为【{capex_lvl}】、盈利弹性属性为【{op_lev}】；"
                "远期细分市场规模 (TAM) 有待专项研究文档入库后建立定量渗透率模型。"
            ),
            "moat_analysis": {
                "network_effects": f"所属 {industry_name} 赛道网络/双边效应强度需结合公司用户与渠道规模附注进一步判别",
                "switching_costs": pricing_verdict,
                "cost_advantage_and_scale": gm_benchmark_note or f"需结合毛利率曲线与 {capex_lvl} 下的产能规模摊薄效率核验",
                "intangible_assets": f"已接入 {source_filing} 实证财务结果；专利壁垒、监管牌照及商誉减值风险待审阅年报 Risk Factors 附注",
                "reinvestment_efficiency": (
                    f"资本再投资质量参考实证 ROE {roe_pct:.1f}% 与自由现金流 {fcf_str}（持续创造超额资本回报方构成真护城河）"
                    if roe_pct is not None
                    else f"资本效率与盈利释放节奏受【{op_lev}】及【{capex_lvl}】约束"
                ),
            },
            "supply_chain_analysis": {
                "upstream_suppliers": {
                    "core_suppliers": f"{upstream_text}（以上为 {industry_name} 共性上游供给节点；{ticker} 具名前五大供应商明细待 10-K 原文补齐核验）",
                    "supplier_concentration": f"库存与上游议价监控：{dio_guide}；当前红线排查规则：{red_flags[0] if red_flags else '重点跟踪应付/库存与营收增速偏离度'}",
                    "supply_chain_risks": f"上游供应约束主要来自：{upstream_items[0] if upstream_items else '核心原材料、产能瓶颈及关键交付周期波动'}",
                },
                "downstream_customers": {
                    "customer_structure": downstream_text,
                    "top5_customer_concentration": (
                        f"SEC 单一客户披露红线参考 {float(conc_redline)*100:.0f}%（行业经验阈值），具体前五大客户占收比尚待 10-K 附注核验"
                        if isinstance(conc_redline, (int, float))
                        else "待核验年报附注中单一客户营收占比是否触及 10% 披露线"
                    ),
                    "default_and_churn_risks": f"{pricing_verdict}；需同步监测下游回款账龄（DSO）与续约滞后风险",
                },
            },
            "financial_statement_deep_dive": {
                "profitability_quality": profit_desc,
                "net_cash_status": cash_desc,
                "inventory_cycle_position": f"{dio_guide}；个股最新实测存货周转天数与预警状态请对照上方【供应链与存货周期探针】。",
            },
            "catalysts": (bull_triggers[:2] if bull_triggers else [f"{industry_name} 需求复苏与毛利中枢修复"])
            + [f"{company_name}（{source_filing}）后续季度营收延续性与自由现金流放量验证"],
            "kill_switch_risks": (
                [f"近 3 年营收复合增速 {rev_cagr_3y * 100:.1f}% 呈持续收缩趋势，需核查需求见顶或市场份额流失"] if is_rev_contracting else []
            ) + (bear_defenses[:2] if bear_defenses else [f"{industry_name} 下游景气回落或竞争恶化冲击毛利率"])
            + [
                "净利润/营业利润尚未转正且若现金消耗持续，存在股权稀释与融资风险"
                if not is_profitable
                else ("有息债务大于现金储备，利率高位或现金流走弱将放大财务杠杆压力" if (not is_net_cash and cash is not None and debt is not None) else "上游关键瓶颈交付延迟或主要客户订单集中度风险")
            ],
            **cls.fact_based_verdict(audited_facts, industry_name),
            "qualitative_scores": {
                "moat_score": moat_score,
                "supply_chain_risk_level": "MEDIUM" if is_profitable else "HIGH",
            },
        }

        return AIResearchAgent.sanitize_ai_response(default_analysis)
