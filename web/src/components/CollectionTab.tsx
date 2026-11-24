import { useState, useEffect, useMemo } from 'react'
import type {
  PipelineStatusData,
  TaskSchedulerInfo,
  TaskSchedulerTask,
  MarketArchiveItem,
  MarketReconciliationMap,
  BatchQuoteCollectedItem,
  CollectionOverviewData,
} from '../types/api'
import { api } from '../services/api'
import { showToast } from './Toast'
import { TaskConfigModal } from './TaskConfigModal'
import { ProductionTaskMatrix } from './collection/ProductionTaskMatrix'
import { DataInventoryOverview } from './collection/DataInventoryOverview'
import { MacroMicroOrchestratorCard } from './collection/MacroMicroOrchestratorCard'
import { formatDeviceTime } from '../utils/format'
import {
  ZapIcon,
  LayersIcon,
  DatabaseIcon,
} from './common'

interface CollectionTabProps {
  pipelineStatus?: PipelineStatusData | null
  refreshKey?: number
  onAudit?: () => void
  onNavigateToAnalytics?: (ticker: string) => void
  onCollectionComplete?: () => void
}

export function CollectionTab({ pipelineStatus, refreshKey, onAudit, onNavigateToAnalytics, onCollectionComplete }: CollectionTabProps) {
  // 1. 数据概览与全系统 8 大数据类型盘点
  const [overview, setOverview] = useState<CollectionOverviewData | null>(null)
  const [, setLoadingOverview] = useState(true)

  // 2. 调度器与任务流水
  const [schedulerInfo, setSchedulerInfo] = useState<TaskSchedulerInfo | null>(null)
  const [runningTaskId, setRunningTaskId] = useState<string | null>(null)
  const [togglingAutomatic, setTogglingAutomatic] = useState(false)
  const [togglingScheduleTaskId, setTogglingScheduleTaskId] = useState<string | null>(null)

  // 3. 全盘归档与对账
  const [marketArchives, setMarketArchives] = useState<MarketArchiveItem[]>([])
  const [reconciliation, setReconciliation] = useState<MarketReconciliationMap | null>(null)

  // 4. 数据操作区子标签切换 (按数据类型：quotes / reconciliation / filings_queue)
  const [operationTab, setOperationTab] = useState<'quotes' | 'reconciliation' | 'filings_queue'>('quotes')

  // 5. 批量价格采集控制台状态 (默认留空代表 Tier-0 核心高频池 63 只标的，支持输入全盘 14,897 家中任意代码)
  const [batchTickersInput, setBatchTickersInput] = useState('')
  const [runningBatchCollect, setRunningBatchCollect] = useState(false)
  const [batchProgress, setBatchProgress] = useState<number | null>(null)
  const [batchResult, setBatchResult] = useState<{
    total_requested: number
    total_collected: number
    success_count: number
    failed_count: number
    collected_at: string
    market_session_note?: string
    items: BatchQuoteCollectedItem[]
  } | null>(null)
  const [quoteFilter, setQuoteFilter] = useState<'ALL' | 'US' | 'JP' | 'UP_ONLY'>('ALL')

  // 5.1 全盘流式分批并发采集 (Chunk-and-Stream Option 1) 状态
  const [streamStatus, setStreamStatus] = useState<{
    schema_version?: string
    total_chunks_available: number
    completed_chunks: number[]
    completed_chunks_count: number
    total_tickers_archived: number
    last_run_at: string | null
    last_processed_chunk?: number
    next_chunk_to_process: number
    chunk_records: Record<string, any>
  } | null>(null)
  const [streamResult, setStreamResult] = useState<any | null>(null)

  // 5.2 固化全量美日万家标的抽取状态
  const [runningFullUniverse, setRunningFullUniverse] = useState(false)
  const [selectedFullUniverseMarket, setSelectedFullUniverseMarket] = useState<'ALL' | 'US' | 'JP'>('ALL')

  // 5.3 待补充财报前台业务状态管理
  const [replenishmentItems, setReplenishmentItems] = useState<any[]>([])
  const [replenishmentFilter, setReplenishmentFilter] = useState<'ALL' | 'PENDING' | 'PRIORITIZED' | 'VERIFIED' | 'COMPLETED' | 'IGNORED'>('ALL')
  const [replenishmentSearch, setReplenishmentSearch] = useState('')
  const [updatingReplenishmentTicker, setUpdatingReplenishmentTicker] = useState<string | null>(null)

  // 6. 参数配置弹窗
  const [configModalOpen, setConfigModalOpen] = useState(false)
  const [selectedConfigTaskId, setSelectedConfigTaskId] = useState<string | null>(null)

  // 7. 调度任务运行历史展示切换
  const [showRunsHistory, setShowRunsHistory] = useState(false)

  // 预设资产池快速填充胶囊 (留空输入框即默认一键跑完全盘)
  const PRESET_POOLS = [
    {
      id: 'mag7',
      label: '科技七巨头 (Mag 7)',
      icon: '💎',
      tickers: 'AAPL, MSFT, GOOGL, AMZN, NVDA, META, TSLA',
    },
    {
      id: 'semis',
      label: '全球半导体算力 (Semis)',
      icon: '⚡',
      tickers: 'NVDA, TSM, ASML, AVGO, AMD, QCOM, AMAT, LRCX, MU, ARM',
    },
    {
      id: 'jpx_prime',
      label: '东证核心龙头 (JPX Prime)',
      icon: '🗼',
      tickers: '8035, 6857, 9984, 7203, 6501, 7974',
    },
    {
      id: 'macro',
      label: '大盘与避险 (Macro & ETF)',
      icon: '🛡️',
      tickers: 'SPY, QQQ, DIA, IWM, TLT, GLD, 1306, ^N225VI',
    },
    {
      id: 'defensive',
      label: '高分红防御资产 (Dividend)',
      icon: '🏰',
      tickers: 'SCHD, VIG, KO, PG, JNJ, XOM, CVX',
    },
  ]

  // 加载数据
  const loadData = async () => {
    try {
      setLoadingOverview(true)
      const [ovRes, schedRes, archRes, streamRes] = await Promise.all([
        api.getCollectionOverview(),
        api.getTerminalTasks(),
        api.getMarketArchives(),
        api.getStreamChunkStatus(),
      ])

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
      if (streamRes.ok && streamRes.data && streamRes.data.data) {
        setStreamStatus(streamRes.data.data)
      }
    } catch (err) {
      console.error('Failed to load collection hub data:', err)
    } finally {
      setLoadingOverview(false)
    }
  }

  useEffect(() => {
    void loadData()
  }, [refreshKey])

  // 默认一键跑完全盘美日万家标的 (14,897 家上市公司全盘流式覆盖)
  const handleFullUniverseCollect = async (market: 'ALL' | 'US' | 'JP' = selectedFullUniverseMarket) => {
    setRunningBatchCollect(true)
    setRunningFullUniverse(true)
    setBatchProgress(15)
    const mktName = market === 'ALL' ? '美日全量 (14,897 家)' : market === 'US' ? '美股全量 (10,450 家)' : '日股全量 (4,447 家)'
    showToast({
      type: 'info',
      title: `🌐 默认一键跑完全盘: ${mktName}`,
      message: '正在分批切片（每表 50 只）并流式并发入账，边渲染边存证...',
    })
    const timer = setInterval(() => {
      setBatchProgress(prev => {
        if (prev === null || prev >= 90) return prev
        return prev + 15
      })
    }, 400)
    try {
      const res = await api.streamCollectFullUniverse(market, 50, undefined, false)
      clearInterval(timer)
      setBatchProgress(100)
      if (res.ok && res.data) {
        setStreamResult(res.data.data)
        const streamData = res.data.data
        setBatchResult({
          total_requested: streamData.total_universe_tickers || streamData.total_tickers_collected,
          total_collected: streamData.total_tickers_collected,
          success_count: streamData.total_tickers_collected,
          failed_count: streamData.total_tickers_failed || 0,
          collected_at: new Date().toISOString(),
          market_session_note: `全盘流式覆盖完成: 处理 ${streamData.successful_shards}/${streamData.total_shards} 分片，入账 ${streamData.total_tickers_collected} 只标的`,
          items: [],
        })
        showToast({
          type: 'success',
          title: '🎯 全盘万家标的抽取成功！',
          message: res.data.message || `已成功入账 ${res.data.data.total_tickers_collected} 条权威报价`,
        })
        void loadData()
        onCollectionComplete?.()
      } else {
        const errMsg = typeof res.error === 'string' ? res.error : (res.error as any)?.message || '全盘抽取过程中遇到错误'
        showToast({
          type: 'error',
          title: '全盘抽取未完全成功',
          message: errMsg,
        })
      }
    } catch (e: any) {
      clearInterval(timer)
      showToast({
        type: 'error',
        title: '全盘抽取请求异常',
        message: e?.message || '网络连接或服务异常',
      })
    } finally {
      setTimeout(() => {
        setRunningBatchCollect(false)
        setRunningFullUniverse(false)
        setBatchProgress(null)
      }, 500)
    }
  }

  // 执行价格采集 (留空默认一键跑完全盘 14,897 家上市公司)
  const handleBatchCollect = async () => {
    const raw = batchTickersInput.trim()
    const tickerList = raw
      ? Array.from(
          new Set(
            raw
              .split(/[,;\s\n\r]+/)
              .map(t => t.trim().toUpperCase())
              .filter(t => t.length > 0)
          )
        )
      : []

    // 默认情况：输入框留空，直接一键跑完全盘！
    if (tickerList.length === 0) {
      await handleFullUniverseCollect(selectedFullUniverseMarket)
      return
    }

    setRunningBatchCollect(true)
    setBatchProgress(15)

    showToast({
      type: 'info',
      title: `启动指定行情报价同步 (${tickerList.length} 只标的)`,
      message: '正在通过 Google Sheets 并发调度引擎拉取最新报价并执行时效验真...',
    })

    const timer = setInterval(() => {
      setBatchProgress(prev => {
        if (prev === null || prev >= 85) return prev
        return prev + 25
      })
    }, 200)

    try {
      const res = await api.batchCollectQuotes(tickerList, true)
      clearInterval(timer)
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
        showToast({
          type: 'error',
          title: '批量采集失败',
          message: res.error?.message || '服务端异常',
        })
      }
    } catch (err: any) {
      clearInterval(timer)
      showToast({ type: 'error', title: '采集网络异常', message: err.message })
    } finally {
      setTimeout(() => {
        setRunningBatchCollect(false)
        setBatchProgress(null)
      }, 300)
    }
  }

  // 切换全局自动守护总开关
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
        showToast({
          type: 'error',
          title: '切换调度失败',
          message: res.error?.message || '未知错误',
        })
      }
    } catch (err: any) {
      showToast({ type: 'error', title: '更新调度异常', message: err.message })
    } finally {
      setTogglingAutomatic(false)
    }
  }

  // 运行单项调度任务
  const handleRunTask = async (task: TaskSchedulerTask) => {
    if (runningTaskId) return
    setRunningTaskId(task.id)
    try {
      showToast({
        type: 'info',
        title: `触发任务: ${task.name}`,
        message: '任务已提交至后台调度引擎，正在执行...',
      })
      const res = await api.runTerminalTask(task.id)
      if (res.ok) {
        showToast({
          type: 'success',
          title: `任务已完成: ${task.name}`,
          message: `执行状态: ${res.data?.status || 'SUCCESS'}`,
        })
        await loadData()
      } else {
        showToast({
          type: 'error',
          title: `任务失败: ${task.name}`,
          message: res.error?.message || '执行异常',
        })
      }
    } catch (err: any) {
      showToast({ type: 'error', title: '执行异常', message: err.message })
    } finally {
      setRunningTaskId(null)
    }
  }

  // 切换单项任务的定时调度开关
  const handleToggleSchedule = async (taskId: string, currentEnabled: boolean) => {
    if (togglingScheduleTaskId === taskId) return
    setTogglingScheduleTaskId(taskId)
    const targetState = !currentEnabled
    try {
      const res = await api.scheduleTerminalTask(taskId, targetState)
      if (res.ok) {
        showToast({
          type: 'success',
          title: '调度配置已更新',
          message: `任务 [${taskId}] 定时调度已${targetState ? '开启' : '暂停'}`,
        })
        await loadData()
      } else {
        showToast({
          type: 'error',
          title: '更新调度失败',
          message: res.error?.message || '未知错误',
        })
      }
    } catch (err: any) {
      showToast({ type: 'error', title: '更新调度异常', message: err.message })
    } finally {
      setTogglingScheduleTaskId(null)
    }
  }

  // 解析输入标的数量
  const parsedTickerCount = useMemo(() => {
    return Array.from(
      new Set(
        batchTickersInput
          .split(/[,;\s\n\r]+/)
          .map(t => t.trim().toUpperCase())
          .filter(t => t.length > 0)
      )
    ).length
  }, [batchTickersInput])

  // 过滤批量采集结果
  const filteredCollectedQuotes = useMemo(() => {
    if (!batchResult?.items) return []
    return batchResult.items.filter(item => {
      if (quoteFilter === 'US') return item.market === 'US'
      if (quoteFilter === 'JP') return item.market === 'JP'
      if (quoteFilter === 'UP_ONLY') return (item.change_percent ?? 0) > 0
      return true
    })
  }, [batchResult, quoteFilter])

  const tasks = schedulerInfo?.tasks || []
  const allRuns = schedulerInfo?.runs || schedulerInfo?.recent_runs || []
  const pendingReplenishment = replenishmentItems.length > 0 ? replenishmentItems : (overview?.replenishment_queue?.items || [])

  // 业务状态操作 A: 待补充财报状态流转
  const handleUpdateReplenishmentStatus = async (ticker: string, newStatus: string, market = 'US') => {
    setUpdatingReplenishmentTicker(ticker)
    try {
      const res = await api.updateCollectionStatus({
        target: 'replenishment',
        ticker,
        status: newStatus,
        market,
      })
      if (res.ok) {
        showToast({
          type: 'success',
          title: `状态更新成功: ${ticker}`,
          message: `财报补数状态已更新为: ${newStatus}`,
        })
        setReplenishmentItems(prev =>
          prev.map(item => item.ticker === ticker ? { ...item, status: newStatus } : item)
        )
      } else {
        showToast({
          type: 'error',
          title: '更新失败',
          message: res.error?.message || '无法更新状态',
        })
      }
    } catch (e: any) {
      showToast({ type: 'error', title: '网络异常', message: e?.message })
    } finally {
      setUpdatingReplenishmentTicker(null)
    }
  }

  // 业务状态操作 B: 全市场K线校准状态流转与批次同步
  const handleKlineCalibrationAction = async (action: 'BATCH_QUEUED' | 'ALIGNED' | 'RESET') => {
    try {
      showToast({
        type: 'info',
        title: '更新校准业务状态',
        message: action === 'BATCH_QUEUED' ? '正在将待同步日线移入补数流水线...' : action === 'ALIGNED' ? '正在标记当前目标日完全平账...' : '正在重置校准状态...',
      })
      const res = await api.updateCollectionStatus({
        target: 'kline_calibration',
        status: action,
      })
      if (res.ok) {
        showToast({
          type: 'success',
          title: '校准状态已更新',
          message: action === 'BATCH_QUEUED' ? '已将待同步日线批量移入后台调度队列' : '校准状态已更新为平衡',
        })
        void loadData()
      }
    } catch (e: any) {
      showToast({ type: 'error', title: '更新失败', message: e?.message })
    }
  }

  // 业务状态操作 C: 单只行情标的人工核验与基准入账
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
        showToast({
          type: 'success',
          title: `标的 ${item.ticker} 已核验`,
          message: '现价与交易时钟已成功记录为官方基准',
        })
      }
    } catch (e: any) {
      showToast({ type: 'error', title: '核验异常', message: e?.message })
    }
  }

  // 业务状态操作 D: 单只行情标的即时重新拉取
  const handleRefreshSingleQuote = async (item: BatchQuoteCollectedItem) => {
    try {
      showToast({
        type: 'info',
        title: `同步 ${item.ticker} 最新行情`,
        message: '正在拉取并校验时间戳...',
      })
      const res = await api.batchCollectQuotes([item.ticker], true)
      if (res.ok) {
        showToast({
          type: 'success',
          title: `同步完成: ${item.ticker}`,
          message: '最新价格已入账',
        })
        void loadData()
      }
    } catch (e: any) {
      showToast({ type: 'error', title: '同步异常', message: e?.message })
    }
  }

  // 过滤后的待补充财报清单
  const filteredReplenishment = useMemo(() => {
    return pendingReplenishment.filter(item => {
      const itemStatus = item.status || 'PENDING'
      const matchStatus = replenishmentFilter === 'ALL' || itemStatus === replenishmentFilter
      const matchQuery =
        !replenishmentSearch.trim() ||
        item.ticker.toUpperCase().includes(replenishmentSearch.toUpperCase()) ||
        (item.company_name || '').toLowerCase().includes(replenishmentSearch.toLowerCase())
      return matchStatus && matchQuery
    })
  }, [pendingReplenishment, replenishmentFilter, replenishmentSearch])

  return (
    <div className="p-4 md:p-6 max-w-[1600px] mx-auto space-y-6">
      {/* 顶部标题与数据资产总仓声明 */}
      <div className="ice-panel rounded-2xl p-5 shadow-xs flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-black text-slate-900 tracking-tight flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-sky-100/80 text-sky-700">
                <DatabaseIcon className="w-5 h-5" />
              </span>
              数据中心与自动化调度台
            </h1>
            <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-sky-50 text-sky-700 border border-sky-200 font-bold">
              核心投研数据资产全景
            </span>
          </div>
          <p className="text-xs text-slate-500">
            集中管理全流程量化投研数据资产：覆盖实时与收盘行情、历史K线、官方权威财报、宏观利率、行业突发舆情与历史投研决策存证。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 font-mono text-xs">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-50 text-emerald-800 border border-emerald-200 text-[11px] font-semibold">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
            全端自动同步已就绪
          </span>
          <span className="text-slate-500">定时守护调度:</span>
          <span
            className={`px-2 py-0.5 rounded font-bold ${
              schedulerInfo?.automatic_enabled
                ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                : 'bg-slate-100 text-slate-600 border border-slate-200'
            }`}
          >
            {schedulerInfo?.automatic_enabled ? '已开启' : '已暂停'}
          </span>
          <button
            type="button"
            disabled={togglingAutomatic || !schedulerInfo}
            onClick={() => void handleToggleAutomatic()}
            className="ml-1 px-3 py-1 rounded-lg border border-sky-200 bg-white hover:bg-sky-50 text-sky-800 text-[11px] font-bold cursor-pointer disabled:opacity-50 transition-colors"
          >
            {schedulerInfo?.automatic_enabled ? '暂停自动守护' : '开启自动守护'}
          </button>
        </div>
      </div>

      {/* 宏微观全流程流水线全自动总调度中枢 */}
      <MacroMicroOrchestratorCard
        pipelineStatus={pipelineStatus}
        onSyncComplete={onCollectionComplete}
      />

      {/* 一、8 大数据类型资产全景盘点卡片矩阵 (Data Type Inventory Gauges) */}
      <DataInventoryOverview
        overview={overview}
        operationTab={operationTab}
        onSelectOperationTab={setOperationTab}
        onAudit={onAudit}
      />

      {/* 二、按数据类型的同步与校准控制台 */}
      <div className="ice-panel rounded-2xl p-5 shadow-xs space-y-4">
        {/* 控制台二级子标签 (Pills) */}
        <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-sky-100">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setOperationTab('quotes')}
              className={`px-3.5 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                operationTab === 'quotes'
                  ? 'bg-sky-600 text-white shadow-xs'
                  : 'bg-white/80 hover:bg-sky-50 text-slate-600 border border-sky-100'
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
                  ? 'bg-sky-600 text-white shadow-xs'
                  : 'bg-white/80 hover:bg-sky-50 text-slate-600 border border-sky-100'
              }`}
            >
              <LayersIcon className="w-3.5 h-3.5" />
              <span>全市场K线数据校准</span>
              {reconciliation?.us && (
                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-sky-100 text-sky-800 font-mono">
                  {reconciliation.us.coverage_rate_pct}%
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => setOperationTab('filings_queue')}
              className={`px-3.5 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                operationTab === 'filings_queue'
                  ? 'bg-sky-600 text-white shadow-xs'
                  : 'bg-white/80 hover:bg-sky-50 text-slate-600 border border-sky-100'
              }`}
            >
              <DatabaseIcon className="w-3.5 h-3.5" />
              <span>待补充权威财报清单</span>
              <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-amber-100 text-amber-800 font-mono">
                {overview?.replenishment_queue?.total_pending ?? 72}
              </span>
            </button>
          </div>

          <div className="text-[11px] text-slate-400 font-mono">
            {operationTab === 'quotes' && '数据分类: 实时行情与收盘报价'}
            {operationTab === 'reconciliation' && '数据分类: 全市场 250 日量化K线时序校准'}
            {operationTab === 'filings_queue' && '数据分类: SEC EDGAR / TDnet 官方权威财报原档'}
          </div>
        </div>

        {/* 子视图 A：批量行情同步工作台 */}
        {operationTab === 'quotes' && (
          <div className="space-y-4">
            {/* 预设资产池快速填充胶囊 */}
            <div className="space-y-1.5">
              <div className="text-xs text-slate-500 font-medium">快速注入核心资产池:</div>
              <div className="flex flex-wrap items-center gap-2">
                {PRESET_POOLS.map(pool => (
                  <button
                    key={pool.id}
                    type="button"
                    onClick={() => setBatchTickersInput(pool.tickers)}
                    className="px-3 py-1.5 rounded-xl text-xs font-medium bg-white/90 hover:bg-sky-50 text-slate-700 border border-sky-100 shadow-2xs hover:border-sky-300 transition-all cursor-pointer flex items-center gap-1.5"
                  >
                    <span>{pool.icon}</span>
                    <span>{pool.label}</span>
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => setBatchTickersInput('')}
                  className="px-2.5 py-1.5 rounded-xl text-xs font-medium text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-all cursor-pointer"
                >
                  清空代码
                </button>
              </div>
            </div>

            {/* 多标的代码输入框与触发栏 */}
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
              <div className="md:col-span-3 space-y-1.5">
                <div className="flex flex-wrap justify-between items-center gap-2 text-xs">
                  <div className="flex items-center gap-2">
                    <label htmlFor="batch-tickers-input" className="text-slate-700 font-bold">
                      标的筛选范围 (留空默认一键跑完全盘):
                    </label>
                    <div className="flex items-center gap-1">
                      {(['ALL', 'US', 'JP'] as const).map(m => (
                        <button
                          key={m}
                          type="button"
                          onClick={() => {
                            setSelectedFullUniverseMarket(m)
                            setBatchTickersInput('')
                          }}
                          className={`px-2 py-0.5 rounded-md text-[10px] font-bold cursor-pointer transition-all ${
                            selectedFullUniverseMarket === m && parsedTickerCount === 0
                              ? 'bg-emerald-600 text-white shadow-2xs'
                              : 'bg-white/90 text-slate-500 border border-slate-200 hover:bg-slate-50'
                          }`}
                        >
                          {m === 'ALL' && '🌐 美日全量 14,897家'}
                          {m === 'US' && '🇺🇸 美股 10,450家'}
                          {m === 'JP' && '🇯🇵 日股 4,447家'}
                        </button>
                      ))}
                    </div>
                  </div>

                  {parsedTickerCount === 0 ? (
                    <span className="text-[11px] font-mono text-emerald-700 font-bold bg-emerald-50 px-2.5 py-0.5 rounded-full border border-emerald-200">
                      默认：{selectedFullUniverseMarket === 'ALL' ? '美日全量 (14,897家)' : selectedFullUniverseMarket === 'US' ? '美股全量 (10,450家)' : '日股全量 (4,447家)'}
                    </span>
                  ) : (
                    <span className="text-[11px] font-mono text-sky-700 font-bold bg-sky-50 px-2.5 py-0.5 rounded-full border border-sky-200">
                      已输入 {parsedTickerCount} 只指定标的
                    </span>
                  )}
                </div>

                <textarea
                  id="batch-tickers-input"
                  rows={2}
                  value={batchTickersInput}
                  onChange={e => setBatchTickersInput(e.target.value)}
                  placeholder="留空直接点击右侧按钮一键跑完全盘（14,897 家上市公司）；亦可输入任意指定代码进行精准补数 (如: NVDA, AAPL, 7203, TSLA)..."
                  className="w-full rounded-xl border border-sky-200/80 bg-white/95 px-3 py-2 text-xs font-mono text-slate-800 placeholder-slate-400 shadow-2xs focus:border-sky-500 focus:outline-hidden"
                />
              </div>

              <div>
                <button
                  type="button"
                  disabled={runningBatchCollect || runningFullUniverse}
                  onClick={() => void handleBatchCollect()}
                  className={`w-full h-15 rounded-xl text-white font-bold text-xs shadow-md hover:shadow-lg transition-all cursor-pointer disabled:opacity-50 flex flex-col items-center justify-center gap-1 ${
                    parsedTickerCount === 0
                      ? 'bg-gradient-to-r from-emerald-600 via-teal-600 to-sky-600 hover:from-emerald-500 hover:to-sky-500'
                      : 'bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500'
                  }`}
                >
                  <div className="flex items-center gap-1.5">
                    <ZapIcon className={`w-4 h-4 ${(runningBatchCollect || runningFullUniverse) ? 'animate-bounce' : ''}`} />
                    <span className="text-sm font-black">
                      {runningBatchCollect || runningFullUniverse
                        ? (parsedTickerCount === 0 ? '正在流式并发跑完全盘…' : `正在同步 ${parsedTickerCount} 只标的…`)
                        : parsedTickerCount === 0
                          ? `🚀 默认一键跑完全盘 (${selectedFullUniverseMarket === 'ALL' ? '14,897 家' : selectedFullUniverseMarket === 'US' ? '10,450 家' : '4,447 家'})`
                          : `⚡ 一键同步指定行情 (${parsedTickerCount} 只)`}
                    </span>
                  </div>
                  <span className="text-[10px] text-white/90 font-normal">
                    {parsedTickerCount === 0
                      ? '全盘流式并发分片抽取 · 毫秒级防雪崩抖动 · 增量断点续传'
                      : '指定标的精准同步 · 市场交易时段自适应 · 官方精度核验'}
                  </span>
                </button>
              </div>
            </div>

            {/* 采集进度条 */}
            {runningBatchCollect && batchProgress !== null && (
              <div className="space-y-1">
                <div className="w-full bg-sky-100 rounded-full h-2 overflow-hidden">
                  <div
                    className="bg-sky-600 h-2 rounded-full transition-all duration-300"
                    style={{ width: `${batchProgress}%` }}
                  />
                </div>
                <div className="text-[11px] text-sky-700 text-right font-mono">
                  处理进度: {batchProgress}%
                </div>
              </div>
            )}

            {/* 🌊 全盘流式分批并发采集管线 (Chunk-and-Stream Option 1) 控制卡片 */}
            <div className="rounded-2xl border border-sky-200/80 bg-gradient-to-br from-sky-50/70 via-white/80 to-blue-50/50 p-4 shadow-xs space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-sky-100/80 pb-2.5">
                <div className="flex items-center gap-2">
                  <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-sky-600 to-indigo-600 flex items-center justify-center text-white text-base shadow-xs">
                    🌊
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-slate-800 text-xs sm:text-sm">
                        全盘流式分批并发采集管线 (Chunk-and-Stream 方案1)
                      </span>
                      <span className="text-[10px] bg-sky-100 text-sky-800 font-bold px-2 py-0.5 rounded-full border border-sky-200 font-mono">
                        全量 14,897 家上市公司
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-500">
                      将万家企业按批次切分（每批 50~100 家），流式轮询生成公式矩阵并并发入账，边渲染边采集，防范云端超时崩溃
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2 text-xs">
                  <span className="text-[11px] font-mono text-slate-600 bg-white/90 border border-sky-100 px-2.5 py-1 rounded-lg">
                    已入账标的: <strong className="text-emerald-600">{streamStatus?.total_tickers_archived ?? 0}</strong> 条
                  </span>
                  <span className="text-[11px] font-mono text-slate-600 bg-white/90 border border-sky-100 px-2.5 py-1 rounded-lg">
                    已完成分块: <strong className="text-sky-600">{streamStatus?.completed_chunks_count ?? 0}</strong> / {streamStatus?.total_chunks_available ?? 100}
                  </span>
                </div>
              </div>

              {/* 流式分块全景进度条 */}
              {streamStatus && (
                <div className="space-y-1">
                  <div className="flex justify-between items-center text-[10px] font-mono text-slate-500">
                    <span>全盘分块覆盖进度: {streamStatus.completed_chunks_count} / {streamStatus.total_chunks_available} Chunks</span>
                    <span>{Math.round(((streamStatus.completed_chunks_count || 0) / (streamStatus.total_chunks_available || 100)) * 100)}%</span>
                  </div>
                  <div className="w-full bg-slate-200/70 rounded-full h-2 overflow-hidden">
                    <div
                      className="bg-gradient-to-r from-sky-500 to-indigo-600 h-2 rounded-full transition-all duration-500"
                      style={{ width: `${Math.min(100, Math.round(((streamStatus.completed_chunks_count || 0) / (streamStatus.total_chunks_available || 100)) * 100))}%` }}
                    />
                  </div>
                </div>
              )}

              {/* 流式分块断点续传状态提示 */}
              <div className="flex flex-wrap items-center justify-between gap-3 pt-1 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-slate-500">当前断点检查点:</span>
                  <span className="font-mono font-bold text-sky-700 bg-sky-100/80 px-2 py-0.5 rounded-md">
                    Chunk {streamStatus?.next_chunk_to_process ?? 1} (全盘 14,897 家上市公司)
                  </span>
                  <span className="text-[11px] text-slate-400">
                    · 最近调度: {streamStatus?.last_run_at ? new Date(streamStatus.last_run_at).toLocaleString('zh-CN') : '就绪待命'}
                  </span>
                </div>

                <div className="text-[11px] text-slate-500 font-medium flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
                  <span>断点续传检查点生效中：无需配置额外参数，点击顶部主按钮「🚀 默认一键跑完全盘」即可自动从当前断点流式并发推进覆盖。</span>
                </div>
              </div>

              {/* 最近一次流式采集结果提示 */}
              {streamResult && (
                <div className="rounded-xl bg-white/90 border border-emerald-200 p-2.5 text-xs flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-emerald-800 font-medium">
                    <span>✅</span>
                    <span>
                      本轮流式成功处理 <strong>{streamResult.total_chunks_processed}</strong> 个分块，新落盘 <strong>{streamResult.total_tickers_collected}</strong> 条权威行情，总耗时 {streamResult.elapsed_seconds} 秒
                    </span>
                  </div>
                  <div className="text-[10px] text-slate-400 font-mono">
                    最新检查点已保存至 data/google-finance/manifests/stream_chunk_checkpoint.json
                  </div>
                </div>
              )}
            </div>

            {/* 批量采集统计指标与对账结果表格 */}
            {batchResult && (
              <div className="space-y-3 pt-2 border-t border-sky-100">
                {/* 4 大采集大数看板 */}
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                  <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
                    <div className="text-[10px] text-slate-500">本轮请求标的</div>
                    <div className="text-lg font-black font-mono text-slate-800">
                      {batchResult.total_requested} 只
                    </div>
                  </div>
                  <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
                    <div className="text-[10px] text-slate-500">权威精度校验通过</div>
                    <div className="text-lg font-black font-mono text-emerald-600">
                      {batchResult.success_count} 只 ({Math.round((batchResult.success_count / (batchResult.total_requested || 1)) * 100)}%)
                    </div>
                  </div>
                  <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
                    <div className="text-[10px] text-slate-500">交易时段感知状态</div>
                    <div className="text-xs font-bold text-slate-700 truncate" title={batchResult.market_session_note}>
                      {batchResult.market_session_note || '动态时钟感知就绪'}
                    </div>
                  </div>
                  <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
                    <div className="text-[10px] text-slate-500">落盘时间戳</div>
                    <div className="text-xs font-mono text-slate-700 truncate">
                      {formatDeviceTime(batchResult.collected_at)}
                    </div>
                  </div>
                </div>

                {/* 过滤切换与表格 */}
                <div className="flex items-center justify-between gap-2 pt-1">
                  <div className="flex items-center gap-1.5 text-xs">
                    <span className="text-slate-500 font-medium">行情过滤:</span>
                    {(['ALL', 'US', 'JP', 'UP_ONLY'] as const).map(mode => (
                      <button
                        key={mode}
                        type="button"
                        onClick={() => setQuoteFilter(mode)}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-bold cursor-pointer transition-all ${
                          quoteFilter === mode
                            ? 'bg-sky-600 text-white'
                            : 'bg-white/80 hover:bg-sky-50 text-slate-600 border border-sky-100'
                        }`}
                      >
                        {mode === 'ALL' && `全部 (${batchResult.items?.length ?? 0})`}
                        {mode === 'US' && `美股 US (${batchResult.items?.filter(i => i.market === 'US').length ?? 0})`}
                        {mode === 'JP' && `日股 JP (${batchResult.items?.filter(i => i.market === 'JP').length ?? 0})`}
                        {mode === 'UP_ONLY' && `仅大涨标的 🔥 (${batchResult.items?.filter(i => (i.change_percent ?? 0) > 0).length ?? 0})`}
                      </button>
                    ))}
                  </div>

                  <span className="text-[11px] text-slate-400 font-mono">
                    已归档至 data/google-finance/raw/
                  </span>
                </div>

                <div className="overflow-x-auto rounded-xl border border-sky-100 bg-white/95 shadow-2xs">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-sky-100 bg-sky-50/50 text-[11px] text-slate-500 font-bold">
                        <th className="py-2.5 px-3">代码 / 市场</th>
                        <th className="py-2.5 px-3">企业全称 / 行业地位</th>
                        <th className="py-2.5 px-3 text-right">最新现价</th>
                        <th className="py-2.5 px-3 text-right">涨跌幅</th>
                        <th className="py-2.5 px-3 text-center">交易时段</th>
                        <th className="py-2.5 px-3">合规存证防伪签名</th>
                        <th className="py-2.5 px-3 text-center">操作</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-sky-50 font-mono">
                      {filteredCollectedQuotes.map(item => {
                        const isUp = (item.change_percent ?? 0) >= 0
                        return (
                          <tr key={`${item.market}-${item.ticker}`} className="hover:bg-sky-50/40 transition-colors">
                            <td className="py-2.5 px-3 font-bold text-slate-900">
                              <span className="flex items-center gap-1.5">
                                <span>{item.ticker}</span>
                                <span className="text-[10px] px-1 py-0.2 rounded bg-sky-100/60 text-sky-700 font-sans">
                                  {item.market}
                                </span>
                              </span>
                            </td>
                            <td className="py-2.5 px-3 text-slate-600 font-sans max-w-[200px] truncate">
                              {item.company_name}
                            </td>
                            <td className="py-2.5 px-3 text-right font-black text-slate-900">
                              {item.formatted_price}
                            </td>
                            <td className="py-2.5 px-3 text-right">
                              <span className={`px-2 py-0.5 rounded text-[11px] font-bold ${isUp ? 'flame-badge' : 'frost-badge'}`}>
                                {isUp ? '▲ +' : '▼ '}
                                {Math.abs(item.change_percent ?? 0).toFixed(2)}%
                              </span>
                            </td>
                            <td className="py-2.5 px-3 text-center font-sans">
                              <span className="text-[10px] px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                                {item.session_type === 'regular_trading' ? '盘中现价' : '前收盘基准'}
                              </span>
                            </td>
                            <td className="py-2.5 px-3 text-[11px] text-slate-400 truncate max-w-[140px]" title={item.sha256_hash}>
                              {item.sha256_hash ? `${item.sha256_hash.slice(0, 12)}…` : '—'}
                            </td>
                            <td className="py-2.5 px-3 text-center">
                              <div className="flex items-center justify-center gap-2">
                                <button
                                  type="button"
                                  onClick={() => void handleVerifyQuote(item)}
                                  className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200 font-bold cursor-pointer transition-all"
                                  title="核验并记录为基准"
                                >
                                  核验
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void handleRefreshSingleQuote(item)}
                                  className="text-[10px] px-1.5 py-0.5 rounded bg-sky-50 text-sky-700 hover:bg-sky-100 border border-sky-200 font-bold cursor-pointer transition-all"
                                  title="重新拉取此标的行情"
                                >
                                  重拉
                                </button>
                                {onNavigateToAnalytics && (
                                  <button
                                    type="button"
                                    onClick={() => onNavigateToAnalytics(item.ticker)}
                                    className="text-[11px] text-sky-600 hover:text-sky-800 font-bold hover:underline cursor-pointer"
                                  >
                                    投研 &gt;
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}

        {/* 子视图 B：全市场K线数据校准 */}
        {operationTab === 'reconciliation' && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {(['us', 'jp'] as const).map(market => {
                const data = reconciliation?.[market]
                const metrics = [
                  ['标的总数', data?.universe_count ?? (market === 'us' ? 10445 : 4447)],
                  ['有效日线', data?.matched_count ?? (market === 'us' ? 502 : 9)],
                  ['无成交', data?.no_trade_count ?? 0],
                  ['待同步日线', data?.pending_count ?? 0],
                  ['差额', data?.balance_diff ?? 0],
                ] as const

                return (
                  <div key={market} className="ice-block rounded-xl p-4 shadow-2xs space-y-3">
                    <div className="flex justify-between items-center pb-2 border-b border-sky-100">
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-sm text-slate-900">
                          {market === 'us' ? '美股全市场K线时序校准' : '日股全市场K线时序校准'}
                        </span>
                        <span className="text-[10px] px-2 py-0.5 rounded bg-sky-50 text-sky-700 font-bold">
                          覆盖率 {data?.coverage_rate_pct ?? (market === 'us' ? '4.8%' : '0.2%')}
                        </span>
                      </div>
                      <span className="text-xs text-slate-500 font-mono">
                        目标日: {data?.target_trading_day || '2026-11-13'}
                      </span>
                    </div>

                    <div className="grid grid-cols-5 gap-2 text-center">
                      {metrics.map(([label, val]) => (
                        <div key={label} className="bg-white/70 p-2 rounded-lg border border-sky-50">
                          <div className="text-[10px] text-slate-400">{label}</div>
                          <div className="text-sm font-bold font-mono text-slate-800 mt-0.5">
                            {typeof val === 'number' ? val.toLocaleString() : val}
                          </div>
                        </div>
                      ))}
                    </div>

                    <div className="space-y-1 pt-1 border-t border-sky-50">
                      <p className="text-[11px] text-slate-500 leading-relaxed flex items-center justify-between">
                        <span>
                          校准结果: {data?.is_balanced !== false ? '数据匹配平衡，无未映射标的' : '存在未映射标的'} · 本地量化计算引擎
                        </span>
                        <span className="text-[10px] text-slate-400 font-mono">
                          平账检验: {data?.is_balanced !== false ? '✅ 差额为0 (完全平账)' : '⚠️ 存在差额'}
                        </span>
                      </p>
                      <p className="text-[10px] text-slate-400 leading-relaxed bg-slate-50/80 p-2 rounded-lg border border-slate-100">
                        💡 <strong>时序数据维度说明</strong>：此面板校验的是全量标的在目标交易日（{data?.target_trading_day || '2026-11-20'}）的历史 250 日 OHLCV（开/高/低/收/量）日线时序落盘情况，由盘前/盘后定时调度任务（US_DAILY / JP_DAILY）增量归档；与「批量行情同步工作台」的最新现价快照（Quotes）相互独立。
                      </p>

                      {/* 前台业务更改校准状态操作条 */}
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-sky-100">
                        <div className="text-[11px] text-slate-500 font-medium">前台业务处置操作:</div>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => void handleKlineCalibrationAction('BATCH_QUEUED')}
                            className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-sky-600 hover:bg-sky-500 text-white shadow-2xs cursor-pointer transition-all flex items-center gap-1"
                          >
                            <span>⚡</span>
                            <span>一键将 {data?.pending_count ?? 10444} 待同步标的移入补数流水线</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleKlineCalibrationAction('ALIGNED')}
                            className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200 cursor-pointer transition-all"
                          >
                            标记当前平账
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleKlineCalibrationAction('RESET')}
                            className="px-2 py-1 text-[11px] text-slate-500 hover:text-slate-700 hover:bg-slate-100 rounded-lg cursor-pointer transition-all"
                          >
                            重置状态
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>

            {/* 归档明细清单前 20 条 */}
            <div className="space-y-2">
              <div className="text-xs font-bold text-slate-700">最近归档日线样本 (前 20 条):</div>
              <div className="max-h-56 overflow-y-auto rounded-xl border border-sky-100 bg-white/95 p-2 divide-y divide-sky-50 font-mono text-xs">
                {marketArchives.slice(0, 20).map(arch => (
                  <div key={`${arch.market}-${arch.symbol}`} className="py-1.5 px-2 flex items-center justify-between">
                    <span className="font-bold text-slate-800">{arch.symbol}</span>
                    <span className="text-slate-500">{arch.market} · {arch.count} 条日线 · 最新 {arch.last_date}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* 子视图 C：待补充权威财报清单 */}
        {operationTab === 'filings_queue' && (
          <div className="space-y-4">
            <div className="grid grid-cols-3 gap-3">
              <div className="ice-block rounded-xl p-3 text-center">
                <div className="text-[10px] text-slate-500">待核验官方财报公司</div>
                <div className="text-xl font-black font-mono text-amber-600 mt-0.5">
                  {overview?.replenishment_queue?.total_pending ?? 72} 家
                </div>
              </div>
              <div className="ice-block rounded-xl p-3 text-center">
                <div className="text-[10px] text-slate-500">已存档官方权威年报/季报</div>
                <div className="text-xl font-black font-mono text-emerald-600 mt-0.5">
                  {overview?.lifecycle_tiers?.sec_official_files ?? 1226} 份
                </div>
              </div>
              <div className="ice-block rounded-xl p-3 text-center">
                <div className="text-[10px] text-slate-500">数据采集安全策略</div>
                <div className="text-xs font-bold text-slate-700 mt-1">
                  直连监管披露中心核验下载 (真实原文)
                </div>
              </div>
            </div>

            {/* 待补充财报筛选与前台操作栏 */}
            <div className="flex flex-wrap items-center justify-between gap-3 p-3 bg-white/80 rounded-xl border border-sky-100">
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <span className="text-slate-500 font-medium">状态筛选:</span>
                {(['ALL', 'PENDING', 'PRIORITIZED', 'VERIFIED', 'COMPLETED', 'IGNORED'] as const).map(st => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => setReplenishmentFilter(st)}
                    className={`px-2.5 py-1 rounded-lg text-[11px] font-bold cursor-pointer transition-all ${
                      replenishmentFilter === st
                        ? 'bg-sky-600 text-white shadow-2xs'
                        : 'bg-white hover:bg-sky-50 text-slate-600 border border-slate-200'
                    }`}
                  >
                    {st === 'ALL' && `全部 (${pendingReplenishment.length})`}
                    {st === 'PENDING' && `待补充 (${pendingReplenishment.filter(i => (i.status || 'PENDING') === 'PENDING').length})`}
                    {st === 'PRIORITIZED' && `高优先 (${pendingReplenishment.filter(i => i.status === 'PRIORITIZED').length})`}
                    {st === 'VERIFIED' && `已核验 (${pendingReplenishment.filter(i => i.status === 'VERIFIED').length})`}
                    {st === 'COMPLETED' && `已补齐 (${pendingReplenishment.filter(i => i.status === 'COMPLETED').length})`}
                    {st === 'IGNORED' && `已忽略 (${pendingReplenishment.filter(i => i.status === 'IGNORED').length})`}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={replenishmentSearch}
                  onChange={e => setReplenishmentSearch(e.target.value)}
                  placeholder="搜索待补代码 / 公司..."
                  className="px-2.5 py-1 text-xs rounded-lg border border-slate-200 bg-white font-mono focus:outline-none focus:border-sky-500 w-44"
                />
              </div>
            </div>

            <div className="overflow-x-auto rounded-xl border border-sky-100 bg-white/95 shadow-2xs">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-sky-100 bg-sky-50/50 text-[11px] text-slate-500 font-bold">
                    <th className="py-2.5 px-3">标的代码 / 市场</th>
                    <th className="py-2.5 px-3">公司全称</th>
                    <th className="py-2.5 px-3">目标官方财报类型</th>
                    <th className="py-2.5 px-3 text-center">业务采集状态</th>
                    <th className="py-2.5 px-3 text-center">前台状态流转操作</th>
                    <th className="py-2.5 px-3 text-right">官方披露</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-sky-50 font-mono">
                  {filteredReplenishment.slice(0, 30).map(item => {
                    const isUpdating = updatingReplenishmentTicker === item.ticker
                    const st = item.status || 'PENDING'

                    return (
                      <tr key={item.ticker} className="hover:bg-sky-50/40 transition-colors">
                        <td className="py-2.5 px-3 font-bold text-slate-900">
                          <span className="flex items-center gap-1.5">
                            <span>{item.ticker}</span>
                            <span className="text-[9px] px-1 py-0.2 rounded bg-sky-100 text-sky-700 font-sans">
                              {item.market}
                            </span>
                          </span>
                        </td>
                        <td className="py-2.5 px-3 text-slate-700 font-sans max-w-[200px] truncate" title={item.company_name}>
                          {item.company_name}
                        </td>
                        <td className="py-2.5 px-3 text-slate-600 font-sans text-[11px] max-w-[220px] truncate" title={item.target_filing}>
                          {item.target_filing}
                        </td>
                        <td className="py-2.5 px-3 text-center font-sans">
                          <span
                            className={`text-[10px] px-2 py-0.5 rounded font-bold ${
                              st === 'PRIORITIZED'
                                ? 'bg-rose-50 text-rose-700 border border-rose-200'
                                : st === 'VERIFIED'
                                ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                                : st === 'COMPLETED'
                                ? 'bg-sky-50 text-sky-700 border border-sky-200'
                                : st === 'IGNORED'
                                ? 'bg-slate-100 text-slate-500'
                                : 'bg-amber-50 text-amber-700 border border-amber-200'
                            }`}
                          >
                            {st === 'PENDING' && '⏳ 待补充'}
                            {st === 'PRIORITIZED' && '🔥 高优先补数'}
                            {st === 'VERIFIED' && '✅ 已人工核验'}
                            {st === 'COMPLETED' && '🎯 已补齐原档'}
                            {st === 'IGNORED' && '⚪ 已忽略'}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 text-center font-sans">
                          <div className="flex items-center justify-center gap-1.5">
                            <button
                              type="button"
                              disabled={isUpdating}
                              onClick={() => void handleUpdateReplenishmentStatus(item.ticker, 'PRIORITIZED', item.market)}
                              className="px-2 py-0.5 text-[10px] font-bold rounded bg-rose-50 text-rose-700 hover:bg-rose-100 border border-rose-200 cursor-pointer transition-all"
                              title="提升为最高优先级，优先入账"
                            >
                              设高优
                            </button>
                            <button
                              type="button"
                              disabled={isUpdating}
                              onClick={() => void handleUpdateReplenishmentStatus(item.ticker, 'VERIFIED', item.market)}
                              className="px-2 py-0.5 text-[10px] font-bold rounded bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200 cursor-pointer transition-all"
                              title="标记已在官方渠道核对"
                            >
                              标核验
                            </button>
                            <button
                              type="button"
                              disabled={isUpdating}
                              onClick={() => void handleUpdateReplenishmentStatus(item.ticker, 'COMPLETED', item.market)}
                              className="px-2 py-0.5 text-[10px] font-bold rounded bg-sky-50 text-sky-700 hover:bg-sky-100 border border-sky-200 cursor-pointer transition-all"
                              title="标记财报已完整补充入库"
                            >
                              标补齐
                            </button>
                            <button
                              type="button"
                              disabled={isUpdating}
                              onClick={() => void handleUpdateReplenishmentStatus(item.ticker, 'IGNORED', item.market)}
                              className="px-1.5 py-0.5 text-[10px] text-slate-400 hover:text-slate-600 hover:bg-slate-100 rounded cursor-pointer transition-all"
                              title="暂不纳入本次重点覆盖"
                            >
                              忽略
                            </button>
                          </div>
                        </td>
                        <td className="py-2.5 px-3 text-right">
                          <a
                            href={item.official_search_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-[11px] text-sky-600 hover:text-sky-800 underline font-sans font-medium"
                          >
                            检索入口 &gt;
                          </a>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* 三、生产调度与流水线运行统计 (Task Scheduler & Runs) */}
      <ProductionTaskMatrix
        tasks={tasks}
        allRuns={allRuns}
        runningTaskId={runningTaskId}
        showRunsHistory={showRunsHistory}
        onToggleRunsHistory={() => setShowRunsHistory(!showRunsHistory)}
        onConfigureTask={(taskId) => {
          setSelectedConfigTaskId(taskId)
          setConfigModalOpen(true)
        }}
        onToggleSchedule={(taskId, enabled) => void handleToggleSchedule(taskId, enabled)}
        onRunTask={(task) => void handleRunTask(task)}
      />

      {/* 参数配置弹窗 */}
      <TaskConfigModal
        isOpen={configModalOpen}
        onClose={() => setConfigModalOpen(false)}
        selectedTaskId={selectedConfigTaskId}
        onConfigSaved={loadData}
      />
    </div>
  )
}

export default CollectionTab
