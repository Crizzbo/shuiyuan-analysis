import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import type {
  AutomatedValuationData,
  CandidatesData,
  CompanyAnalysisData,
  ComprehensiveFinanceSuiteData,
} from '../types/api'
import { api } from '../services/api'
import { formatDeviceTime, toChinese } from '../utils/format'
import { getErrorMessage, showToast } from '../utils/toast'
import type { AnalyticsFilterPreset } from '../App'
import { BarChartIcon, CoinsIcon, ShieldCheckIcon, RocketIcon, ErrorBoundary } from './common'
import { CandidateListSidebar } from './analytics/CandidateListSidebar'
import { CompanyHeaderCard } from './analytics/CompanyHeaderCard'
import { IndustrySupplyChainCard } from './analytics/IndustrySupplyChainCard'
import { TradingKlineChartCard } from './analytics/TradingKlineChartCard'
import { TradeExecutionPlannerCard } from './analytics/TradeExecutionPlannerCard'
import { MultiAssetPenetrationCard } from './analytics/MultiAssetPenetrationCard'
import { DcfValuationCorridorCard } from './analytics/DcfValuationCorridorCard'
import { QuantMetricsSuiteCard } from './analytics/QuantMetricsSuiteCard'
import { MoatAndSupplyChainCard } from './analytics/MoatAndSupplyChainCard'
import { QuantitativeProbesCard } from './analytics/QuantitativeProbesCard'
import { EventImpactStreamCard } from './analytics/EventImpactStreamCard'
import { AnalyticsCompareModal } from './analytics/AnalyticsCompareModal'

interface AnalyticsTabProps {
  refreshKey?: number
  initialTicker?: string | null
  filterPreset?: AnalyticsFilterPreset | null
  watchlist?: string[]
  onToggleWatchlist?: (ticker: string) => void
  onTickerChanged?: (ticker: string) => void
  onSelectTicker?: (ticker: string) => void
  onSelectEvent?: (eventId: string) => void
  onOpenKnowledge?: (target?: { query?: string; category?: string; docPath?: string }) => void
}

export function AnalyticsTab({
  refreshKey,
  initialTicker,
  filterPreset,
  watchlist = [],
  onToggleWatchlist,
  onTickerChanged,
  onSelectTicker,
  onSelectEvent,
  onOpenKnowledge,
}: AnalyticsTabProps) {
  // 左侧标的资产池状态
  const [candidatesData, setCandidatesData] = useState<CandidatesData | null>(null)
  const [marketFilter, setMarketFilter] = useState<'ALL' | 'US' | 'JP'>('ALL')
  const [assetCategoryFilter, setAssetCategoryFilter] = useState<string>('ALL')
  const [sepaStageFilter, setSepaStageFilter] = useState<'ALL' | 'PIVOT_READY' | 'WATCHLIST' | 'STAGE2'>('ALL')
  const [filingsOnly, setFilingsOnly] = useState(false)
  const [valueOnly, setValueOnly] = useState(false)
  const [qYoyOnly, setQYoyOnly] = useState(false)
  const [watchlistOnly, setWatchlistOnly] = useState(false)
  const [maxBudgetJpy, setMaxBudgetJpy] = useState<number | null>(null)
  const [includeOddLot, setIncludeOddLot] = useState(false)
  const [sortBy, setSortBy] = useState<string>('sepa_pivot_near')
  const [selectedTicker, setSelectedTicker] = useState<string>(() => initialTicker || 'NVDA')
  const [searchQuery, setSearchQuery] = useState('')
  const [activeQuery, setActiveQuery] = useState('')
  const [searchTrigger, setSearchTrigger] = useState(0)
  const [currentPage, setCurrentPage] = useState(1)
  const [loadingCandidates, setLoadingCandidates] = useState(true)

  // 横向对比弹窗状态
  const [showCompareModal, setShowCompareModal] = useState(false)
  const [compareInputTicker, setCompareInputTicker] = useState('AAPL')
  const [compareData, setCompareData] = useState<CompanyAnalysisData | null>(null)
  const [loadingCompare, setLoadingCompare] = useState(false)

  // 右侧个股全息诊断与估值状态
  const [analysis, setAnalysis] = useState<CompanyAnalysisData | null>(null)
  const [loadingAnalysis, setLoadingAnalysis] = useState(true)
  const [analysisError, setAnalysisError] = useState<string | null>(null)

  // 标的量化金融模型矩阵
  const [suite24Data, setSuite24Data] = useState<ComprehensiveFinanceSuiteData | null>(null)
  const [loadingSuite24, setLoadingSuite24] = useState(false)

  // 敏感性情景微调状态
  const [showSensitivity, setShowSensitivity] = useState(false)
  const [customDiscountRate, setCustomDiscountRate] = useState<number>(9.5)
  const [baseLoadedDiscountRate, setBaseLoadedDiscountRate] = useState<number>(9.5)
  const [customTerminalGrowth, setCustomTerminalGrowth] = useState<number>(2.5)
  const [customGrowthRates, setCustomGrowthRates] = useState<string>('18, 14, 10')
  const [customBeta, setCustomBeta] = useState<number>(1.45)
  const [customRiskFreeRate, setCustomRiskFreeRate] = useState<number>(4.42)
  const [baseLoadedRfPct, setBaseLoadedRfPct] = useState<number>(4.42)
  const [tuning, setTuning] = useState(false)
  const [overrideValuation, setOverrideValuation] = useState<AutomatedValuationData | null>(null)
  const [recollectingTicker, setRecollectingTicker] = useState(false)
  const [showMobileSidebar, setShowMobileSidebar] = useState(false)

  const scrollToSection = (sectionId: string) => {
    const el = document.getElementById(sectionId)
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }

  const [prevPresetVer, setPrevPresetVer] = useState<number | undefined>(filterPreset?.version)
  if (filterPreset && filterPreset.version !== prevPresetVer) {
    setPrevPresetVer(filterPreset.version)
    if (filterPreset.market) setMarketFilter(filterPreset.market)
    if (filterPreset.assetCategory) setAssetCategoryFilter(filterPreset.assetCategory)
    if (filterPreset.sepaStage) setSepaStageFilter(filterPreset.sepaStage)
    if (typeof filterPreset.filingsOnly === 'boolean') setFilingsOnly(filterPreset.filingsOnly)
    if (typeof filterPreset.valueOnly === 'boolean') setValueOnly(filterPreset.valueOnly)
    if (typeof filterPreset.qYoyOnly === 'boolean') setQYoyOnly(filterPreset.qYoyOnly)
    if (typeof filterPreset.watchlistOnly === 'boolean') setWatchlistOnly(filterPreset.watchlistOnly)
    if (filterPreset.sortBy) setSortBy(filterPreset.sortBy)
    setCurrentPage(1)
  }

  const [prevInitialTicker, setPrevInitialTicker] = useState(initialTicker)
  if (initialTicker !== prevInitialTicker) {
    setPrevInitialTicker(initialTicker)
    if (initialTicker && initialTicker !== selectedTicker) {
      setSelectedTicker(initialTicker)
    }
  }
  const [prevLoadingTicker, setPrevLoadingTicker] = useState(selectedTicker)
  if (selectedTicker !== prevLoadingTicker) {
    setPrevLoadingTicker(selectedTicker)
    setAnalysis(null)
    setSuite24Data(null)
    setLoadingAnalysis(true)
    setLoadingSuite24(true)
    setAnalysisError(null)
  }

  const selectTickerAndNotify = useCallback(
    (tk: string) => {
      const clean = tk.trim().toUpperCase()
      if (!clean) return
      setSelectedTicker(clean)
      onTickerChanged?.(clean)
    },
    [onTickerChanged]
  )

  const stepCandidate = useCallback(
    (delta: -1 | 1) => {
      const list = candidatesData?.candidates || []
      if (list.length === 0) return
      const curIdx = list.findIndex((c) => c.ticker === selectedTicker)
      const nextIdx =
        curIdx < 0
          ? delta > 0
            ? 0
            : list.length - 1
          : (curIdx + delta + list.length) % list.length
      selectTickerAndNotify(list[nextIdx].ticker)
    },
    [candidatesData, selectedTicker, selectTickerAndNotify]
  )

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const tag = (e.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (e.key === '[') {
        e.preventDefault()
        stepCandidate(-1)
      } else if (e.key === ']') {
        e.preventDefault()
        stepCandidate(1)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [stepCandidate])

  const applyCandidatesResponse = useCallback(
    (res: Awaited<ReturnType<typeof api.getAnalyticsCandidates>>, page: number) => {
      if (res.ok) {
        setCandidatesData(res.data)
        setCurrentPage(res.data.page || page)
      }
    },
    []
  )

  // 1. 加载左侧标的池（支持分页、搜索、SEPA、自选与排序）
  const loadCandidates = useCallback(
    async (
      page = 1,
      market: 'ALL' | 'US' | 'JP' = 'ALL',
      query = '',
      category = 'ALL',
      signal?: AbortSignal
    ) => {
      try {
        const res = await api.getAnalyticsCandidates(market, 20, page, query, category, signal, {
          sepaStage: sepaStageFilter,
          filingsOnly,
          valueOnly,
          qYoyOnly,
          tickers: watchlistOnly ? watchlist : undefined,
          sortBy,
          maxBudgetJpy,
          includeOddLot,
        })
        if (!signal?.aborted) applyCandidatesResponse(res, page)
      } catch (err) {
        if (!signal?.aborted) {
          showToast({ type: 'error', title: '加载标的池失败', message: getErrorMessage(err) })
        }
      } finally {
        if (!signal?.aborted) setLoadingCandidates(false)
      }
    },
    [applyCandidatesResponse, sepaStageFilter, filingsOnly, valueOnly, qYoyOnly, watchlistOnly, watchlist, sortBy, maxBudgetJpy, includeOddLot]
  )

  const applyAnalysisResponse = useCallback((res: Awaited<ReturnType<typeof api.getCompanyAnalysis>>) => {
    if (res.ok) {
      setAnalysis(res.data)
      setAnalysisError(null)
      setOverrideValuation(null)
      setShowSensitivity(false)
      const autoVal = res.data.automated_valuation
      const baseFair = autoVal?.valuation_corridor?.base_fair_value
      if (autoVal && baseFair) {
        const rfPct = Number(((autoVal.underlying_facts?.risk_free_rate ?? 0.0442) * 100).toFixed(2))
        setCustomDiscountRate(baseFair.discount_rate_pct)
        setBaseLoadedDiscountRate(baseFair.discount_rate_pct)
        setCustomTerminalGrowth(baseFair.terminal_growth_pct)
        setCustomGrowthRates(baseFair.growth_rates_pct.join(', '))
        setCustomBeta(autoVal.capital_cost_wacc.beta)
        setCustomRiskFreeRate(rfPct)
        setBaseLoadedRfPct(rfPct)
      } else {
        const isJp = res.data.market === 'JP'
        const defRf = isJp ? 1.1 : 4.42
        setCustomRiskFreeRate(defRf)
        setBaseLoadedRfPct(defRf)
        setCustomTerminalGrowth(isJp ? 1.5 : 2.5)
        setCustomBeta(isJp ? 1.2 : 1.1)
        setCustomGrowthRates('10, 8, 5')
      }
    } else {
      setAnalysisError(res.error?.message || '获取标的深度研报失败')
    }
  }, [])

  // 2. 加载右侧个股深度全息研报
  const loadAnalysis = useCallback(
    async (ticker: string, signal?: AbortSignal) => {
      try {
        const res = await api.getCompanyAnalysis(ticker, signal)
        if (!signal?.aborted) applyAnalysisResponse(res)
      } catch (err) {
        if (!signal?.aborted) setAnalysisError(getErrorMessage(err))
      } finally {
        if (!signal?.aborted) setLoadingAnalysis(false)
      }
    },
    [applyAnalysisResponse]
  )

  // 3. 在任务调度中为指定股票发起全维度数据补采与平账核验
  const handleRecollectStock = async (tickerToRun: string) => {
    const symbol = tickerToRun.trim().toUpperCase()
    if (!symbol || recollectingTicker) return
    setRecollectingTicker(true)
    showToast({
      type: 'info',
      title: `在任务调度中更新标的 [${symbol}] 数据`,
      message: '正在拉取最新报价、核验官方三表底稿、重算均线并刷新 DCF 估值走廊...',
    })
    try {
      const res = await api.runTerminalTask('STOCK_DOSSIER_COLLECT', symbol)
      if (res.ok) {
        showToast({
          type: 'success',
          title: `[${symbol}] 全量数据更新完成`,
          message: '官方三表已平账，内在价值走廊已根据最新财报数据重算完成。',
        })
        setSelectedTicker(symbol)
        setLoadingAnalysis(true)
        await loadAnalysis(symbol)
        await loadCandidates(currentPage, marketFilter, activeQuery, assetCategoryFilter)
      } else {
        showToast({
          type: 'error',
          title: '更新数据失败',
          message: res.error?.message || '调度器未能完成该标的数据采集',
        })
      }
    } catch (err) {
      showToast({
        type: 'error',
        title: '请求异常',
        message: getErrorMessage(err),
      })
    } finally {
      setRecollectingTicker(false)
    }
  }

  // 4. 加载量化金融模型全息计算套件
  const loadSuite24 = useCallback(async (ticker: string, signal?: AbortSignal) => {
    try {
      const res = await api.getFinanceModels(ticker, signal)
      if (signal?.aborted) return
      if (res.ok) {
        setSuite24Data(res.data)
      } else {
        setSuite24Data(null)
      }
    } catch {
      if (!signal?.aborted) setSuite24Data(null)
    } finally {
      if (!signal?.aborted) setLoadingSuite24(false)
    }
  }, [])

  // 市场过滤器切换（状态变化由下方 useEffect 自动触发单次带 AbortController 的请求）
  const handleMarketChange = (m: 'ALL' | 'US' | 'JP') => {
    setMarketFilter(m)
    setCurrentPage(1)
  }

  // 资产类别过滤器切换
  const handleAssetCategoryChange = (cat: string) => {
    setAssetCategoryFilter(cat)
    setCurrentPage(1)
  }

  // 搜索提交
  const handleSearchSubmit = (e: FormEvent) => {
    e.preventDefault()
    const trimmed = searchQuery.trim()
    setActiveQuery(trimmed)
    setCurrentPage(1)
    setSearchTrigger((v) => v + 1)
  }

  // 清除搜索
  const handleClearSearch = () => {
    setSearchQuery('')
    setActiveQuery('')
    setCurrentPage(1)
    setSearchTrigger((v) => v + 1)
  }

  // 分页切换
  const handlePageChange = (page: number) => {
    setCurrentPage(page)
  }

  // 应用敏感性微调或指定无风险利率试算
  const handleApplySensitivity = async (e: FormEvent, overrideRfPct?: number) => {
    e.preventDefault()
    if (!selectedTicker) return
    setTuning(true)
    try {
      const parsedGrowths = customGrowthRates
        .split(/[,，\s]+/)
        .map(x => Number(x.trim()) / 100)
        .filter(x => Number.isFinite(x))

      const rfToSend = overrideRfPct ?? (Math.abs(customRiskFreeRate - baseLoadedRfPct) > 0.001 ? customRiskFreeRate : undefined)
      const waccChanged = Math.abs(customDiscountRate - baseLoadedDiscountRate) > 0.001
      const res = await api.calculateAutoValuation(selectedTicker, {
        discount_rate: waccChanged ? customDiscountRate / 100 : undefined,
        terminal_growth: customTerminalGrowth / 100,
        growth_rates: parsedGrowths.length ? parsedGrowths : undefined,
        beta: customBeta,
        risk_free_rate: rfToSend !== undefined ? rfToSend / 100 : undefined,
      })
      if (res.ok) {
        setOverrideValuation(res.data)
        const baseFair = res.data.valuation_corridor?.base_fair_value
        if (baseFair) {
          setCustomDiscountRate(baseFair.discount_rate_pct)
          setBaseLoadedDiscountRate(baseFair.discount_rate_pct)
        }
      } else {
        showToast({ type: 'error', title: '估值参数试算未通过', message: res.error?.message || '请检查参数有效性' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '敏感性试算请求失败', message: getErrorMessage(err) })
    } finally {
      setTuning(false)
    }
  }

  // 恢复官方基准
  const handleResetSensitivity = () => {
    setOverrideValuation(null)
    const autoVal = analysis?.automated_valuation
    const baseFair = autoVal?.valuation_corridor?.base_fair_value
    if (autoVal && baseFair) {
      const rfPct = Number(((autoVal.underlying_facts?.risk_free_rate ?? 0.0442) * 100).toFixed(2))
      setCustomDiscountRate(baseFair.discount_rate_pct)
      setBaseLoadedDiscountRate(baseFair.discount_rate_pct)
      setCustomTerminalGrowth(baseFair.terminal_growth_pct)
      setCustomGrowthRates(baseFair.growth_rates_pct.join(', '))
      setCustomBeta(autoVal.capital_cost_wacc.beta)
      setCustomRiskFreeRate(rfPct)
      setBaseLoadedRfPct(rfPct)
    }
  }

  // 加载横向对比标的
  const handleRunCompare = async (e?: FormEvent) => {
    if (e) e.preventDefault()
    const target = compareInputTicker.trim().toUpperCase()
    if (!target) return
    setLoadingCompare(true)
    try {
      const res = await api.getCompanyAnalysis(target)
      if (res.ok) {
        setCompareData(res.data)
      } else {
        showToast({ type: 'error', title: '对比标的获取失败', message: res.error?.message || target })
      }
    } catch (err) {
      showToast({ type: 'error', title: '对比请求异常', message: getErrorMessage(err) })
    } finally {
      setLoadingCompare(false)
    }
  }

  // 导出 Markdown 买方投研备忘录
  const handleExportMemo = () => {
    if (!analysis) return
    const val = activeValuation
    const corr = val?.valuation_corridor
    const generatedAt = quote?.timestamp_iso || quote?.timestamp_formatted || '实时生成'
    const mdLines = [
      `# ${analysis.ticker} (${analysis.company_name}) 买方深度投研备忘录`,
      `- **数据基准时效**: ${generatedAt}`,
      `- **当前报价**: ${sym}${curPrice.toFixed(2)} (${toChinese(quote?.session_type) || '待同步'})`,
      `- **所属市场与行业**: ${analysis.market} · ${indProf?.sector_name_zh || '—'} / ${indProf?.industry_name_zh || '—'}`,
      ``,
      `## 1. 多阶段 DCF 估值走廊与资本成本`,
      corr ? `- **中性公允价值**: ${sym}${corr.base_fair_value.value_per_share.toFixed(2)} (保守底线 ${sym}${corr.conservative_floor.value_per_share.toFixed(2)} / 乐观靶心 ${sym}${corr.optimistic_target.value_per_share.toFixed(2)})` : `- **状态**: ${analysis.automated_valuation_issue || '未启用 DCF 估值'}`,
      val?.capital_cost_wacc ? `- **WACC 综合折现率**: ${val.capital_cost_wacc.wacc_pct}% (Ke ${val.capital_cost_wacc.cost_of_equity_pct}% · Beta ${val.capital_cost_wacc.beta})` : '',
      corr?.valuation_verdict ? `- **核心定性结论**: ${corr.valuation_verdict}` : '',
      ``,
      `## 2. 商业护城河与产业链结构`,
      `- **商业模式**: ${analysis.ai_qualitative_analysis?.business_model || '—'}`,
      `- **核心驱动与胜负手**: ${analysis.ai_qualitative_analysis?.winner_factor || '—'}`,
      `- **核心催化**: ${(analysis.ai_qualitative_analysis?.catalysts || []).join('；') || '—'}`,
      `- **Kill Switch 风险**: ${(analysis.ai_qualitative_analysis?.kill_switch_risks || []).join('；') || '—'}`,
    ].filter((x) => x !== undefined).join('\n')

    const blob = new Blob([mdLines], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${analysis.ticker}_research_memo.md`
    a.click()
    URL.revokeObjectURL(url)
    showToast({ type: 'success', title: '备忘录导出成功', message: `已保存 ${analysis.ticker}_research_memo.md` })
  }

  useEffect(() => {
    const controller = new AbortController()
    void api
      .getAnalyticsCandidates(marketFilter, 20, currentPage, activeQuery, assetCategoryFilter, controller.signal, {
        sepaStage: sepaStageFilter,
        filingsOnly,
        valueOnly,
        qYoyOnly,
        tickers: watchlistOnly ? watchlist : undefined,
        sortBy,
        maxBudgetJpy,
        includeOddLot,
      })
      .then((res) => {
        if (!controller.signal.aborted) applyCandidatesResponse(res, currentPage)
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          showToast({ type: 'error', title: '加载标的池失败', message: getErrorMessage(err) })
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingCandidates(false)
      })
    return () => controller.abort()
  }, [applyCandidatesResponse, currentPage, marketFilter, activeQuery, assetCategoryFilter, sepaStageFilter, filingsOnly, valueOnly, qYoyOnly, watchlistOnly, watchlist, sortBy, maxBudgetJpy, includeOddLot, searchTrigger, refreshKey])

  useEffect(() => {
    if (!selectedTicker) return
    const controller = new AbortController()
    const isInitialLoad = !analysis || analysis.ticker !== selectedTicker
    if (isInitialLoad) {
      setLoadingAnalysis(true)
      setLoadingSuite24(true)
    }
    void api
      .getCompanyAnalysis(selectedTicker, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          applyAnalysisResponse(res)
          setLoadingAnalysis(false)
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setAnalysisError(getErrorMessage(err))
          setLoadingAnalysis(false)
        }
      })
    void api
      .getFinanceModels(selectedTicker, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          if (res.ok) setSuite24Data(res.data)
          setLoadingSuite24(false)
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadingSuite24(false)
      })
    return () => controller.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedTicker, refreshKey, applyAnalysisResponse])

  // 当前有效估值模型与指标派生
  const activeValuation = overrideValuation || analysis?.automated_valuation
  const curPrice = activeValuation?.current_price ?? analysis?.quote.price ?? 0
  const sym = activeValuation?.currency_symbol ?? (analysis?.market === 'JP' ? '¥' : '$')
  const wacc = activeValuation?.capital_cost_wacc
  const ratios = activeValuation?.profitability_ratios
  const probes = analysis?.quantitative_probes
  const indProf = analysis?.industry_profile
  const quote = analysis?.quote

  return (
    <div className="p-4 md:p-6 max-w-[1600px] mx-auto space-y-5">
      {/* 顶部「冰与火」主题个股投研指挥横幅 */}
      <div className="ice-panel rounded-2xl p-5 shadow-xs flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start sm:items-center gap-3.5 min-w-0">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-[#0284c7] via-[#0369a1] to-[#082f49] border border-[#38bdf8]/40 flex items-center justify-center text-white shadow-xs shrink-0">
            <BarChartIcon className="w-5 h-5 text-sky-200" />
          </div>
          <div className="space-y-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-black text-[var(--text-primary)] tracking-tight">
                标的深度投研与估值模型台
              </h1>
              <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-bold font-mono">
                全量 {(candidatesData?.universe_total ?? candidatesData?.total ?? 0).toLocaleString()} 标的
              </span>
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              官方财报三表平账核验 · 多阶段自由现金流折现 (DCF) · 25 项买方级定量风险与护城河透视
            </p>
          </div>
        </div>
        <div className="text-[11px] text-[var(--text-muted)] font-mono flex flex-wrap items-center gap-2.5">
          <span
            className={`font-semibold flex items-center gap-1.5 px-2.5 py-1 rounded-full border ${
              analysis?.is_tradable_entity === false
                ? 'text-amber-700 dark:text-amber-300 bg-amber-50/90 dark:bg-amber-950/60 border-amber-200 dark:border-amber-800'
                : probes?.financial_audit?.balance_sheet_balanced === true
                  ? 'text-emerald-700 dark:text-emerald-300 bg-emerald-50/90 dark:bg-emerald-950/60 border-emerald-200 dark:border-emerald-800'
                  : 'text-sky-700 dark:text-sky-300 bg-sky-50/90 dark:bg-sky-950/60 border-sky-200/80 dark:border-sky-800'
            }`}
          >
            <span className="w-2 h-2 rounded-full bg-sky-500 animate-pulse" />
            <span>
              {analysis?.is_tradable_entity === false
                ? '宏观实体隔离'
                : probes?.financial_audit?.balance_sheet_balanced === true
                  ? '三表平账通过'
                  : probes?.financial_audit?.has_audited_statement
                    ? '财报已核对'
                    : '三表待归档'}
            </span>
          </span>
          <span>·</span>
          <span>{activeValuation ? '多情景DCF走廊就绪' : '多资产诊断视图'}</span>
          <span>·</span>
          <span>{toChinese(quote?.session_type) || '等待实时同步'}</span>
        </div>
      </div>

      {/* 移动端/窄视口快速折叠标的池指示条 */}
      <div className="lg:hidden ice-panel rounded-xl p-2.5 flex items-center justify-between shadow-2xs">
        <div className="flex items-center gap-2 text-xs font-semibold text-[var(--text-primary)]">
          <span className="w-2 h-2 rounded-full bg-sky-500" />
          <span>当前标的: <span className="font-mono font-bold text-sky-700 dark:text-sky-300">{selectedTicker || '未选择'}</span></span>
          {analysis?.company_name && (
            <span className="text-[11px] text-[var(--text-muted)] truncate max-w-[130px] sm:max-w-xs">
              · {analysis.company_name}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => setShowMobileSidebar(prev => !prev)}
          className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)] border border-sky-200/80 dark:border-sky-800 text-sky-700 dark:text-sky-300 hover:bg-sky-50 dark:hover:bg-slate-800 cursor-pointer transition-all flex items-center gap-1 shrink-0"
        >
          <span>{showMobileSidebar ? '收起标的池 ✕' : `切换标的 (${(candidatesData?.total ?? candidatesData?.universe_total ?? 0).toLocaleString()}家) ▼`}</span>
        </button>
      </div>

      {/* 左右分栏核心工作区 */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* 左侧：标的资产全量索引与检索栏 */}
        <div className={`${showMobileSidebar ? 'block' : 'hidden'} lg:block lg:col-span-4 xl:col-span-3`}>
          <CandidateListSidebar
            candidatesData={candidatesData}
            marketFilter={marketFilter}
            assetCategoryFilter={assetCategoryFilter}
            sepaStageFilter={sepaStageFilter}
            filingsOnly={filingsOnly}
            valueOnly={valueOnly}
            qYoyOnly={qYoyOnly}
            watchlistOnly={watchlistOnly}
            maxBudgetJpy={maxBudgetJpy}
            includeOddLot={includeOddLot}
            sortBy={sortBy}
            watchlist={watchlist}
            selectedTicker={selectedTicker}
            searchQuery={searchQuery}
            currentPage={currentPage}
            loadingCandidates={loadingCandidates}
            recollectingTicker={recollectingTicker}
            onMarketChange={handleMarketChange}
            onAssetCategoryChange={handleAssetCategoryChange}
            onSepaStageChange={(st) => {
              setSepaStageFilter(st)
              setCurrentPage(1)
            }}
            onToggleFilingsOnly={() => {
              setFilingsOnly((p) => !p)
              setCurrentPage(1)
            }}
            onToggleValueOnly={() => {
              setValueOnly((p) => !p)
              setCurrentPage(1)
            }}
            onToggleQYoyOnly={() => {
              setQYoyOnly((p) => !p)
              setCurrentPage(1)
            }}
            onToggleWatchlistOnly={() => {
              setWatchlistOnly((p) => !p)
              setCurrentPage(1)
            }}
            onMaxBudgetChange={(budget) => {
              setMaxBudgetJpy(budget)
              if (budget && (sortBy === 'default' || sortBy === 'sepa_pivot_near')) setSortBy('affordable_vcp')
              setCurrentPage(1)
            }}
            onToggleOddLot={() => {
              setIncludeOddLot((p) => !p)
              setCurrentPage(1)
            }}
            onSortByChange={(sb) => {
              setSortBy(sb)
              setCurrentPage(1)
            }}
            onToggleWatchlist={(tk) => onToggleWatchlist?.(tk)}
            onSearchChange={setSearchQuery}
            onSearchSubmit={handleSearchSubmit}
            onClearSearch={handleClearSearch}
            onSelectTicker={(tk) => {
              selectTickerAndNotify(tk)
              setShowMobileSidebar(false)
            }}
            onPageChange={handlePageChange}
            onRecollectStock={handleRecollectStock}
          />
        </div>

        {/* 右侧：个股深度研究与多模型估值主工作台 */}
        <div className="lg:col-span-8 xl:col-span-9 space-y-5">
          {/* 顶层标的工作台导航与快捷锚点栏 */}
          <div className="ice-panel flex flex-wrap items-center justify-between gap-3 p-2.5 rounded-xl shadow-xs sticky top-[49px] z-30">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-[var(--text-muted)] font-medium mr-1">工作台导航:</span>
              <button
                type="button"
                onClick={() => scrollToSection('sec-header')}
                className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)]/90 hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-sky-200/70 dark:border-sky-800/60 cursor-pointer transition-all flex items-center"
              >
                <span>标的概览</span>
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('sec-industry')}
                className="px-2.5 py-1 rounded-lg text-xs font-bold bg-indigo-50/90 dark:bg-indigo-950/60 hover:bg-indigo-100 dark:hover:bg-slate-800 text-indigo-800 dark:text-indigo-200 border border-indigo-200/80 dark:border-indigo-800 cursor-pointer transition-all flex items-center"
              >
                <span>产业链与同业</span>
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('sec-moat')}
                className="px-2.5 py-1 rounded-lg text-xs font-bold bg-emerald-50/90 dark:bg-emerald-950/50 hover:bg-emerald-100 dark:hover:bg-slate-800 text-emerald-800 dark:text-emerald-200 border border-emerald-200/80 dark:border-emerald-800 cursor-pointer transition-all flex items-center"
              >
                <span>商业与护城河</span>
              </button>
              {analysis?.multi_asset_profile && (
                <button
                  type="button"
                  onClick={() => scrollToSection('sec-multi-asset')}
                  className="px-2.5 py-1 rounded-lg text-xs font-bold bg-amber-50 dark:bg-amber-950/60 hover:bg-amber-100 text-amber-800 dark:text-amber-300 border border-amber-300/80 dark:border-amber-800 cursor-pointer transition-all flex items-center gap-1.5 shadow-2xs"
                >
                  {analysis.asset_category === 'Broad_Or_Sector_ETF' ? (
                    <BarChartIcon className="w-3.5 h-3.5" />
                  ) : analysis.asset_category === 'Gold_And_Commodity' ? (
                    <CoinsIcon className="w-3.5 h-3.5" />
                  ) : analysis.asset_category === 'Dividend_And_Defensive' ? (
                    <ShieldCheckIcon className="w-3.5 h-3.5" />
                  ) : (
                    <RocketIcon className="w-3.5 h-3.5" />
                  )}
                  <span>
                    {analysis.asset_category === 'Broad_Or_Sector_ETF'
                      ? 'ETF穿透分析'
                      : analysis.asset_category === 'Gold_And_Commodity'
                      ? '黄金与实际利率'
                      : analysis.asset_category === 'Dividend_And_Defensive'
                      ? '红利安全造血'
                      : '多资产专有通道'}
                  </span>
                </button>
              )}
              <button
                type="button"
                onClick={() => scrollToSection('sec-dcf')}
                className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)]/90 hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-sky-200/70 dark:border-sky-800/60 cursor-pointer transition-all flex items-center"
              >
                <span>多阶段DCF估值</span>
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('sec-kline')}
                className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)]/90 hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-sky-200/70 dark:border-sky-800/60 cursor-pointer transition-all flex items-center"
              >
                <span>K线看盘</span>
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('sec-trade-plan')}
                className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)]/90 hover:bg-rose-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] hover:text-rose-700 dark:hover:text-rose-300 border border-rose-200/70 dark:border-rose-800/60 cursor-pointer transition-all flex items-center"
              >
                <span>交易风控</span>
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('sec-models-25')}
                className="px-2.5 py-1 rounded-lg text-xs font-bold bg-sky-50/90 dark:bg-sky-950/60 hover:bg-sky-100 dark:hover:bg-sky-900/70 text-sky-900 dark:text-sky-200 border border-sky-200 dark:border-sky-800 cursor-pointer transition-all flex items-center gap-1.5 shadow-2xs"
              >
                <span>25项量化指标</span>
                <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-gradient-to-r from-sky-600 to-blue-600 text-white font-mono">
                  {suite24Data?.total_models ? `${suite24Data.total_models}项` : '25项'}
                </span>
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('sec-probes')}
                className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)]/90 hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-sky-200/70 dark:border-sky-800/60 cursor-pointer transition-all flex items-center"
              >
                <span>财务结构与风险诊断</span>
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('sec-radar')}
                className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)]/90 hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-sky-200/70 dark:border-sky-800/60 cursor-pointer transition-all flex items-center"
              >
                <span>关联舆情雷达</span>
              </button>
            </div>

            <div className="flex items-center gap-2 text-xs text-[var(--text-muted)] font-mono">
              <div className="flex items-center gap-1 mr-1">
                <button
                  type="button"
                  onClick={() => stepCandidate(-1)}
                  title="上一只候选标的 (快捷键 [ )"
                  className="px-1.5 py-0.5 rounded border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-sky-400 hover:text-sky-600 cursor-pointer transition-colors"
                >
                  ◀
                </button>
                <button
                  type="button"
                  onClick={() => stepCandidate(1)}
                  title="下一只候选标的 (快捷键 ] )"
                  className="px-1.5 py-0.5 rounded border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-sky-400 hover:text-sky-600 cursor-pointer transition-colors"
                >
                  ▶
                </button>
              </div>
              <span>当前标的:</span>
              <span className="font-bold text-sky-700 dark:text-sky-300 px-2 py-0.5 rounded bg-sky-50/80 dark:bg-sky-950/60 border border-sky-200 dark:border-sky-800">
                {selectedTicker}
              </span>
              <span>·</span>
              <span>{formatDeviceTime(suite24Data?.as_of || analysis?.quote?.timestamp_iso || analysis?.quote?.timestamp_formatted || '')}</span>
            </div>
          </div>

          {loadingAnalysis ? (
            <div className="ice-panel p-16 text-center text-xs text-[var(--text-muted)] rounded-2xl space-y-3">
              <div className="w-8 h-8 border-3 border-sky-500 border-t-transparent rounded-full animate-spin mx-auto" />
              <div className="text-sm font-semibold text-[var(--text-primary)]">
                正在调取官方财报并计算多阶段现金流折现 (DCF) 内在价值…
              </div>
              <p className="text-xs text-[var(--text-secondary)]">
                核验官方财务报表勾稽平衡、提取企业自由现金流并测算公允价值区间
              </p>
            </div>
          ) : analysisError ? (
            <div className="p-8 text-center text-rose-700 dark:text-rose-300 bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 rounded-2xl space-y-3">
              <div className="text-sm font-bold">获取标的深度研报失败</div>
              <p className="text-xs opacity-90">{analysisError}</p>
              <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => loadAnalysis(selectedTicker)}
                  className="px-3 py-1.5 rounded-lg bg-[var(--bg-card)] text-[var(--text-primary)] border border-[var(--border-color)] text-xs font-medium cursor-pointer"
                >
                  重新加载
                </button>
                <button
                  type="button"
                  disabled={recollectingTicker}
                  onClick={() => void handleRecollectStock(selectedTicker)}
                  className="px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white text-xs font-semibold cursor-pointer disabled:opacity-50 transition-all flex items-center gap-1.5 shadow-xs"
                >
                  {recollectingTicker ? (
                    <>
                      <div className="w-3 h-3 border-2 border-white border-t-transparent rounded-full animate-spin" />
                      <span>正在调度拉取中...</span>
                    </>
                  ) : (
                    <>
                      <span>在任务调度中拉取 [{selectedTicker}] 全量数据</span>
                    </>
                  )}
                </button>
              </div>
            </div>
          ) : analysis ? (
            <>
              {/* 1. 标的概览标头卡片 */}
              <CompanyHeaderCard
                analysis={analysis}
                probes={probes}
                indProf={indProf}
                quote={quote}
                wacc={wacc}
                ratios={ratios}
                curPrice={curPrice}
                sym={sym}
                activeValuation={activeValuation}
                suite24Data={suite24Data}
                recollectingTicker={recollectingTicker}
                onRecollectStock={handleRecollectStock}
                isWatched={watchlist.includes(analysis.ticker)}
                onToggleWatchlist={onToggleWatchlist}
                onOpenCompare={() => {
                  setCompareInputTicker(analysis.ticker === 'NVDA' ? 'AMD' : 'NVDA')
                  setShowCompareModal(true)
                  void handleRunCompare()
                }}
                onExportMemo={handleExportMemo}
                onOpenKnowledge={onOpenKnowledge}
              />

              {/* 1.1 产业链结构、行业经济基准与同赛道竞对全景 (基本面研究首位) */}
              <IndustrySupplyChainCard
                ticker={analysis.ticker}
                indProf={indProf}
                peers={analysis.industry_peers}
                knowledgeContext={analysis.knowledge_context}
                isNonCorporate={analysis.asset_category === 'Broad_Or_Sector_ETF' || analysis.asset_category === 'Gold_And_Commodity'}
                onSelectTicker={(tk) => selectTickerAndNotify(tk)}
                onOpenKnowledge={onOpenKnowledge}
              />

              {/* 1.2 公司商业模式、营收结构、五大护城河与上下游穿透 */}
              <MoatAndSupplyChainCard
                aiQual={analysis.ai_qualitative_analysis}
                knowledgeContext={analysis.knowledge_context}
                onOpenKnowledge={onOpenKnowledge}
              />

              {/* 1.3 买方多资产差异化穿透深度分析卡片 (ETF/黄金) */}
              <MultiAssetPenetrationCard
                profile={analysis.multi_asset_profile}
                ticker={selectedTicker}
                companyName={analysis.company_name}
                hasFinancials={Boolean(probes?.financial_audit?.has_audited_statement)}
                onSelectTicker={(tk) => selectTickerAndNotify(tk)}
              />

              {/* 2. 自动带入数据多阶段 DCF / 剩余收益内在价值走廊 */}
              <DcfValuationCorridorCard
                activeValuation={activeValuation}
                analysis={analysis}
                curPrice={curPrice}
                sym={sym}
                customDiscountRate={customDiscountRate}
                customTerminalGrowth={customTerminalGrowth}
                customGrowthRates={customGrowthRates}
                customBeta={customBeta}
                customRiskFreeRate={customRiskFreeRate}
                tuning={tuning}
                showSensitivity={showSensitivity}
                setShowSensitivity={setShowSensitivity}
                setCustomDiscountRate={setCustomDiscountRate}
                setCustomTerminalGrowth={setCustomTerminalGrowth}
                setCustomGrowthRates={setCustomGrowthRates}
                setCustomBeta={setCustomBeta}
                setCustomRiskFreeRate={setCustomRiskFreeRate}
                onApplySensitivity={handleApplySensitivity}
                onResetSensitivity={handleResetSensitivity}
              />

              {/* 3. 技术走势与 SEPA 买点风控台 (ErrorBoundary 隔离) */}
              <ErrorBoundary name="看盘主图与交易风控台">
                <TradingKlineChartCard
                  ticker={analysis.ticker}
                  market={analysis.market}
                  sym={sym}
                  ohlcvProbe={probes?.timing_and_ohlcv_probe}
                  executionPlan={analysis.trading_execution_plan}
                  traderContext={analysis.trader_position_context}
                />

                <TradeExecutionPlannerCard
                  ticker={analysis.ticker}
                  market={analysis.market}
                  sym={sym}
                  plan={analysis.trading_execution_plan}
                  valuation={activeValuation}
                  onPositionRecorded={() => setSearchTrigger((n) => n + 1)}
                />
              </ErrorBoundary>

              {/* 4. 核心金融量化指标体系 */}
              <QuantMetricsSuiteCard
                suite24Data={suite24Data}
                analysis={analysis}
                loadingSuite24={loadingSuite24}
                selectedTicker={selectedTicker}
                onReloadSuite24={loadSuite24}
                onOpenKnowledge={onOpenKnowledge}
              />

              {/* 5. 定量诊断探针 */}
              <QuantitativeProbesCard
                probes={probes}
                assetCategory={analysis.asset_category}
              />

              {/* 6. 关联突发舆情与业务分部因果冲击 */}
              <EventImpactStreamCard
                eventsAnalysis={analysis.events_analysis}
                onSelectTicker={(tk) => (onSelectTicker ? onSelectTicker(tk) : selectTickerAndNotify(tk))}
                onSelectEvent={onSelectEvent}
              />
            </>
          ) : null}
        </div>
      </div>

      {/* 横向双标的对比弹窗 */}
      {showCompareModal && analysis && (
        <AnalyticsCompareModal
          analysis={analysis}
          activeValuation={activeValuation}
          compareData={compareData}
          compareInputTicker={compareInputTicker}
          loadingCompare={loadingCompare}
          sym={sym}
          curPrice={curPrice}
          onChangeCompareTicker={setCompareInputTicker}
          onSubmitCompare={handleRunCompare}
          onClose={() => setShowCompareModal(false)}
        />
      )}
    </div>
  )
}

export default AnalyticsTab
