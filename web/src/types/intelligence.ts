export interface ComplianceAuditSummary {
  accounting_identity: {
    total_audited: number
    balanced_count: number
    warning_count: number
    balance_rate_pct: number
    status: string
  }
  quote_freshness: {
    total_snapshots: number
    regular_trading_count: number
    previous_close_count: number
    stale_blocked_count: number
    fresh_rate_pct: number | null
    max_staleness_hours: number
  }
  prediction_ledger: {
    total_predictions: number
    unique_tickers: number
    integrity_valid: boolean
    hash_chain_status: string
  }
  event_radar: {
    total_events: number
    confirmed_facts: number
    quarantined_rumors: number
    official_certificates: number
    quarantine_rate_pct: number
  }
  architecture_governance: {
    four_layer_purity_pct: number
    unit_tests_pass: number
    unit_tests_total: number
    knowledge_links: number
  }
}

export interface TerminalNewsItem {
  title: string
  published_at: string | null
  source: string
  /** 发布方与来源类别：按消息来源登记表判定 */
  source_publisher?: string
  source_kind_zh?: string
  category?: string
  category_zh?: string
  severity?: string
  involved_entities?: string[]
  micro_physical_impact?: string
  is_distilled?: boolean
}

export interface TaskConfigSchedule {
  type?: string
  cron_expr?: string
  display_zh?: string
  [key: string]: unknown
}

export interface TaskConfigParams {
  chunk_batch_size?: number
  batch_size?: number
  chunk_size?: number
  timeout_seconds?: number
  timeout?: number
  market_filter?: string
  auto_stream_valuation?: boolean
  vix_alert_threshold?: number
  fetch_limit_per_source?: number
  [key: string]: unknown
}

export interface TaskConfigItem {
  enabled?: boolean
  name_zh?: string
  description_zh?: string
  track?: string
  schedule?: TaskConfigSchedule
  params?: TaskConfigParams
  [key: string]: unknown
}

export interface TerminalTasksConfigData {
  version?: string
  updated_at?: string
  tasks: Record<string, TaskConfigItem>
  [key: string]: unknown
}

// 11. 分数据合规质检与审计规则
export interface AuditRuleResult {
  rule_id: string
  name_zh: string
  dimension: string
  description: string
  standard: string
  status: 'PASS' | 'WARNING' | 'FAIL' | 'NOT_CHECKED'
  checked_count: number
  passed_count: number
  issue_count: number
  pass_rate_pct: number | null // 未查验时为空
  details: string
}

export interface DataAnomalyItem {
  item_id: string
  dimension: 'QUOTES' | 'OHLCV' | 'FILINGS' | 'MACRO' | 'RADAR' | 'LEDGER'
  ticker: string
  market: string
  issue_type: 'CORRUPT' | 'INCOMPLETE' | 'STALE' | 'UNBALANCED' | 'QUARANTINED'
  severity: 'ERROR' | 'WARNING' | 'INFO'
  title: string
  description: string
  current_value: string
  expected_standard: string
  detected_at: string
  remediation_action: 'ENQUEUE_REPLENISH' | 'RECOLLECT' | 'MARK_VERIFIED' | 'IGNORE' | string
  status: 'PENDING' | 'VERIFIED' | 'RESOLVED' | 'IGNORED' | string
  affected_tickers?: string[]
}

export interface ReplenishmentQueueData {
  items: Array<{
    ticker: string
    market: string
    company_name: string
    cik?: string
    jpx_code?: string
    official_search_url?: string
    target_filing?: string
    status: string
    updated_at?: string
  }>
  total: number
  page: number
  page_size: number
  total_pages: number
  pending_count: number
}

export interface KlineGapItem {
  ticker: string
  market: string
  company_name: string
  bars_count: number
  last_date: string | null
  gap_status: 'READY' | 'UNDER_200' | 'MISSING'
}

export interface KlineGapsData {
  items: KlineGapItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface LedgerEntryItem {
  prediction_id: string
  prediction_date: string
  market: string
  ticker: string
  company_name: string
  baseline_price: number
  rating: string
  safe_entry_trigger: number
  pessimistic_floor: number
  neutral_fair_value: number
  optimistic_target: number
  tactical_action: string
  status: string
  hash_short: string
  outcome_date?: string | null
  outcome_price?: number | null
  realized_return_pct?: number | null
  excess_alpha_pct?: number | null
  corridor_hit?: number | null
  rating_zh?: string
}

/** 复盘成绩：只统计买入价能对上当日归档收盘价的记录 */
export interface LedgerScorecard {
  total_reviews: number
  verified_reviews: number
  excluded: { reason: string; reason_zh: string; count: number }[]
  win_rate_pct: number | null
  excess_alpha_mean_pct: number | null
  excess_alpha_median_pct: number | null
  corridor_hit_rate_pct: number | null
  verified_by_rating: Record<string, number>
  baseline_tolerance_pct: number
}

export interface LedgerEntriesData {
  items: LedgerEntryItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
  ledger_valid: boolean
  ledger_error?: string | null
  stats: Record<string, unknown>
  scorecard?: LedgerScorecard
}

export interface LogFileContentData {
  filename: string
  lines: string[]
  total_lines: number
  size_bytes: number
}

export interface DimensionAuditSummary {
  dimension: string
  name_zh: string
  health_score: number | null // 没有规则查验过时为空
  status: 'HEALTHY' | 'WARNING' | 'ANOMALOUS' | 'NOT_CHECKED'
  total_records: number
  rule_count: number
  passed_rules: number
  unchecked_rules: number
  corrupt_count: number
  incomplete_count: number
  warning_count: number
  rules: AuditRuleResult[]
}

export interface FullComplianceAuditReport {
  audited_at: string
  overall_health_score: number | null
  overall_status: 'HEALTHY' | 'WARNING' | 'ANOMALOUS'
  total_records_checked: number
  total_anomalies_count: number
  total_corrupt_count: number
  total_incomplete_count: number
  dimensions: Record<string, DimensionAuditSummary>
  anomalies: DataAnomalyItem[]
}

export interface ReplenishmentTaskItem {
  ticker: string
  market: string
  company_name: string
  target_filing?: string
  official_search_url?: string
  status?: 'PENDING' | 'PRIORITIZED' | 'VERIFIED' | 'COMPLETED' | 'IGNORED'
  updated_at?: string
}

// 14. 投研知识库索引、企业上下文关联与原生文档读取
export interface KnowledgeCatalogSummary {
  total_items: number
  methodology_count: number
  sectors_count: number
  industries_count: number
  business_models_count: number
  metrics_count: number
  company_dossiers_count: number
  macro_transmissions_count: number
  graph_nodes: number
  graph_edges: number
}

export interface KnowledgeCategoryCount {
  key: 'ALL' | 'methodology' | 'industry' | 'business_model' | 'metric' | 'company_dossier' | 'macro' | string
  label: string
  count: number
}

export interface KnowledgeCatalogItem {
  id: string
  category: 'methodology' | 'industry' | 'business_model' | 'metric' | 'company_dossier' | 'macro' | string
  category_zh: string
  title: string
  subtitle: string
  summary: string
  doc_path?: string | null
  tags: string[]
  industry_id?: string
  bm_id?: string
  metric_id?: string
  company_id?: string
  ticker?: string
  market?: string
  metadata?: Record<string, unknown>
}

export interface KnowledgeMacroTransmission {
  macro_indicator_id: string
  target_type: string
  target_id: string
  affected_industries: string[]
  transmission_channel_zh: string
  sensitivity_direction: string
  step_gate: string
}

export interface KnowledgeCatalogData {
  summary: KnowledgeCatalogSummary
  categories: KnowledgeCategoryCount[]
  total_matched: number
  items: KnowledgeCatalogItem[]
  macro_transmissions: KnowledgeMacroTransmission[]
}

export interface KnowledgeMetricEntry {
  metric_id: string
  name: string
  definition: string
  unit: string
  cadence: string
  comparability_notes: string
  source_candidates?: string | string[]
  applicability?: string
}

export interface KnowledgeDocumentData {
  doc_path: string
  title: string
  category: string
  category_zh: string
  format: 'md' | 'json' | 'txt' | string
  headings: string[]
  content: string
  truncated: boolean
  metadata?: Record<string, unknown>
  related_metrics?: KnowledgeMetricEntry[]
}

export interface CompanyKnowledgeContext {
  industry_doc?: {
    id: string
    industry_id: string
    title: string
    sector_name_zh?: string
    doc_path?: string | null
    calibration_status?: string
  } | null
  business_models: Array<{
    id: string
    bm_id: string
    name: string
    doc_path?: string | null
    summary?: string
  }>
  key_metrics: KnowledgeMetricEntry[]
  macro_transmissions: Array<{
    macro_indicator_id: string
    channel_zh: string
    direction: string
    step_gate: string
  }>
  company_dossier?: {
    company_id: string
    title: string
    doc_path?: string | null
    research_status?: string
    evidence_path?: string | null
  } | null
}

