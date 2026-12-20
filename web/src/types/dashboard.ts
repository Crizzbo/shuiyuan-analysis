import type {
  DataReadinessInfo,
  IndicatorItem,
  KpiItem,
  MarketQuoteItem,
  QuoteFreshness,
  SepaBreadthData,
} from './common'
import type { LogItem, PipelineStatusData } from './collection'
import type { DebtStrain } from '../utils/valuationIndex'

export interface TaskSchedulerTask {
  id: string
  name: string
  schedule: string
  enabled: boolean
  automatic: boolean
  track: 'local' | 'collection'
  /** 以下取自后端任务清单 config/scheduler_tasks.json */
  group?: string
  needs_ticker?: boolean
  dimension?: string
  dimension_name?: string
  description?: string
  serves_stock_analysis?: string
}

export interface TaskSchedulerGroup {
  id: string
  label: string
  hint: string
}

export interface TaskSchedulerRun {
  run_id: string
  task: string
  slot: string | null
  trigger: 'scheduled' | 'manual' | string
  status: 'QUEUED' | 'RUNNING' | 'SUCCESS' | 'PARTIAL_SUCCESS' | 'FAILED' | 'CANCELLED' | string
  created_at: string
  started_at: string | null
  finished_at: string | null
  error?: string | null
  result?: {
    message?: string
    items?: unknown[]
    [key: string]: unknown
  } | null
}

/** 任务链里的一步。状态、时间与说明取自该任务自己的执行记录；WAITING 还没轮到，SKIPPED 链已结束而这一步没有执行 */
export interface TaskChainStep {
  stage: number
  task: string
  run_id: string | null
  status: string
  started_at: string | null
  finished_at: string | null
  message: string
}

export interface TaskChainRun {
  chain_run_id: string
  status: 'RUNNING' | 'SUCCESS' | 'PARTIAL_SUCCESS' | 'CANCELLED' | string
  /** 当前（或结束时所在的）阶段，从 0 起 */
  stage: number
  created_at: string
  finished_at: string | null
  steps: TaskChainStep[]
}

export interface TaskChainView {
  id: string
  name: string
  description: string
  stages: { label: string; tasks: string[] }[]
  latest_run: TaskChainRun | null
}

export interface TaskSchedulerInfo {
  scheduled: boolean
  automatic_enabled: boolean
  automatic_available: boolean
  /** 谁在执行任务：self 本服务；external 别的进程（本服务让路）；none 调度线程未运行 */
  executor?: 'self' | 'external' | 'none'
  groups?: TaskSchedulerGroup[]
  tasks: TaskSchedulerTask[]
  /** 任务链：任务清单里按阶段先后执行的一组任务，及其最近一次执行 */
  chains?: TaskChainView[]
  active_runs?: TaskSchedulerRun[]
  recent_runs?: TaskSchedulerRun[]
  runs?: TaskSchedulerRun[]
}

export interface MarketArchiveItem {
  symbol: string
  market: string
  count: number
  last_date: string | null
  close?: number | null
  archived_at: string
}

export interface MarketReconciliationItem {
  market: 'US' | 'JP' | string
  target_trading_day: string
  as_of: string
  universe_count: number
  matched_count: number
  no_trade_count: number
  pending_count: number
  unmapped_count: number
  error_count: number
  coverage_rate_pct: number
  active_trade_rate_pct: number
  core_universe_count?: number
  core_matched_count?: number
  core_coverage_rate_pct?: number
  unmapped_symbols: string[]
  is_balanced: boolean
  balance_diff: number
  narrative_zh: string
}

export interface MarketReconciliationMap {
  us?: MarketReconciliationItem | null
  jp?: MarketReconciliationItem | null
}

export interface EquityValuationCard {
  ticker: string
  company_name: string
  market: 'US' | 'JP'
  currency: string
  current_price: number | null
  formatted_price: string
  data_status: string
  timestamp_formatted: string
  has_valuation: boolean
  corridor?: {
    conservative_floor?: number
    base_fair_value?: number
    optimistic_target?: number
    margin_of_safety_pct?: number
    verdict_grade?: string
    verdict_zh?: string
    valuation_verdict?: string
  } | null
  fundamentals?: {
    free_cash_flow_formatted?: string
    net_cash_status?: string
    wacc_pct?: string
    gross_margin?: string
  } | null
}

export interface TradingSessionItem {
  market: string
  name_zh: string
  session_status: string
  session_status_zh: string
  is_open: boolean
  trading_day: string
  timezone: string
  status_tone: string
}

export interface TradingSessionsData {
  benchmark_date: string
  benchmark_note: string
  us: TradingSessionItem
  jp: TradingSessionItem
}

export interface MarketRegimeData {
  regime_title: string
  regime_status: string
  regime_status_zh: string
  regime_tone: string
  strategy_guidance: string
  adr_us: string
  adr_jp: string
  net_highs_52w: string
}

export interface BenchmarkIndexItem {
  ticker: string
  name_zh: string
  price: number
  formatted_price: string
  change: string
  change_pct: string
  /** 没有涨跌读数时为空，页面不着涨跌色 */
  is_up: boolean | null
  data_status: string
  data_status_zh: string
  freshness?: QuoteFreshness | null
  role: string
  detail: string
  param_reflection?: string
  currency: string
  sparkline_data?: number[]
  sparkline_dates?: string[]
  sparkline_basis?: string
  sparkline_period?: string
  symbol: string
  market: string
}

export interface MacroGaugeItem {
  id: string
  name_zh: string
  value: string
  display_value: string
  role: string
  status: string
  status_code: string
  tone: 'warning' | 'good' | 'accent' | 'critical'
  detail: string
  param_reflection?: string
  data_status: string
  data_status_zh: string
  freshness?: QuoteFreshness | null
}

export interface MacroMultiAssetItem {
  ticker: string
  name_zh: string
  group: string
  role: string
  market: 'US' | 'JP' | string
  currency: string
  symbol: string
  price: number | null
  formatted_price: string
  change_pct: number | null
  change_pct_str: string
  momentum_20d_pct: number | null
  above_ma50?: boolean | null
  /** 没有涨跌读数时为空，页面不着涨跌色 */
  is_up: boolean | null
  data_status: string
  data_status_zh: string
  freshness?: QuoteFreshness | null
  sparkline_data?: number[]
}

export interface HolisticPillarItem {
  id: string
  name_zh: string
  responsibility_zh: string
  status: 'FAVORABLE' | 'NEUTRAL' | 'CAUTION' | 'ADVERSE' | 'UNAVAILABLE' | string
  tone: 'good' | 'accent' | 'warning' | 'critical' | 'info' | string
  // 缺数据的方面分值为空
  score: number | null
  summary_zh: string
  status_zh?: string
  // 这个方面有没有计入结论
  available?: boolean
  // 列表最后一项是结论本身，不是依据
  is_conclusion?: boolean
  evidence_zh?: string[]
  missing_zh?: string[]
}

export interface HolisticMarketSynthesis {
  overall_stance: string
  overall_stance_zh: string
  stance_tone: 'good' | 'accent' | 'warning' | 'critical' | string
  // 行情不足时这三项为空：后端不输出仓位建议、置信分与模型路由
  composite_score: number | null
  recommended_strategy_model: string | null
  suggested_equity_exposure_pct: number | null
  stop_loss_policy_zh: string
  executive_thesis_zh: string
  divergences: string[]
  pillars: HolisticPillarItem[]
  action_checklist_zh: string[]
  stance_short_zh?: string
  // 依据的完整程度：共几个方面、几个有数据、缺的是哪些
  pillars_total_count?: number
  pillars_used_count?: number
  missing_pillars_zh?: string[]
  evidence_weight_pct?: number
  data_insufficient?: boolean
}

export interface DashboardSummaryData {
  as_of?: string
  freshness_banner: string
  readiness?: DataReadinessInfo
  task_scheduler?: TaskSchedulerInfo | null
  trading_sessions?: TradingSessionsData
  market_regime?: MarketRegimeData
  holistic_synthesis?: HolisticMarketSynthesis
  benchmark_indices?: BenchmarkIndexItem[]
  macro_multi_assets?: MacroMultiAssetItem[]
  macro_gauges?: MacroGaugeItem[]
  kpis: KpiItem[]
  markets: {
    all_quotes?: MarketQuoteItem[]
    daily_archives?: MarketArchiveItem[]
    reconciliation?: MarketReconciliationMap | null
    benchmark_indices?: BenchmarkIndexItem[]
    us_indices: MarketQuoteItem[]
    jp_indices: MarketQuoteItem[]
    jp_core_equities: MarketQuoteItem[]
    market_session_note?: string
    market_status?: string
  }
  indicators: IndicatorItem[]
  core_equities_valuation?: EquityValuationCard[]
  sepa_breadth: SepaBreadthData
  events_summary: {
    total_events: number
    severity_counts: Record<string, number>
    verification_counts: Record<string, number>
    top_events: EventItem[]
  }
  pipeline: PipelineStatusData
  recent_logs: LogItem[]
  market_statistics?: MarketStatisticsData
}

export interface MarketStatisticsData {
  advance_decline: {
    us: {
      advancers: number
      decliners: number
      unchanged: number
      total: number
      ad_ratio: number | null
      advancers_pct: number
      decliners_pct: number
      regime: string
      median_return_pct: string
    }
    jp: {
      advancers: number
      decliners: number
      unchanged: number
      total: number
      ad_ratio: number | null
      advancers_pct: number
      decliners_pct: number
      regime: string
      median_return_pct: string
    }
    histogram: Array<{
      range: string
      count: number
      pct: number
      tone: 'up' | 'down' | 'neutral'
    }>
    distribution_shape?: { label: string; quartile_skew: number; sample_count: number } | null
  }
  ma_penetration: {
    above_20d_pct: number | null
    above_50d_pct: number | null
    above_150d_pct: number | null
    above_200d_pct: number | null
    /** 后端按读数落档生成（config/market_breadth_params.json），页面只显示 */
    tiers?: BreadthTier[]
    high_low: {
      new_52w_highs: number
      new_52w_lows: number
      net_expansion: number
      regime: string
      status_code?: string
      tone?: BreadthTone
      eligible_count?: number
      role?: string
      definition_zh?: string
      reflection_zh?: string
    }
  }
  sectors: Array<{
    id: string
    name_zh: string
    return_pct: number
    return_formatted: string
    volume_ratio: number | null
    advancers_pct: number | null
    // 组内有行情的成员数与成员总数
    sample_count?: number
    member_count?: number
    top_driver: string
    top_driver_tickers?: string[]
    is_up: boolean
    strength_rank: number
  }>
  sepa_funnel: {
    total_screened: number
    /** 旧版筛选结果没有这一层的同批计数时为 null */
    stage_1_base_building: number | null
    stage_2_trend_aligned: number
    stage_3_near_high: number
    // 有没有全市场筛选结果；没有时各阶段的 0 不代表“筛过、没有”
    screened?: boolean
    screened_at?: string | null
    stage_4_vcp_candidates: number
    /** 相对强度门槛（与个股页趋势模板同一份） */
    rs_threshold?: number
    top_candidates: Array<{
      ticker: string
      name_zh: string
      price: string
      chg_pct: string
      vcp_contraction_stages: number
      pivot_price: string
      catalyst_driver: string
    }>
  }
  capital_and_sentiment: {
    vix?: number | null
    fear_greed_score: number | null
    fear_greed_gauge: string
    put_call_ratio: number | null
    put_call_signal: string
    institutional_net_inflow_str: string
    volume_expansion_ratio: number | null
    volume_verdict: string
    volume_sample_count?: number
    cards?: Array<{
      id: string
      title: string
      value: string
      status: string
      status_zh: string
      sub: string
      val_color: string
      detail: string
    }>
  }
}

// 3. 行情矩阵
export interface MarketQuotesData {
  freshness_banner?: string
  market_session_note?: string
  us_indices: MarketQuoteItem[]
  jp_indices: MarketQuoteItem[]
  jp_core_equities?: MarketQuoteItem[]
  all_ready_quotes?: MarketQuoteItem[]
  all_quotes?: MarketQuoteItem[]
  total_ready?: number
  stale_blocked_count?: number
}

export interface WatchlistMonitorItem {
  ticker: string
  market: 'US' | 'JP' | string
  currency: string
  company_name: string
  asset_category?: string
  is_non_corporate?: boolean
  price: number | null
  quote_timestamp?: string | null
  freshness?: QuoteFreshness | null
  change_percent: number | null
  data_status: string
  session_type: string
  sepa_stage: string
  vcp_code?: string | null
  rs_rank?: number | null
  pivot_price?: number | null
  // 参考价的出处：筛选给出的突破价，或近 60 日最高价
  pivot_basis?: 'screening' | 'high_60d' | null
  /** 日线历史的最后一天；过旧（daily_history_current 为 false）时不计算均线、量比与参考价 */
  daily_history_as_of?: string | null
  daily_history_current?: boolean
  dist_to_pivot_pct?: number | null
  ma50?: number | null
  above_ma50?: boolean | null
  vol_ratio?: number | null
  fair_value?: number | null
  margin_of_safety_pct?: number | null
  roic_pct?: number | null
  fundamental_rating?: string | null
  valuation_mode?: string | null
  valuation_status?: string | null
  /** 列表页估值索引：估值时间（UTC）、三表是否官方来源、财报会计期；STALE_RULES 表示按旧规则算出、等待重算 */
  valued_at?: string | null
  filing_verified?: boolean | null
  period_end?: string | null
  valuation_buy_zone?: boolean
  debt_strain?: DebtStrain | null
  alert_above?: number | null
  alert_below?: number | null
  alert_triggered?: boolean
  alert_tag:
    | 'DUAL_RESONANCE_TRIGGER'
    | 'PRICE_ALERT_ABOVE'
    | 'PRICE_ALERT_BELOW'
    | 'PIVOT_BUY_ZONE'
    | 'EXTENDED_GT_5PCT'
    | 'APPROACHING_PIVOT'
    | 'BELOW_MA50_WARN'
    | 'CHANNEL_UPTREND'
    | 'CHANNEL_CONSOLIDATING'
    | 'MULTI_ASSET_WATCH'
    | 'WATCH'
    | string
  alert_zh: string
  sparkline_data?: number[]
}

export interface WatchlistMonitorData {
  items: WatchlistMonitorItem[]
  total: number
}

// 4. 量化与宏观指标
export interface IndicatorsData {
  indicators: IndicatorItem[]
  sepa_breadth: SepaBreadthData
}

// 5. 事件情报
export interface EventItem {
  event_id: string
  title: string
  /** 页面显示用的标题：申报系统的机器标题已换成“公司 提交 表格 类别” */
  display_title?: string
  /** 入库时的原始标题 */
  original_title?: string
  category: string
  category_zh?: string
  severity: 'P0' | 'P1' | 'P2' | 'P3' | string
  severity_zh?: string
  severity_tone?: string
  published_at: string
  published_date?: string
  published_time?: string
  published_at_iso?: string
  collected_at: string
  source_name: string
  /** 来源类别、发布方、能否当事实用：后端按消息来源登记表判定 */
  source_kind?: string
  source_kind_zh?: string
  source_publisher?: string
  counts_as_fact?: boolean
  subject_ticker?: string | null
  filing_form?: string | null
  filing_items?: string[]
  url?: string
  credibility_tier: string
  credibility_tier_zh?: string
  credibility_score: number
  verification_status: string
  verification_status_zh?: string
  verification_status_tone?: string
  verification_note?: string
  micro_physical_impact?: string
  involved_entities?: string[] | string
  affected_business_segments?: string[] | string
  estimated_duration?: string
  requires_deep_analysis?: boolean
  raw_content?: string
  clean_content?: string
  is_quarantined_rumor: boolean
}

export interface EventsData {
  total_events: number
  filtered_count: number
  severity_counts: Record<string, number>
  verification_counts: Record<string, number>
  available_dates?: string[]
  date_counts?: Record<string, number>
  selected_date?: string | null
  events: EventItem[]
}

// 6. 采集中心

export type BreadthTone = 'positive' | 'neutral' | 'negative' | 'hot'

export interface BreadthTier {
  id: string
  window: number
  title: string
  role: string
  definition_zh: string
  pct: number | null
  eligible_count: number
  status: string
  tone: BreadthTone
  status_zh: string
  reflection_zh: string
}
