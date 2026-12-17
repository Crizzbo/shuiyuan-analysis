import type { MarketQuoteItem } from './common'
import type { CompanyKnowledgeContext } from './intelligence'
import type { TraderPositionContext } from './trader'
import type { DebtStrain } from '../utils/valuationIndex'

export interface ProspectusSummary {
  period_end: string
  source_url: string
  /** 金额单位：百万（原币种） */
  columns: string[]
  rows: { key: string; label_zh: string; values: (number | null)[] }[]
  notes_zh: string[]
  valuation_note_zh: string
  disclosure_zh?: string
}

export interface CandidateItem {
  ticker: string
  market: 'US' | 'JP' | string
  company_name: string
  source_tag: string
  latest_price: number | null
  change_percent?: number | null
  currency: string
  data_status: string
  has_quote?: boolean
  /** 三表有官方底账（目前只有 SEC）；人工整理档案不算 */
  has_sec_filing: boolean
  /** 有人工整理的公司档案（未与原件核对） */
  has_manual_dossier?: boolean
  sepa_stage?: 'PIVOT_READY' | 'WATCHLIST' | 'NONE' | string
  readiness_status?: string
  priority?: number
  vcp_code?: string | null
  rs_rank?: number | null
  pivot_price?: number | null
  dist_to_pivot_pct?: number | null
  dryup_ratio?: number | null
  avg_vol_50d?: number | null
  unit_lot_shares?: number
  effective_lot_shares?: number
  min_entry_cost_jpy?: number | null
  affordable_shares?: number | null
  asset_category?: string
  multi_asset_action?: string
  valuation_status?: string | null
  /** 列表页估值索引：估值时间（UTC）、三表是否官方来源、财报会计期；STALE_RULES 表示按旧规则算出、等待重算 */
  valued_at?: string | null
  filing_verified?: boolean | null
  period_end?: string | null
  industry_id?: string | null
  industry_name_zh?: string | null
  sec_sic?: string | null
  fair_value?: number | null
  margin_of_safety_pct?: number | null
  valuation_mode?: 'DCF' | 'REIT_FFO' | 'RESIDUAL_INCOME' | 'RELATIVE_MULTIPLES' | string | null
  valuation_model?: string | null
  ev_to_ebit?: number | null
  ev_to_sales?: number | null
  ev_to_fcf?: number | null
  p_to_e?: number | null
  p_to_b?: number | null
  p_to_sales?: number | null
  p_to_fcf?: number | null
  fcf_yield_pct?: number | null
  roic_pct?: number | null
  roic_minus_wacc_pct?: number | null
  nopat_to_assets_pct?: number | null
  roic_distorted_by_buyback?: boolean
  sbc_adjusted?: boolean
  gross_margin_pct?: number | null
  operating_margin_pct?: number | null
  latest_quarter_frame?: string | null
  latest_quarter_yoy_pct?: number | null
  latest_quarter_op_margin_pct?: number | null
  debt_strain?: DebtStrain | null
  fundamental_rating?: string | null
  fundamental_stance?: string | null
}

export interface CandidatesData {
  total?: number
  universe_total?: number
  universe_listed_total?: number
  universe_extra_assets?: number
  page?: number
  page_size?: number
  total_pages?: number
  fx_usdjpy?: number
  max_budget_jpy?: number | null
  include_odd_lot?: boolean
  total_qualified_count: number
  tier0_pivot_ready_count: number
  tier1_watchlist_count: number
  sepa_pivot_count?: number
  sepa_watchlist_count?: number
  filings_ready_count?: number
  value_quality_count?: number
  q_yoy_accelerated_count?: number
  value_index_size?: number
  market: string
  asset_category?: string
  sepa_stage?: string
  value_only?: boolean
  q_yoy_only?: boolean
  asset_category_breakdown?: Record<string, number>
  candidates: CandidateItem[]
}

export interface ETFProfile {
  benchmark_index: string
  expense_ratio_pct?: number | null
  tracking_error_bps?: number | null
  aum_billions?: number | null
  holdings_count?: number | null
  top_holdings: Array<{ ticker: string; name: string; weight_pct: number }>
  style_factors?: {
    market_cap_style: string
    beta_to_sp500: number
    dividend_yield_pct: number
    interest_rate_duration_years: number
  } | null
  rate_cut_sensitivity: string
  rebalance_frequency: string
  data_basis?: string
}

export interface CommodityProfile {
  asset_sub_type: string
  backing_type: string
  real_yield_10y_tips_pct?: number | null
  real_yield_elasticity?: number | null
  central_bank_buying_trend: string
  physical_premium_pct?: number | null
  gold_silver_ratio?: number | null
  live_10y_nominal_yield_pct?: number | null
  aisc_cost_per_oz?: number | null
  vault_location?: string
  inflation_hedge_rating: string
  data_basis?: string
}

export interface DividendProfile {
  dividend_yield_pct?: number | null
  payout_ratio_pct?: number | null
  consecutive_dividend_growth_years?: number | null
  free_cash_flow_coverage_ratio?: number | null
  downside_volatility_pct?: number | null
  defensive_moat_type: string
  data_basis?: string
}

export interface MultiAssetProfile {
  asset_category: 'Growth_Equity' | 'Broad_Or_Sector_ETF' | 'Gold_And_Commodity' | 'Dividend_And_Defensive' | string
  category_name_zh: string
  data_basis?: string
  data_basis_zh?: string
  etf_profile?: ETFProfile | null
  commodity_profile?: CommodityProfile | null
  dividend_profile?: DividendProfile | null
}

export interface IndustryPeerItem {
  ticker: string
  company_name: string
  market: string
  currency: string
  latest_price?: number | null
  change_percent?: number | null
  rs_rank?: number | null
  sepa_stage?: string | null
  dist_to_pivot_pct?: number | null
  has_sec_filing?: boolean
}

export interface CompanyAnalysisData {
  ticker: string
  market: 'US' | 'JP' | string
  company_name: string
  is_tradable_entity?: boolean
  entity_warning?: string
  identity_status?: 'KNOWN' | 'UNKNOWN_TICKER'
  asset_category?: 'Growth_Equity' | 'Broad_Or_Sector_ETF' | 'Gold_And_Commodity' | 'Dividend_And_Defensive' | string
  multi_asset_profile?: MultiAssetProfile | null
  scoring_disabled: boolean
  quote: MarketQuoteItem
  industry_profile: {
    industry_id: string
    industry_name_zh: string
    sector_name_zh: string
    macro_sector_id?: string
    macro_sector_name_zh: string
    description: string
    key_drivers: string[]
    accounting_focus: string[]
    moat_types: string[]
    risk_factors: string[]
    representative_tickers?: string[]
    causal_sensitivities?: {
      industry_catalysts: string[]
      industry_risks: string[]
      leading_optimistic_trigger: string
      leading_pessimistic_trigger: string
      valuation_route: string
    }
    economic_structure?: {
      typical_cogs_ratio: number
      typical_markup_ratio: number
      capex_intensity: string
      operating_leverage_exposure: string
      typical_gross_margin_range_pct: number[]
      /** 本行业不比毛利率的原因（银行、保险、资管、公用事业等）；有值时不显示毛利率区间与加价率 */
      gross_margin_not_applicable_zh?: string | null
    } | null
    supply_chain_dynamics?: {
      upstream_bottlenecks: string[]
      downstream_profile: string
      pricing_power_verdict: string
    } | null
    financial_guardrails?: {
      dio_healthy_days: number
      dio_warning_days: number
      rd_capitalization_max_allowed_pct: number
      top_customer_concentration_redline_pct: number
      debt_covenant_buffer_minimum_pct: number
    } | null
    forensic_audit_rules?: {
      red_flag_rules: string[]
      channel_and_revenue_checks: string[]
    } | null
    causal_scenarios?: {
      leading_bull_triggers: string[]
      leading_bear_defenses: string[]
      core_catalyst_dimensions: string[]
    } | null
    sec_sic?: string | null
    sec_sic_desc?: string | null
    company_vs_industry?: {
      actual_gross_margin_pct?: number | null
      gross_margin_verdict?: string | null
      gross_margin_status?: 'ABOVE' | 'WITHIN' | 'BELOW' | 'CYCLICAL' | 'UNDISCLOSED' | 'NOT_APPLICABLE' | null
      industry_gross_margin_range_pct?: [number, number] | null
      cost_of_revenue_basis?: string | null
      revenue_basis?: string | null
      actual_dio_days?: number | null
      dio_verdict?: string | null
      dio_status?: 'HEALTHY' | 'SLOW' | 'WARNING' | 'PROCESS_INVENTORY' | null
      industry_dio_warning_days?: number | null
      /** 区间与存货线的来源：同行几家哪年年报，或未经财报核对 */
      gross_margin_range_basis_zh?: string | null
      dio_benchmark_basis_zh?: string | null
      /** 与规模最接近的同行逐项比较：只标高低，不下结论 */
      peer_comparison?: {
        peer_tickers: string[]
        company_fiscal_year?: number | null
        basis_zh: string
        rows: {
          key: string
          label_zh: string
          company: number | null
          peer_median: number | null
          peer_count: number
          position: 'ABOVE' | 'BELOW' | 'EQUAL' | null
        }[]
      } | null
    } | null
  }
  industry_peers?: IndustryPeerItem[]
  /** 人工整理档案缺的项为空，页面写“未覆盖”，不代写 */
  ai_qualitative_analysis: {
    business_model?: string | null
    revenue_mix?: string | null
    winner_factor?: string | null
    market_share_and_crn?: string | null
    tam_and_cagr?: string | null
    moat_analysis: {
      network_effects?: string
      switching_costs?: string
      cost_advantage_and_scale?: string
      intangible_assets?: string
      reinvestment_efficiency?: string
    }
    supply_chain_analysis: {
      upstream_suppliers?: {
        core_suppliers?: string
        supplier_concentration?: string
        supply_chain_risks?: string
      }
      downstream_customers?: {
        customer_structure?: string
        top5_customer_concentration?: string
        default_and_churn_risks?: string
      }
    }
    financial_statement_deep_dive: {
      profitability_quality?: string
      net_cash_status?: string
      inventory_cycle_position?: string
    }
    catalysts: string[]
    kill_switch_risks: string[]
    rating: string
    stance: string
    tactical_action: string
    analysis_mode: string
    /** 文字来自人工整理的公司档案（未与公告原件核对）时出现 */
    source_notice?: { kind: string; file_name: string | null; text: string } | null
    /** 精选档案文字引用的财年早于最新已审计年报时出现 */
    basis_notice?: {
      cited_fiscal_year: number
      latest_fiscal_year: number
      latest_period_end: string | null
      text: string
    }
  }
  three_state_scenario_corridor: {
    pessimistic_floor: {
      label: string
      price: number
      drawdown_pct: number
      trigger_events: string[]
      rationale: string
    }
    neutral_fair: {
      label: string
      price: number
      upside_pct: number
      rationale: string
    }
    optimistic_target: {
      label: string
      price: number
      upside_pct: number
      trigger_events: string[]
      rationale: string
    }
    tactical_discipline: {
      current_price: number
      tactical_action: string
      strike_zone_verdict: string
    }
    corridor_basis: string
    corridor_note: string
  }
  corridor_status: {
    available: boolean
    basis: string
    note?: string
    reason?: string
  }
  quantitative_probes: {
    financial_audit: {
      has_audited_statement: boolean
      source_filing?: string
      /** 三表来自官方底账（目前只有 SEC）；为 false 表示人工整理、未与原件核对 */
      filing_verified?: boolean
      period?: string
      currency?: string
      balance_sheet_balanced: boolean
      metrics?: Record<string, number>
      balance_sheet_abs_diff?: number
      balance_sheet_rel_pct?: number
      /** 刚上市、还没有年报的公司：招股书摘要，只展示，不进入估值 */
      prospectus?: ProspectusSummary
      scheduled_calculation?: { roa: number; period: string; source_filing: string; source_path: string; input_sha256: string } | null
      latest_quarter?: {
        frame: string
        period_end: string
        form: string
        revenue: number
        revenue_yoy_pct?: number | null
        operating_income?: number | null
        operating_margin_pct?: number | null
        net_income?: number | null
      } | null
      historical_series?: Array<{
        fiscal_year: number
        period_end: string
        form: string
        revenue: number
        gross_margin_pct?: number | null
        operating_margin_pct?: number | null
        net_income?: number | null
        free_cash_flow?: number | null
        fcf_margin_pct?: number | null
        diluted_shares?: number | null
        roic_pct?: number | null
        revenue_yoy_pct?: number | null
        fcf_yoy_pct?: number | null
        shares_yoy_pct?: number | null
      }>
    }
    credit_kmv_probe: {
      status: string
      symbol?: string
      asset_class?: string
      equity_volatility_pct?: number
      volatility_basis?: string
      volatility_basis_zh?: string
      default_point_debt?: number
      distance_to_default_DD?: number
      implied_default_probability?: number
      is_black_swan_alert?: boolean
      credit_health_status?: string
      note?: string
    }
    timing_and_ohlcv_probe: {
      status: string
      sepa_telemetry?: {
        as_of_date?: string
        currency?: string
        pivot_price?: number
        pivot_buy_point?: number
        current_price?: number
        is_stage_2?: boolean
        contractions?: Array<{ drop_pct: number; duration_days: number }>
        vcp_contraction_footprint?: string
        signal?: string
        trend_stage?: string
        trend_stage_zh?: string
        hard_stop_loss_price?: number
        [key: string]: unknown
      }
      recent_closes?: number[]
      recent_dates?: string[]
      ohlcv_bars?: OhlcvBarItem[]
      has_ohlc?: boolean
      has_volume?: boolean
      total_bars?: number
      technical_summary?: {
        as_of_date?: string
        latest_close?: number
        ma20?: number | null
        ma50?: number | null
        ma150?: number | null
        ma200?: number | null
        vol_ma50?: number | null
        latest_vol_ratio?: number | null
        period_high?: number
        period_low?: number
        atr14_pct?: number | null
      }
      archive_period?: string
      currency?: string
      note?: string
    }
    forensics_m_score_probe?: {
      status?: string
      data_completeness?: string
      comparison_basis_zh?: string
      asset_class?: string
      m_score?: number
      is_manipulation_suspect?: boolean
      risk_rating?: string
      manipulation_probability_pct?: number
      interpretation_zh?: string
      variables?: Record<string, number>
      note?: string
    }
    reverse_dcf_probe?: {
      status: string
      target_price?: number
      implied_fcf_growth_5y_pct?: number
      discount_rate_pct?: number
      terminal_growth_pct?: number
      iterations?: number
      summary_zh?: string
      note?: string
    }
    inventory_dio_probe?: {
      status?: string
      inventory_val?: number
      estimated_dio_days?: number | null
      inventory_to_revenue_pct?: number
      dio_health?: string
      note?: string
    }
  }
  automated_valuation?: AutomatedValuationData | null
  automated_valuation_issue?: string | null
  /** 估值来源：当日分析快照（收盘后生成、只读）或实时试算 */
  valuation_source?:
    | { kind: 'SNAPSHOT'; trading_date: string; generated_at: string; valuation_params_version: string; snapshot_file: string }
    | { kind: 'LIVE'; stale_snapshot_date?: string | null }
  events_analysis?: {
    ticker: string
    matched_count?: number
    total_events_count: number
    recent_events: {
      event_id: string
      title: string
      /** 后端整理过的可读标题（SEC 申报的原始标题是表单号加公司登记名） */
      display_title?: string
      category: string
      category_zh?: string
      severity: string
      published_at: string
      published_date?: string
      published_time?: string
      source_name: string
      verification_status: string
      micro_physical_impact?: string
      involved_entities: string[]
      affected_business_segments: string[]
      estimated_duration?: string
    }[]
    sotp_impact?: SotpImpactData | null
  }
  knowledge_context?: CompanyKnowledgeContext | null
  trading_execution_plan?: TradingExecutionPlanData | null
  trader_position_context?: TraderPositionContext | null
}

export interface OhlcvBarItem {
  date: string
  open: number
  high: number
  low: number
  close: number
  volume: number
  ma20?: number | null
  ma50?: number | null
  ma150?: number | null
  ma200?: number | null
  vol_ma50?: number | null
  vol_ratio?: number | null
}

export interface PositionSizingPlan {
  market: string
  currency_symbol: string
  lot_size: number
  account_capital: number
  risk_budget_pct: number
  max_risk_amount: number
  entry_price: number
  stop_price: number
  target_price: number
  shares: number
  lots: number
  position_value: number
  position_weight_pct: number
  actual_risk_amount: number
  actual_risk_pct: number
  stop_distance_pct: number
  reward_risk_ratio: number
  expected_profit_amount: number
  is_executable: boolean
  blocked_reason?: string | null
  tranches: Array<{
    stage: string
    trigger_price: number
    shares: number
  }>
  holistic_regime_budget?: {
    overall_stance?: string
    overall_stance_zh?: string
    recommended_strategy_model?: string
    suggested_equity_exposure_pct: number
    regime_equity_cap_amount: number
  }
}

export interface TradingExecutionPlanData {
  status: 'READY' | 'INSUFFICIENT_BARS' | string
  ticker: string
  market: string
  currency_symbol: string
  as_of_date?: string
  bars_used?: number
  has_full_ohlcv?: boolean
  trend_stage?: string
  trend_stage_zh?: string
  trend_template_passed?: boolean
  trend_passed_count?: number
  trend_total_count?: number
  trend_criteria_checks?: Array<{
    key: string
    label: string
    passed: boolean
  }>
  vcp_status?: string
  vcp_status_zh?: string
  vcp_footprint?: string
  rs_rank?: number
  is_volume_dryup_confirmed?: boolean
  is_breakout_volume_confirmed?: boolean
  buy_signal?: string
  buy_signal_zh?: string
  directive_zh?: string
  narrative_zh?: string
  price_levels?: {
    current_price: number
    pivot_price: number
    extended_limit_price: number
    hard_stop_loss_price: number
    recommended_stop_price: number
    aggressive_stop_price: number
    breakeven_trigger_price: number
    target_profit_price: number
    aggressive_target_price: number
    chandelier_stop_price?: number | null
    current_to_pivot_pct: number
    is_within_buy_range: boolean
    ma20?: number | null
    ma50?: number | null
    ma150?: number | null
    ma200?: number | null
    high_52w?: number | null
    low_52w?: number | null
  }
  chandelier_exit?: {
    ticker: string
    as_of_date: string
    current_price: number
    highest_high_period: number
    atr_period: number
    raw_chandelier_exit: number
    ratchet_stop_price: number
    is_triggered: boolean
    profit_cushion_pct: number
    action_verdict: string
  } | null
  default_sizing?: {
    institutional: PositionSizingPlan
    aggressive: PositionSizingPlan
    small_cap_pyramid?: Record<string, unknown> | null
  }
}

export interface SotpImpactData {
  status?: string
  total_events_evaluated?: number
  affected_segments_count?: number
  estimated_enterprise_value_delta_pct?: number
  penetration_level?: string
  impact_summary?: string
  affected_segments?: Array<string | { segment_name?: string; segment?: string; [key: string]: unknown }>
  segment_impacts?: Array<{
    segment_name: string
    revenue_impact_pct: number
    margin_impact_bps: number
    qualitative_summary: string
  }>
}


export interface ValuationForecastRow {
  year: number
  cash_flow?: number
  opening_book?: number
  net_income?: number
  residual_income?: number
  closing_book?: number
  present_value: number
}

export interface ValuationScenarioItem {
  value_per_share: number
  equity_value?: number
  enterprise_value?: number | null
  discount_rate_pct: number
  /** 永续阶段（企业成熟后）折现率；剩余收益模型为 null */
  terminal_discount_rate_pct?: number | null
  terminal_growth_pct: number
  growth_rates_pct: number[]
  forecast?: ValuationForecastRow[]
  label: string
  scenario_status?: string
  scenario_tag?: string
  description: string
}

/** 市场估值回落参考价：经营按中性情景不变，折现按长期常规风险溢价（与三情景分开列示；未做市场校准时为空） */
export interface MarketNormalizedValue {
  value_per_share: number
  discount_rate_pct: number
  terminal_discount_rate_pct?: number | null
  terminal_growth_pct: number
  label: string
  description: string
}

export interface ValuationCorridor {
  conservative_floor: ValuationScenarioItem
  base_fair_value: ValuationScenarioItem
  optimistic_target: ValuationScenarioItem
  current_price: number
  margin_of_safety_pct: number
  verdict_grade: string
  valuation_verdict: string
  market_normalized_value?: MarketNormalizedValue | null
  /** 反推现价要求的未来 5 年现金流增速，并放到三种情景之间说明 */
  market_implied_growth?: {
    cash_flow_growth_5y_pct: number | null
    solve_status: 'SOLVED' | 'ABOVE_RANGE' | 'BELOW_RANGE' | string
    band: string
    scenario_equivalent_growth_pct: Record<string, number | null>
    text: string
  } | null
}

export interface AutomatedValuationData {
  ticker: string
  company_name: string
  market: string
  currency: string
  currency_symbol: string
  valuation_mode?: 'DCF' | 'REIT_FFO' | 'RESIDUAL_INCOME' | 'RELATIVE_MULTIPLES' | string
  valuation_model?: string
  valuation_model_zh?: string
  relative_valuation_note?: string
  current_price: number
  quote_timestamp: string
  underlying_facts: {
    source_filing: string
    /** 三表来源标记与是否为认可的官方来源（人工整理资料为 UNVERIFIED / false） */
    filing_provenance?: string
    filing_verified?: boolean
    debt_strain?: DebtStrain | null
    period_end: string
    free_cash_flow: number
    free_cash_flow_formatted: string
    ffo?: number
    ffo_per_share?: number
    p_to_ffo?: number
    implied_cap_rate_pct?: number
    diluted_shares: number
    shares_formatted: string
    cash: number
    cash_formatted: string
    total_debt: number | null
    debt_formatted: string
    net_debt: number | null
    net_cash_status: string
    total_assets: number
    total_liabilities: number
    stockholders_equity: number
    revenue: number
    operating_income: number
    net_income: number
    is_balanced: boolean
    balance_sheet_diff: number
    balance_sheet_status: string
    risk_free_rate: number
    risk_free_rate_label: string
    market_equity: number
    market_debt: number
  }
  valuation_corridor?: ValuationCorridor | null
  capital_cost_wacc: {
    wacc_pct: number
    cost_of_equity_pct: number
    after_tax_cost_of_debt_pct: number
    equity_weight_pct: number
    debt_weight_pct: number
    beta: number
    beta_basis?: string
    beta_basis_zh?: string
    realized_vol_60d_pct?: number | null
    tax_rate_pct: number
    /** 中性价使用的股权风险溢价及来源：市场隐含（MARKET_IMPLIED）或长期常规（LONG_RUN） */
    equity_risk_premium_pct?: number
    erp_basis?: 'MARKET_IMPLIED' | 'LONG_RUN'
    erp_basis_zh?: string
    long_run_equity_risk_premium_pct?: number
    long_run_wacc_pct?: number
    terminal_discount_rate_pct?: number
    /** 按长期常规回报衡量，全市场整体偏贵的幅度（%） */
    market_premium_over_long_run_pct?: number | null
    market_calibration_file?: string | null
  }
  profitability_ratios: {
    roe_pct?: number
    roa_pct?: number
    gross_margin_pct?: number
    operating_margin_pct?: number
    fcf_conversion_pct?: number
  }
  valuation_multiples?: {
    enterprise_value?: number | null
    ev_to_ebit?: number | null
    ev_to_sales?: number | null
    ev_to_fcf?: number | null
    p_to_e?: number | null
    p_to_b?: number | null
    p_to_sales?: number | null
    p_to_fcf?: number | null
    fcf_yield_pct?: number | null
    roic_pct?: number | null
    roic_minus_wacc_pct?: number | null
    nopat_to_assets_pct?: number | null
    roic_distorted_by_buyback?: boolean
    net_debt_to_ebit?: number | null
    p_to_ffo?: number | null
    implied_cap_rate_pct?: number | null
    intangible_capex_adjusted?: boolean
    sbc_adjusted?: boolean
    stock_based_compensation?: number | null
  }
  valuation_diagnostics?: string[]
  calculation_provenance: {
    method_version: string | null
    input_sha256: string | null
    implementation_path: string | null
  }
}

export interface ValuationCompanyItem {
  ticker: string
  company_name: string
  market: string
  currency: string
  sector_zh: string
  /** 列表不逐只回归，非核心标的为空；个股估值结果里有按统一规则取的值 */
  beta: number | null
  beta_basis: string
  price: number | null
  formatted_price: string
  has_quote: boolean
  has_filing: boolean
  /** 底账没写财年时为空，不补默认年份 */
  fiscal_year: number | string | null
  /** 底账没写平账结论时为空（未核验），不默认通过 */
  is_balanced: boolean | null
  data_status: string
}

// 13. 24 大专业量化与金融估值模型全息套件
export interface ModelParameterInterpretation {
  param_name: string
  param_key: string
  param_value: string
  benchmark_range: string
  status_level: 'safe' | 'warning' | 'critical' | 'info' | string
  economic_intuition: string
  decision_implication: string
}

export interface FinanceModelItem {
  model_id: string
  name_zh: string
  category: string
  status: string
  execution_ms: number
  theory_origin: string
  output_summary: string
  details: Record<string, unknown>
  executive_takeaway?: string
  core_param_reflection?: string
  parameter_interpretations?: ModelParameterInterpretation[]
  /** 状态为 CALCULATED_ESTIMATED 时，列出按代理变量或固定假设估算的输入 */
  estimated_inputs?: string[]
}

export interface ComprehensiveFinanceSuiteData {
  as_of: string
  ticker: string
  total_models: number
  executed_count: number
  verified_count: number
  estimated_count?: number
  calculated_count?: number
  total_execution_ms: number
  categories_covered: string[]
  models: FinanceModelItem[]
}


// 10. 系统配置
