import { useState } from 'react'
import type { AnalyticsFilterPreset } from '../App'
import type { KnowledgeOpenTarget } from '../types/api'
import { useCompanyAnalytics } from '../hooks/useCompanyAnalytics'
import { exportResearchMemo } from '../utils/exportResearchMemo'
import { formatDeviceTime, formatNumber } from '../utils/format'
import { BarChartIcon, CoinsIcon, ErrorBoundary, FreshnessBadge, RocketIcon, ShieldCheckIcon } from './common'
import { AnalyticsCompareModal } from './analytics/AnalyticsCompareModal'
import { CandidateListSidebar } from './analytics/CandidateListSidebar'
import StockAnalysisView from './stock/StockAnalysisView'
import { CompanyHeaderCard } from './analytics/CompanyHeaderCard'
import { DcfValuationCorridorCard } from './analytics/DcfValuationCorridorCard'
import { EventImpactStreamCard } from './analytics/EventImpactStreamCard'
import { IndustrySupplyChainCard } from './analytics/IndustrySupplyChainCard'
import { MoatAndSupplyChainCard } from './analytics/MoatAndSupplyChainCard'
import { MultiAssetPenetrationCard } from './analytics/MultiAssetPenetrationCard'
import { QuantMetricsSuiteCard } from './analytics/QuantMetricsSuiteCard'
import { QuantitativeProbesCard } from './analytics/QuantitativeProbesCard'
import { TradeExecutionPlannerCard } from './analytics/TradeExecutionPlannerCard'
import { TradingKlineChartCard } from './analytics/TradingKlineChartCard'

interface AnalyticsTabProps {
  refreshKey?: number
  initialTicker?: string | null
  filterPreset?: AnalyticsFilterPreset | null
  watchlist?: string[]
  onToggleWatchlist?: (ticker: string) => void
  onTickerChanged?: (ticker: string) => void
  onSelectTicker?: (ticker: string) => void
  onSelectEvent?: (eventId: string) => void
  onOpenKnowledge?: (target?: KnowledgeOpenTarget) => void
}

const DEFAULT_NAV_CLS =
  'px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)]/90 hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-sky-200/70 dark:border-sky-800/60 cursor-pointer transition-all flex items-center'

function scrollToSection(sectionId: string) {
  document.getElementById(sectionId)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

type StockViewMode = 'new' | 'classic'
const STOCK_VIEW_KEY = 'watersource.stockView'
const STOCK_VIEWS: { mode: StockViewMode; label: string; note: string }[] = [
  { mode: 'new', label: '个股分析', note: '按行业方法、财务质量、偿债与风险、趋势、估值分组列出读数，每项都能展开核对用到的数据' },
  { mode: 'classic', label: '原版页面', note: '原版页面在确认停用前保留，不再增加新内容；两个页面的数字有出入时以个股分析为准' },
]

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
  const [showMobileSidebar, setShowMobileSidebar] = useState(false)
  // 个股页版本：默认显示个股分析（只读个股分析主干的结果）；原版在确认停用前可切回。选择记在浏览器本地。
  const [stockView, setStockView] = useState<StockViewMode>(() =>
    localStorage.getItem(STOCK_VIEW_KEY) === 'classic' ? 'classic' : 'new',
  )
  const chooseStockView = (mode: StockViewMode) => {
    localStorage.setItem(STOCK_VIEW_KEY, mode)
    setStockView(mode)
  }
  const analytics = useCompanyAnalytics({
    refreshKey,
    initialTicker,
    filterPreset,
    watchlist,
    onTickerChanged,
    detailEnabled: stockView === 'classic',
  })

  const { analysis, overrideValuation, suite24Data, candidatesData, selectedTicker } = analytics
  const activeValuation = overrideValuation || analysis?.automated_valuation
  const curPrice = activeValuation?.current_price ?? analysis?.quote.price ?? 0
  const sym = activeValuation?.currency_symbol ?? (analysis?.market === 'JP' ? '¥' : '$')
  const wacc = activeValuation?.capital_cost_wacc
  const ratios = activeValuation?.profitability_ratios
  const probes = analysis?.quantitative_probes
  const indProf = analysis?.industry_profile
  const quote = analysis?.quote

  const statusBadgeCls =
    analysis?.is_tradable_entity === false
      ? 'text-amber-700 dark:text-amber-300 bg-amber-50/90 dark:bg-amber-950/60 border-amber-200 dark:border-amber-800'
      : probes?.financial_audit?.balance_sheet_balanced === true
        ? 'text-emerald-700 dark:text-emerald-300 bg-emerald-50/90 dark:bg-emerald-950/60 border-emerald-200 dark:border-emerald-800'
        : 'text-sky-700 dark:text-sky-300 bg-sky-50/90 dark:bg-sky-950/60 border-sky-200/80 dark:border-sky-800'

  const statusBadgeText =
    analysis?.is_tradable_entity === false
      ? '宏观实体隔离'
      : probes?.financial_audit?.balance_sheet_balanced === true
        ? '三表平账通过'
        : probes?.financial_audit?.has_audited_statement
          ? '财报已核对'
          : '三表待归档'

  const multiAssetLabel =
    analysis?.asset_category === 'Broad_Or_Sector_ETF'
      ? 'ETF穿透分析'
      : analysis?.asset_category === 'Gold_And_Commodity'
        ? '黄金与实际利率'
        : analysis?.asset_category === 'Dividend_And_Defensive'
          ? '红利与现金流'
          : '多资产专有通道'

  return (
    <div className="p-4 md:p-6 max-w-[1600px] mx-auto space-y-5">
      <div className="ice-panel rounded-2xl p-5 shadow-xs flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start sm:items-center gap-3.5 min-w-0">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-[#0284c7] via-[#0369a1] to-[#082f49] border border-[#38bdf8]/40 flex items-center justify-center text-white shadow-xs shrink-0">
            <BarChartIcon className="w-5 h-5 text-sky-200" />
          </div>
          <div className="space-y-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-black text-[var(--text-primary)] tracking-tight">
                {stockView === 'new' ? '个股分析' : '标的深度投研与估值模型台'}
              </h1>
              <span className="text-xs px-2.5 py-0.5 rounded-full bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-bold font-mono">
                {candidatesData?.universe_listed_total
                  ? `上市股票 ${formatNumber(candidatesData.universe_listed_total)} 只${candidatesData.universe_extra_assets ? ` + 基金与商品 ${candidatesData.universe_extra_assets} 只` : ''}`
                  : `全量 ${formatNumber(candidatesData?.universe_total ?? candidatesData?.total ?? 0)} 标的`}
              </span>
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              {stockView === 'new'
                ? '在左侧选一只股票，查看它的数据就绪情况、各项读数与结论'
                : '官方财报三表平账核验 · 多阶段自由现金流折现 (DCF) · 25 项定量风险与护城河指标'}
            </p>
          </div>
        </div>
        {/* 以下状态取自原版页面的分析结果，只在原版页面显示；个股分析自己的数据就绪情况见页面内 */}
        {stockView === 'classic' && (
        <div className="text-xs text-[var(--text-muted)] font-mono flex flex-wrap items-center gap-2.5">
          <span className={`font-semibold flex items-center gap-1.5 px-2.5 py-1 rounded-full border ${statusBadgeCls}`}>
            <span className="w-2 h-2 rounded-full bg-sky-500 animate-pulse" />
            <span>{statusBadgeText}</span>
          </span>
          <span>·</span>
          <span>{activeValuation ? '多情景DCF走廊就绪' : '多资产诊断视图'}</span>
          <span>·</span>
          <FreshnessBadge freshness={quote?.freshness} />
        </div>
        )}
      </div>

      <div className="lg:hidden ice-panel rounded-xl p-2.5 flex items-center justify-between shadow-2xs">
        <div className="flex items-center gap-2 text-xs font-semibold text-[var(--text-primary)]">
          <span className="w-2 h-2 rounded-full bg-sky-500" />
          <span>
            当前标的: <span className="font-mono font-bold text-sky-700 dark:text-sky-300">{selectedTicker || '未选择'}</span>
          </span>
          {analysis?.company_name && (
            <span className="text-xs text-[var(--text-muted)] truncate max-w-[130px] sm:max-w-xs">
              · {analysis.company_name}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => setShowMobileSidebar((prev) => !prev)}
          className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[var(--bg-card)] border border-sky-200/80 dark:border-sky-800 text-sky-700 dark:text-sky-300 hover:bg-sky-50 dark:hover:bg-slate-800 cursor-pointer transition-all flex items-center gap-1 shrink-0"
        >
          <span>
            {showMobileSidebar
              ? '收起标的池 ✕'
              : `切换标的 (${formatNumber(candidatesData?.total ?? candidatesData?.universe_total ?? 0)}家) ▼`}
          </span>
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className={`${showMobileSidebar ? 'block' : 'hidden'} lg:block lg:col-span-4 xl:col-span-3`}>
          <CandidateListSidebar
            candidatesData={candidatesData}
            marketFilter={analytics.marketFilter}
            assetCategoryFilter={analytics.assetCategoryFilter}
            sepaStageFilter={analytics.sepaStageFilter}
            filingsOnly={analytics.filingsOnly}
            valueOnly={analytics.valueOnly}
            qYoyOnly={analytics.qYoyOnly}
            watchlistOnly={analytics.watchlistOnly}
            maxBudgetJpy={analytics.maxBudgetJpy}
            includeOddLot={analytics.includeOddLot}
            sortBy={analytics.sortBy}
            watchlist={watchlist}
            selectedTicker={selectedTicker}
            searchQuery={analytics.searchQuery}
            currentPage={analytics.currentPage}
            loadingCandidates={analytics.loadingCandidates}
            isRecollecting={analytics.isRecollecting}
            onMarketChange={analytics.setMarketFilter}
            onAssetCategoryChange={analytics.setAssetCategoryFilter}
            onSepaStageChange={analytics.setSepaStageFilter}
            onToggleFilingsOnly={analytics.toggleFilingsOnly}
            onToggleValueOnly={analytics.toggleValueOnly}
            onToggleQYoyOnly={analytics.toggleQYoyOnly}
            onToggleWatchlistOnly={analytics.toggleWatchlistOnly}
            onMaxBudgetChange={analytics.updateMaxBudgetJpy}
            onToggleOddLot={analytics.toggleOddLot}
            onSortByChange={analytics.updateSortBy}
            onToggleWatchlist={(tk) => onToggleWatchlist?.(tk)}
            onSearchChange={analytics.setSearchQuery}
            onSearchSubmit={analytics.handleSearchSubmit}
            onClearSearch={analytics.handleClearSearch}
            onSelectTicker={(tk) => {
              analytics.selectTickerAndNotify(tk)
              setShowMobileSidebar(false)
            }}
            onPageChange={analytics.setCurrentPage}
            onRecollectStock={analytics.handleRecollectStock}
          />
        </div>

        <div className="lg:col-span-8 xl:col-span-9 space-y-5">
          <div className="ice-panel flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 rounded-xl">
            <span className="text-[13px] text-[var(--text-secondary)]">
              {STOCK_VIEWS.find((v) => v.mode === stockView)?.note}
            </span>
            <div className="flex gap-1.5" role="tablist" aria-label="个股页版本">
              {STOCK_VIEWS.map((v) => (
                <button
                  key={v.mode}
                  type="button"
                  role="tab"
                  aria-selected={stockView === v.mode}
                  onClick={() => chooseStockView(v.mode)}
                  className={`px-3 py-1.5 rounded-lg text-[13px] font-semibold border cursor-pointer transition-colors ${
                    stockView === v.mode
                      ? 'bg-sky-600 text-white border-sky-600'
                      : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)] hover:border-sky-400'
                  }`}
                >
                  {v.label}
                </button>
              ))}
            </div>
          </div>
          {stockView === 'new' ? (
            selectedTicker ? (
              <StockAnalysisView
                ticker={selectedTicker}
                refreshKey={`${refreshKey ?? 0}-${analytics.dataVersion}`}
                collecting={analytics.isRecollecting(selectedTicker)}
                onCollect={(tk) => void analytics.handleRecollectStock(tk)}
              />
            ) : null
          ) : (
          <>
          {/* @deprecated 2026-12-13：以下为原版个股页（及其 analytics/ 下的卡片、useCompanyAnalytics 里的估值调参与对比）。
              个股页默认显示上面的个股分析；原版只在用户切回时加载，不再增加新内容，确认停用后整体清理。 */}
          <div className="ice-panel flex flex-wrap items-center justify-between gap-3 p-2.5 rounded-xl shadow-xs sticky top-[49px] z-30">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-[var(--text-muted)] font-medium mr-1">工作台导航:</span>
              <button type="button" onClick={() => scrollToSection('sec-header')} className={DEFAULT_NAV_CLS}>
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
                  <span>{multiAssetLabel}</span>
                </button>
              )}
              <button type="button" onClick={() => scrollToSection('sec-dcf')} className={DEFAULT_NAV_CLS}>
                <span>多阶段DCF估值</span>
              </button>
              <button type="button" onClick={() => scrollToSection('sec-kline')} className={DEFAULT_NAV_CLS}>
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
                <span className="px-1.5 py-0.2 rounded-full text-xs bg-gradient-to-r from-sky-600 to-blue-600 text-white font-mono">
                  {suite24Data?.total_models ? `${suite24Data.total_models}项` : '25项'}
                </span>
              </button>
              <button type="button" onClick={() => scrollToSection('sec-probes')} className={DEFAULT_NAV_CLS}>
                <span>财务结构与风险诊断</span>
              </button>
              <button type="button" onClick={() => scrollToSection('sec-radar')} className={DEFAULT_NAV_CLS}>
                <span>关联舆情雷达</span>
              </button>
            </div>

            <div className="flex items-center gap-2 text-xs text-[var(--text-muted)] font-mono">
              <div className="flex items-center gap-1 mr-1">
                <button
                  type="button"
                  onClick={() => analytics.stepCandidate(-1)}
                  title="上一只候选标的 (快捷键 [ )"
                  className="px-1.5 py-0.5 rounded border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-sky-400 hover:text-sky-600 cursor-pointer transition-colors"
                >
                  ◀
                </button>
                <button
                  type="button"
                  onClick={() => analytics.stepCandidate(1)}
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

          {analytics.loadingAnalysis ? (
            <div className="ice-panel p-16 text-center text-xs text-[var(--text-muted)] rounded-2xl space-y-3">
              <div className="w-8 h-8 border-3 border-sky-500 border-t-transparent rounded-full animate-spin mx-auto" />
              <div className="text-sm font-semibold text-[var(--text-primary)]">
                正在调取官方财报并计算多阶段现金流折现 (DCF) 内在价值…
              </div>
              <p className="text-xs text-[var(--text-secondary)]">
                核验官方财务报表勾稽平衡、提取企业自由现金流并测算公允价值区间
              </p>
            </div>
          ) : analytics.analysisError ? (
            <div className="p-8 text-center text-rose-700 dark:text-rose-300 bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 rounded-2xl space-y-3">
              <div className="text-sm font-bold">获取标的深度研报失败</div>
              <p className="text-xs opacity-90">{analytics.analysisError}</p>
              <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => void analytics.loadAnalysis(selectedTicker)}
                  className="px-3 py-1.5 rounded-lg bg-[var(--bg-card)] text-[var(--text-primary)] border border-[var(--border-color)] text-xs font-medium cursor-pointer"
                >
                  重新加载
                </button>
                <button
                  type="button"
                  disabled={analytics.isRecollecting(selectedTicker)}
                  onClick={() => void analytics.handleRecollectStock(selectedTicker)}
                  className="px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white text-xs font-semibold cursor-pointer disabled:opacity-50 transition-all flex items-center gap-1.5 shadow-xs"
                >
                  {analytics.isRecollecting(selectedTicker) ? (
                    <>
                      <div className="w-3 h-3 border-2 border-white border-t-transparent rounded-full animate-spin" />
                      <span>正在调度拉取中...</span>
                    </>
                  ) : (
                    <span>在任务调度中拉取 [{selectedTicker}] 全量数据</span>
                  )}
                </button>
              </div>
            </div>
          ) : analysis ? (
            <>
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
                recollectingTicker={analytics.isRecollecting(analysis.ticker)}
                onRecollectStock={analytics.handleRecollectStock}
                isWatched={watchlist.includes(analysis.ticker)}
                onToggleWatchlist={onToggleWatchlist}
                onOpenCompare={() => {
                  analytics.setCompareInputTicker(analysis.ticker === 'NVDA' ? 'AMD' : 'NVDA')
                  analytics.setShowCompareModal(true)
                  void analytics.handleRunCompare()
                }}
                onExportMemo={() => exportResearchMemo(analysis, activeValuation, curPrice, sym)}
                onOpenKnowledge={onOpenKnowledge}
              />

              <IndustrySupplyChainCard
                ticker={analysis.ticker}
                indProf={indProf}
                peers={analysis.industry_peers}
                knowledgeContext={analysis.knowledge_context}
                isNonCorporate={
                  analysis.asset_category === 'Broad_Or_Sector_ETF' ||
                  analysis.asset_category === 'Gold_And_Commodity'
                }
                onSelectTicker={(tk) => analytics.selectTickerAndNotify(tk)}
                onOpenKnowledge={onOpenKnowledge}
              />

              <MoatAndSupplyChainCard
                aiQual={analysis.ai_qualitative_analysis}
                knowledgeContext={analysis.knowledge_context}
                onOpenKnowledge={onOpenKnowledge}
              />

              <MultiAssetPenetrationCard
                profile={analysis.multi_asset_profile}
                ticker={selectedTicker}
                companyName={analysis.company_name}
                hasFinancials={Boolean(probes?.financial_audit?.has_audited_statement)}
                onSelectTicker={(tk) => analytics.selectTickerAndNotify(tk)}
              />

              <DcfValuationCorridorCard
                activeValuation={activeValuation}
                analysis={analysis}
                curPrice={curPrice}
                sym={sym}
                customDiscountRate={analytics.customDiscountRate}
                customTerminalGrowth={analytics.customTerminalGrowth}
                customGrowthRates={analytics.customGrowthRates}
                customBeta={analytics.customBeta}
                customRiskFreeRate={analytics.customRiskFreeRate}
                tuning={analytics.tuning}
                showSensitivity={analytics.showSensitivity}
                setShowSensitivity={analytics.setShowSensitivity}
                setCustomDiscountRate={analytics.setCustomDiscountRate}
                setCustomTerminalGrowth={analytics.setCustomTerminalGrowth}
                setCustomGrowthRates={analytics.setCustomGrowthRates}
                setCustomBeta={analytics.setCustomBeta}
                setCustomRiskFreeRate={analytics.setCustomRiskFreeRate}
                onApplySensitivity={analytics.handleApplySensitivity}
                onResetSensitivity={analytics.handleResetSensitivity}
              />

              <ErrorBoundary name="看盘主图与交易风控台">
                <TradingKlineChartCard
                  ticker={analysis.ticker}
                  market={analysis.market}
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
                  onPositionRecorded={analytics.bumpSearchTrigger}
                />
              </ErrorBoundary>

              <QuantMetricsSuiteCard
                suite24Data={suite24Data}
                analysis={analysis}
                loadingSuite24={analytics.loadingSuite24}
                selectedTicker={selectedTicker}
                onReloadSuite24={analytics.loadSuite24}
                onOpenKnowledge={onOpenKnowledge}
              />

              <QuantitativeProbesCard probes={probes} assetCategory={analysis.asset_category} />

              <EventImpactStreamCard
                eventsAnalysis={analysis.events_analysis}
                onSelectTicker={(tk) => (onSelectTicker ? onSelectTicker(tk) : analytics.selectTickerAndNotify(tk))}
                onSelectEvent={onSelectEvent}
              />
            </>
          ) : null}
          </>
          )}
        </div>
      </div>

      {analytics.showCompareModal && analysis && (
        <AnalyticsCompareModal
          analysis={analysis}
          activeValuation={activeValuation}
          compareData={analytics.compareData}
          compareInputTicker={analytics.compareInputTicker}
          loadingCompare={analytics.loadingCompare}
          sym={sym}
          curPrice={curPrice}
          onChangeCompareTicker={analytics.setCompareInputTicker}
          onSubmitCompare={analytics.handleRunCompare}
          onClose={() => analytics.setShowCompareModal(false)}
        />
      )}
    </div>
  )
}

export default AnalyticsTab
