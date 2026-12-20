# -*- coding: utf-8 -*-
"""估值参数页：把 config/valuation_params.json 里与行业有关的参数按行业摊开，写明每项的取值、出处与检验依据，
并处理页面上的修改（存为本机修改，见 financial_core.engines.valuation_params）。

每个行业列出同一组参数（INDUSTRY_PARAMS），取值为“参数文件 + 本机修改”后的生效值；
行业检验依据来自 config/industry_param_evidence.json（scripts/calibrate_industry_params.py 生成）。
通用参数（COMMON_PARAMS）对所有行业相同，也可在页面修改。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge
from financial_core.engines.valuation_params import (
    base_value,
    get_path,
    load_base_valuation_params,
    load_param_overrides,
    load_valuation_params,
    pick_by_membership,
    save_param_override,
)

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_PATH = ROOT / "config" / "industry_param_evidence.json"

# kind：membership = 行业是否在名单里（开关）；industry_number = 按行业查表的数值；readonly = 只展示
# unit：pct = 小数按百分数显示；pp = 小数按百分点显示；x = 倍数；空 = 原样
INDUSTRY_PARAMS: List[Dict[str, Any]] = [
    {"key": "growth_correction", "group": "增长", "label": "前 5 年营收增速行业修正", "kind": "industry_number",
     "path": "growth.industry_bias_correction.by_industry", "unit": "pp", "min": -0.05, "max": 0.05, "missing": 0.0,
     "missing_text": "不修正（按全市场历史规律）", "doc": "growth.industry_bias_correction.说明",
     "source": "SEC 官方年报逐行业留出检验", "evidence": "growth",
     "hint": "负数上调、正数下调，三个情景同幅"},
    {"key": "own_trailing_growth", "group": "增长", "label": "按公司自身近 3 年增速出发", "kind": "membership",
     "path": "growth.own_trailing_growth.industries", "doc": "growth.own_trailing_growth.说明",
     "source": "用户定（2026-12-14.27）；行业检验结果见增速修正一项"},
    {"key": "low_margin_cap_exempt", "group": "增长", "label": "不受低利润率首年增速上限约束", "kind": "membership",
     "path": "growth.low_margin_cap.exempt_industries", "doc": None,
     "source": "经验规则，未经统计校准（营业利润率低于 8% 时首年增速不高于 15%，名单内行业不受此限）"},
    {"key": "fallback_path", "group": "增长", "label": "缺营收历史时的兜底增速路径", "kind": "readonly",
     "path": "growth.fallback_paths", "doc": "growth.说明", "source": "经验值，只用于日股与缺营收增速的公司"},
    {"key": "cyclical", "group": "周期", "label": "按周期行业估值（周期中位现金流）", "kind": "membership",
     "path": "cyclical.industries", "doc": "cyclical.说明", "evidence": "volatility",
     "source": "名单由用户定；半导体设备、油服按 SEC 年报营收与利润率波动检验列入（2026-12-14.29）"},
    {"key": "cyclical_add_back", "group": "周期", "label": "周期行业照常加回扩张期资本开支", "kind": "membership",
     "path": "maintenance_capex.cyclical_add_back_industries", "doc": "maintenance_capex.cyclical_add_back_说明",
     "source": "用户定（2026-12-14.19）"},
    {"key": "process_inventory", "group": "周期", "label": "库存按工艺决定、不判断积压", "kind": "membership",
     "path": "cyclical.process_inventory_industries", "doc": "cyclical.benchmark_说明", "source": "主观规则，非统计结果"},
    {"key": "asset_beta", "group": "资本成本", "label": "行业去杠杆贝塔", "kind": "industry_number",
     "path": "cost_of_capital.beta_shrinkage.industry_asset_beta.by_industry", "unit": "", "min": 0.1, "max": 3.0,
     "missing": None, "missing_text": "表里没有，沿用全市场平均", "doc": "cost_of_capital.beta_shrinkage.industry_asset_beta.说明",
     "source": "Damodaran 美国行业去杠杆贝塔（2026 年 1 月数据）", "source_detail_path": "cost_of_capital.beta_shrinkage.industry_asset_beta.sources"},
    {"key": "beta_relever_exempt", "group": "资本成本", "label": "贝塔不按负债换算", "kind": "membership",
     "path": "cost_of_capital.beta_shrinkage.relever.exempt_industries", "doc": "cost_of_capital.beta_shrinkage.relever.说明",
     "source": "方法规则（银行、保险的负债是经营资产）"},
    {"key": "low_risk", "group": "资本成本", "label": "低风险资产溢价档", "kind": "membership",
     "path": "discount.low_risk_industries", "doc": "discount.low_risk_industries_说明",
     "source": "经验值，未经统计校准（低风险档资产风险溢价见通用参数）"},
    {"key": "coverage_spreads", "group": "资本成本", "label": "债务信用利差表", "kind": "readonly",
     "path": "cost_of_capital.cost_of_debt.coverage_spreads.by_industry", "doc": "cost_of_capital.cost_of_debt.coverage_spreads.说明",
     "source": "Damodaran 大型公司合成评级表；受监管公用事业为经验值"},
    {"key": "leverage_exempt", "group": "资本成本", "label": "不按高杠杆下调永续增速", "kind": "membership",
     "path": "leverage.exempt_industries", "doc": "leverage.exempt_industries_说明", "source": "主观规则"},
    {"key": "goodwill_kept", "group": "永续期", "label": "新增投资回报率含商誉计", "kind": "membership",
     "path": "terminal_reinvestment.goodwill_kept_industries", "doc": "terminal_reinvestment.goodwill_kept_说明",
     "source": "用户定（2026-12-14.27）"},
    {"key": "relative_multiple", "group": "相对估值", "label": "行业 EV/EBITDA 锚", "kind": "industry_number",
     "path": "relative_multiple.by_industry", "unit": "x", "min": 1.0, "max": 60.0, "missing": None,
     "missing_text": "表里没有，按所属板块或缺省值", "doc": "relative_multiple.说明", "source": "经验值，未经统计校准"},
    {"key": "capex_proxy_ratio", "group": "现金流", "label": "资本开支取不到时按折旧估：资本开支/折旧比", "kind": "industry_number",
     "path": "financial_basis.capex_from_depreciation_proxy.by_industry", "unit": "x", "min": 0.2, "max": 5.0, "missing": None,
     "missing_text": "表里没有，按全市场比值（见通用参数）", "doc": "financial_basis.capex_from_depreciation_proxy.说明",
     "source": "SEC 官方年报现金流量表，最近 5 个财年资本开支合计 ÷ 折旧合计，行业中位与留一检验",
     "evidence": "capex_proxy", "hint": "只用于资本开支用公司自定义科目、数据里取不到的公司"},
    {"key": "model_routing", "group": "估值模型", "label": "专用估值模型", "kind": "readonly",
     "path": "model_routing.profiles", "doc": None, "source": "用户定的模型分流规则（逐条见说明）"},
]

COMMON_PARAMS: List[Dict[str, Any]] = [
    {"key": "forecast_years", "group": "预测期", "label": "预测年数", "path": "forecast_years", "unit": "", "min": 5, "max": 20,
     "doc": None, "source": "方法设定"},
    {"key": "terminal_growth_us", "group": "折现与永续", "label": "永续增速（美股）", "path": "discount.terminal_growth.US", "unit": "pct",
     "min": 0.0, "max": 0.04, "doc": "discount.说明", "source": "长期名义经济增速的经验值"},
    {"key": "terminal_growth_jp", "group": "折现与永续", "label": "永续增速（日股）", "path": "discount.terminal_growth.JP", "unit": "pct",
     "min": 0.0, "max": 0.04, "doc": "discount.说明", "source": "长期名义经济增速的经验值"},
    {"key": "min_gap", "group": "折现与永续", "label": "折现率高出永续增速的最小间隔", "path": "discount.min_gap_over_terminal_growth",
     "unit": "pct", "min": 0.005, "max": 0.05, "doc": "discount.说明", "source": "方法设定"},
    {"key": "asset_spread_us", "group": "折现与永续", "label": "资产风险溢价下限（美股）", "path": "discount.asset_risk_spread.US",
     "unit": "pct", "min": 0.0, "max": 0.1, "doc": "discount.说明", "source": "经验值，未经统计校准"},
    {"key": "low_risk_spread", "group": "折现与永续", "label": "低风险行业资产风险溢价", "path": "discount.low_risk_asset_spread",
     "unit": "pct", "min": 0.0, "max": 0.1, "doc": "discount.low_risk_industries_说明", "source": "经验值，未经统计校准"},
    {"key": "erp_normal", "group": "资本成本", "label": "长期常规股权风险溢价", "path": "cost_of_capital.equity_risk_premium.normal",
     "unit": "pct", "min": 0.02, "max": 0.1, "doc": "cost_of_capital.equity_risk_premium.说明",
     "source": "长期经验值；中性公允价用的风险溢价每日由全市场价格反推（市场校准）"},
    {"key": "beta_reversion", "group": "资本成本", "label": "贝塔向 1 回归的权重", "path": "cost_of_capital.beta_shrinkage.mean_reversion_weight",
     "unit": "", "min": 0.0, "max": 1.0, "doc": "cost_of_capital.beta_shrinkage.说明", "source": "Blume 调整的经验权重"},
    {"key": "tax_us", "group": "资本成本", "label": "法定税率（美股）", "path": "cost_of_capital.statutory_tax_rate.US", "unit": "pct",
     "min": 0.0, "max": 0.5, "doc": None, "source": "美国联邦法定税率"},
    {"key": "fade_end", "group": "增长", "label": "第 6–10 年过渡终点高出永续增速", "path": "growth.fade_end_over_terminal",
     "unit": "pct", "min": 0.0, "max": 0.03, "doc": "growth.fade_end_over_terminal_说明", "source": "SEC 年报 2010–2016 基准年第 6–10 年实际增速"},
    {"key": "industry_correction_on", "group": "增长", "label": "按行业修正营收增速", "path": "growth.industry_bias_correction.enabled",
     "unit": "", "doc": "growth.industry_bias_correction.说明", "source": "SEC 年报逐行业留出检验"},
    {"key": "suite_same_growth", "group": "增长", "label": "综合分析页按同一份历史规律定增速", "path": "growth.suite_fallback_from_base_rates",
     "unit": "", "doc": "growth.suite_fallback_说明", "source": "方法统一（个股页没有估值时也不另用一套分档）"},
    {"key": "by_margin", "group": "增长", "label": "营收增速按营业利润率分档", "path": "growth.revenue_growth_by_margin",
     "unit": "", "doc": "growth.revenue_growth_by_margin_说明", "source": "SEC 年报留出检验；用户定关闭"},
    {"key": "cyc_weight", "group": "周期", "label": "周期行业中性情景当前现金流权重", "path": "cyclical.current_weight_in_base",
     "unit": "", "min": 0.0, "max": 1.0, "doc": "cyclical.说明", "source": "主观规则"},
    {"key": "cyc_years", "group": "周期", "label": "周期中位取近几年", "path": "cyclical.mid_cycle_years", "unit": "", "min": 3, "max": 10,
     "doc": "cyclical.说明", "source": "主观规则"},
    {"key": "reinvest_on", "group": "永续期", "label": "永续期再投资上限", "path": "terminal_reinvestment.enabled", "unit": "",
     "doc": "terminal_reinvestment.说明", "source": "价值驱动公式（McKinsey《Valuation》）"},
    {"key": "goodwill_excluded", "group": "永续期", "label": "新增投资回报率扣除商誉", "path": "terminal_reinvestment.return_on_new_capital_excludes_goodwill",
     "unit": "", "doc": "terminal_reinvestment.return_on_new_capital_excludes_goodwill_说明", "source": "用户定（2026-12-14.25）"},
    {"key": "capex_trigger", "group": "现金流", "label": "资本开支超过折旧几倍视为扩张", "path": "maintenance_capex.capex_to_depreciation_trigger",
     "unit": "x", "min": 1.0, "max": 5.0, "doc": "maintenance_capex.说明", "source": "主观规则，非统计结果"},
    {"key": "capex_proxy_on", "group": "现金流", "label": "资本开支取不到时按折旧估", "path": "financial_basis.capex_from_depreciation_proxy.enabled",
     "unit": "", "doc": "financial_basis.capex_from_depreciation_proxy.说明", "source": "SEC 年报逐行业检验（各行业比值见行业参数）"},
    {"key": "capex_proxy_default", "group": "现金流", "label": "全市场资本开支/折旧比", "path": "financial_basis.capex_from_depreciation_proxy.default_ratio",
     "unit": "x", "min": 0.2, "max": 5.0, "doc": "financial_basis.capex_from_depreciation_proxy.说明",
     "source": "SEC 官方年报现金流量表，全部公司最近 5 个财年比值的中位"},
    {"key": "capex_excerpts_on", "group": "现金流", "label": "资本开支取年报现金流量表摘录", "path": "financial_basis.capex_from_filing_excerpts",
     "unit": "", "doc": "financial_basis.capex_from_filing_excerpts_说明", "source": "SEC 官方年报 XBRL 报表页逐行抄录（康菲、菲利普斯 66、NextEra）"},
    {"key": "reit_multiple_from_ke", "group": "房地产信托", "label": "FFO 倍数按股权成本减增速", "path": "reit.multiple_from_cost_of_equity",
     "unit": "", "doc": "reit.multiple_from_cost_of_equity_说明", "source": "与其他公司同一套贝塔和市场风险溢价"},
    {"key": "reit_cap_on", "group": "房地产信托", "label": "FFO 倍数按上市同类市价封顶", "path": "reit.market_multiple_caps.enabled",
     "unit": "", "doc": "reit.market_multiple_caps.说明", "source": "Nareit REITWatch 2026-11（价格日 2026-10-30）"},
    {"key": "reit_cap_conservative", "group": "房地产信托", "label": "保守倍数上限", "path": "reit.market_multiple_caps.conservative",
     "unit": "x", "min": 5.0, "max": 40.0, "doc": "reit.market_multiple_caps.说明", "source": "Nareit 12 家市价/FFO 下四分位"},
    {"key": "reit_cap_base", "group": "房地产信托", "label": "基准倍数上限", "path": "reit.market_multiple_caps.base",
     "unit": "x", "min": 5.0, "max": 40.0, "doc": "reit.market_multiple_caps.说明", "source": "Nareit 12 家市价/FFO 中位数"},
    {"key": "reit_cap_optimistic", "group": "房地产信托", "label": "乐观倍数上限", "path": "reit.market_multiple_caps.optimistic",
     "unit": "x", "min": 5.0, "max": 40.0, "doc": "reit.market_multiple_caps.说明", "source": "Nareit 12 家市价/FFO 最高"},
    {"key": "persistent_conv_on", "group": "增长", "label": "现金流长期高于利润时转化率不回落", "path": "growth.persistent_conversion.enabled",
     "unit": "", "doc": "growth.persistent_conversion.说明", "source": "公司自身近 5 年 SEC 年报自由现金流率"},
    {"key": "persistent_conv_start", "group": "增长", "label": "适用的当年转化率下限", "path": "growth.persistent_conversion.min_start_conversion",
     "unit": "x", "min": 1.0, "max": 5.0, "doc": "growth.persistent_conversion.说明", "source": "方法设定"},
    {"key": "persistent_conv_ratio", "group": "增长", "label": "自由现金流率最低与最高之比下限", "path": "growth.persistent_conversion.min_margin_ratio",
     "unit": "x", "min": 0.3, "max": 1.0, "doc": "growth.persistent_conversion.说明", "source": "方法设定"},
    {"key": "captive_finance_debt", "group": "资本结构", "label": "金融子公司借款不计入净负债", "path": "capital_structure.exclude_captive_finance_debt",
     "unit": "", "doc": "capital_structure.说明", "source": "通用汽车 2025 年年报合并资产负债表分部列示与现金流量表"},
    {"key": "adr_same_ccy_ratio", "group": "境外公司", "label": "美元财报也按换股比例折算", "path": "adr.apply_same_currency_ratio",
     "unit": "", "doc": "adr.apply_same_currency_ratio_说明", "source": "换股比例逐家登记，出处为各公司提交给 SEC 的境外公司年报封面"},
    {"key": "adr_block_unregistered", "group": "境外公司", "label": "换股比例未登记的不估值", "path": "adr.block_unregistered_foreign_filers",
     "unit": "", "doc": "adr.block_unregistered_foreign_filers_说明", "source": "方法设定"},
    {"key": "adr_other_classes", "group": "境外公司", "label": "另有同权股份时按合计股数", "path": "adr.add_registered_other_share_classes",
     "unit": "", "doc": "adr.add_registered_other_share_classes_说明", "source": "Petrobras 2025 年 20-F 封面（普通股与优先股股数）"},
    {"key": "skip_unmarked_screening_chunks", "group": "数据清理", "label": "未标明真实行情的初筛分块不进候选池",
     "path": "data_hygiene.skip_unmarked_screening_chunks", "unit": "", "doc": "data_hygiene.skip_unmarked_screening_chunks_说明",
     "source": "方法设定"},
    {"key": "history_fiscal_period_keys", "group": "数据清理", "label": "多年走势按财年归行", "path": "data_hygiene.history_fiscal_period_keys",
     "unit": "", "doc": "data_hygiene.history_fiscal_period_keys_说明", "source": "SEC 官方年报财务数据的期间起止日"},
    {"key": "fiscal_year_from_period_end", "group": "数据清理", "label": "财年按结账日推算", "path": "data_hygiene.fiscal_year_from_period_end",
     "unit": "", "doc": "data_hygiene.fiscal_year_from_period_end_说明", "source": "SEC 官方年报财务数据的期间起止日"},
    {"key": "dedupe_events_by_title_time", "group": "数据清理", "label": "同来源同时间同标题的新闻只算一条", "path": "data_hygiene.dedupe_events_by_title_time",
     "unit": "", "doc": "data_hygiene.dedupe_events_by_title_time_说明", "source": "方法设定"},
    {"key": "history_cash_flow_fx", "group": "数据清理", "label": "境外公司历史现金流先换汇再比较", "path": "data_hygiene.history_cash_flow_fx",
     "unit": "", "doc": "data_hygiene.history_cash_flow_fx_说明", "source": "帝国石油年报（SEC 官方年报，加元申报）"},
    {"key": "suite_financials_ocf", "group": "现金流", "label": "综合分析页金融公司按经营现金流列示", "path": "financial_basis.suite_financials_use_operating_cash_flow",
     "unit": "", "doc": "financial_basis.suite_financials_use_operating_cash_flow_说明", "source": "方法设定（与个股估值页同一做法）"},
    {"key": "quarter_sti", "group": "数据清理", "label": "年报缺短期投资时用季报数", "path": "data_hygiene.quarter_short_term_investments_when_annual_missing",
     "unit": "", "doc": "data_hygiene.quarter_short_term_investments_when_annual_missing_说明", "source": "英伟达 2026 年季报（SEC 官方季报财务数据）"},
    {"key": "recurring_intangible_capex", "group": "现金流", "label": "每年都有的无形资产投入从现金流里扣", "path": "owner_fcf.deduct_recurring_intangible_capex.enabled",
     "unit": "", "doc": "owner_fcf.deduct_recurring_intangible_capex.说明", "source": "康卡斯特年报（SEC 官方年报无形资产投入）"},
    {"key": "core_lines_same_period_only", "group": "现金流", "label": "利润、现金流、存货、股数只认当期", "path": "financial_basis.core_lines_same_period_only",
     "unit": "", "doc": "financial_basis.core_lines_same_period_only_说明", "source": "迪尔 2025 财年年报（SEC 官方年报财务数据未单列营业利润）"},
    {"key": "ttm_anchor_fallback", "group": "现金流", "label": "近四季利润被一次性费用压低时改用年报", "path": "financial_basis.ttm_earnings_anchor_fallback.enabled",
     "unit": "", "doc": "financial_basis.ttm_earnings_anchor_fallback.说明", "source": "默沙东、吉利德、辉瑞 2026 年季报（SEC 官方季报财务数据）"},
    {"key": "ttm_anchor_fallback_ratio", "group": "现金流", "label": "近四季营业利润低于年报的比例", "path": "financial_basis.ttm_earnings_anchor_fallback.max_ratio",
     "unit": "pct", "min": 0.3, "max": 0.95, "doc": "financial_basis.ttm_earnings_anchor_fallback.说明", "source": "方法设定（标普 100 里只有默沙东、吉利德、辉瑞、通用汽车低于七成）"},
    {"key": "fade_not_above_explicit", "group": "增长", "label": "第 6–10 年增速不高于前五年", "path": "growth.fade_end_not_above_explicit",
     "unit": "", "doc": "growth.fade_end_not_above_explicit_说明", "source": "方法设定（奥驰亚、3M、UPS 后五年增速反升）"},
    {"key": "interest_addback_cap", "group": "资本结构", "label": "加回利息不超过有息负债乘债务成本", "path": "capital_structure.interest_addback_cap_at_debt_rate",
     "unit": "", "doc": "capital_structure.interest_addback_cap_at_debt_rate_说明", "source": "迪尔、西部数据年报（SEC 官方年报利息费用与有息负债）"},
    {"key": "reit_ffo_preferred", "group": "房地产信托", "label": "运营现金流扣优先股股息", "path": "reit.ffo_deducts_preferred_dividends",
     "unit": "", "doc": "reit.ffo_deducts_preferred_dividends_说明", "source": "公共存储年报（SEC 官方年报优先股股息）"},
    {"key": "user_rate_terminal_spread", "group": "折现与永续", "label": "手填折现率时成熟期折现率同幅移动", "path": "discount.user_rate_keeps_terminal_spread",
     "unit": "", "doc": "discount.user_rate_keeps_terminal_spread_说明", "source": "方法设定（苹果照填页面折现率的对照）"},
    {"key": "leverage_exempt_book_value", "group": "资本成本", "label": "按净资产估值的金融公司不判高杠杆", "path": "leverage.exempt_book_value_models",
     "unit": "", "doc": "leverage.exempt_book_value_models_说明", "source": "方法设定（高盛、大摩与摩根大通的对照）"},
    {"key": "leverage_reported_growth", "group": "资本成本", "label": "中度杠杆按公司实际增速判断", "path": "leverage.moderate_uses_reported_growth",
     "unit": "", "doc": "leverage.moderate_uses_reported_growth_说明", "source": "方法设定"},
    {"key": "debt_strain_coverage", "group": "资本成本", "label": "偿债吃紧：营业利润不到利息的几倍", "path": "leverage.debt_strain.min_interest_coverage",
     "unit": "x", "min": 0.5, "max": 5.0, "doc": "leverage.debt_strain.说明", "source": "用户定（2026-12-17）"},
    {"key": "debt_strain_net_debt", "group": "资本成本", "label": "偿债吃紧：净负债超过市值的几倍", "path": "leverage.debt_strain.max_net_debt_to_market_cap",
     "unit": "x", "min": 0.3, "max": 5.0, "doc": "leverage.debt_strain.说明", "source": "用户定（2026-12-17）"},
    {"key": "valuation_cap", "group": "折现与永续", "label": "市场估值回落参考价的折现率上限", "path": "market_normalized.discount_cap",
     "unit": "pct", "min": 0.05, "max": 0.3, "doc": "market_normalized.说明", "source": "方法设定"},
    {"key": "registered_us_splits", "group": "数据清理", "label": "登记过的美股拆股按拆股后股数计", "path": "corporate_actions.registered_splits",
     "unit": "", "doc": "corporate_actions.说明", "source": "公司拆股公告（闪迪 8 拆 1，2026-11-19 生效）"},
]


def _doc(params: Dict[str, Any], path: Optional[str]) -> str:
    if not path:
        return ""
    try:
        value = get_path(params, path)
    except KeyError:
        return ""
    return value if isinstance(value, str) else ""


def _load_evidence() -> Dict[str, Any]:
    if not EVIDENCE_PATH.is_file():
        return {}
    try:
        return json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def _safe_get(params: Dict[str, Any], path: str) -> Any:
    try:
        return get_path(params, path)
    except KeyError:
        return None


def _industry_value(spec: Dict[str, Any], params: Dict[str, Any], base: Dict[str, Any], industry: str,
                    overrides: Dict[str, Any]) -> Dict[str, Any]:
    kind, path = spec["kind"], spec["path"]
    if kind == "membership":
        current = _safe_get(params, path) or []
        original = _safe_get(base, path) or []
        # 每个行业只看自己在不在名单里，与参数文件原值不同才算本机已改（别的行业改了不牵连本行业）
        return {"value": industry in current, "base_value": industry in original, "edit_path": path,
                "overridden": (industry in current) != (industry in original)}
    if kind == "industry_number":
        table = _safe_get(params, path) or {}
        original = _safe_get(base, path) or {}
        item_path = f"{path}.{industry}"
        value = table.get(industry, spec.get("missing"))
        return {"value": value, "base_value": original.get(industry, spec.get("missing")), "edit_path": item_path,
                "overridden": item_path in overrides, "in_table": industry in table,
                "missing_text": spec.get("missing_text") if industry not in table else ""}
    # 只展示的几项
    if spec["key"] == "fallback_path":
        rule = pick_by_membership(params["growth"]["fallback_paths"], industry=industry)
        scope = "本行业专用" if industry in (rule.get("industries") or []) else "缺省路径"
        return {"value": " / ".join(f"{r * 100:.1f}%" for r in rule["rates"]) + f"（{scope}，第 1–5 年）"}
    if spec["key"] == "coverage_spreads":
        own = (_safe_get(params, path) or {}).get(industry)
        return {"value": "本行业专用利差表" if own else "通用利差表（按利息覆盖倍数）"}
    if spec["key"] == "model_routing":
        hits = [p for p in params["model_routing"]["profiles"] if industry in (p.get("match") or {}).get("industries", [])]
        names = [p.get("name_zh") or p["id"] for p in hits]
        return {"value": "、".join(names) if names else "按行业通用模型（企业自由现金流折现；银行保险按剩余收益）",
                "notes": [f"{p.get('name_zh') or p['id']}：{p.get('说明', '')}" for p in hits]}
    return {"value": None}


def _source_detail(spec: Dict[str, Any], params: Dict[str, Any], industry: str) -> str:
    detail_path = spec.get("source_detail_path")
    if not detail_path:
        return ""
    table = _safe_get(params, detail_path) or {}
    return str(table.get(industry) or "")


def _is_integer(value: Any) -> bool:
    """参数文件原值是整数（不含开关）时，页面只接受整数。"""
    return isinstance(value, int) and not isinstance(value, bool)


_PATH_LIKE = re.compile(r"[（(][^（）()]*(?:/|\.py|\.json)[^（）()]*[）)]")


def _plain_source(text: str) -> str:
    """页面上的出处说明去掉括号里的文件路径，数据库名称换成中文说法。"""
    text = _PATH_LIKE.sub("", str(text or ""))
    return _plain_text(text.replace("SEC EDGAR companyfacts", "SEC 官方年报财务数据"))


# 参数文件里的说明写给改参数文件的人看，带文件路径、参数键名和带序号的版本号；
# 页面上换成中文说法。先按整句替换（键名在句子里的说法各不相同），再换文件名和版本号。
_PLAIN_PHRASES: Tuple[Tuple[str, str], ...] = (
    ("历史规律表（config/valuation_base_rates.json，", "历史规律表（"),
    ("（config/valuation_base_rates.json 的 revenue_growth_by_margin 一节，", "（历史规律表里按利润率分档的一节，"),
    ("历史规律表查表时改用 assumed_trailing_cagr（营收大致持平那一档）", "历史规律表查表时改用营收大致持平那一档"),
    ("近 mid_cycle_years 年报表自由现金流", "近几年（年数见通用参数“周期中位取近几年”）报表自由现金流"),
    ("（current_weight_in_base 为当前现金流的权重，", "（当前现金流的权重见通用参数，"),
    ("且至少要有 min_years 年历史", "且要有足够年数的历史"),
    ("process_inventory_industries 的库存", "名单内行业的库存"),
    ("向 1 回归 mean_reversion_weight（", "向 1 回归（权重见通用参数，"),
    ("，见 sources。", "，见各行业出处。"),
    ("起（apply_to_measured）有实测贝塔时", "起有实测贝塔时"),
    ("用 market_debt_to_equity（经验值", "用固定的全市场负债/市值（经验值"),
    ("（见 relever_reversion_target）", ""),
    ("补上 regulated_utilities：此前只写了板块名 utilities", "补上受监管公用事业：此前只写了板块名“公用事业”"),
    ("再限定在 min/max_spread_over_risk_free 之间", "再限定在利差上下限之间"),
    ("default 参照", "缺省档参照"),
    ("by_industry 的受监管公用事业", "受监管公用事业"),
    ("先按估值用的行业代号查 by_industry，查不到再按该行业所属板块查 by_sector，都没有用 default",
     "先按行业查，查不到再按该行业所属板块查，都没有用缺省值"),
    ("此前表里写的是板块名（utilities、consumer_staples）和 gold_mining", "此前表里写的是板块名（公用事业、必需消费）和金矿"),
    ("由 scripts/calibrate_industry_params.py --write 从", "由行业检验脚本从"),
    ("按 mean_reversion_weight 向 1 回归", "按回归权重向 1 回归"),
    ("最后限定在 final_bounds。default_prior_variance 仅在当日尚无市场校准时使用。",
     "最后限定在上下限之内。当日尚无市场校准时用缺省的先验方差。"),
    ("（cap_conversion_at_start_after_add_back，", "（"),
    ("折旧摊销的 capex_to_depreciation_trigger 倍", "折旧摊销的设定倍数"),
    ("已超过净利润 skip_when_fcf_over_net_income 倍", "已超过净利润一定倍数"),
    ("data/screening/results 下的初筛分块", "初筛分块"),
    ("（input_mode 在 verified_screening_input_modes 里）", ""),
    ("标了 SIMULATED_HASH 的分块", "标了模拟行情的分块"),
    ("可在本机运行 scripts/dedupe_event_radar.py 清理（默认只列出，加 --apply 删除）",
     "可在本机运行重复新闻清理脚本清理（默认只列出，确认后才删除）"),
    ("一律过渡到永续增速加 fade_end_over_terminal", "一律过渡到永续增速加“第 6–10 年过渡终点高出永续增速”一项"),
    ("见 cyclical 节", "见周期行业一节"),
    ("（不超过 max_pre_split_shares）", ""),
    ("补上板块查找与 mining", "补上板块查找与采矿"),
    ("设 enabled 为 false ", "关掉即"),
    ("enabled 设为 false ", "关掉即"),
    ("设为 false ", "关掉即"),
    ("设为 false", "关掉即"),
    ("为 true 时", "打开时"),
    ("为 false 沿用", "关掉时沿用"),
)
_PLAIN_FILES: Tuple[Tuple[str, str], ...] = (
    ("scripts/calibrate_industry_params.py", "行业检验脚本"),
    ("config/industry_param_evidence.json", "行业检验结果"),
    ("config/valuation_base_rates.json", "历史规律表"),
    ("config/captive_finance_debt.json", "金融子公司借款登记表"),
)
_ANY_FILE = re.compile(r"(?:[\w.-]+/)+[\w.-]+\.(?:py|json|csv|md)(?:\s+--[\w-]+)?|\b[\w-]+\.(?:py|json)\b")
_VERSION_STAMP = re.compile(r"(\d{4}-\d{2}-\d{2})\.\d+")


def _plain_text(text: Any) -> str:
    """页面上的说明与出处：去掉文件路径和参数键名，版本号只留日期（2026-12-14.28 → 2026-12-14）。"""
    out = str(text or "")
    for old, new in _PLAIN_PHRASES:
        out = out.replace(old, new)
    for old, new in _PLAIN_FILES:
        out = out.replace(old, new)
    out = _ANY_FILE.sub("参数文件", out)
    return _VERSION_STAMP.sub(r"\1", out)


def _label_of(path: str, names: Dict[str, str]) -> Tuple[str, Optional[Dict[str, Any]]]:
    """配置路径对应的中文名（行业表带行业名）；查不到时给通用说法，不显示路径。"""
    for spec in INDUSTRY_PARAMS + COMMON_PARAMS:
        if spec["path"] == path:
            return spec["label"], spec
    table_path, _, industry = path.rpartition(".")
    for spec in INDUSTRY_PARAMS:
        if spec["kind"] == "industry_number" and spec["path"] == table_path:
            return f"{names.get(industry, '某行业')} · {spec['label']}", spec
    return "一项估值参数", None


def _history_item(entry: Dict[str, Any], names: Dict[str, str]) -> Dict[str, Any]:
    """修改记录加上中文名、单位与名单变动（加入/移出了哪些行业），撤销记录的“之后”取参数文件原值。"""
    item = dict(entry)
    path = str(entry.get("path") or "")
    label, spec = _label_of(path, names)
    after = base_value(path) if entry.get("action") == "reset" else entry.get("after")
    item.update({"label": label, "unit": (spec or {}).get("unit", ""), "after": after, "membership_changes": []})
    before = entry.get("before")
    if spec and spec.get("kind") == "membership" and isinstance(before, list) and isinstance(after, list):
        item["membership_changes"] = (
            [{"industry": names.get(i, "某行业"), "member": True} for i in after if i not in before]
            + [{"industry": names.get(i, "某行业"), "member": False} for i in before if i not in after])
    return item


def build_valuation_param_catalog() -> Dict[str, Any]:
    params = load_valuation_params()
    base = load_base_valuation_params()
    overrides = load_param_overrides()
    values = overrides["values"]
    evidence = _load_evidence()
    ev_industries = evidence.get("industries") or {}
    bridge = IndustryTaxonomyBridge()

    industries = []
    for record in bridge.get_all_records():
        ind = record.industry_id
        ev = ev_industries.get(ind) or {}
        items = []
        for spec in INDUSTRY_PARAMS:
            item = {"key": spec["key"], "source_detail": _plain_text(_source_detail(spec, params, ind))}
            item.update(_industry_value(spec, params, base, ind, values))
            if spec.get("evidence") == "growth":
                item["evidence"] = ev.get("growth") or {}
            elif spec.get("evidence") == "capex_proxy":
                item["evidence"] = ev.get("capex_proxy") or {}
            elif spec.get("evidence") == "volatility":
                vol = ev.get("volatility") or {}
                item["evidence"] = vol
                says = vol.get("data_says_cyclical")
                if says is not None and bool(says) != bool(item.get("value")):
                    item.setdefault("notes", []).append(
                        "历史年报显示本行业波动像周期行业，但目前未列入周期组，可按需打开。" if says
                        else "历史年报显示本行业波动不大，但目前列在周期组（此前人工决定保留）。")
            items.append(item)
        industries.append({
            "industry_id": ind,
            "name_zh": record.industry_name_zh,
            "sector": getattr(record, "macro_sector_id", ""),
            "sec_companies": ev.get("sec_companies", 0),
            "sample_tickers": ev.get("sample_tickers", []),
            "params": items,
            "overridden_count": sum(1 for it in items if it.get("overridden")),
        })

    common = []
    for spec in COMMON_PARAMS:
        path = spec["path"]
        common.append({
            "key": spec["key"], "group": spec["group"], "label": spec["label"], "kind": "common", "unit": spec.get("unit", ""),
            "min": spec.get("min"), "max": spec.get("max"), "value": _safe_get(params, path), "base_value": base_value(path),
            "edit_path": path, "overridden": path in values, "explanation": _plain_text(_doc(params, spec.get("doc"))),
            "source": _plain_text(spec["source"]), "integer": _is_integer(base_value(path)),
        })
    names = {r["industry_id"]: r["name_zh"] for r in industries}

    return {
        "version": params["version"],
        # 页面只显示日期：版本号里的序号是参数文件内部的修改次数，对看页面的人没有意义
        "version_label": _VERSION_STAMP.sub(r"\1", str(params.get("version") or "")),
        "base_version": base["version"],
        "overrides": [{"path": p, "value": v, "base_value": base_value(p)} for p, v in sorted(values.items())],
        "history": [_history_item(h, names) for h in reversed(overrides["history"][-30:])],
        "evidence": {**{k: evidence.get(k) for k in ("version", "generated_on")},
                     "method": {k: _plain_text(v) for k, v in (evidence.get("method") or {}).items()},
                     "survivorship_note": _plain_text(evidence.get("survivorship_note")),
                     "source": _plain_source(evidence.get("source") or "")},
        "calibration_status": params.get("calibration_status", ""),
        "industry_param_specs": [
            {"key": s["key"], "group": s["group"], "label": s["label"], "kind": s["kind"], "unit": s.get("unit", ""),
             "min": s.get("min"), "max": s.get("max"), "hint": s.get("hint", ""), "explanation": _plain_text(_doc(params, s.get("doc"))),
             "source": _plain_text(s["source"]), "evidence": s.get("evidence", ""),
             "integer": s["kind"] == "industry_number" and all(_is_integer(v) for v in (_safe_get(base, s["path"]) or {}).values())
             and bool(_safe_get(base, s["path"]))}
            for s in INDUSTRY_PARAMS
        ],
        "industries": industries,
        "common": common,
    }


def _allowed_paths() -> Tuple[set, set, Dict[str, Dict[str, Any]]]:
    membership = {s["path"] for s in INDUSTRY_PARAMS if s["kind"] == "membership"}
    tables = {s["path"]: s for s in INDUSTRY_PARAMS if s["kind"] == "industry_number"}
    common = {s["path"]: s for s in COMMON_PARAMS}
    return membership, set(tables), {**tables, **common}


def _plain_number(value: Any, unit: str) -> str:
    """报错里的数按页面上的单位写（百分数、百分点、倍）。"""
    if value is None:
        return "不限"
    if unit in ("pct", "pp"):
        return f"{round(value * 100, 4):g}" + ("%" if unit == "pct" else " 个百分点")
    return f"{value:g}" + (" 倍" if unit == "x" else "")


def apply_param_change(body: Dict[str, Any]) -> Dict[str, Any]:
    """页面修改。body：
    - {"action": "membership", "path": 名单路径, "industry": 行业, "member": true/false}
    - {"action": "set", "path": 数值或开关路径（行业表为 表路径.行业）, "value": 值}
    - {"action": "reset", "path": 路径}（撤销本机修改）；名单路径带 "industry" 时只把该行业恢复为参数文件原值；
      {"action": "reset_all"}
    只接受本页列出的参数；越界、类型不符时报错（ValueError，文字用参数的中文名，不含配置路径）。"""
    action = str(body.get("action") or "")
    path = str(body.get("path") or "")
    note = str(body.get("note") or "")
    membership, tables, specs = _allowed_paths()
    records = IndustryTaxonomyBridge().get_all_records()
    names = {r.industry_id: r.industry_name_zh for r in records}
    label, _ = _label_of(path, names)

    def save(value: Any, *, reset: bool = False) -> Dict[str, Any]:
        try:
            return save_param_override(path, value, reset=reset, note=note)
        except (ValueError, KeyError) as exc:
            raise ValueError(str(exc).replace(path, label).strip("'\"")) from exc

    if action == "reset_all":
        out = None
        for p in list(load_param_overrides()["values"]):
            out = save_param_override(p, None, reset=True, note=note or "全部撤销")
        return out or {"version": load_valuation_params()["version"], "path": "", "value": None}

    if path in membership and action in ("membership", "reset") and (action == "membership" or body.get("industry")):
        industry = str(body.get("industry") or "")
        if industry not in names:
            raise ValueError("没有这个行业")
        member = bool(body.get("member")) if action == "membership" else industry in (base_value(path) or [])
        current = list(get_path(load_valuation_params(), path))
        if member:
            if industry not in current:
                current.append(industry)  # 成员与参数文件相同时（不论先后）视为没有修改
        else:
            current = [x for x in current if x != industry]
        return save(current)
    if action == "membership":
        raise ValueError(f"「{label}」不是本页可改的行业名单")

    table_path, _, industry = path.rpartition(".")
    spec = specs.get(path) or (specs.get(table_path) if table_path in tables else None)
    if spec is None and path not in membership:
        raise ValueError(f"「{label}」不是本页可改的参数")
    if table_path in tables and industry not in names:
        raise ValueError("没有这个行业")
    if action == "reset":
        return save(None, reset=True)
    if action != "set" or spec is None:
        raise ValueError("页面发来的操作无法识别")
    value = body.get("value")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        lo, hi = spec.get("min"), spec.get("max")
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            unit = spec.get("unit", "")
            raise ValueError(f"{label} 须在 {_plain_number(lo, unit)} 到 {_plain_number(hi, unit)} 之间")
        if _is_integer(base_value(path)):
            if float(value) != int(value):
                raise ValueError(f"{label} 须为整数")
            value = int(value)
    return save(value)
