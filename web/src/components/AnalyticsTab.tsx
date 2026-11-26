import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import type {
  AutomatedValuationData,
  CandidatesData,
  CompanyAnalysisData,
  ComprehensiveFinanceSuiteData,
} from '../types/api'
import { api } from '../services/api'
import { formatDeviceTime } from '../utils/format'
import { getErrorMessage, showToast } from '../utils/toast'
import { BarChartIcon, CoinsIcon, ShieldCheckIcon, RocketIcon } from './common'
import { CandidateListSidebar } from './analytics/CandidateListSidebar'
import { CompanyHeaderCard } from './analytics/CompanyHeaderCard'
import { MultiAssetPenetrationCard } from './analytics/MultiAssetPenetrationCard'
import { DcfValuationCorridorCard } from './analytics/DcfValuationCorridorCard'
import { QuantMetricsSuiteCard } from './analytics/QuantMetricsSuiteCard'
import { MoatAndSupplyChainCard } from './analytics/MoatAndSupplyChainCard'
import { QuantitativeProbesCard } from './analytics/QuantitativeProbesCard'
import { EventImpactStreamCard } from './analytics/EventImpactStreamCard'

interface AnalyticsTabProps {
  refreshKey?: number
  initialTicker?: string | null
}

export function AnalyticsTab({ refreshKey, initialTicker }: AnalyticsTabProps) {
  // 左侧标的资产池状态
  const [candidatesData, setCandidatesData] = useState<CandidatesData | null>(null)
  const [marketFilter, setMarketFilter] = useState<'ALL' | 'US' | 'JP'>('ALL')
  const [assetCategoryFilter, setAssetCategoryFilter] = useState<string>('ALL')
  const [selectedTicker, setSelectedTicker] = useState<string>(() => initialTicker || 'NVDA')
  const [searchQuery, setSearchQuery] = useState('')
  const [activeQuery, setActiveQuery] = useState('')
  const [currentPage, setCurrentPage] = useState(1)
  const [loadingCandidates, setLoadingCandidates] = useState(true)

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
  const [customTerminalGrowth, setCustomTerminalGrowth] = useState<number>(2.5)
  const [customGrowthRates, setCustomGrowthRates] = useState<string>('18, 14, 10')
  const [customBeta, setCustomBeta] = useState<number>(1.45)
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

  const [prevInitialTicker, setPrevInitialTicker] = useState(initialTicker)
  if (initialTicker !== prevInitialTicker) {
    setPrevInitialTicker(initialTicker)
    if (initialTicker && initialTicker !== selectedTicker) {
      setSelectedTicker(initialTicker)
    }
  }
  const [prevLoadingKey, setPrevLoadingKey] = useState(`${selectedTicker}:${refreshKey ?? 0}`)
  const currentLoadingKey = `${selectedTicker}:${refreshKey ?? 0}`
  if (currentLoadingKey !== prevLoadingKey) {
    setPrevLoadingKey(currentLoadingKey)
    setLoadingAnalysis(true)
    setAnalysisError(null)
  }

  const applyCandidatesResponse = useCallback(
    (res: Awaited<ReturnType<typeof api.getAnalyticsCandidates>>, page: number) => {
      if (res.ok) {
        setCandidatesData(res.data)
        setCurrentPage(res.data.page || page)
      }
    },
    []
  )

  // 1. 加载左侧标的池（支持分页、搜索与资产类别过滤）
  const loadCandidates = useCallback(
    async (
      page = 1,
      market: 'ALL' | 'US' | 'JP' = 'ALL',
      query = '',
      category = 'ALL',
      signal?: AbortSignal
    ) => {
      try {
        const res = await api.getAnalyticsCandidates(market, 20, page, query, category, signal)
        if (!signal?.aborted) applyCandidatesResponse(res, page)
      } catch (err) {
        if (!signal?.aborted) {
          showToast({ type: 'error', title: '加载标的池失败', message: getErrorMessage(err) })
        }
      } finally {
        if (!signal?.aborted) setLoadingCandidates(false)
      }
    },
    [applyCandidatesResponse]
  )

  const applyAnalysisResponse = useCallback((res: Awaited<ReturnType<typeof api.getCompanyAnalysis>>) => {
    if (res.ok) {
      setAnalysis(res.data)
      setAnalysisError(null)
      setOverrideValuation(null)
      setShowSensitivity(false)
      const autoVal = res.data.automated_valuation
      if (autoVal) {
        const baseFair = autoVal.valuation_corridor.base_fair_value
        setCustomDiscountRate(baseFair.discount_rate_pct)
        setCustomTerminalGrowth(baseFair.terminal_growth_pct)
        setCustomGrowthRates(baseFair.growth_rates_pct.join(', '))
        setCustomBeta(autoVal.capital_cost_wacc.beta)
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
    setLoadingCandidates(true)
  }

  // 资产类别过滤器切换
  const handleAssetCategoryChange = (cat: string) => {
    setAssetCategoryFilter(cat)
    setCurrentPage(1)
    setLoadingCandidates(true)
  }

  // 搜索提交
  const handleSearchSubmit = (e: FormEvent) => {
    e.preventDefault()
    const trimmed = searchQuery.trim()
    setActiveQuery(trimmed)
    setCurrentPage(1)
    setLoadingCandidates(true)
  }

  // 清除搜索
  const handleClearSearch = () => {
    setSearchQuery('')
    setActiveQuery('')
    setCurrentPage(1)
    setLoadingCandidates(true)
  }

  // 分页切换
  const handlePageChange = (page: number) => {
    setCurrentPage(page)
    setLoadingCandidates(true)
  }

  // 应用敏感性微调
  const handleApplySensitivity = async (e: FormEvent) => {
    e.preventDefault()
    if (!selectedTicker) return
    setTuning(true)
    try {
      const parsedGrowths = customGrowthRates
        .split(/[,，\s]+/)
        .map(x => Number(x.trim()) / 100)
        .filter(x => Number.isFinite(x))

      const res = await api.calculateAutoValuation(selectedTicker, {
        discount_rate: customDiscountRate / 100,
        terminal_growth: customTerminalGrowth / 100,
        growth_rates: parsedGrowths.length ? parsedGrowths : undefined,
        beta: customBeta,
      })
      if (res.ok) {
        setOverrideValuation(res.data)
      }
    } catch (err) {
      console.error('Failed to tune sensitivity:', err)
    } finally {
      setTuning(false)
    }
  }

  // 恢复官方基准
  const handleResetSensitivity = () => {
    setOverrideValuation(null)
    const autoVal = analysis?.automated_valuation
    if (autoVal) {
      const baseFair = autoVal.valuation_corridor.base_fair_value
      setCustomDiscountRate(baseFair.discount_rate_pct)
      setCustomTerminalGrowth(baseFair.terminal_growth_pct)
      setCustomGrowthRates(baseFair.growth_rates_pct.join(', '))
      setCustomBeta(autoVal.capital_cost_wacc.beta)
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    void api
      .getAnalyticsCandidates(marketFilter, 20, currentPage, activeQuery, assetCategoryFilter, controller.signal)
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
  }, [applyCandidatesResponse, currentPage, marketFilter, activeQuery, assetCategoryFilter, refreshKey])

  useEffect(() => {
    if (!selectedTicker) return
    const controller = new AbortController()
    void api
      .getCompanyAnalysis(selectedTicker, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) applyAnalysisResponse(res)
      })
      .catch((err) => {
        if (!controller.signal.aborted) setAnalysisError(getErrorMessage(err))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingAnalysis(false)
      })
    void api
      .getFinanceModels(selectedTicker, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted && res.ok) setSuite24Data(res.data)
      })
      .catch(() => {
        // 取消或降级时不干扰主研报
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingSuite24(false)
      })
    return () => controller.abort()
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
                全量 14,892 标的
              </span>
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              官方财报三表平账核验 · 多阶段自由现金流折现 (DCF) · 25 项买方级定量风险与护城河透视
            </p>
          </div>
        </div>
        <div className="text-[11px] text-[var(--text-muted)] font-mono flex flex-wrap items-center gap-2.5">
          <span className="text-sky-700 dark:text-sky-300 font-semibold flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-sky-50/90 dark:bg-sky-950/60 border border-sky-200/80 dark:border-sky-800">
            <span className="w-2 h-2 rounded-full bg-sky-500 animate-pulse" />
            <span>财务报表平衡通过</span>
          </span>
          <span>·</span>
          <span>多情景估值区间</span>
          <span>·</span>
          <span>前收盘价基准</span>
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
          <span>{showMobileSidebar ? '收起标的池 ✕' : '切换标的 (14,892家) ▼'}</span>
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
            selectedTicker={selectedTicker}
            searchQuery={searchQuery}
            currentPage={currentPage}
            loadingCandidates={loadingCandidates}
            recollectingTicker={recollectingTicker}
            onMarketChange={handleMarketChange}
            onAssetCategoryChange={handleAssetCategoryChange}
            onSearchChange={setSearchQuery}
            onSearchSubmit={handleSearchSubmit}
            onClearSearch={handleClearSearch}
            onSelectTicker={(tk) => {
              setSelectedTicker(tk)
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
                onClick={() => scrollToSection('sec-financials')}
                className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)]/90 hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-sky-200/70 dark:border-sky-800/60 cursor-pointer transition-all flex items-center"
              >
                <span>官方三表底稿</span>
              </button>
              <button
                type="button"
                onClick={() => scrollToSection('sec-moat')}
                className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)]/90 hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-sky-200/70 dark:border-sky-800/60 cursor-pointer transition-all flex items-center"
              >
                <span>护城河与供应链</span>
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
                recollectingTicker={recollectingTicker}
                onRecollectStock={handleRecollectStock}
              />

              {/* 1.5 买方多资产差异化穿透深度分析卡片 */}
              <MultiAssetPenetrationCard
                profile={analysis.multi_asset_profile}
                ticker={selectedTicker}
                companyName={analysis.company_name}
              />

              {/* 2. 自动带入数据多阶段 DCF 内在价值走廊 */}
              <DcfValuationCorridorCard
                activeValuation={activeValuation}
                analysis={analysis}
                curPrice={curPrice}
                sym={sym}
                customDiscountRate={customDiscountRate}
                customTerminalGrowth={customTerminalGrowth}
                customGrowthRates={customGrowthRates}
                customBeta={customBeta}
                tuning={tuning}
                showSensitivity={showSensitivity}
                setShowSensitivity={setShowSensitivity}
                setCustomDiscountRate={setCustomDiscountRate}
                setCustomTerminalGrowth={setCustomTerminalGrowth}
                setCustomGrowthRates={setCustomGrowthRates}
                setCustomBeta={setCustomBeta}
                onApplySensitivity={handleApplySensitivity}
                onResetSensitivity={handleResetSensitivity}
              />

              {/* 3. 核心金融量化指标体系 */}
              <QuantMetricsSuiteCard
                suite24Data={suite24Data}
                loadingSuite24={loadingSuite24}
                selectedTicker={selectedTicker}
                onReloadSuite24={loadSuite24}
              />

              {/* 4. 商业模式壁垒与护城河解构 */}
              <MoatAndSupplyChainCard aiQual={analysis.ai_qualitative_analysis} />

              {/* 5. 定量诊断探针 */}
              <QuantitativeProbesCard probes={probes} />

              {/* 6. 关联突发舆情与业务分部因果冲击 */}
              <EventImpactStreamCard eventsAnalysis={analysis.events_analysis} />
            </>
          ) : null}
        </div>
      </div>
    </div>
  )
}

export default AnalyticsTab
