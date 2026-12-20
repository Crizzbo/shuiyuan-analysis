// 终端统一 API 响应信封
export interface ApiResponse<T> {
  ok: boolean
  data: T
  meta: {
    as_of: string
    updated_at: string
    source: string
    status: string
    run_id?: string
  }
  error: {
    code: string
    message: string
    details?: unknown
  } | null
}

// 1. 健康与环境
export interface HealthData {
  service_connected: boolean
  environment: string
  architecture_layers_ok: boolean
  ledger_valid: boolean
  ledger_error: string | null
  ledger_total_predictions: number
  /** 附有行情出处、可回查当日基准价的记录数（早期记录没有出处） */
  ledger_verifiable_predictions: number
  latest_data_ts: string
  ready_asset_count: number
  pipeline_state: string
  uptime_seconds?: number
  started_at?: string
  workspace_db_ok?: boolean
  watchlist_count?: number
  open_positions_count?: number
  sse_subscribers?: number
  scheduler_alive?: boolean
  /** 自动调度总开关；null 表示读不到 */
  scheduler_automatic_enabled?: boolean | null
  scheduler_heartbeat?: {
    last_beat_at: string | null
    mode: 'service' | 'cycle' | null
    age_minutes: number | null
    stale: boolean
  } | null
  http_metrics?: {
    requests_total: number
    errors_5xx: number
    avg_latency_ms: number
    median_latency_ms?: number
    p95_latency_ms?: number
  }
}

// 2. 总览工作台 KPI 与摘要
export interface KpiItem {
  id: string
  label: string
  value: string | number
  unit?: string
  subtext?: string
  tone: 'good' | 'warning' | 'accent' | 'critical' | 'info' | string
}

/** 行情时效标签：后端按 config/quote_freshness_labels.json 生成，页面只显示 text_zh */
export interface QuoteFreshness {
  status: string
  label_zh: string
  tone: 'live' | 'baseline' | 'stale' | 'missing' | string
  as_of_date: string | null
  text_zh: string
}

export interface MarketQuoteItem {
  ticker: string
  market: 'US' | 'JP' | string
  company_name: string
  price: number | null
  previous_close?: number | null
  change?: number | null
  change_percent?: number | null
  currency: string
  formatted_price?: string
  timestamp_iso?: string
  timestamp_formatted?: string
  session_type?: string
  staleness_status?: string
  is_valid: boolean
  // 通过时效核验的报价按所处时段取值：盘前、盘中（FRESH）、午间休市、盘后、前收盘基准；显示文字以后端给的 freshness 为准
  data_status: 'PRE_MARKET' | 'FRESH' | 'LUNCH_BREAK' | 'AFTER_HOURS' | 'PREVIOUS_CLOSE' | 'STALE_BLOCKED' | 'NOT_CONFIGURED' | string
  freshness?: QuoteFreshness | null
  source?: string
  source_file?: string
  sparkline_data?: number[]
  sparkline_dates?: string[]
  sparkline_basis?: string
  sparkline_period?: string
}

/** 公司名称索引（后端名称表 config/company_names.json）：names 为代码到简称，aliases 为简称或检索词到代码 */
export interface CompanyNameIndex {
  names: Record<string, string>
  aliases: Record<string, string>
}

export interface TickerSparklineData {
  ticker: string
  market: 'US' | 'JP' | string
  company_name: string
  price: number | null
  previous_close?: number | null
  change_percent?: number | null
  currency: string
  data_status: string
  sparkline_data: number[]
  sparkline_dates: string[]
  sparkline_basis: string
  sparkline_period: string
}

export interface BatchQuoteCollectedItem extends MarketQuoteItem {
  change?: number | null
  change_percent?: number | null
  previous_close?: number | null
  volume?: string | number | null
  is_fresh_today?: boolean
  sha256_hash?: string
  status?: string
  message?: string
}

export interface BatchQuotesResponseData {
  total_requested: number
  total_collected: number
  success_count: number
  failed_count: number
  collected_at: string
  market_session_note: string
  items: BatchQuoteCollectedItem[]
}

export interface IndicatorItem {
  id: string
  name_zh: string
  value: string | number
  display_value: string
  unit?: string
  signal?: string
  signal_zh?: string
  data_status?: string
  as_of?: string
  source: string
}

export interface SepaBreadthData {
  total_universe_scale: number
  stage_2_pivot_ready_count: number
  watchlist_forming_count: number
  trend_disqualified_count: number
  us_chunks: number
  jp_chunks: number
  elapsed_seconds: number
  updated_at: string
}

export interface DataReadinessInfo {
  latest_date_str: string
  latest_timestamp_utc: string
  macro_indices_completed: string[]
  equities_completed: string[]
  total_completed_count: number
  total_required_count?: number
  data_source_summary: string
  market_session_note: string
}


export interface ReadinessData {
  ready: boolean
  checks: {
    ledger_valid: boolean
    workspace_db_ok: boolean
    universe_index_ready: boolean
    frontend_bundle_ready: boolean
  }
}

