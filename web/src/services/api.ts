import type {
  ApiResponse,
  AutomatedValuationData,
  BatchQuotesResponseData,
  CandidatesData,
  CollectionOverviewData,
  CompanyAnalysisData,
  ComprehensiveFinanceSuiteData,
  DashboardSummaryData,
  EventItem,
  EventsData,
  FullComplianceAuditReport,
  HealthData,
  IndicatorsData,
  LogsData,
  MarketArchiveItem,
  MarketQuotesData,
  MarketReconciliationMap,
  MarketStatisticsData,
  PipelineRunItem,
  PipelineStatusData,
  SettingsData,
  StreamChunkStatusData,
  StreamFullUniverseData,
  TaskRerunResult,
  TaskSchedulerInfo,
  TerminalNewsItem,
  TerminalTasksConfigData,
  TickerSparklineData,
  ValuationCompanyItem,
} from '../types/api'

const BASE_URL = '' // 相对路径，由 Vite proxy 或 Python 网关同源处理

async function request<T>(endpoint: string, options?: RequestInit): Promise<ApiResponse<T>> {
  const url = `${BASE_URL}${endpoint}`
  const headers = {
    'Content-Type': 'application/json',
    Accept: 'application/json',
    ...(options?.headers || {}),
  }

  try {
    const res = await fetch(url, { ...options, headers })
    const json = (await res.json()) as ApiResponse<T>
    if (!res.ok && !json.error) {
      return {
        ok: false,
        data: {} as T,
        meta: { as_of: '', updated_at: '', source: '', status: 'ERROR' },
        error: { code: `HTTP_${res.status}`, message: `请求失败: ${res.statusText}` },
      }
    }
    return json
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    const errorMsg = err instanceof Error ? err.message : '网络连接异常'
    return {
      ok: false,
      data: {} as T,
      meta: { as_of: '', updated_at: '', source: '', status: 'NETWORK_ERROR' },
      error: { code: 'NETWORK_ERROR', message: errorMsg },
    }
  }
}

export const api = {
  // 1. 系统健康与环境
  getHealth: (signal?: AbortSignal) => request<HealthData>('/api/health', { signal }),

  // 2. 总览工作台
  getDashboardSummary: (signal?: AbortSignal) =>
    request<DashboardSummaryData>('/api/dashboard/summary', { signal }),
  getMarketStatistics: (signal?: AbortSignal) =>
    request<MarketStatisticsData>('/api/market/statistics', { signal }),

  // 3. 行情矩阵与批量采集
  getMarketQuotes: (market: 'ALL' | 'US' | 'JP' = 'ALL', signal?: AbortSignal) =>
    request<MarketQuotesData>(`/api/markets/quotes?market=${market}`, { signal }),

  getTickerSparkline: (ticker: string, signal?: AbortSignal) =>
    request<TickerSparklineData>(`/api/markets/sparkline?ticker=${encodeURIComponent(ticker)}`, { signal }),

  batchCollectQuotes: (tickers: string[] | string, forceRefresh = false) =>
    request<BatchQuotesResponseData>('/api/terminal/quotes/batch-collect', {
      method: 'POST',
      body: JSON.stringify({ tickers, force_refresh: forceRefresh }),
    }),

  getStreamChunkStatus: (signal?: AbortSignal) =>
    request<{ status: string; data: StreamChunkStatusData }>('/api/terminal/quotes/stream-chunk-status', { signal }),

  streamChunkCollect: (startChunk = 1, endChunk = 5, dryRun = false, maxWorkers = 4) =>
    request<{
      status: string
      message: string
      data: {
        pipeline: string
        start_chunk: number
        end_chunk: number
        processed_chunks: number[]
        total_chunks_processed: number
        total_tickers_collected: number
        total_tickers_failed: number
        elapsed_seconds: number
        chunk_results: Array<{
          chunk: number
          status: string
          tickers_collected?: number
          elapsed_seconds?: number
          receipt_file?: string
          error?: string
        }>
        errors: string[]
        checkpoint: Record<string, unknown>
      }
    }>('/api/terminal/quotes/stream-chunk-collect', {
      method: 'POST',
      body: JSON.stringify({
        start_chunk: startChunk,
        end_chunk: endChunk,
        dry_run: dryRun,
        max_workers: maxWorkers,
      }),
    }),

  streamCollectFullUniverse: (market: 'ALL' | 'US' | 'JP' = 'ALL', chunkSize = 50, limitChunks?: number, dryRun = false) =>
    request<{ status: string; message: string; data: StreamFullUniverseData }>(
      '/api/terminal/quotes/full-universe',
      {
        method: 'POST',
        body: JSON.stringify({
          market,
          chunk_size: chunkSize,
          limit_chunks: limitChunks,
          dry_run: dryRun,
        }),
      }
    ),

  // 4. 宏观与量化指标
  getLatestIndicators: (signal?: AbortSignal) =>
    request<IndicatorsData>('/api/indicators/latest', { signal }),

  // 5. 事件情报库
  getEvents: (
    params?: {
      severity?: string
      verification_status?: string
      date?: string
      q?: string
      limit?: number
    },
    signal?: AbortSignal
  ) => {
    const sp = new URLSearchParams()
    if (params?.severity) sp.set('severity', params.severity)
    if (params?.verification_status) sp.set('verification_status', params.verification_status)
    if (params?.date) sp.set('date', params.date)
    if (params?.q) sp.set('q', params.q)
    if (params?.limit) sp.set('limit', String(params.limit))
    return request<EventsData>(`/api/events?${sp.toString()}`, { signal })
  },

  getEventDetail: (eventId: string, signal?: AbortSignal) =>
    request<EventItem>(`/api/events/${encodeURIComponent(eventId)}`, { signal }),

  distillEvents: () =>
    request<{ message: string; cycle_result?: Record<string, unknown>; total_events: number }>(
      '/api/events/distill',
      { method: 'POST', body: '{}' }
    ),

  // 6. 采集中心
  getCollectionOverview: (signal?: AbortSignal) =>
    request<CollectionOverviewData>('/api/collection/overview', { signal }),

  rerunCollectionTask: (pipelineId: string) =>
    request<TaskRerunResult>('/api/collection/tasks/rerun', {
      method: 'POST',
      body: JSON.stringify({ pipeline_id: pipelineId }),
    }),

  toggleCollectionTask: (pipelineId: string, enabled?: boolean) =>
    request<{ pipeline_id: string; enabled: boolean; status: string }>(
      '/api/collection/tasks/toggle',
      {
        method: 'POST',
        body: JSON.stringify({ pipeline_id: pipelineId, enabled }),
      }
    ),

  // 7. 计算分析
  getAnalyticsCandidates: (
    market: 'ALL' | 'US' | 'JP' = 'ALL',
    limit = 20,
    page = 1,
    q = '',
    assetCategory = 'ALL',
    signal?: AbortSignal
  ) => {
    const params = new URLSearchParams()
    if (market) params.set('market', market)
    if (limit) params.set('limit', String(limit))
    if (page) params.set('page', String(page))
    if (q) params.set('q', q)
    if (assetCategory && assetCategory !== 'ALL') params.set('asset_category', assetCategory)
    return request<CandidatesData>(`/api/analytics/candidates?${params.toString()}`, { signal })
  },

  getCompanyAnalysis: (ticker: string, signal?: AbortSignal) =>
    request<CompanyAnalysisData>(`/api/analytics/company?ticker=${encodeURIComponent(ticker)}`, { signal }),

  // 8. 流水线状态与启停
  getPipelineStatus: (signal?: AbortSignal) =>
    request<PipelineStatusData>('/api/pipeline/status', { signal }),

  startPipeline: (mode = 'local_audit_sync', market = 'ALL') =>
    request<{ run_id: string; message: string }>('/api/pipeline/start', {
      method: 'POST',
      body: JSON.stringify({ mode, market }),
    }),

  stopPipeline: (runId?: string) =>
    request<{ message: string; run_id: string }>('/api/pipeline/stop', {
      method: 'POST',
      body: JSON.stringify({ run_id: runId }),
    }),

  getPipelineRuns: (signal?: AbortSignal) =>
    request<{ runs: PipelineRunItem[] }>('/api/pipeline/runs', { signal }),

  // 9. 系统日志
  getLogs: (
    params?: { level?: string; module?: string; q?: string; limit?: number },
    signal?: AbortSignal
  ) => {
    const sp = new URLSearchParams()
    if (params?.level) sp.set('level', params.level)
    if (params?.module) sp.set('module', params.module)
    if (params?.q) sp.set('q', params.q)
    if (params?.limit) sp.set('limit', String(params.limit || 100))
    return request<LogsData>(`/api/logs?${sp.toString()}`, { signal })
  },

  // 10. 系统配置与合规
  getSettings: (signal?: AbortSignal) => request<SettingsData>('/api/settings', { signal }),

  // 11. 终端后台任务与定时调度
  getTerminalTasks: (signal?: AbortSignal) =>
    request<TaskSchedulerInfo>('/api/terminal/tasks', { signal }),

  startTerminalBatch: () =>
    request<{ run_id: string }>('/api/terminal/tasks/start', { method: 'POST', body: '{}' }),

  setTerminalAutomatic: (enabled: boolean) =>
    request<TaskSchedulerInfo>('/api/terminal/tasks/automatic', {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    }),

  runTerminalTask: (taskId: string, ticker?: string) =>
    request<{ run_id: string; status: string; task: string; ticker?: string }>(
      '/api/terminal/tasks/run',
      {
        method: 'POST',
        body: JSON.stringify({ task: taskId, ticker }),
      }
    ),

  scheduleTerminalTask: (taskId: string, enabled: boolean) =>
    request<{ enabled: boolean }>('/api/terminal/tasks/schedule', {
      method: 'POST',
      body: JSON.stringify({ task: taskId, enabled }),
    }),

  getMarketArchives: (signal?: AbortSignal) =>
    request<{ items: MarketArchiveItem[]; reconciliation?: MarketReconciliationMap }>(
      '/api/terminal/market-archives',
      { signal }
    ),

  getTerminalNews: (signal?: AbortSignal) =>
    request<{ items: TerminalNewsItem[] }>('/api/terminal/news', { signal }),

  // 12. 自动化估值与量化模型套组
  getFinanceCompanies: (signal?: AbortSignal) =>
    request<{ companies: ValuationCompanyItem[]; total_count: number }>('/api/finance/companies', { signal }),

  getFinanceModels: (ticker = 'NVDA', signal?: AbortSignal) =>
    request<ComprehensiveFinanceSuiteData>(
      `/api/finance/models?ticker=${encodeURIComponent(ticker)}`,
      { signal }
    ),

  getAutoValuation: (ticker: string, signal?: AbortSignal) =>
    request<AutomatedValuationData>(
      `/api/finance/auto-calculate?ticker=${encodeURIComponent(ticker)}`,
      { signal }
    ),

  calculateAutoValuation: (ticker: string, adjustments?: Record<string, unknown>) =>
    request<AutomatedValuationData>('/api/finance/auto-calculate', {
      method: 'POST',
      body: JSON.stringify({ ticker, adjustments }),
    }),

  // 13. 全盘任务参数化 JSON 配置 (SSOT)
  getTaskConfig: (signal?: AbortSignal) =>
    request<TerminalTasksConfigData>('/api/tasks/config', { signal }),

  updateTaskConfig: (config: TerminalTasksConfigData | Record<string, unknown>) =>
    request<TerminalTasksConfigData>('/api/tasks/config', {
      method: 'POST',
      body: JSON.stringify(config),
    }),

  // 14. 合规审计与全盘密码学验签
  getAuditOverview: (signal?: AbortSignal) =>
    request<SettingsData>('/api/audit/overview', { signal }),

  verifyLedgerIntegrity: () =>
    request<SettingsData>('/api/terminal/ledger/verify', {
      method: 'POST',
      body: JSON.stringify({ action: 'verify' }),
    }),

  // 15. 分数据维度深度合规审计与规则质检
  getDataIntegrityAudit: (signal?: AbortSignal) =>
    request<FullComplianceAuditReport>('/api/audit/data-integrity', { signal }),

  remediateAuditAnomaly: (params: {
    item_id: string
    action: string
    ticker?: string
    market?: string
    note?: string
  }) =>
    request<Record<string, unknown>>('/api/audit/remediate', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  // 16. 前台业务更改采集状态
  updateCollectionStatus: (params: {
    target: 'replenishment' | 'task' | 'kline_calibration'
    ticker?: string
    status: string
    market?: string
    task_id?: string
  }) =>
    request<Record<string, unknown>>('/api/collection/status/update', {
      method: 'POST',
      body: JSON.stringify(params),
    }),
}
