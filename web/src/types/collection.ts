import type { DataReadinessInfo } from './common'
import type { ComplianceAuditSummary, ReplenishmentTaskItem } from './intelligence'

export interface CollectionPipelineItem {
  pipeline_id: string
  name_zh: string
  enabled: boolean
  completed: number
  total: number
  failed: number
  status_zh: string
  updated_at: string | null
  data_status: string
  is_running?: boolean
  current_stock?: string | null
  track?: 'LOCAL_AUDIT_SYNC' | 'DATA_COLLECTION' | string
  category?: string
  schedule_display?: string
  schedule_zh?: string
  throughput_label?: string
}

export interface CollectionOverviewData {
  pipelines: CollectionPipelineItem[]
  source_catalog?: Array<{ id: string; dataset?: string; trust?: string; mode: 'disabled' | 'scheduled' | 'available' }>
  event_sources?: Array<{ name: string; role: 'scheduled' | 'candidate' | 'radar'; priority?: string }>
  lifecycle_tiers: {
    hot_files: number
    warm_files: number
    cold_files: number
    sec_official_files: number
    hot_max_days: number
    warm_max_days: number
  }
  replenishment_queue: {
    total_pending: number
    created_at: string
    policy: string
    items: ReplenishmentTaskItem[]
  }
  radar_cycles?: unknown[]
  readiness?: DataReadinessInfo
  data_type_inventory?: DataTypeInventoryMap
}

export interface StreamChunkStatusData {
  schema_version: string
  total_chunks_available: number
  completed_chunks: number[]
  completed_chunks_count: number
  total_tickers_archived: number
  last_run_at: string | null
  last_processed_chunk: number
  next_chunk_to_process: number
  chunk_records: Record<string, unknown>
}

export interface StreamFullUniverseData {
  pipeline: string
  market: string
  total_universe_tickers: number
  total_shards: number
  successful_shards: number
  failed_shards: number
  total_tickers_collected: number
  total_tickers_failed: number
  elapsed_seconds: number
  completed_at: string
  dry_run: boolean
  errors: string[]
}

export interface TaskRerunResult {
  pipeline_id: string
  run_id?: string
  status: string
  duration_ms: number
  execution_mode: 'blocking_sync'
  details: Record<string, unknown>
}

// 7. 计算分析（无打分）

export interface PipelineSubFlow {
  run_id: string
  name: string
  status: string
  progress_pct: number
  message: string
  started_at?: string | null
  finished_at?: string | null
  details?: unknown
}

// 8. 流水线控制状态
export interface PipelineStatusData {
  pipeline_state: 'IDLE' | 'QUEUED' | 'RUNNING' | 'STOPPING' | 'STOPPED' | 'SUCCESS' | 'FAILED' | 'PARTIAL_SUCCESS' | string
  is_running: boolean
  active_run_id: string | null
  last_run_id?: string | null
  master_run_id?: string | null
  current_stage: string
  active_pipeline_task?: string | null
  current_processing_stock?: string | null
  progress_pct: number
  summary?: string
  local_audit_sync?: PipelineSubFlow
  data_ingestion?: PipelineSubFlow
  board_engine_status?: {
    is_running: boolean
    status_code: string
    status_label: string
    active_tasks_count: number
    pending_queue_count: number
    total_tasks_tracked: number
  }
  kanban_counts?: Record<string, number>
}

export interface PipelineRunItem {
  run_id: string
  started_at: string
  finished_at?: string
  mode: string
  market: string
  status: string
  stages_completed?: number
  total_stages?: number
  summary?: string
}

// 9. 系统日志
export interface LogItem {
  task?: string
  /** 任务中文名，取自后端任务清单 */
  task_name?: string
  status?: string
  log_id: string
  timestamp: string
  level: 'INFO' | 'WARN' | 'ERROR' | 'DEBUG' | string
  module: string
  message: string
  run_id?: string
}

export interface LogFileInfo {
  filename: string
  /** 这个文件记的是什么 */
  label?: string
  path: string
  size_bytes: number
  size_formatted: string
  exists: boolean
  last_modified: number | null
}

export interface LogsData {
  total_buffered: number
  available_modules: string[]
  log_files?: LogFileInfo[]
  logs: LogItem[]
}

// 12. 自动带入数据金融估值模型

export interface SettingsData {
  architecture_policy: {
    dependency_direction: string
    existing_tools_modified: boolean
    scoring_mode: string
    quote_max_staleness_hours: number
  }
  lifecycle_policy: {
    hot_quote_max_age_days: number
    warm_quote_max_age_days: number
    cold_compression: string
  }
  environment_discovery: {
    gdrive_detected: boolean
    edge_detected: boolean
    python_executable: string
  }
  prediction_ledger: {
    integrity_valid: boolean
    integrity_error: string | null
    total_predictions: number
    /** 附有行情出处、可回查当日基准价的记录数 */
    verifiable_predictions: number
    total_outcomes: number
    total_reviews: number
    unique_tickers: number
    status_distribution: Record<string, number>
  }
  api_contract_endpoints: Array<{
    method: string
    path: string
    purpose: string
  }>
  compliance_audit?: ComplianceAuditSummary
  data_type_inventory?: DataTypeInventoryMap
}

export interface DataTypeInventoryMap {
  universe: { total: number; us_count: number; jp_count: number; us_companies?: number; label: string; unit: string }
  // 以下 null 表示后端取不到真实数（显示“—”），不是 0
  filings: { total: number; covered_companies: number; universe_companies?: number; coverage_pct?: number; pending_replenishment: number | null; label: string; unit: string }
  quotes: { total: number; active_pool: number; precision_pass_rate_pct: number | null; label: string; unit: string }
  screening: { total_chunks: number | null; us_chunks: number | null; jp_chunks: number | null; results: number | null; label: string; unit: string }
  macro: { total_series: number | null; label: string; unit: string }
  events: { channels: number; processed_hashes: number; p0_p1_triggers: number; label: string; unit: string }
  ledger: { total: number | null; active: number | null; resolved: number | null; unique_tickers: number | null; label: string; unit: string }
  knowledge: { sectors: number | null; industries: number | null; models: number | null; metrics: number | null; label: string; unit: string }
}

