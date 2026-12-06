import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import type { AnalyticsFilterPreset } from '../App'
import { api } from '../services/api'
import type {
  AutomatedValuationData,
  CandidatesData,
  CompanyAnalysisData,
  ComprehensiveFinanceSuiteData,
} from '../types/api'
import { getErrorMessage, showToast } from '../utils/toast'

interface UseCompanyAnalyticsOptions {
  refreshKey?: number
  initialTicker?: string | null
  filterPreset?: AnalyticsFilterPreset | null
  watchlist: string[]
  onTickerChanged?: (ticker: string) => void
}

export function useCompanyAnalytics({
  refreshKey,
  initialTicker,
  filterPreset,
  watchlist,
  onTickerChanged,
}: UseCompanyAnalyticsOptions) {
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

  const [showCompareModal, setShowCompareModal] = useState(false)
  const [compareInputTicker, setCompareInputTicker] = useState('AAPL')
  const [compareData, setCompareData] = useState<CompanyAnalysisData | null>(null)
  const [loadingCompare, setLoadingCompare] = useState(false)

  const [analysis, setAnalysis] = useState<CompanyAnalysisData | null>(null)
  const [loadingAnalysis, setLoadingAnalysis] = useState(true)
  const [analysisError, setAnalysisError] = useState<string | null>(null)
  const [suite24Data, setSuite24Data] = useState<ComprehensiveFinanceSuiteData | null>(null)
  const [loadingSuite24, setLoadingSuite24] = useState(false)

  const [showSensitivity, setShowSensitivity] = useState(false)
  const [customDiscountRate, setCustomDiscountRate] = useState<number>(9.5)
  const [baseLoadedDiscountRate, setBaseLoadedDiscountRate] = useState<number>(9.5)
  const [customTerminalGrowth, setCustomTerminalGrowth] = useState<number>(2.5)
  const [customGrowthRates, setCustomGrowthRates] = useState<string>('18, 14, 10, 8, 6')
  const [customBeta, setCustomBeta] = useState<number>(1.45)
  const [customRiskFreeRate, setCustomRiskFreeRate] = useState<number>(4.42)
  const [baseLoadedRfPct, setBaseLoadedRfPct] = useState<number>(4.42)
  const [tuning, setTuning] = useState(false)
  const [overrideValuation, setOverrideValuation] = useState<AutomatedValuationData | null>(null)
  // 正在调估值（打开了敏感性面板或已有自定义估值）时，后台推送引起的刷新只更新数据，不动输入与自定义结果
  const customizingRef = useRef(false)
  useEffect(() => {
    customizingRef.current = Boolean(overrideValuation) || showSensitivity
  }, [overrideValuation, showSensitivity])
  const [recollectingTicker, setRecollectingTicker] = useState(false)

  const syncValuationInputs = useCallback((data: CompanyAnalysisData | null) => {
    const autoVal = data?.automated_valuation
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
      return
    }
    if (data) {
      const isJp = data.market === 'JP'
      const defRf = isJp ? 1.1 : 4.42
      setCustomRiskFreeRate(defRf)
      setBaseLoadedRfPct(defRf)
      setCustomTerminalGrowth(isJp ? 1.5 : 2.5)
      setCustomBeta(isJp ? 1.2 : 1.1)
      setCustomGrowthRates('10, 8, 6, 5, 4')
    }
  }, [])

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
        curIdx < 0 ? (delta > 0 ? 0 : list.length - 1) : (curIdx + delta + list.length) % list.length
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

  const loadCandidates = useCallback(
    async (page = currentPage, signal?: AbortSignal) => {
      try {
        const res = await api.getAnalyticsCandidates(marketFilter, 20, page, activeQuery, assetCategoryFilter, signal, {
          sepaStage: sepaStageFilter,
          filingsOnly,
          valueOnly,
          qYoyOnly,
          tickers: watchlistOnly ? watchlist : undefined,
          sortBy,
          maxBudgetJpy,
          includeOddLot,
        })
        if (!signal?.aborted && res.ok) {
          setCandidatesData(res.data)
          setCurrentPage(res.data.page || page)
        }
      } catch (err) {
        if (!signal?.aborted) {
          showToast({ type: 'error', title: '加载标的池失败', message: getErrorMessage(err) })
        }
      } finally {
        if (!signal?.aborted) setLoadingCandidates(false)
      }
    },
    [currentPage, marketFilter, activeQuery, assetCategoryFilter, sepaStageFilter, filingsOnly, valueOnly, qYoyOnly, watchlistOnly, watchlist, sortBy, maxBudgetJpy, includeOddLot]
  )

  const applyAnalysisResponse = useCallback(
    (res: Awaited<ReturnType<typeof api.getCompanyAnalysis>>, background = false) => {
      if (res.ok) {
        setAnalysis(res.data)
        setAnalysisError(null)
        if (background && customizingRef.current) return
        setOverrideValuation(null)
        setShowSensitivity(false)
        syncValuationInputs(res.data)
      } else {
        setAnalysisError(res.error?.message || '获取标的深度研报失败')
      }
    },
    [syncValuationInputs]
  )

  const loadAnalysis = useCallback(
    async (ticker: string, signal?: AbortSignal, background = false) => {
      try {
        const res = await api.getCompanyAnalysis(ticker, signal)
        if (!signal?.aborted) applyAnalysisResponse(res, background)
      } catch (err) {
        if (!signal?.aborted) setAnalysisError(getErrorMessage(err))
      } finally {
        if (!signal?.aborted) setLoadingAnalysis(false)
      }
    },
    [applyAnalysisResponse]
  )

  const loadSuite24 = useCallback(async (ticker: string, signal?: AbortSignal) => {
    try {
      const res = await api.getFinanceModels(ticker, signal)
      if (!signal?.aborted) setSuite24Data(res.ok ? res.data : null)
    } catch {
      if (!signal?.aborted) setSuite24Data(null)
    } finally {
      if (!signal?.aborted) setLoadingSuite24(false)
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void loadCandidates(currentPage, controller.signal)
    return () => controller.abort()
  }, [loadCandidates, currentPage, searchTrigger, refreshKey])

  // 同一标的、刷新计数变了 = 后台推送引起的刷新；换标的或首次加载按完整加载处理
  const lastLoadRef = useRef<{ ticker: string; refreshKey?: number } | null>(null)
  useEffect(() => {
    if (!selectedTicker) return
    const controller = new AbortController()
    const last = lastLoadRef.current
    const background = last?.ticker === selectedTicker && last.refreshKey !== refreshKey
    lastLoadRef.current = { ticker: selectedTicker, refreshKey }
    void loadAnalysis(selectedTicker, controller.signal, background)
    void loadSuite24(selectedTicker, controller.signal)
    return () => controller.abort()
  }, [selectedTicker, refreshKey, loadAnalysis, loadSuite24])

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
      if (res.ok && res.data.run_id) {
        const run = await api.waitForTerminalTask(res.data.run_id)
        if (run.status !== 'SUCCESS') {
          showToast({
            type: run.status === 'FAILED' ? 'error' : 'warning',
            title: `[${symbol}] 数据更新状态 ${run.status}`,
            message: run.result?.message || '请查看任务记录',
          })
          return
        }
        showToast({
          type: 'success',
          title: `[${symbol}] 数据更新任务完成`,
          message: run.result?.message || '已刷新该标的的分析结果。',
        })
        setSelectedTicker(symbol)
        setLoadingAnalysis(true)
        await Promise.all([loadAnalysis(symbol), loadCandidates(currentPage)])
      } else {
        showToast({
          type: 'error',
          title: '更新数据失败',
          message: res.error?.message || '调度器未能完成该标的数据采集',
        })
      }
    } catch (err) {
      showToast({ type: 'error', title: '请求异常', message: getErrorMessage(err) })
    } finally {
      setRecollectingTicker(false)
    }
  }

  const handleApplySensitivity = async (e: FormEvent, overrideRfPct?: number) => {
    e.preventDefault()
    if (!selectedTicker) return
    setTuning(true)
    try {
      const parsedGrowths = customGrowthRates
        .split(/[,，\s]+/)
        .map((x) => Number(x.trim()) / 100)
        .filter((x) => Number.isFinite(x))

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

  const handleResetSensitivity = () => {
    setOverrideValuation(null)
    syncValuationInputs(analysis)
  }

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

  return {
    candidatesData,
    marketFilter,
    assetCategoryFilter,
    sepaStageFilter,
    filingsOnly,
    valueOnly,
    qYoyOnly,
    watchlistOnly,
    maxBudgetJpy,
    includeOddLot,
    sortBy,
    selectedTicker,
    searchQuery,
    currentPage,
    loadingCandidates,
    showCompareModal,
    compareInputTicker,
    compareData,
    loadingCompare,
    analysis,
    loadingAnalysis,
    analysisError,
    suite24Data,
    loadingSuite24,
    showSensitivity,
    customDiscountRate,
    customTerminalGrowth,
    customGrowthRates,
    customBeta,
    customRiskFreeRate,
    tuning,
    overrideValuation,
    recollectingTicker,
    setMarketFilter: (m: 'ALL' | 'US' | 'JP') => {
      setMarketFilter(m)
      setCurrentPage(1)
    },
    setAssetCategoryFilter: (cat: string) => {
      setAssetCategoryFilter(cat)
      setCurrentPage(1)
    },
    setSepaStageFilter: (st: 'ALL' | 'PIVOT_READY' | 'WATCHLIST' | 'STAGE2') => {
      setSepaStageFilter(st)
      setCurrentPage(1)
    },
    toggleFilingsOnly: () => {
      setFilingsOnly((p) => !p)
      setCurrentPage(1)
    },
    toggleValueOnly: () => {
      setValueOnly((p) => !p)
      setCurrentPage(1)
    },
    toggleQYoyOnly: () => {
      setQYoyOnly((p) => !p)
      setCurrentPage(1)
    },
    toggleWatchlistOnly: () => {
      setWatchlistOnly((p) => !p)
      setCurrentPage(1)
    },
    updateMaxBudgetJpy: (budget: number | null) => {
      setMaxBudgetJpy(budget)
      if (budget && (sortBy === 'default' || sortBy === 'sepa_pivot_near')) setSortBy('affordable_vcp')
      setCurrentPage(1)
    },
    toggleOddLot: () => {
      setIncludeOddLot((p) => !p)
      setCurrentPage(1)
    },
    updateSortBy: (sb: string) => {
      setSortBy(sb)
      setCurrentPage(1)
    },
    setSearchQuery,
    setCurrentPage,
    setShowCompareModal,
    setCompareInputTicker,
    setShowSensitivity,
    setCustomDiscountRate,
    setCustomTerminalGrowth,
    setCustomGrowthRates,
    setCustomBeta,
    setCustomRiskFreeRate,
    bumpSearchTrigger: () => setSearchTrigger((n) => n + 1),
    handleSearchSubmit: (e: FormEvent) => {
      e.preventDefault()
      setActiveQuery(searchQuery.trim())
      setCurrentPage(1)
      setSearchTrigger((v) => v + 1)
    },
    handleClearSearch: () => {
      setSearchQuery('')
      setActiveQuery('')
      setCurrentPage(1)
      setSearchTrigger((v) => v + 1)
    },
    selectTickerAndNotify,
    stepCandidate,
    loadAnalysis,
    loadSuite24,
    handleRecollectStock,
    handleApplySensitivity,
    handleResetSensitivity,
    handleRunCompare,
  }
}
