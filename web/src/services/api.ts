import type {
  ApiResponse,
  AutomatedValuationData,
  CompanyNameIndex,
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
  KlineGapsData,
  KnowledgeCatalogData,
  KnowledgeDocumentData,
  LedgerEntriesData,
  LogFileContentData,
  LogsData,
  MarketArchiveItem,
  MarketQuotesData,
  MarketReconciliationMap,
  MarketStatisticsData,
  PipelineRunItem,
  PipelineStatusData,
  PositionSizingPlan,
  ReadinessData,
  ReplenishmentQueueData,
  SettingsData,
  StreamChunkStatusData,
  StreamFullUniverseData,
  TaskRerunResult,
  TaskSchedulerInfo,
  TerminalNewsItem,
  TerminalTasksConfigData,
  TickerSparklineData,
  TraderWorkspaceData,
  ValuationParamChange,
  ValuationParamChangeResult,
  ValuationParamsCatalog,
  ValuationCompanyItem,
  WatchlistMonitorData,
} from '../types/api'

import type { StockAnalysisData, StockOptionCheck, StockOptionInput } from '../types/stockAnalysis'

const BASE_URL = '' // 相对路径，由 Vite proxy 或 Python 网关同源处理

function failed<T>(code: string, message: string, status: string): ApiResponse<T> {
  return {
    ok: false,
    data: {} as T,
    meta: { as_of: '', updated_at: '', source: '', status },
    error: { code, message },
  }
}

/**
 * 读取失败时返回 ok:false（不抛异常，取消请求除外），data 是空对象。
 * 页面拿到 ok:false 不能把空对象当成“没有数据”或“0”显示，要提示读取失败；
 * 只要成功数据的地方可以用 ensureOk 把失败转成异常，交给已有的 catch 提示。
 */
async function request<T>(endpoint: string, options?: RequestInit): Promise<ApiResponse<T>> {
  const url = `${BASE_URL}${endpoint}`
  const headers = {
    'Content-Type': 'application/json',
    Accept: 'application/json',
    ...(options?.headers || {}),
  }

  let res: Response
  try {
    res = await fetch(url, { ...options, headers })
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    return failed<T>('NETWORK_ERROR', '连不上服务，请确认服务正在运行后重试', 'NETWORK_ERROR')
  }

  let json: ApiResponse<T> | null = null
  try {
    json = (await res.json()) as ApiResponse<T>
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    json = null
  }
  // 网关或代理返回的错误页不是 JSON，不把英文解析错误显示给用户
  if (json === null || typeof json !== 'object') {
    return failed<T>(`HTTP_${res.status}`, `服务返回的内容无法读取（状态 ${res.status}）`, 'ERROR')
  }
  if (!res.ok && json.ok !== false) {
    return failed<T>(`HTTP_${res.status}`, json.error?.message || `请求失败（状态 ${res.status}）`, 'ERROR')
  }
  // 三个分批更新报价的旧接口直接返回 {status:'success', data}，没有 ok 字段；
  // 页面按“整包就是 data”来读（res.data.data），这里补成标准格式，否则会被当成读取失败
  if (res.ok && json.ok === undefined && (json as { status?: unknown }).status === 'success') {
    return {
      ok: true,
      data: json as unknown as T,
      meta: { as_of: '', updated_at: '', source: '', status: 'OK' },
      error: null,
    } as ApiResponse<T>
  }
  if (json.ok === false && !json.error?.message) {
    return { ...json, error: { code: json.error?.code || 'ERROR', message: '请求没有成功' } }
  }
  return json
}

/** 读取失败时抛出带中文说明的异常；成功时返回 data */
export class ApiRequestError extends Error {
  code: string
  constructor(code: string, message: string) {
    super(message)
    this.name = 'ApiRequestError'
    this.code = code
  }
}

export function ensureOk<T>(res: ApiResponse<T>): T {
  if (!res.ok) {
    throw new ApiRequestError(res.error?.code || 'ERROR', res.error?.message || '读取失败')
  }
  return res.data
}

/** 读取失败时的说明文字；成功时返回 null */
export function loadErrorOf(res: { ok: boolean; error?: { message?: string } | null }): string | null {
  return res.ok ? null : res.error?.message || '读取失败'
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

  getCompanyNames: (signal?: AbortSignal) =>
    request<CompanyNameIndex>('/api/companies/names', { signal }),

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
    signal?: AbortSignal,
    extra?: {
      sepaStage?: string
      filingsOnly?: boolean
      valueOnly?: boolean
      qYoyOnly?: boolean
      tickers?: string[]
      sortBy?: string
      maxBudgetJpy?: number | null
      includeOddLot?: boolean
    }
  ) => {
    const params = new URLSearchParams()
    if (market) params.set('market', market)
    if (limit) params.set('limit', String(limit))
    if (page) params.set('page', String(page))
    if (q) params.set('q', q)
    if (assetCategory && assetCategory !== 'ALL') params.set('asset_category', assetCategory)
    if (extra?.sepaStage && extra.sepaStage !== 'ALL') params.set('sepa_stage', extra.sepaStage)
    if (extra?.filingsOnly) params.set('filings_only', 'true')
    if (extra?.valueOnly) params.set('value_only', 'true')
    if (extra?.qYoyOnly) params.set('q_yoy_only', 'true')
    if (extra?.tickers && extra.tickers.length > 0) params.set('tickers', extra.tickers.join(','))
    if (extra?.sortBy && extra.sortBy !== 'default') params.set('sort_by', extra.sortBy)
    if (extra?.maxBudgetJpy && extra.maxBudgetJpy > 0) params.set('max_budget_jpy', String(extra.maxBudgetJpy))
    if (extra?.includeOddLot) params.set('include_odd_lot', 'true')
    return request<CandidatesData>(`/api/analytics/candidates?${params.toString()}`, { signal })
  },

  refreshValueIndex: (tickers?: string[]) =>
    request<{ status: string; updated: number; total_indexed: number; updated_at: string }>(
      '/api/pipeline/refresh-value-index',
      {
        method: 'POST',
        body: JSON.stringify(tickers && tickers.length ? { tickers } : {}),
      }
    ),

  // 个股分析新主干：事实包 → 行业方法与数学分析 → 结论（只读）
  getStockAnalysis: (ticker: string, signal?: AbortSignal) =>
    request<StockAnalysisData>(`/api/stock/analysis?ticker=${encodeURIComponent(ticker)}`, { signal }),

  // 核算用户填写的一张期权合约（只读）；条款不合规时 error.message 是给用户看的中文原因
  checkStockOption: (ticker: string, input: StockOptionInput, signal?: AbortSignal) =>
    request<StockOptionCheck>(
      `/api/stock/option-check?${new URLSearchParams({ ticker, ...input }).toString()}`,
      { signal }
    ),

  getCompanyAnalysis: (ticker: string, signal?: AbortSignal) =>
    request<CompanyAnalysisData>(`/api/analytics/company?ticker=${encodeURIComponent(ticker)}`, { signal }),

  // 8. 旧流水线的状态与启停（@deprecated 2026-12-13：页面已不再调用，全流程更新改走任务链 startTerminalChain；保留待确认后清理）
  getPipelineStatus: (signal?: AbortSignal) =>
    request<PipelineStatusData>('/api/pipeline/status', { signal }),

  startPipeline: (mode = 'local_audit_sync', market = 'ALL') =>
    request<{ run_id: string; message: string }>('/api/pipeline/start', {
      method: 'POST',
      body: JSON.stringify({ mode, market }),
    }),

  // 只查询当日全市场分析是否覆盖最新收盘，不派发任何任务
  getDailyAnalysisStatus: () =>
    request<{
      status: string
      up_to_date: boolean
      active_tasks: string[]
      target_us_day: string
      target_jp_day: string
      last_screened_at: string
      scanned_universe_count: number
      message: string
    }>('/api/pipeline/ensure-daily-analysis', {
      method: 'POST',
      body: JSON.stringify({}),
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

  // 10b. 估值参数页：各行业参数、出处与检验依据；修改存为本机修改
  getValuationParams: (signal?: AbortSignal) =>
    request<ValuationParamsCatalog>('/api/valuation-params', { signal }),

  updateValuationParam: (change: ValuationParamChange) =>
    request<ValuationParamChangeResult>('/api/valuation-params', {
      method: 'POST',
      body: JSON.stringify(change),
    }),

  // 11. 终端后台任务与定时调度
  getTerminalTasks: (signal?: AbortSignal) =>
    request<TaskSchedulerInfo>('/api/terminal/tasks', { signal }),

  waitForTerminalTask: async (runId: string) => {
    for (let attempt = 0; attempt < 60; attempt += 1) {
      const snapshot = await request<TaskSchedulerInfo>('/api/terminal/tasks')
      if (!snapshot.ok) throw new Error(snapshot.error?.message || '读取任务状态失败')
      const runs = snapshot.data.runs ?? [
        ...(snapshot.data.active_runs ?? []), ...(snapshot.data.recent_runs ?? []),
      ]
      const run = runs.find((row) => row.run_id === runId)
      if (run && run.status !== 'QUEUED' && run.status !== 'RUNNING') return run
      await new Promise((resolve) => setTimeout(resolve, 2000))
    }
    throw new Error('任务尚未结束，可在任务调度中继续查看')
  },

  startTerminalChain: (chain: string) =>
    request<{ chain_run_id: string; chain: string; started: boolean }>('/api/terminal/chains/start', {
      method: 'POST',
      body: JSON.stringify({ chain }),
    }),

  stopTerminalChain: (chainRunId: string) =>
    request<{ stopped: boolean }>('/api/terminal/chains/stop', {
      method: 'POST',
      body: JSON.stringify({ chain_run_id: chainRunId }),
    }),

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
  getDataIntegrityAudit: (signal?: AbortSignal, refresh = false) =>
    request<FullComplianceAuditReport>(`/api/audit/data-integrity${refresh ? '?refresh=1' : ''}`, { signal }),

  remediateAuditAnomaly: (params: {
    item_id: string
    action: string
    ticker?: string
    market?: string
    dimension?: string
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

  // 17. P1/P2 全量补数队列、K线缺口检索、本地原档导入、账本浏览、磁盘日志查看与自定义金融测算
  getCollectionReplenishment: (
    params?: { q?: string; market?: string; status?: string; page?: number; page_size?: number },
    signal?: AbortSignal
  ) => {
    const sp = new URLSearchParams()
    if (params?.q) sp.set('q', params.q)
    if (params?.market) sp.set('market', params.market)
    if (params?.status) sp.set('status', params.status)
    if (params?.page) sp.set('page', String(params.page))
    if (params?.page_size) sp.set('page_size', String(params.page_size))
    return request<ReplenishmentQueueData>(`/api/collection/replenishment?${sp.toString()}`, { signal })
  },

  getCollectionKlineGaps: (
    params?: { q?: string; market?: string; gap_type?: string; page?: number; page_size?: number },
    signal?: AbortSignal
  ) => {
    const sp = new URLSearchParams()
    if (params?.q) sp.set('q', params.q)
    if (params?.market) sp.set('market', params.market)
    if (params?.gap_type) sp.set('gap_type', params.gap_type)
    if (params?.page) sp.set('page', String(params.page))
    if (params?.page_size) sp.set('page_size', String(params.page_size))
    return request<KlineGapsData>(`/api/collection/kline-gaps?${sp.toString()}`, { signal })
  },

  importCollectionSource: (body: {
    ticker: string
    market?: string
    mode?: 'file' | 'facts'
    relative_path?: string
    source_url?: string
    published_date?: string
    verification_notes?: string
    facts?: Record<string, unknown>
  }) =>
    request<Record<string, unknown>>('/api/collection/import-source', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  getLedgerEntries: (
    params?: { q?: string; status?: string; market?: string; page?: number; page_size?: number },
    signal?: AbortSignal
  ) => {
    const sp = new URLSearchParams()
    if (params?.q) sp.set('q', params.q)
    if (params?.status) sp.set('status', params.status)
    if (params?.market) sp.set('market', params.market)
    if (params?.page) sp.set('page', String(params.page))
    if (params?.page_size) sp.set('page_size', String(params.page_size))
    return request<LedgerEntriesData>(`/api/ledger/entries?${sp.toString()}`, { signal })
  },

  getLogFile: (filename: string, tail = 300, signal?: AbortSignal) =>
    request<LogFileContentData>(
      `/api/logs/file?filename=${encodeURIComponent(filename)}&tail=${tail}`,
      { signal }
    ),

  calculateFinance: (method: string, parameters: Record<string, unknown>) =>
    request<{ result: Record<string, unknown>; method_version?: string; input_sha256?: string }>(
      '/api/finance/calculate',
      {
        method: 'POST',
        body: JSON.stringify({ method, parameters }),
      }
    ),

  // 18. 投研知识库：目录，以及某个条目的阅读内容（只按条目取，不按文件路径取）
  getKnowledgeCatalog: (
    params?: { q?: string; category?: string; limit?: number },
    signal?: AbortSignal
  ) => {
    const sp = new URLSearchParams()
    if (params?.q) sp.set('q', params.q)
    if (params?.category) sp.set('category', params.category)
    if (params?.limit) sp.set('limit', String(params.limit))
    return request<KnowledgeCatalogData>(`/api/knowledge/catalog?${sp.toString()}`, { signal })
  },

  getKnowledgeDocument: (itemId: string, signal?: AbortSignal) =>
    request<KnowledgeDocumentData>(
      `/api/knowledge/doc?item=${encodeURIComponent(itemId)}`,
      { signal }
    ),

  // 19. 自选股盯盘监视器与实盘仓位风控核算
  getReadiness: (signal?: AbortSignal) => request<ReadinessData>('/api/ready', { signal }),

  getWatchlistMonitor: (tickers: string[], signal?: AbortSignal) =>
    request<WatchlistMonitorData>(
      `/api/markets/watchlist-monitor?tickers=${encodeURIComponent(tickers.join(','))}`,
      { signal }
    ),

  calculatePositionSize: (params: {
    account_capital: number
    risk_budget_pct: number
    entry_price: number
    stop_price: number
    market: string
    target_price?: number
    profile?: string
  }) =>
    request<PositionSizingPlan>('/api/analytics/position-size', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  // 20. 服务端持久化交易员工作区（自选预警与实盘计划持仓台账）
  getTraderWorkspace: (signal?: AbortSignal) =>
    request<TraderWorkspaceData>('/api/trader/workspace', { signal }),

  exportTraderWorkspace: (signal?: AbortSignal) =>
    request<Record<string, unknown>>('/api/trader/workspace/export', { signal }),

  mutateTraderWatchlist: (payload: {
    action: 'add' | 'remove' | 'toggle' | 'alerts' | 'sync'
    ticker?: string
    tickers?: string[]
    alert_above?: number | null
    alert_below?: number | null
    note?: string
  }) =>
    request<TraderWorkspaceData>('/api/trader/watchlist', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  mutateTraderPositions: (payload: {
    action: 'open' | 'close' | 'delete'
    position_id?: string
    ticker?: string
    market?: string
    shares?: number
    entry_price?: number
    stop_price?: number
    target_price?: number | null
    profile?: string
    risk_budget_pct?: number
    exit_price?: number
    note?: string
  }) =>
    request<TraderWorkspaceData>('/api/trader/positions', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
}
