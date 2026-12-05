import { useCallback, useEffect, useState } from 'react'
import type { DashboardSummaryData, MarketQuoteItem, MarketStatisticsData } from '../types/api'
import { api } from '../services/api'
import { getErrorMessage, showToast } from '../utils/toast'
import type { AnalyticsFilterPreset } from '../App'
import { TradingSessionBar } from './dashboard/TradingSessionBar'
import { WatchlistMonitorCard } from './dashboard/WatchlistMonitorCard'
import { MacroCompassCard } from './dashboard/MacroCompassCard'
import { MacroMultiAssetMatrixCard } from './dashboard/MacroMultiAssetMatrixCard'
import { MarketBreadthAndSectorsCard } from './dashboard/MarketBreadthAndSectorsCard'
import { SepaFunnelAndSentimentCard } from './dashboard/SepaFunnelAndSentimentCard'
import { SepaValueBreakoutBoard } from './dashboard/SepaValueBreakoutBoard'

interface DashboardTabProps {
  onNavigateTab: (tabId: string) => void
  onSelectEvent: (eventId: string) => void
  onSelectTicker?: (ticker: string) => void
  onNavigateAnalyticsPreset?: (preset: Omit<AnalyticsFilterPreset, 'version'>) => void
  refreshKey?: number
  watchlist?: string[]
  recentTickers?: string[]
  onToggleWatchlist?: (ticker: string) => void
}

const DEFAULT_MARKET_STATS: MarketStatisticsData = {
  advance_decline: {
    us: {
      advancers: 0,
      decliners: 0,
      unchanged: 0,
      total: 0,
      ad_ratio: 1.0,
      advancers_pct: 0,
      decliners_pct: 0,
      regime: '全市场数据载入中...',
      median_return_pct: '—',
    },
    jp: {
      advancers: 0,
      decliners: 0,
      unchanged: 0,
      total: 0,
      ad_ratio: 1.0,
      advancers_pct: 0,
      decliners_pct: 0,
      regime: '全市场数据载入中...',
      median_return_pct: '—',
    },
    histogram: [],
  },
  ma_penetration: {
    above_20d_pct: 0,
    above_50d_pct: 0,
    above_150d_pct: 0,
    above_200d_pct: 0,
    high_low: {
      new_52w_highs: 0,
      new_52w_lows: 0,
      net_expansion: 0,
      regime: '正在统计均线与高低点...',
    },
  },
  sectors: [],
  sepa_funnel: {
    total_screened: 0,
    stage_1_base_building: 0,
    stage_2_trend_aligned: 0,
    stage_3_near_high: 0,
    stage_4_vcp_candidates: 0,
    top_candidates: [],
  },
  capital_and_sentiment: {
    fear_greed_score: null,
    fear_greed_gauge: '暂无可靠来源',
    put_call_ratio: null,
    put_call_signal: '待接入期权/PCR数据源',
    institutional_net_inflow_str: '—',
    volume_expansion_ratio: null,
    volume_verdict: '待计算日线量能',
  },
}

const VALID_MACRO_TONES = new Set(['warning', 'accent', 'info', 'good'])

export function DashboardTab({
  onNavigateTab,
  onSelectEvent,
  onSelectTicker,
  onNavigateAnalyticsPreset,
  refreshKey,
  watchlist = [],
  recentTickers = [],
  onToggleWatchlist,
}: DashboardTabProps) {
  const [data, setData] = useState<DashboardSummaryData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [isExtractingNews, setIsExtractingNews] = useState(false)
  const [showDispatcher, setShowDispatcher] = useState(false)

  const applySummaryResponse = useCallback((res: Awaited<ReturnType<typeof api.getDashboardSummary>>) => {
    if (res.ok) {
      setData(res.data)
      setError(null)
    } else {
      setError(res.error?.message || '获取总览数据失败')
    }
  }, [])

  const loadData = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const res = await api.getDashboardSummary(signal)
        if (signal?.aborted) return
        applySummaryResponse(res)
      } catch (err) {
        if (!signal?.aborted) setError(getErrorMessage(err))
      } finally {
        if (!signal?.aborted) setLoading(false)
      }
    },
    [applySummaryResponse]
  )

  useEffect(() => {
    const controller = new AbortController()
    void api
      .getDashboardSummary(controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) applySummaryResponse(res)
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(getErrorMessage(err))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [applySummaryResponse, refreshKey])

  const handleExtractNews = async () => {
    if (isExtractingNews) return
    setIsExtractingNews(true)
    showToast({
      type: 'info',
      title: '官方资讯分时采集与AI提炼',
      message: '正在向后端发起新闻抓取与事件雷达因果提炼...',
    })

    try {
      const res = await api.runTerminalTask('OFFICIAL_NEWS')
      if (res.ok) {
        showToast({
          type: 'success',
          title: '官方资讯采集已完成',
          message: '新资讯已采集并由事件雷达引擎完成提炼入库。',
        })
        await loadData()
      } else {
        showToast({
          type: 'error',
          title: '提交采集失败',
          message: res.error?.message || '未能完成事件雷达脉冲采集',
        })
      }
    } catch (err) {
      showToast({
        type: 'error',
        title: '请求异常',
        message: getErrorMessage(err),
      })
    } finally {
      setIsExtractingNews(false)
    }
  }

  if (loading && !data) {
    return (
      <div className="p-8 flex items-center justify-center min-h-[400px]">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 border-3 border-sky-500 border-t-transparent rounded-full animate-spin" />
          <div className="text-sm text-[var(--text-muted)]">正在汇集全市场每日量化统计、板块天梯与宏观指标...</div>
        </div>
      </div>
    )
  }

  if (error && !data) {
    return (
      <div className="p-8 text-center text-[#d03b3b] bg-[#331114]/20 border border-[#d03b3b]/30 rounded-xl m-6">
        <p className="font-semibold">总览数据加载失败: {error}</p>
        <button
          type="button"
          onClick={() => {
            setLoading(true)
            void loadData()
          }}
          className="mt-3 px-4 py-1.5 bg-[#d03b3b] text-white text-xs rounded-lg hover:bg-[#b03030] cursor-pointer"
        >
          重新拉取
        </button>
      </div>
    )
  }

  const readiness = data?.readiness
  const stats: MarketStatisticsData = data?.market_statistics || DEFAULT_MARKET_STATS
  const backendBenchmarks = data?.benchmark_indices || data?.markets?.benchmark_indices || []
  const benchmarkIndices = backendBenchmarks.map((b) => ({
    ticker: b.ticker,
    nameZh: b.name_zh,
    desc: b.role,
    detail: b.detail,
    param_reflection: b.param_reflection,
    market: b.market,
    currency: b.currency,
    symbol: b.symbol,
    formatted_price: b.formatted_price,
    change: b.change,
    change_pct: b.change_pct,
    is_up: b.is_up,
    data_status: b.data_status,
    data_status_zh: b.data_status_zh,
    sparkline_data: b.sparkline_data,
    sparkline_dates: b.sparkline_dates,
    sparkline_basis: b.sparkline_basis,
    sparkline_period: b.sparkline_period,
    quote: {
      ticker: b.ticker,
      market: b.market,
      company_name: b.name_zh,
      currency: b.currency,
      price: b.price,
      raw_price: b.price,
      formatted_price: b.formatted_price,
      is_valid: b.price !== null && b.price > 0,
      data_status: b.data_status,
      timestamp_formatted: b.data_status_zh,
    } as MarketQuoteItem,
  }))

  const backendMacro = data?.macro_gauges || []
  const macroGauges = backendMacro.map((g) => ({
    id: g.id,
    nameZh: g.name_zh,
    value: g.display_value || g.value,
    role: g.role,
    status: g.status,
    status_code: g.status_code,
    tone: (VALID_MACRO_TONES.has(g.tone) ? g.tone : 'info') as 'warning' | 'accent' | 'info' | 'good',
    detail: g.detail,
    param_reflection: g.param_reflection,
    data_status: g.data_status,
    data_status_zh: g.data_status_zh,
  }))

  return (
    <div className="p-4 md:p-6 space-y-6 max-w-[1600px] mx-auto">
      <TradingSessionBar
        benchmarkDate={data?.trading_sessions?.benchmark_date || readiness?.latest_date_str}
        benchmarkNote={data?.trading_sessions?.benchmark_note}
        tradingSessions={data?.trading_sessions}
        schedulerInfo={data?.task_scheduler}
        showDispatcher={showDispatcher}
        onToggleDispatcher={() => setShowDispatcher((v) => !v)}
        onNavigateTab={onNavigateTab}
        onTaskCompleted={() => loadData()}
        onSelectTicker={onSelectTicker}
      />

      {/* 交易员多标的自选盯盘看盘台 */}
      <WatchlistMonitorCard
        watchlist={watchlist}
        recentTickers={recentTickers}
        refreshKey={refreshKey}
        onSelectTicker={onSelectTicker}
        onToggleWatchlist={onToggleWatchlist}
      />

      {/* 全市场 SEPA 突破与基本面低估共振优选榜 */}
      <SepaValueBreakoutBoard
        refreshKey={refreshKey}
        onSelectTicker={onSelectTicker}
        onNavigateAnalyticsPreset={onNavigateAnalyticsPreset}
      />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-8 space-y-5">
          <MacroCompassCard
            benchmarkDate={data?.trading_sessions?.benchmark_date || readiness?.latest_date_str}
            benchmarkNote={data?.trading_sessions?.benchmark_note}
            marketRegime={data?.market_regime}
            holisticSynthesis={data?.holistic_synthesis}
            benchmarkIndices={benchmarkIndices}
            macroGauges={macroGauges}
            usAD={stats.advance_decline.us}
            jpAD={stats.advance_decline.jp}
            ma={stats.ma_penetration}
            onNavigateTab={onNavigateTab}
            onSelectTicker={onSelectTicker}
          />

          <MacroMultiAssetMatrixCard
            items={data?.macro_multi_assets}
            onSelectTicker={onSelectTicker}
          />

          <MarketBreadthAndSectorsCard
            usAD={stats.advance_decline.us}
            jpAD={stats.advance_decline.jp}
            histogram={stats.advance_decline.histogram}
            distributionShape={stats.advance_decline.distribution_shape}
            sectors={stats.sectors}
            ma={stats.ma_penetration}
            onSelectTicker={onSelectTicker}
          />
        </div>

        <SepaFunnelAndSentimentCard
          funnel={stats.sepa_funnel}
          sentiment={stats.capital_and_sentiment}
          eventsSummary={data?.events_summary}
          isExtractingNews={isExtractingNews}
          onExtractNews={() => void handleExtractNews()}
          onSelectEvent={onSelectEvent}
          onNavigateTab={onNavigateTab}
          onSelectTicker={onSelectTicker}
          onNavigateAnalyticsPreset={onNavigateAnalyticsPreset}
        />
      </div>
    </div>
  )
}

export default DashboardTab
