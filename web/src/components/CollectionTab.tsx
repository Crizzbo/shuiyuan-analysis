import { useCallback, useEffect, useMemo, useState } from 'react'
import type {
  BatchQuoteCollectedItem,
  CollectionOverviewData,
  MarketArchiveItem,
  MarketReconciliationMap,
  ReplenishmentTaskItem,
  StreamChunkStatusData,
  StreamFullUniverseData,
  TaskSchedulerInfo,
  TaskSchedulerTask,
} from '../types/api'
import { api } from '../services/api'
import { schedulerSummary } from '../services/schedulerState'
import { getErrorMessage, showToast } from '../utils/toast'
import { TaskBoard } from './collection/TaskBoard'
import { DataInventoryOverview } from './collection/DataInventoryOverview'
import { TaskChainCard } from './collection/TaskChainCard'
import { BatchQuotesWorkbench, type BatchQuotesResultState } from './collection/BatchQuotesWorkbench'
import { KlineCalibrationPanel } from './collection/KlineCalibrationPanel'
import { FilingsReplenishmentPanel } from './collection/FilingsReplenishmentPanel'
import { ConfirmDialog, DatabaseIcon, LayersIcon, LoadErrorNotice, ZapIcon } from './common'
import { formatNumber } from '../utils/format'

const REPLENISHMENT_STATUS_ZH: Record<string, string> = {
  PENDING: '待补充',
  PRIORITIZED: '高优先补数',
  VERIFIED: '已核验',
  COMPLETED: '已补齐',
  IGNORED: '已忽略',
}

interface CollectionTabProps {
  refreshKey?: number
  onAudit?: () => void
  onNavigateToAnalytics?: (ticker: string) => void
  onNavigateToLogsRun?: (runId: string) => void
  onCollectionComplete?: () => void
}

export function CollectionTab({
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
  // 输入框为空时点主按钮会采集整个名单，先弹确认框
  const [confirmFullRun, setConfirmFullRun] = useState(false)
  const [batchResult, setBatchResult] = useState<BatchQuotesResultState | null>(null)
  const [quoteFilter, setQuoteFilter] = useState<'ALL' | 'US' | 'JP' | 'UP_ONLY'>('ALL')

  const [streamStatus, setStreamStatus] = useState<StreamChunkStatusData | null>(null)
  const [streamResult, setStreamResult] = useState<StreamFullUniverseData | null>(null)
  const [runningFullUniverse, setRunningFullUniverse] = useState(false)
  const [selectedFullUniverseMarket, setSelectedFullUniverseMarket] = useState<'ALL' | 'US' | 'JP'>('ALL')

  const [replenishmentItems, setReplenishmentItems] = useState<ReplenishmentTaskItem[]>([])
  const [collectionError, setCollectionError] = useState<string | null>(null)
  const [updatingReplenishmentTicker, setUpdatingReplenishmentTicker] = useState<string | null>(null)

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
      // 哪一块没读到就如实说出来，避免页面把读取失败当成“0 条”展示
      const failedParts = [
        [ovRes, '采集概况'],
        [schedRes, '后台任务'],
        [archRes, '行情存档'],
        [streamRes, '分批更新进度'],
      ]
        .filter(([res]) => !(res as { ok: boolean }).ok)
        .map(([, label]) => label as string)
      setCollectionError(failedParts.length ? `${failedParts.join('、')}没有读到` : null)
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
          setCollectionError(getErrorMessage(err))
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
          setCollectionError(getErrorMessage(err))
        }
      })
    return () => controller.abort()
  }, [applyCollectionBundle, refreshKey])

  // 有任务链正在执行时每 3 秒读一次调度状态：任务“开始执行”不触发整页刷新，靠这里让每一步的状态跟上
  const chainRunning = (schedulerInfo?.chains || []).some((chain) => chain.latest_run && !chain.latest_run.finished_at)
  useEffect(() => {
    if (!chainRunning) return
    const timer = window.setInterval(() => {
      void api.getTerminalTasks().then((res) => {
        if (res.ok && res.data) setSchedulerInfo(res.data)
      }).catch(() => undefined)
    }, 3000)
    return () => window.clearInterval(timer)
  }, [chainRunning])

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
      message: '正在按每批 50 只分批更新报价，每批完成就保存…',
    })
    // 后台整批跑完才返回，没有逐批进度可读，页面只显示“进行中”，不按时间编造百分比
    try {
      const res = await api.streamCollectFullUniverse(market, 50, undefined, false)
      if (res.ok && res.data?.data) {
        const streamData = res.data.data
        setStreamResult(streamData)
        setBatchResult({
          total_requested: streamData.total_universe_tickers || streamData.total_tickers_collected,
          total_collected: streamData.total_tickers_collected,
          success_count: streamData.total_tickers_collected,
          failed_count: streamData.total_tickers_failed || 0,
          collected_at: new Date().toISOString(),
          market_session_note: `全市场更新完成：完成 ${streamData.successful_shards}/${streamData.total_shards} 批，保存 ${streamData.total_tickers_collected} 只股票的报价`,
          items: [],
        })
        const doneMsg = `已保存 ${formatNumber(streamData.total_tickers_collected)} 条报价`
        showToast({
          type: 'success',
          title: '全市场报价更新完成',
          message: res.data.message || doneMsg,
        })
        void loadData()
        onCollectionComplete?.()
      } else {
        showToast({
          type: 'error',
          title: '全市场报价没有全部更新',
          message: res.error?.message || '可以再点一次接着更新',
        })
      }
    } catch (err) {
      showToast({ type: 'error', title: '全市场报价更新没有完成', message: getErrorMessage(err) })
    } finally {
      setRunningBatchCollect(false)
      setRunningFullUniverse(false)
    }
  }

  const closeFullRunConfirm = useCallback(() => setConfirmFullRun(false), [])

  const handleBatchCollect = async () => {
    if (parsedTickerList.length === 0) {
      // 没填代码 = 采集整个名单，耗时长，先让用户确认
      setConfirmFullRun(true)
      return
    }
    setRunningBatchCollect(true)
    showToast({
      type: 'info',
      title: `启动指定行情报价同步 (${parsedTickerList.length} 只标的)`,
      message: '正在拉取最新报价，并核对报价是否过期…',
    })
    try {
      const res = await api.batchCollectQuotes(parsedTickerList, true)
      if (res.ok && res.data) {
        setBatchResult(res.data)
        showToast({
          type: 'success',
          title: `批量行情同步完成 (成功 ${res.data.success_count}/${res.data.total_requested})`,
          message: `时效状态: ${res.data.market_session_note || '已保存'}`,
        })
        void loadData()
        onCollectionComplete?.()
      } else {
        showToast({ type: 'error', title: '批量采集失败', message: res.error?.message || '服务端异常' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '采集网络异常', message: getErrorMessage(err) })
    } finally {
      setRunningBatchCollect(false)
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
    if (task.needs_ticker && !cleanTicker) {
      showToast({ type: 'warning', title: '请输入股票代码', message: `${task.name}需要填写股票代码` })
      return
    }
    setRunningTaskId(task.id)
    try {
      const res = await api.runTerminalTask(task.id, cleanTicker)
      if (res.ok) {
        showToast({
          type: 'success',
          title: `任务已提交: ${task.name || task.id}${cleanTicker ? ` (${cleanTicker})` : ''}`,
          message: '已排入后台，完成后这里会自动刷新。',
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

  const handleToggleSchedule = async (taskId: string, currentEnabled: boolean) => {
    try {
      const res = await api.scheduleTerminalTask(taskId, !currentEnabled)
      if (res.ok) {
        showToast({
          type: 'success',
          title: `${tasks.find((t) => t.id === taskId)?.name || '任务'}：定时已${!currentEnabled ? '开启' : '停用'}`,
          message: !currentEnabled ? '按排程自动执行' : '不再定时执行，仍可手动执行',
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
        showToast({ type: 'success', title: `状态更新成功: ${ticker}`, message: `财报补数状态已更新为：${REPLENISHMENT_STATUS_ZH[newStatus] ?? '已更新'}` })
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

  const fullRunCount =
    selectedFullUniverseMarket === 'ALL'
      ? usUniverseCount + jpUniverseCount
      : selectedFullUniverseMarket === 'US'
        ? usUniverseCount
        : jpUniverseCount
  const fullRunScope = { ALL: '美股和日股', US: '美股', JP: '日股' }[selectedFullUniverseMarket]
  const fullRunMessage = `没有填写股票代码，将采集${fullRunScope}的整个名单${
    fullRunCount > 0 ? `，约 ${formatNumber(fullRunCount)} 家` : '（名单家数还没有读到）'
  }，每批 50 只分批更新报价，耗时较长。确定开始吗？只想更新几只股票的话，请先在输入框里填写代码。`

  return (
    <div className="p-4 md:p-6 max-w-[1600px] mx-auto space-y-6">
      <ConfirmDialog
        open={confirmFullRun}
        title="采集整个名单？"
        message={fullRunMessage}
        confirmLabel="开始采集整个名单"
        onCancel={closeFullRunConfirm}
        onConfirm={() => {
          setConfirmFullRun(false)
          void handleFullUniverseCollect(selectedFullUniverseMarket)
        }}
      />
      <LoadErrorNotice
        message={collectionError}
        subject="采集中心"
        hasStaleData={overview !== null}
        onRetry={() => void loadData()}
      />
      <div className="ice-panel rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-black text-[var(--text-primary)] tracking-tight flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-sky-100/80 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-sky-500/30">
                <DatabaseIcon className="w-5 h-5" />
              </span>
              采集中心
            </h1>
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            行情、日线、官方财报、利率与消息的采集现状，以及各项后台任务的排程与执行记录。
          </p>
        </div>

        {/* 调度现状取自调度接口的真实状态，与首页任务条用同一句话 */}
        <div className="flex flex-wrap items-center gap-2.5 text-[13px]">
          <span className="text-[var(--text-secondary)]">{schedulerSummary(schedulerInfo)}</span>
          <button
            type="button"
            disabled={togglingAutomatic || !schedulerInfo?.automatic_available}
            title={schedulerInfo && !schedulerInfo.automatic_available ? '本服务以只手动执行的方式启动，不能打开自动调度' : undefined}
            onClick={() => void handleToggleAutomatic()}
            className="px-3 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-sky-400 text-[var(--text-secondary)] text-[13px] font-semibold cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {schedulerInfo?.automatic_enabled ? '关闭自动调度' : '打开自动调度'}
          </button>
        </div>
      </div>

      <TaskChainCard info={schedulerInfo} onChanged={() => void loadData()} onNavigateToLogsRun={onNavigateToLogsRun} />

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
                <span className={`text-xs px-1.5 py-0.2 rounded-full font-mono ${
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
              <span className={`text-xs px-1.5 py-0.2 rounded-full font-mono ${
                operationTab === 'filings_queue'
                  ? 'bg-white/20 text-white'
                  : 'bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300'
              }`}>
                {overview?.replenishment_queue?.total_pending ?? pendingReplenishment.length}
              </span>
            </button>
          </div>

          <div className="text-xs text-[var(--text-muted)] font-mono">
            {operationTab === 'quotes' && '数据分类：实时行情与收盘报价'}
            {operationTab === 'reconciliation' && '数据分类：重点研究股票自动更新，全市场近 250 个交易日日线归档'}
            {operationTab === 'filings_queue' && '数据分类：美国证监会与东京证券交易所的官方财报原文'}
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

      <TaskBoard
        info={schedulerInfo}
        runningTaskId={runningTaskId}
        onToggleSchedule={(taskId, enabled) => void handleToggleSchedule(taskId, enabled)}
        onRunTask={(task, ticker) => void handleRunTask(task, ticker)}
        onNavigateToLogsRun={onNavigateToLogsRun}
      />
    </div>
  )
}

export default CollectionTab
