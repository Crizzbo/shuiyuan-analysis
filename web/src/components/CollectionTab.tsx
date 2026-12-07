import { useCallback, useEffect, useMemo, useState } from 'react'
import type {
  BatchQuoteCollectedItem,
  CollectionOverviewData,
  MarketArchiveItem,
  MarketReconciliationMap,
  PipelineStatusData,
  ReplenishmentTaskItem,
  StreamChunkStatusData,
  StreamFullUniverseData,
  TaskSchedulerInfo,
  TaskSchedulerTask,
} from '../types/api'
import { api } from '../services/api'
import { getErrorMessage, showToast } from '../utils/toast'
import { TaskConfigModal } from './TaskConfigModal'
import { ProductionTaskMatrix } from './collection/ProductionTaskMatrix'
import { DataInventoryOverview } from './collection/DataInventoryOverview'
import { MacroMicroOrchestratorCard } from './collection/MacroMicroOrchestratorCard'
import { BatchQuotesWorkbench, type BatchQuotesResultState } from './collection/BatchQuotesWorkbench'
import { KlineCalibrationPanel } from './collection/KlineCalibrationPanel'
import { FilingsReplenishmentPanel } from './collection/FilingsReplenishmentPanel'
import { DatabaseIcon, LayersIcon, ZapIcon } from './common'
import { formatNumber } from '../utils/format'

interface CollectionTabProps {
  pipelineStatus?: PipelineStatusData | null
  refreshKey?: number
  onAudit?: () => void
  onNavigateToAnalytics?: (ticker: string) => void
  onNavigateToLogsRun?: (runId: string) => void
  onCollectionComplete?: () => void
}

export function CollectionTab({
  pipelineStatus,
  refreshKey,
  onAudit,
  onNavigateToAnalytics,
  onNavigateToLogsRun,
  onCollectionComplete,
}: CollectionTabProps) {
  const [overview, setOverview] = useState<CollectionOverviewData | null>(null)
  const [schedulerInfo, setSchedulerInfo] = useState<TaskSchedulerInfo | null>(null)
  const [runningTaskId, setRunningTaskId] = useState<string | null>(null)
  const [togglingAutomatic, setTogglingAutomatic] = useState(false)

  const [marketArchives, setMarketArchives] = useState<MarketArchiveItem[]>([])
  const [reconciliation, setReconciliation] = useState<MarketReconciliationMap | null>(null)
  const [operationTab, setOperationTab] = useState<'quotes' | 'reconciliation' | 'filings_queue'>('quotes')

  const [batchTickersInput, setBatchTickersInput] = useState('')
  const [runningBatchCollect, setRunningBatchCollect] = useState(false)
  const [batchProgress, setBatchProgress] = useState<number | null>(null)
  const [batchResult, setBatchResult] = useState<BatchQuotesResultState | null>(null)
  const [quoteFilter, setQuoteFilter] = useState<'ALL' | 'US' | 'JP' | 'UP_ONLY'>('ALL')

  const [streamStatus, setStreamStatus] = useState<StreamChunkStatusData | null>(null)
  const [streamResult, setStreamResult] = useState<StreamFullUniverseData | null>(null)
  const [runningFullUniverse, setRunningFullUniverse] = useState(false)
  const [selectedFullUniverseMarket, setSelectedFullUniverseMarket] = useState<'ALL' | 'US' | 'JP'>('ALL')

  const [replenishmentItems, setReplenishmentItems] = useState<ReplenishmentTaskItem[]>([])
  const [updatingReplenishmentTicker, setUpdatingReplenishmentTicker] = useState<string | null>(null)
  const [configModalOpen, setConfigModalOpen] = useState(false)
  const [selectedConfigTaskId, setSelectedConfigTaskId] = useState<string | null>(null)
  const [showRunsHistory, setShowRunsHistory] = useState(false)

  const usUniverseCount = reconciliation?.us?.universe_count ?? overview?.data_type_inventory?.universe?.us_count ?? 0
  const jpUniverseCount = reconciliation?.jp?.universe_count ?? overview?.data_type_inventory?.universe?.jp_count ?? 0

  const applyCollectionBundle = useCallback(
    ([ovRes, schedRes, archRes, streamRes]: [
      Awaited<ReturnType<typeof api.getCollectionOverview>>,
      Awaited<ReturnType<typeof api.getTerminalTasks>>,
      Awaited<ReturnType<typeof api.getMarketArchives>>,
      Awaited<ReturnType<typeof api.getStreamChunkStatus>>,
    ]) => {
      if (ovRes.ok && ovRes.data) {
        setOverview(ovRes.data)
        if (ovRes.data.replenishment_queue?.items) {
          setReplenishmentItems(ovRes.data.replenishment_queue.items)
        }
      }
      if (schedRes.ok && schedRes.data) {
        setSchedulerInfo(schedRes.data)
      }
      if (archRes.ok && archRes.data) {
        setMarketArchives(archRes.data.items || [])
        if (archRes.data.reconciliation) {
          setReconciliation(archRes.data.reconciliation)
        }
      }
      if (streamRes.ok && streamRes.data?.data) {
        setStreamStatus(streamRes.data.data)
      }
    },
    []
  )

  const loadData = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const bundle = await Promise.all([
          api.getCollectionOverview(signal),
          api.getTerminalTasks(signal),
          api.getMarketArchives(signal),
          api.getStreamChunkStatus(signal),
        ])
        if (!signal?.aborted) applyCollectionBundle(bundle)
      } catch (err) {
        if (!signal?.aborted) {
          showToast({ type: 'error', title: '加载采集中心失败', message: getErrorMessage(err) })
        }
      }
    },
    [applyCollectionBundle]
  )

  useEffect(() => {
    const controller = new AbortController()
    void Promise.all([
      api.getCollectionOverview(controller.signal),
      api.getTerminalTasks(controller.signal),
      api.getMarketArchives(controller.signal),
      api.getStreamChunkStatus(controller.signal),
    ])
      .then((bundle) => {
        if (!controller.signal.aborted) applyCollectionBundle(bundle)
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          showToast({ type: 'error', title: '加载采集中心失败', message: getErrorMessage(err) })
        }
      })
    return () => controller.abort()
  }, [applyCollectionBundle, refreshKey])

  const parsedTickerList = useMemo(() => {
    const raw = batchTickersInput.trim()
    if (!raw) return []
    return Array.from(
      new Set(
        raw
          .split(/[,;\s\n\r]+/)
          .map((t) => t.trim().toUpperCase())
          .filter((t) => t.length > 0)
      )
    )
  }, [batchTickersInput])

  const handleFullUniverseCollect = async (market: 'ALL' | 'US' | 'JP' = selectedFullUniverseMarket) => {
    setRunningBatchCollect(true)
    setRunningFullUniverse(true)
    setBatchProgress(15)
    const totUni = formatNumber(usUniverseCount + jpUniverseCount)
    const mktName =
      market === 'ALL'
        ? `美日全量 (${totUni} 家)`
        : market === 'US'
        ? `美股全量 (${formatNumber(usUniverseCount)} 家)`
        : `日股全量 (${formatNumber(jpUniverseCount)} 家)`
    showToast({
      type: 'info',
      title: `默认一键跑完全盘: ${mktName}`,
      message: '正在分批切片（每表 50 只）并流式并发入账，边渲染边存证...',
    })
    const timer = window.setInterval(() => {
      setBatchProgress((prev) => (prev === null || prev >= 90 ? prev : prev + 15))
    }, 400)
    try {
      const res = await api.streamCollectFullUniverse(market, 50, undefined, false)
      window.clearInterval(timer)
      setBatchProgress(100)
      if (res.ok && res.data?.data) {
        const streamData = res.data.data
        setStreamResult(streamData)
        setBatchResult({
          total_requested: streamData.total_universe_tickers || streamData.total_tickers_collected,
          total_collected: streamData.total_tickers_collected,
          success_count: streamData.total_tickers_collected,
          failed_count: streamData.total_tickers_failed || 0,
          collected_at: new Date().toISOString(),
          market_session_note: `全盘流式覆盖完成: 处理 ${streamData.successful_shards}/${streamData.total_shards} 分片，入账 ${streamData.total_tickers_collected} 只标的`,
          items: [],
        })
        const doneMsg = `已入账 ${formatNumber(streamData.total_tickers_collected)} 条报价`
        showToast({
          type: 'success',
          title: '全盘万家标的抽取成功',
          message: res.data.message || doneMsg,
        })
        void loadData()
        onCollectionComplete?.()
      } else {
        showToast({
          type: 'error',
          title: '全盘抽取未完全成功',
          message: res.error?.message || '全盘抽取过程中遇到错误',
        })
      }
    } catch (err) {
      window.clearInterval(timer)
      showToast({ type: 'error', title: '全盘抽取请求异常', message: getErrorMessage(err) })
    } finally {
      window.setTimeout(() => {
        setRunningBatchCollect(false)
        setRunningFullUniverse(false)
        setBatchProgress(null)
      }, 500)
    }
  }

  const handleBatchCollect = async () => {
    if (parsedTickerList.length === 0) {
      await handleFullUniverseCollect(selectedFullUniverseMarket)
      return
    }
    setRunningBatchCollect(true)
    setBatchProgress(15)
    showToast({
      type: 'info',
      title: `启动指定行情报价同步 (${parsedTickerList.length} 只标的)`,
      message: '正在通过 Google Sheets 并发调度引擎拉取最新报价并执行时效验真...',
    })
    const timer = window.setInterval(() => {
      setBatchProgress((prev) => (prev === null || prev >= 85 ? prev : prev + 25))
    }, 200)
    try {
      const res = await api.batchCollectQuotes(parsedTickerList, true)
      window.clearInterval(timer)
      setBatchProgress(100)
      if (res.ok && res.data) {
        setBatchResult(res.data)
        showToast({
          type: 'success',
          title: `批量行情同步完成 (成功 ${res.data.success_count}/${res.data.total_requested})`,
          message: `时效状态: ${res.data.market_session_note || '已安全落盘'}`,
        })
        void loadData()
        onCollectionComplete?.()
      } else {
        showToast({ type: 'error', title: '批量采集失败', message: res.error?.message || '服务端异常' })
      }
    } catch (err) {
      window.clearInterval(timer)
      showToast({ type: 'error', title: '采集网络异常', message: getErrorMessage(err) })
    } finally {
      window.setTimeout(() => {
        setRunningBatchCollect(false)
        setBatchProgress(null)
      }, 300)
    }
  }

  const handleToggleAutomatic = async () => {
    if (togglingAutomatic || !schedulerInfo) return
    const targetState = !schedulerInfo.automatic_enabled
    setTogglingAutomatic(true)
    try {
      const res = await api.setTerminalAutomatic(targetState)
      if (res.ok) {
        showToast({
          type: 'success',
          title: '定时守护配置已更新',
          message: `全系统定时任务调度已${targetState ? '开启' : '暂停'}`,
        })
        await loadData()
        onCollectionComplete?.()
      } else {
        showToast({ type: 'error', title: '切换调度失败', message: res.error?.message || '未知错误' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '更新调度异常', message: getErrorMessage(err) })
    } finally {
      setTogglingAutomatic(false)
    }
  }

  const handleRunTask = async (task: TaskSchedulerTask, customTicker?: string) => {
    if (runningTaskId) return
    const cleanTicker = customTicker?.trim().toUpperCase() || undefined
    if (task.id === 'STOCK_DOSSIER_COLLECT' && !cleanTicker) {
      showToast({ type: 'warning', title: '请输入股票代码', message: '指定个股全维度采集需要填写目标代码（如 NVDA / 8035）' })
      return
    }
    setRunningTaskId(task.id)
    try {
      const res = await api.runTerminalTask(task.id, cleanTicker)
      if (res.ok) {
        showToast({
          type: 'success',
          title: `任务已提交: ${task.name || task.id}${cleanTicker ? ` (${cleanTicker})` : ''}`,
          message: `正在后台队列执行 (Run ID: ${res.data?.run_id?.slice(0, 8) || 'QUEUED'})`,
        })
        window.setTimeout(() => void loadData(), 1500)
      } else {
        showToast({ type: 'error', title: '执行失败', message: res.error?.message || '任务调度失败' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '请求异常', message: getErrorMessage(err) })
    } finally {
      setRunningTaskId(null)
    }
  }

  const handleRunPipeline = async (pipelineName: string, subTasks: TaskSchedulerTask[], customTicker?: string) => {
    if (runningTaskId || subTasks.length === 0) return
    const cleanTicker = customTicker?.trim().toUpperCase() || undefined
    const tasksToSubmit = subTasks.filter((t) => !(t.id === 'STOCK_DOSSIER_COLLECT' && !cleanTicker))
    if (tasksToSubmit.length === 0) {
      showToast({ type: 'warning', title: '无可提交子任务', message: '请先输入目标股票代码再执行单票全维采集' })
      return
    }
    setRunningTaskId(tasksToSubmit[0].id)
    try {
      const submittedIds: string[] = []
      const failedNames: string[] = []
      for (const st of tasksToSubmit) {
        const res = await api.runTerminalTask(st.id, st.id === 'STOCK_DOSSIER_COLLECT' ? cleanTicker : undefined)
        if (res.ok) {
          submittedIds.push(`${st.id}(${res.data?.run_id?.slice(0, 6) || 'OK'})`)
        } else {
          failedNames.push(st.id)
        }
      }
      if (submittedIds.length > 0) {
        showToast({
          type: failedNames.length === 0 ? 'success' : 'warning',
          title: `流水线已全链路下发: ${pipelineName}`,
          message: `已并发提交 ${submittedIds.length} 项子任务: ${submittedIds.join(' · ')}${failedNames.length > 0 ? `；失败: ${failedNames.join(', ')}` : ''}`,
        })
        window.setTimeout(() => void loadData(), 1500)
      } else {
        showToast({ type: 'error', title: '流水线下发失败', message: '全部子任务提交均未成功，请检查调度器日志' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '流水线请求异常', message: getErrorMessage(err) })
    } finally {
      setRunningTaskId(null)
    }
  }

  const handleToggleSchedule = async (taskId: string, currentEnabled: boolean) => {
    try {
      const res = await api.scheduleTerminalTask(taskId, !currentEnabled)
      if (res.ok) {
        showToast({
          type: 'success',
          title: `定时配置已更新: ${taskId}`,
          message: !currentEnabled ? '已启用定时自动调度' : '已切换为手动触发',
        })
        await loadData()
      }
    } catch (err) {
      showToast({ type: 'error', title: '定时开关更新失败', message: getErrorMessage(err) })
    }
  }

  const handleUpdateReplenishmentStatus = async (ticker: string, newStatus: string, market = 'US') => {
    setUpdatingReplenishmentTicker(ticker)
    try {
      const res = await api.updateCollectionStatus({ target: 'replenishment', ticker, status: newStatus, market })
      if (res.ok) {
        showToast({ type: 'success', title: `状态更新成功: ${ticker}`, message: `财报补数状态已更新为: ${newStatus}` })
        setReplenishmentItems((prev) =>
          prev.map((item) => (item.ticker === ticker ? { ...item, status: newStatus as ReplenishmentTaskItem['status'] } : item))
        )
      } else {
        showToast({ type: 'error', title: '更新失败', message: res.error?.message || '无法更新状态' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '网络异常', message: getErrorMessage(err) })
    } finally {
      setUpdatingReplenishmentTicker(null)
    }
  }

  const handleKlineCalibrationAction = async (action: 'BATCH_QUEUED' | 'ALIGNED' | 'RESET') => {
    try {
      showToast({
        type: 'info',
        title: action === 'ALIGNED' ? '核验归档平账状态' : '触发后台日线增量同步',
        message: action === 'BATCH_QUEUED' ? '正在将美日核心池日线任务提交后台调度队列 (US_DAILY / JP_DAILY)...' : action === 'ALIGNED' ? '正在核验并标记当前平账状态...' : '正在提交增量补偿并刷新归档缓存...',
      })
      const res = await api.updateCollectionStatus({ target: 'kline_calibration', status: action })
      if (res.ok) {
        showToast({
          type: 'success',
          title: action === 'ALIGNED' ? '归档状态已确认' : '后台同步任务已提交',
          message: action === 'ALIGNED' ? '校准状态已更新为平衡' : 'US_DAILY / JP_DAILY 已入队并在后台静默拉取最新日线',
        })
        void loadData()
      }
    } catch (err) {
      showToast({ type: 'error', title: '更新失败', message: getErrorMessage(err) })
    }
  }

  const handleVerifyQuote = async (item: BatchQuoteCollectedItem) => {
    try {
      const res = await api.remediateAuditAnomaly({
        item_id: `QUOTE-${item.ticker}`,
        action: 'MARK_VERIFIED',
        ticker: item.ticker,
        market: item.market,
        note: '前台行情工作台人工核验',
      })
      if (res.ok) {
        showToast({ type: 'success', title: `标的 ${item.ticker} 已核验`, message: '现价与交易时钟已成功记录为官方基准' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '核验异常', message: getErrorMessage(err) })
    }
  }

  const handleRefreshSingleQuote = async (item: BatchQuoteCollectedItem) => {
    try {
      showToast({ type: 'info', title: `同步 ${item.ticker} 最新行情`, message: '正在拉取并校验时间戳...' })
      const res = await api.batchCollectQuotes([item.ticker], true)
      if (res.ok) {
        showToast({ type: 'success', title: `同步完成: ${item.ticker}`, message: '最新价格已入账' })
        void loadData()
      }
    } catch (err) {
      showToast({ type: 'error', title: '同步异常', message: getErrorMessage(err) })
    }
  }

  const filteredCollectedQuotes = useMemo(() => {
    const items = batchResult?.items || []
    if (quoteFilter === 'ALL') return items
    if (quoteFilter === 'UP_ONLY') return items.filter((i) => (i.change_percent ?? 0) > 0)
    return items.filter((i) => i.market === quoteFilter)
  }, [batchResult, quoteFilter])

  const pendingReplenishment = useMemo<ReplenishmentTaskItem[]>(
    () => (replenishmentItems.length > 0 ? replenishmentItems : overview?.replenishment_queue?.items || []),
    [replenishmentItems, overview]
  )

  const tasks = schedulerInfo?.tasks || []
  const allRuns = schedulerInfo?.runs || schedulerInfo?.recent_runs || []

  return (
    <div className="p-4 md:p-6 max-w-[1600px] mx-auto space-y-6">
      <div className="ice-panel rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-black text-[var(--text-primary)] tracking-tight flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-sky-100/80 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-sky-500/30">
                <DatabaseIcon className="w-5 h-5" />
              </span>
              数据中心与自动化调度台
            </h1>
            <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-500/35 font-bold">
              核心投研数据资产全景
            </span>
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            集中管理全流程量化投研数据资产：覆盖实时与收盘行情、历史K线、官方权威财报、宏观利率、行业突发舆情与历史投研决策存证。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 font-mono text-xs">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-50 dark:bg-emerald-950/50 text-emerald-800 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/35 text-[11px] font-semibold">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
            全端自动同步已就绪
          </span>
          <span className="text-[var(--text-muted)]">定时守护调度:</span>
          <span
            className={`px-2 py-0.5 rounded font-bold border ${
              schedulerInfo?.automatic_enabled
                ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                : 'bg-[var(--bg-card)] text-[var(--text-muted)] border-[var(--border-color)]'
            }`}
          >
            {schedulerInfo?.automatic_enabled ? '已开启' : '已暂停'}
          </span>
          <button
            type="button"
            disabled={togglingAutomatic || !schedulerInfo}
            onClick={() => void handleToggleAutomatic()}
            className="ml-1 px-3 py-1 rounded-lg border border-sky-200/80 dark:border-sky-500/30 bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-sky-800 dark:text-sky-300 text-[11px] font-bold cursor-pointer disabled:opacity-50 transition-colors"
          >
            {schedulerInfo?.automatic_enabled ? '暂停自动守护' : '开启自动守护'}
          </button>
        </div>
      </div>

      <MacroMicroOrchestratorCard
        pipelineStatus={pipelineStatus}
        onSyncComplete={onCollectionComplete}
        universeTotal={overview?.data_type_inventory?.universe?.total}
      />

      <DataInventoryOverview
        overview={overview}
        operationTab={operationTab}
        onSelectOperationTab={setOperationTab}
        onAudit={onAudit}
      />

      <div className="ice-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--border-color)]">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setOperationTab('quotes')}
              className={`px-3.5 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                operationTab === 'quotes'
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                  : 'bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] border border-[var(--border-color)]'
              }`}
            >
              <ZapIcon className="w-3.5 h-3.5" />
              <span>批量行情同步工作台</span>
            </button>

            <button
              type="button"
              onClick={() => setOperationTab('reconciliation')}
              className={`px-3.5 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                operationTab === 'reconciliation'
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                  : 'bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] border border-[var(--border-color)]'
              }`}
            >
              <LayersIcon className="w-3.5 h-3.5" />
              <span>日线时序自动保鲜</span>
              {reconciliation?.us && (
                <span className={`text-[10px] px-1.5 py-0.2 rounded-full font-mono ${
                  operationTab === 'reconciliation'
                    ? 'bg-white/20 text-white'
                    : 'bg-sky-100 dark:bg-sky-900/50 text-sky-800 dark:text-sky-300'
                }`}>
                  核心 {reconciliation.us.core_coverage_rate_pct ?? reconciliation.us.coverage_rate_pct}%
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => setOperationTab('filings_queue')}
              className={`px-3.5 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                operationTab === 'filings_queue'
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                  : 'bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] border border-[var(--border-color)]'
              }`}
            >
              <DatabaseIcon className="w-3.5 h-3.5" />
              <span>待补充权威财报清单</span>
              <span className={`text-[10px] px-1.5 py-0.2 rounded-full font-mono ${
                operationTab === 'filings_queue'
                  ? 'bg-white/20 text-white'
                  : 'bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300'
              }`}>
                {overview?.replenishment_queue?.total_pending ?? pendingReplenishment.length}
              </span>
            </button>
          </div>

          <div className="text-[11px] text-[var(--text-muted)] font-mono">
            {operationTab === 'quotes' && '数据分类: 实时行情与收盘报价'}
            {operationTab === 'reconciliation' && '数据分类: 核心投研池自动保鲜 + 全盘背景 250 日 OHLCV 归档'}
            {operationTab === 'filings_queue' && '数据分类: SEC EDGAR / TDnet 官方权威财报原档'}
          </div>
        </div>

        {operationTab === 'quotes' && (
          <BatchQuotesWorkbench
            usUniverseCount={usUniverseCount}
            jpUniverseCount={jpUniverseCount}
            batchTickersInput={batchTickersInput}
            parsedTickerCount={parsedTickerList.length}
            selectedMarket={selectedFullUniverseMarket}
            runningBatchCollect={runningBatchCollect}
            runningFullUniverse={runningFullUniverse}
            batchProgress={batchProgress}
            batchResult={batchResult}
            filteredQuotes={filteredCollectedQuotes}
            quoteFilter={quoteFilter}
            streamStatus={streamStatus}
            streamResult={streamResult}
            onChangeInput={setBatchTickersInput}
            onSelectMarket={setSelectedFullUniverseMarket}
            onSelectQuoteFilter={setQuoteFilter}
            onBatchCollect={() => void handleBatchCollect()}
            onVerifyQuote={(item) => void handleVerifyQuote(item)}
            onRefreshSingleQuote={(item) => void handleRefreshSingleQuote(item)}
            onNavigateToAnalytics={onNavigateToAnalytics}
          />
        )}

        {operationTab === 'reconciliation' && (
          <KlineCalibrationPanel
            reconciliation={reconciliation}
            marketArchives={marketArchives}
            onCalibrationAction={(action) => void handleKlineCalibrationAction(action)}
            onNavigateToAnalytics={onNavigateToAnalytics}
          />
        )}

        {operationTab === 'filings_queue' && (
          <FilingsReplenishmentPanel
            pendingReplenishment={pendingReplenishment}
            totalPending={overview?.replenishment_queue?.total_pending ?? pendingReplenishment.length}
            secOfficialFiles={overview?.lifecycle_tiers?.sec_official_files ?? 0}
            updatingTicker={updatingReplenishmentTicker}
            onUpdateStatus={(ticker, status, market) => void handleUpdateReplenishmentStatus(ticker, status, market)}
            onNavigateToAnalytics={onNavigateToAnalytics}
            onImportSuccess={() => {
              void loadData()
              onCollectionComplete?.()
            }}
          />
        )}
      </div>

      <ProductionTaskMatrix
        tasks={tasks}
        allRuns={allRuns}
        runningTaskId={runningTaskId}
        showRunsHistory={showRunsHistory}
        onToggleRunsHistory={() => setShowRunsHistory((v) => !v)}
        onConfigureTask={(taskId) => {
          setSelectedConfigTaskId(taskId)
          setConfigModalOpen(true)
        }}
        onToggleSchedule={(taskId, enabled) => void handleToggleSchedule(taskId, enabled)}
        onRunTask={(task, customTicker) => void handleRunTask(task, customTicker)}
        onRunPipeline={(name, subTasks, customTicker) => void handleRunPipeline(name, subTasks, customTicker)}
        onNavigateToLogsRun={onNavigateToLogsRun}
      />

      <TaskConfigModal
        isOpen={configModalOpen}
        onClose={() => setConfigModalOpen(false)}
        selectedTaskId={selectedConfigTaskId}
        onConfigSaved={() => void loadData()}
      />
    </div>
  )
}

export default CollectionTab
