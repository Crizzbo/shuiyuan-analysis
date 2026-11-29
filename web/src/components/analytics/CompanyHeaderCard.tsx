import { useMemo, useState } from 'react'
import type { AutomatedValuationData, CompanyAnalysisData, ComprehensiveFinanceSuiteData } from '../../types/api'
import { formatDeviceTime, toChinese } from '../../utils/format'
import { showToast } from '../../utils/toast'
import { InfoTooltip, RefreshIcon, Sparkline } from '../common'

interface CompanyHeaderCardProps {
  analysis: CompanyAnalysisData
  probes: CompanyAnalysisData['quantitative_probes'] | null | undefined
  indProf: CompanyAnalysisData['industry_profile'] | null | undefined
  quote: CompanyAnalysisData['quote'] | null | undefined
  wacc: AutomatedValuationData['capital_cost_wacc'] | null | undefined
  ratios: AutomatedValuationData['profitability_ratios'] | null | undefined
  curPrice: number
  sym: string
  activeValuation?: AutomatedValuationData | null
  suite24Data?: ComprehensiveFinanceSuiteData | null
  recollectingTicker: boolean
  onRecollectStock: (ticker: string) => void
  isWatched?: boolean
  onToggleWatchlist?: (ticker: string) => void
  onOpenCompare?: () => void
  onExportMemo?: () => void
  onOpenKnowledge?: (target?: { query?: string; category?: string; docPath?: string }) => void
}

export function CompanyHeaderCard({
  analysis,
  probes,
  indProf,
  quote,
  wacc,
  ratios,
  curPrice,
  sym,
  activeValuation,
  suite24Data,
  recollectingTicker,
  onRecollectStock,
  isWatched = false,
  onToggleWatchlist,
  onOpenCompare,
  onExportMemo,
  onOpenKnowledge,
}: CompanyHeaderCardProps) {
  const [copiedTicker, setCopiedTicker] = useState(false)
  const aiQual = analysis.ai_qualitative_analysis
  const etf = analysis.multi_asset_profile?.etf_profile
  const comm = analysis.multi_asset_profile?.commodity_profile
  const divP = analysis.multi_asset_profile?.dividend_profile
  const ohlcvProbe = probes?.timing_and_ohlcv_probe
  const ohlcvBarsCount: number = Number(ohlcvProbe?.total_bars ?? ohlcvProbe?.recent_closes?.length ?? 0)
  const roeReal = ratios?.roe_pct ?? probes?.financial_audit?.metrics?.roe_pct
  const fcfConvReal = ratios?.fcf_conversion_pct ?? probes?.financial_audit?.metrics?.fcf_conversion_pct
  const dioProbe = probes?.inventory_dio_probe
  const kmvDd = probes?.credit_kmv_probe?.distance_to_default_DD

  const sepaModelDetails = useMemo(() => {
    const m = suite24Data?.models?.find((x) => x.model_id === 'sepa_vcp')
    return (m?.details as Record<string, unknown> | undefined) ?? undefined
  }, [suite24Data])

  const sepaTel = ohlcvProbe?.sepa_telemetry
  const high52w = typeof sepaTel?.high_52w === 'number' && sepaTel.high_52w > 0 ? sepaTel.high_52w : null
  const pivotPx =
    (typeof sepaModelDetails?.pivot_price === 'number' && sepaModelDetails.pivot_price > 0
      ? sepaModelDetails.pivot_price
      : null) ??
    (typeof sepaTel?.pivot_price === 'number' && sepaTel.pivot_price > 0 ? sepaTel.pivot_price : null)
  const stopLossPx =
    typeof sepaModelDetails?.hard_stop_loss_price === 'number' && sepaModelDetails.hard_stop_loss_price > 0
      ? sepaModelDetails.hard_stop_loss_price
      : null
  const stageZh =
    typeof sepaModelDetails?.trend_stage_zh === 'string' && sepaModelDetails.trend_stage_zh
      ? sepaModelDetails.trend_stage_zh
      : sepaTel?.is_stage_2 === true
      ? '第二阶段主升浪'
      : sepaTel?.signal === 'CONSOLIDATING_OR_BASING'
      ? '整固/筑底观察'
      : null
  const dcfFair =
    typeof activeValuation?.valuation_corridor?.base_fair_value?.value_per_share === 'number' &&
    activeValuation.valuation_corridor.base_fair_value.value_per_share > 0
      ? activeValuation.valuation_corridor.base_fair_value.value_per_share
      : null
  const dcfMos =
    typeof activeValuation?.valuation_corridor?.margin_of_safety_pct === 'number'
      ? activeValuation.valuation_corridor.margin_of_safety_pct
      : null
  const rewardRisk =
    dcfFair !== null && stopLossPx !== null && curPrice > stopLossPx && dcfFair > curPrice
      ? (dcfFair - curPrice) / (curPrice - stopLossPx)
      : null
  const dayChgPct =
    typeof quote?.change_percent === 'number' && Number.isFinite(quote.change_percent)
      ? quote.change_percent
      : null

  const handleCopyTicker = () => {
    void navigator.clipboard?.writeText(analysis.ticker).then(() => {
      setCopiedTicker(true)
      showToast({ type: 'success', title: '代码已复制', message: `${analysis.ticker} 已复制到剪贴板` })
      window.setTimeout(() => setCopiedTicker(false), 1800)
    }).catch(() => undefined)
  }

  const sparkData = useMemo(() => {
    if (quote?.sparkline_data && Array.isArray(quote.sparkline_data) && quote.sparkline_data.length >= 2) {
      return quote.sparkline_data.filter((v: unknown): v is number => typeof v === 'number' && Number.isFinite(v))
    }
    if (quote?.previous_close && curPrice > 0) {
      return [quote.previous_close, curPrice]
    }
    return null
  }, [quote, curPrice])

  const sparkDates: string[] | undefined = Array.isArray(quote?.sparkline_dates) ? quote.sparkline_dates : undefined
  const sparkDeltaPct =
    sparkData && sparkData.length >= 2 && sparkData[0] > 0
      ? ((sparkData[sparkData.length - 1] - sparkData[0]) / sparkData[0]) * 100
      : null
  const sparkCaption =
    quote?.sparkline_period || (sparkData && sparkData.length >= 3 ? `近${sparkData.length}日走势` : '昨收对比')

  if (analysis.is_tradable_entity === false) {
    return (
      <div id="sec-header" className="scroll-mt-16 ice-panel rounded-2xl p-5 shadow-xs space-y-3 border border-amber-300/70 dark:border-amber-600/40">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <h2 className="text-xl font-black font-mono text-[var(--text-primary)]">{analysis.ticker}</h2>
            <span className="text-sm font-bold text-[var(--text-secondary)]">{analysis.company_name}</span>
            <span className="text-xs px-2.5 py-0.5 rounded-full bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-700 font-semibold">
              非上市公司可交易代码
            </span>
          </div>
        </div>
        <p className="text-xs text-amber-800 dark:text-amber-200 bg-amber-50/70 dark:bg-amber-950/30 p-3 rounded-xl border border-amber-200/70 dark:border-amber-700/40">
          {analysis.entity_warning || '该实体为宏观事件/监管机构主体标签，不存在独立财务三表与股价行情，已隔离免予计算。'}
        </p>
      </div>
    )
  }

  return (
    <div id="sec-header" className="scroll-mt-16 ice-panel rounded-2xl p-5 shadow-xs space-y-4">
      <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4 pb-4 border-b border-sky-200/60 dark:border-sky-800/50">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            {onToggleWatchlist && (
              <button
                type="button"
                onClick={() => onToggleWatchlist(analysis.ticker)}
                title={isWatched ? '移出自选池' : '加入自选跟踪池'}
                className={`w-7 h-7 rounded-lg flex items-center justify-center border text-sm transition-all cursor-pointer ${
                  isWatched
                    ? 'bg-amber-50 dark:bg-amber-950/50 border-amber-300 dark:border-amber-600 text-amber-500 shadow-2xs'
                    : 'bg-[var(--bg-card)] border-[var(--border-color)] text-[var(--text-muted)] hover:text-amber-500 hover:border-amber-300'
                }`}
              >
                {isWatched ? '★' : '☆'}
              </button>
            )}
            <h2 className="text-2xl font-black font-mono text-[var(--text-primary)]">
              {analysis.ticker}
            </h2>
            <button
              type="button"
              onClick={handleCopyTicker}
              title="点击复制股票代码到下单终端或表格"
              className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-muted)] hover:text-sky-600 dark:hover:text-sky-300 hover:border-sky-300 cursor-pointer transition-colors"
            >
              {copiedTicker ? '✓ 已复制' : '复制'}
            </button>
            <span className="text-lg font-bold text-[var(--text-secondary)]">
              {analysis.company_name}
            </span>
            <span className="text-xs px-2.5 py-0.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-secondary)] font-medium">
              {analysis.market === 'US' ? '美股市场 (SEC)' : '日股市场 (JPX)'} · {indProf?.industry_name_zh || '综合'}
            </span>
          </div>
          <div className="text-xs text-[var(--text-muted)] mt-1 flex flex-wrap items-center gap-2">
            <span>行业定位: {indProf?.sector_name_zh || '—'}</span>
            <span>·</span>
            <span>细分领域: {indProf?.macro_sector_name_zh || '—'}</span>
            {onOpenKnowledge && analysis.knowledge_context?.industry_doc && (
              <button
                type="button"
                onClick={() =>
                  onOpenKnowledge({
                    category: 'industry',
                    docPath: analysis.knowledge_context?.industry_doc?.doc_path || analysis.knowledge_context?.industry_doc?.id,
                  })
                }
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-sky-800 hover:bg-sky-100 dark:hover:bg-sky-900/60 font-medium cursor-pointer transition-colors"
              >
                <span>📖 行业图谱: {analysis.knowledge_context.industry_doc.title}</span>
              </button>
            )}
            {onOpenKnowledge && analysis.knowledge_context?.company_dossier && (
              <button
                type="button"
                onClick={() =>
                  onOpenKnowledge({
                    category: 'company_dossier',
                    docPath: analysis.knowledge_context?.company_dossier?.doc_path || undefined,
                    query: analysis.ticker,
                  })
                }
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200/80 dark:border-indigo-800 hover:bg-indigo-100 dark:hover:bg-indigo-900/60 font-medium cursor-pointer transition-colors"
              >
                <span>🗂 企业证据档案</span>
              </button>
            )}
          </div>
        </div>

        {/* 状态徽章群 */}
        <div className="flex flex-wrap items-center gap-2.5">
          {/* 行情走势微图与现价 */}
          <div className="flex items-center gap-3 bg-[var(--bg-card)] px-3 py-1.5 rounded-xl border border-[var(--border-color)] shadow-2xs">
            {sparkData && sparkData.length >= 2 && (
              <div className="flex flex-col items-start gap-0.5">
                <Sparkline
                  data={sparkData}
                  dates={sparkDates}
                  currencySymbol={sym}
                  width={116}
                  height={30}
                />
                <div className="flex items-center gap-1.5 text-[9px] font-mono text-[var(--text-muted)]">
                  <span>{sparkCaption}</span>
                  {sparkDeltaPct !== null && (
                    <span className={sparkDeltaPct >= 0 ? 'text-rose-600 dark:text-rose-400 font-bold' : 'text-blue-600 dark:text-sky-400 font-bold'}>
                      {sparkDeltaPct >= 0 ? '+' : ''}
                      {sparkDeltaPct.toFixed(1)}%
                    </span>
                  )}
                </div>
              </div>
            )}
            <div className="text-right">
              <div className="flex items-center justify-end gap-1.5">
                <span className="text-xs font-mono font-black text-[var(--text-primary)]">
                  {curPrice > 0 ? `${sym}${curPrice.toFixed(2)}` : '待报价'}
                </span>
                {dayChgPct !== null && (
                  <span
                    className={`text-[10px] px-1.5 py-0.2 rounded font-mono font-bold border ${
                      dayChgPct >= 0
                        ? 'flame-badge text-rose-600 dark:text-rose-400'
                        : 'frost-badge text-blue-600 dark:text-sky-400'
                    }`}
                  >
                    {dayChgPct >= 0 ? '+' : ''}
                    {dayChgPct.toFixed(2)}%
                  </span>
                )}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] font-mono">
                {quote?.timestamp_iso ? formatDeviceTime(quote.timestamp_iso) : '暂无有效快照'}
              </div>
            </div>
          </div>

          <span className="text-xs px-2.5 py-1 rounded-full bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-semibold font-mono">
            {toChinese(quote?.session_type) || '等待行情同步'}
          </span>

          {analysis.asset_category === 'Broad_Or_Sector_ETF' || Boolean(etf) ? (
            <span className="text-xs px-2.5 py-1 rounded-full font-semibold border bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 border-purple-200 dark:border-purple-800">
              ETF 成分股穿透
            </span>
          ) : analysis.asset_category === 'Gold_And_Commodity' || Boolean(comm) ? (
            <span className="text-xs px-2.5 py-1 rounded-full font-semibold border bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800">
              大宗商品实物映射
            </span>
          ) : analysis.asset_category === 'Dividend_And_Defensive' || Boolean(divP) ? (
            <span className="text-xs px-2.5 py-1 rounded-full font-semibold border bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800">
              红利防御现金流
            </span>
          ) : (
            <span
              className={`text-xs px-2.5 py-1 rounded-full font-semibold border ${
                probes?.financial_audit?.balance_sheet_balanced === true
                  ? 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800'
                  : probes?.financial_audit?.balance_sheet_balanced === false
                    ? 'bg-rose-50 dark:bg-rose-950/60 text-rose-600 dark:text-rose-300 border-rose-200 dark:border-rose-800'
                    : 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800'
              }`}
            >
              {probes?.financial_audit?.balance_sheet_balanced === true
                ? '三表平账通过'
                : probes?.financial_audit?.balance_sheet_balanced === false
                  ? '三表平账偏差'
                  : '三表待归档'}
            </span>
          )}
        </div>
      </div>

      {/* 标的数据完备度与操作工具栏 */}
      <div className="ice-block rounded-xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-bold text-[11px] text-[var(--text-secondary)] flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-sky-500 animate-pulse" />
            <span>标的概况:</span>
          </span>
          <span className="px-2 py-0.5 rounded bg-[var(--surface-color)] text-[var(--text-primary)] border border-[var(--border-color)] font-mono text-[11px] font-bold">
            现价: {curPrice > 0 ? `${sym}${curPrice.toFixed(2)}` : '待报价'} ({toChinese(quote?.session_type) || '待行情同步'})
          </span>

          {analysis.asset_category === 'Broad_Or_Sector_ETF' || Boolean(etf) ? (
            <>
              <span className="px-2 py-0.5 rounded border font-mono text-[11px] bg-purple-50 dark:bg-purple-950/50 text-purple-700 dark:text-purple-300 border-purple-200 dark:border-purple-500/35 font-semibold">
                穿透: {etf?.holdings_count != null ? `${etf.holdings_count} 只成分股` : '待明细归档'}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 font-mono text-[11px] font-semibold">
                费率: {etf?.expense_ratio_pct != null ? `${etf.expense_ratio_pct.toFixed(2)}%` : '—'}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 font-mono text-[11px]">
                规模: {etf?.aum_billions != null ? `$${etf.aum_billions}B` : '—'}
              </span>
            </>
          ) : analysis.asset_category === 'Gold_And_Commodity' || Boolean(comm) ? (
            <>
              <span className="px-2 py-0.5 rounded border font-mono text-[11px] bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800 font-semibold">
                TIPS实际利率: {comm?.real_yield_10y_tips_pct != null ? `${comm.real_yield_10y_tips_pct.toFixed(2)}%` : '—'}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 font-mono text-[11px] font-semibold">
                金银比: {comm?.gold_silver_ratio ?? '—'}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 font-mono text-[11px]">
                实物溢价: {comm?.physical_premium_pct != null ? `+${comm.physical_premium_pct.toFixed(2)}%` : '—'}
              </span>
            </>
          ) : analysis.asset_category === 'Dividend_And_Defensive' || Boolean(divP) ? (
            <>
              <span className="px-2 py-0.5 rounded border font-mono text-[11px] bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800 font-semibold">
                股息率: {divP?.dividend_yield_pct != null ? `${divP.dividend_yield_pct.toFixed(2)}%` : '—'}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 font-mono text-[11px] font-semibold">
                FCF覆盖: {divP?.free_cash_flow_coverage_ratio != null ? `${divP.free_cash_flow_coverage_ratio.toFixed(1)}x` : '—'}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 font-mono text-[11px]">
                连续增息: {divP?.consecutive_dividend_growth_years != null ? `${divP.consecutive_dividend_growth_years} 年` : '—'}
              </span>
            </>
          ) : (
            <>
              <span className={`px-2 py-0.5 rounded border font-mono text-[11px] ${
                probes?.financial_audit?.balance_sheet_balanced === true
                  ? 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700 font-semibold'
                  : 'bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-700'
              }`}>
                三表: {probes?.financial_audit?.balance_sheet_balanced === true ? '平账通过' : probes?.financial_audit?.balance_sheet_balanced === false ? '待平账' : '待归档'}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 font-mono text-[11px] font-semibold">
                WACC: {wacc?.wacc_pct != null ? `${wacc.wacc_pct.toFixed(2)}%` : '待核算'}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 font-mono text-[11px]">
                日K: {ohlcvBarsCount > 0 ? `${ohlcvBarsCount} 根实测` : '待同步日线'}
              </span>
            </>
          )}

          <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 font-mono text-[11px]">
            雷达: {analysis.events_analysis?.recent_events?.length || 0} 篇关联事件
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          {onOpenCompare && (
            <button
              type="button"
              onClick={onOpenCompare}
              className="px-2.5 py-1 rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-sky-300 text-[var(--text-primary)] text-xs font-semibold cursor-pointer transition-all"
            >
              横向对比
            </button>
          )}
          {onExportMemo && (
            <button
              type="button"
              onClick={onExportMemo}
              className="px-2.5 py-1 rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-sky-300 text-[var(--text-primary)] text-xs font-semibold cursor-pointer transition-all"
            >
              导出备忘录
            </button>
          )}
          {onOpenKnowledge && (
            <button
              type="button"
              onClick={() =>
                onOpenKnowledge({
                  category: analysis.knowledge_context?.industry_doc ? 'industry' : 'metric',
                  docPath:
                    analysis.knowledge_context?.industry_doc?.doc_path ||
                    analysis.knowledge_context?.industry_doc?.id ||
                    undefined,
                  query: analysis.knowledge_context?.industry_doc ? '' : (indProf?.industry_name_zh || ''),
                })
              }
              className="px-2.5 py-1 rounded-lg border border-sky-200 dark:border-sky-800 bg-sky-50/70 dark:bg-sky-950/40 hover:border-sky-400 text-sky-800 dark:text-sky-200 text-xs font-semibold cursor-pointer transition-all"
            >
              投研典籍
            </button>
          )}
          <button
            type="button"
            disabled={recollectingTicker}
            onClick={() => void onRecollectStock(analysis.ticker)}
            className="px-3 py-1 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white text-xs font-semibold cursor-pointer disabled:opacity-50 transition-all flex items-center gap-1.5 shadow-xs"
          >
            {recollectingTicker ? (
              <>
                <div className="w-3 h-3 border-2 border-white border-t-transparent rounded-full animate-spin" />
                <span>调度中…</span>
              </>
            ) : (
              <>
                <RefreshIcon className="w-3 h-3" />
                <span>调度更新</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* 买方交易决策关键价位速览 (仅在真实指标就绪时显示) */}
      {(high52w !== null || pivotPx !== null || stopLossPx !== null || dcfFair !== null) && (
        <div className="rounded-xl px-3.5 py-2.5 bg-gradient-to-r from-sky-50/80 via-slate-50/70 to-indigo-50/60 dark:from-slate-900/80 dark:via-slate-900/60 dark:to-sky-950/40 border border-sky-200/70 dark:border-sky-800/50 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-[11px] font-mono">
          <span className="font-sans font-bold text-sky-800 dark:text-sky-300 flex items-center gap-1.5">
            <span>交易关键位</span>
            {stageZh && (
              <span className="px-1.5 py-0.2 rounded bg-white/80 dark:bg-slate-800 border border-sky-200 dark:border-sky-700 text-[10px] font-semibold">
                {stageZh}
              </span>
            )}
          </span>
          {high52w !== null && curPrice > 0 && (
            <span className="text-[var(--text-secondary)]">
              52周高:{' '}
              <strong className="text-[var(--text-primary)]">
                {sym}
                {high52w.toFixed(2)}
              </strong>{' '}
              <span className="text-[var(--text-muted)]">
                ({(((curPrice - high52w) / high52w) * 100).toFixed(1)}%)
              </span>
            </span>
          )}
          {pivotPx !== null && (
            <span className="text-[var(--text-secondary)]">
              突破枢轴:{' '}
              <strong className="text-sky-700 dark:text-sky-300">
                {sym}
                {pivotPx.toFixed(2)}
              </strong>
              {curPrice > 0 && (
                <span className="text-[var(--text-muted)]">
                  {' '}
                  ({pivotPx >= curPrice ? `距买点 +${(((pivotPx - curPrice) / curPrice) * 100).toFixed(1)}%` : '已站上枢轴'})
                </span>
              )}
            </span>
          )}
          {stopLossPx !== null && (
            <span className="text-[var(--text-secondary)]">
              SEPA硬止损:{' '}
              <strong className="text-rose-600 dark:text-rose-400">
                {sym}
                {stopLossPx.toFixed(2)}
              </strong>
              {curPrice > 0 && (
                <span className="text-rose-600/80 dark:text-rose-400/80">
                  {' '}
                  ({(((stopLossPx - curPrice) / curPrice) * 100).toFixed(1)}%)
                </span>
              )}
            </span>
          )}
          {dcfFair !== null && (
            <span className="text-[var(--text-secondary)]">
              DCF公允:{' '}
              <strong className={dcfMos !== null && dcfMos > 0 ? 'text-emerald-700 dark:text-emerald-300' : 'text-[var(--text-primary)]'}>
                {sym}
                {dcfFair.toFixed(2)}
              </strong>
              {dcfMos !== null && (
                <span className={dcfMos >= 0 ? 'text-emerald-600 dark:text-emerald-400 font-bold' : 'text-amber-600 dark:text-amber-400 font-bold'}>
                  {' '}
                  ({dcfMos >= 0 ? `安全边际 +${dcfMos.toFixed(1)}%` : `溢价 ${Math.abs(dcfMos).toFixed(1)}%`})
                </span>
              )}
            </span>
          )}
          {rewardRisk !== null && (
            <span className="text-[var(--text-secondary)]">
              盈亏比:{' '}
              <strong className={rewardRisk >= 2.0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'}>
                {rewardRisk.toFixed(2)} : 1
              </strong>
            </span>
          )}
        </div>
      )}

      {/* 关键财务与资本效率指标 (Key Financial & Capital Efficiency Metrics) */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 pt-1">
        {(analysis.asset_category === 'Broad_Or_Sector_ETF' || Boolean(etf) ? [
          {
            id: 'vital_fee',
            title: '综合管理费率',
            value: etf?.expense_ratio_pct != null ? `${etf.expense_ratio_pct}%` : '—',
            sub: '年度持有管理费率',
            valColor: 'text-[var(--text-primary)]',
            role: '年度综合管理费率',
            detail: '基金每年计提的总运营费用占资产规模比例，直接决定长期被动持有的复利摩擦损耗。',
            reflection: etf?.expense_ratio_pct != null ? `当前费率为 ${etf.expense_ratio_pct}%。` : '待补全官方招募书费率数据。',
          },
          {
            id: 'vital_track',
            title: '跟踪误差 (Tracking Error)',
            value: etf?.tracking_error_bps != null ? `${etf.tracking_error_bps} bps` : '—',
            sub: '年化基准偏离度',
            valColor: 'text-purple-600 dark:text-purple-400',
            role: '年化跟踪偏离度',
            detail: '衡量 ETF 净值回报率与其所跟踪基准指数回报率的年化标准差，反映复制精度。',
            reflection: etf?.tracking_error_bps != null ? `年化跟踪误差 ${etf.tracking_error_bps} bps。` : '待归档净值序列跟踪误差。',
          },
          {
            id: 'vital_aum',
            title: '资产规模 (AUM)',
            value: etf?.aum_billions != null ? `$${etf.aum_billions}B` : '—',
            sub: '底层资金深度',
            valColor: 'text-purple-600 dark:text-purple-400',
            role: '资产管理总规模',
            detail: '该 ETF 当前所托管的底层资产净值总量，代表机构资金深度与买卖价差流动性。',
            reflection: etf?.aum_billions != null ? `资产管理规模 $${etf.aum_billions}B。` : '待更新基金规模披露。',
          },
          {
            id: 'vital_beta',
            title: '市场敏感度 (Beta)',
            value: etf?.style_factors?.beta_to_sp500 != null ? `${etf.style_factors.beta_to_sp500.toFixed(2)}` : '—',
            sub: '相对大盘基准系数',
            valColor: 'text-[var(--text-primary)]',
            role: 'CAPM 贝塔系数',
            detail: '相对标普500指数的系统性联动敏感度。',
            reflection: etf?.style_factors?.beta_to_sp500 != null ? `实测相对 Beta 为 ${etf.style_factors.beta_to_sp500.toFixed(2)}。` : '待序列回归 Beta。',
          },
          {
            id: 'vital_yield',
            title: '年度股息收益率',
            value: etf?.style_factors?.dividend_yield_pct != null ? `${etf.style_factors.dividend_yield_pct.toFixed(2)}%` : '—',
            sub: '成分股现金分红',
            valColor: 'text-[var(--text-primary)]',
            role: '近12个月现金分红收益率',
            detail: '底层企业现金分红归集后的加权平均分红率。',
            reflection: etf?.style_factors?.dividend_yield_pct != null ? `年度股息率约 ${etf.style_factors.dividend_yield_pct.toFixed(2)}%。` : '待分红日历归档。',
          },
          {
            id: 'vital_duration',
            title: '利率敏感度 / 久期',
            value: etf?.style_factors?.interest_rate_duration_years != null ? `${etf.style_factors.interest_rate_duration_years} 年` : '—',
            sub: '利率曲线敏感弹性',
            valColor: 'text-emerald-600 dark:text-emerald-400',
            role: '久期与利率敏感性',
            detail: '衡量基准利率变动 100bps 时资产净值的价格弹性。',
            reflection: etf?.rate_cut_sensitivity || '受宏观贴现率中枢驱动。',
          },
        ] : analysis.asset_category === 'Gold_And_Commodity' || Boolean(comm) ? [
          {
            id: 'vital_tips',
            title: '10Y TIPS 实际利率',
            value: comm?.real_yield_10y_tips_pct != null ? `${comm.real_yield_10y_tips_pct.toFixed(2)}%` : '—',
            sub: '负相关无息对冲锚',
            valColor: 'text-amber-600 dark:text-amber-400',
            role: '美国10年期通胀保值国债实际收益率',
            detail: '黄金资产的核心宏观机会成本定价因子。',
            reflection: comm?.real_yield_10y_tips_pct != null ? `当前 10Y TIPS 实际利率 ${comm.real_yield_10y_tips_pct.toFixed(2)}%。` : '待对齐 TIPS 实际利率。',
          },
          {
            id: 'vital_elasticity',
            title: '实际利率弹性',
            value: comm?.real_yield_elasticity != null ? `${comm.real_yield_elasticity}` : '—',
            sub: '宏观对冲负相关性',
            valColor: 'text-amber-600 dark:text-amber-400',
            role: '实际利率对金价的弹性系数',
            detail: '衡量实际利率每波动 100 bps 时的资产定价弹性。',
            reflection: comm?.real_yield_elasticity != null ? `实证实际利率弹性为 ${comm.real_yield_elasticity}。` : '待宏观相关性更新。',
          },
          {
            id: 'vital_ratio',
            title: '全球金银比 (Gold/Silver)',
            value: comm?.gold_silver_ratio != null ? `${comm.gold_silver_ratio}` : '—',
            sub: '避险与工业剪刀差',
            valColor: 'text-[var(--text-primary)]',
            role: '一盎司黄金可兑换白银盎司数',
            detail: '衡量避险需求与工业商品周期的相对强弱。',
            reflection: comm?.gold_silver_ratio != null ? `当前金银比读数 ${comm.gold_silver_ratio}。` : '待贵金属比价归档。',
          },
          {
            id: 'vital_prem',
            title: '实物交割溢价',
            value: comm?.physical_premium_pct != null ? `+${comm.physical_premium_pct.toFixed(2)}%` : '—',
            sub: '现货升贴水结构',
            valColor: 'text-[var(--text-primary)]',
            role: '现货相较期货交割升贴水',
            detail: '反映线下实物交割需求强度。',
            reflection: comm?.physical_premium_pct != null ? `实物交割溢价 +${comm.physical_premium_pct.toFixed(2)}%。` : '待更新现货升贴水。',
          },
          {
            id: 'vital_cb',
            title: '央行储备动向',
            value: comm?.central_bank_buying_trend ? '官方披露追踪' : '—',
            sub: comm?.central_bank_buying_trend || 'WGC/IMF储备追踪',
            valColor: 'text-rose-600 dark:text-rose-400',
            role: '主权央行官方储备结构变化',
            detail: '主权央行黄金外汇储备净变动趋势。',
            reflection: comm?.central_bank_buying_trend || '待季度世界黄金协会数据更新。',
          },
          {
            id: 'vital_vault',
            title: '实物保管体系',
            value: comm?.vault_location ? '实物审计托管' : '—',
            sub: comm?.vault_location || '金库交割明细待归档',
            valColor: 'text-emerald-600 dark:text-emerald-400',
            role: '底层实物审计与托管资质',
            detail: '物理资产托管机构及交割条审计状态。',
            reflection: comm?.backing_type || comm?.vault_location || '待查验托管审计声明。',
          },
        ] : analysis.asset_category === 'Dividend_And_Defensive' || Boolean(divP) ? [
          {
            id: 'vital_div_yield',
            title: '股息收益率 (TTM)',
            value: divP?.dividend_yield_pct != null ? `${divP.dividend_yield_pct.toFixed(2)}%` : '—',
            sub: divP?.dividend_yield_pct != null ? '近12个月分红回报' : '待分红日历归档',
            valColor: 'text-emerald-600 dark:text-emerald-400',
            role: '现金分红年化收益率',
            detail: '过去12个月累计派发现金分红除以当前股票现价。',
            reflection: divP?.dividend_yield_pct != null ? `实测股息率为 ${divP.dividend_yield_pct.toFixed(2)}%。` : '尚未归档官方年度分红明细。',
          },
          {
            id: 'vital_payout',
            title: '股利支付率 (Payout)',
            value: divP?.payout_ratio_pct != null ? `${divP.payout_ratio_pct.toFixed(1)}%` : '—',
            sub: divP?.payout_ratio_pct != null ? '利润分配留存比例' : '待年报分红归档',
            valColor: 'text-[var(--text-primary)]',
            role: '分红总额占会计净利润比例',
            detail: '评估企业分红派息相对于盈利的可持续安全性。',
            reflection: divP?.payout_ratio_pct != null ? `当前股利支付率 ${divP.payout_ratio_pct.toFixed(1)}%。` : '待补全历史派息比率数据。',
          },
          {
            id: 'vital_fcf_cov',
            title: 'FCF 派息覆盖倍数',
            value: divP?.free_cash_flow_coverage_ratio != null ? `${divP.free_cash_flow_coverage_ratio.toFixed(1)}x` : '—',
            sub: divP?.free_cash_flow_coverage_ratio != null ? '自由现金流覆盖倍' : '待财报现金流归档',
            valColor: 'text-emerald-600 dark:text-emerald-400',
            role: '自由现金流对分红覆盖倍数',
            detail: '识别内生现金流派息与举债分红的核心定量测试。',
            reflection: divP?.free_cash_flow_coverage_ratio != null ? `FCF 覆盖分红 ${divP.free_cash_flow_coverage_ratio.toFixed(1)} 倍。` : '待补全现金流覆盖计算。',
          },
          {
            id: 'vital_growth_yrs',
            title: '连续增息年数',
            value: divP?.consecutive_dividend_growth_years != null ? `${divP.consecutive_dividend_growth_years} 年` : '—',
            sub: divP?.consecutive_dividend_growth_years != null ? '分红连续递增纪录' : '待历年股息序列',
            valColor: 'text-[var(--text-primary)]',
            role: '连续递增每股分红年数',
            detail: '穿越加息周期维持每股分红增长的长期纪律。',
            reflection: divP?.consecutive_dividend_growth_years != null ? `累计连续增息 ${divP.consecutive_dividend_growth_years} 年。` : '待长期分红历时记录。',
          },
          {
            id: 'vital_downside_vol',
            title: '下行半方差波动',
            value: divP?.downside_volatility_pct != null ? `${divP.downside_volatility_pct.toFixed(1)}%` : '—',
            sub: '单边下行波动测度',
            valColor: 'text-emerald-600 dark:text-emerald-400',
            role: '下行波动率',
            detail: '仅度量负向收益波动幅度。',
            reflection: divP?.downside_volatility_pct != null ? `下行半方差 ${divP.downside_volatility_pct.toFixed(1)}%。` : '待完整日K序列归档计算。',
          },
          {
            id: 'vital_moat_rating',
            title: '防御护城河定位',
            value: divP?.defensive_moat_type ? '行业实证归档' : '—',
            sub: divP?.defensive_moat_type || '待定性护城河评估',
            valColor: 'text-purple-600 dark:text-purple-400',
            role: '长期防御与造血壁垒',
            detail: '现金流稳定性与行业防御定性定位。',
            reflection: divP?.defensive_moat_type || '参考下方护城河与供应链全景模块。',
          },
        ] : [
          {
            id: 'vital_wacc',
            title: '资本成本 (WACC)',
            value: wacc?.wacc_pct != null ? `${wacc.wacc_pct.toFixed(2)}%` : '—',
            sub: wacc?.beta != null ? `Beta ${wacc.beta} CAPM加权` : '待核验无风险利率',
            valColor: 'text-[var(--text-primary)]',
            role: '估值贴现基准锚',
            detail: '代表企业股权机会成本与税后债务融资成本的加权平均总资金成本，在多阶段 DCF 模型中担任所有未来现金流的贴现分母。',
            reflection: wacc?.wacc_pct != null
              ? `当前实测 WACC 为 ${wacc.wacc_pct.toFixed(2)}%（权益成本 ${wacc.cost_of_equity_pct?.toFixed(2) ?? '—'}% · 权益权重 ${wacc.equity_weight_pct?.toFixed(1) ?? '—'}%），无虚构预设。`
              : '尚未完成实时现价、三表资本结构与对应币种无风险利率的联动测算。',
          },
          {
            id: 'vital_roe',
            title: '净资产收益率 (ROE)',
            value: roeReal != null ? `${Number(roeReal).toFixed(1)}%` : '—',
            sub: roeReal != null ? '官方三表实测回报' : '待三表归档',
            valColor: Number(roeReal) >= 20 ? 'text-rose-600 dark:text-rose-400' : 'text-[var(--text-primary)]',
            role: '股东资本造血效率',
            detail: '净利润除以归母股东权益，直观反映管理层利用股东每 1 元净资产在一年内产出的纯利润水平。',
            reflection: roeReal != null
              ? `基于核验后官方财报三表直接核算的当期 ROE 为 ${Number(roeReal).toFixed(2)}%。`
              : '缺少官方归母净资产或净利润披露，暂未输出 ROE。',
          },
          {
            id: 'vital_eva',
            title: '超额利差 (EVA Spread)',
            value: roeReal != null && wacc?.wacc_pct != null
              ? `${(Number(roeReal) - wacc.wacc_pct) >= 0 ? '+' : ''}${(Number(roeReal) - wacc.wacc_pct).toFixed(1)}%`
              : '—',
            sub: roeReal != null && wacc?.wacc_pct != null
              ? (Number(roeReal) - wacc.wacc_pct >= 0 ? 'ROE > WACC 价值创造' : '低于资本成本线')
              : '需同时具备 ROE 与 WACC',
            valColor: roeReal != null && wacc?.wacc_pct != null && (Number(roeReal) - wacc.wacc_pct) >= 0
              ? 'text-blue-600 dark:text-sky-400'
              : 'text-amber-600 dark:text-amber-400',
            role: '护城河价值创造利差',
            detail: '衡量企业净资产回报率超出综合资本成本 (ROE − WACC) 的正超额回报，是判断商业模式护城河宽窄的核心尺标。',
            reflection: roeReal != null && wacc?.wacc_pct != null
              ? `实际 ROE (${Number(roeReal).toFixed(1)}%) 与 WACC (${wacc.wacc_pct.toFixed(2)}%) 差额为 ${(Number(roeReal) - wacc.wacc_pct).toFixed(1)} 个百分点。`
              : '需先完成 ROE 与 WACC 联动计算后生成超额利差。',
          },
          {
            id: 'vital_fcf',
            title: '自由现金流转化率',
            value: fcfConvReal != null ? `${Number(fcfConvReal).toFixed(1)}%` : '—',
            sub: fcfConvReal != null ? 'FCF / 净利润' : '待现金流三表归档',
            valColor: 'text-[var(--text-primary)]',
            role: '利润含金量验真指标',
            detail: '自由现金流与会计净利润之比，检验账面盈利有多少比例转化为真金白银净现金流入。',
            reflection: fcfConvReal != null
              ? `当期实测自由现金流转化率为 ${Number(fcfConvReal).toFixed(1)}%（直接由官方 FCF ÷ 净利润算出）。`
              : '缺少完整自由现金流或净利润底账，拒绝使用模板百分比代替。',
          },
          {
            id: 'vital_dio',
            title: '存货周转天数 (DIO)',
            value: dioProbe?.estimated_dio_days != null
              ? `${dioProbe.estimated_dio_days} 天`
              : dioProbe?.status === 'NOT_APPLICABLE_OR_NO_INVENTORY'
                ? '轻资产/未单列'
                : '—',
            sub: dioProbe?.estimated_dio_days != null
              ? (dioProbe.dio_health || '存货周期实测')
              : (dioProbe?.status === 'NOT_APPLICABLE_OR_NO_INVENTORY' ? '无单独存货项' : '待财报存货科目'),
            valColor: 'text-[var(--text-primary)]',
            role: '供应链存货周转监控',
            detail: '衡量库存商品从入库到卖出变现的平均停留天数。',
            reflection: dioProbe?.estimated_dio_days != null
              ? `根据官方财报存货余额与营业成本测算，实际 DIO 为 ${dioProbe.estimated_dio_days} 天（占营收 ${dioProbe.inventory_to_revenue_pct ?? '—'}%）。`
              : (dioProbe?.note || '该标的财报未单列实体存货项目，暂不适用存货天数指标。'),
          },
          {
            id: 'vital_kmv',
            title: '偿债安全度 (KMV)',
            value: kmvDd != null ? `${Number(kmvDd).toFixed(1)}σ` : '—',
            sub: kmvDd != null
              ? (Number(kmvDd) >= 3.0 ? '远离违约警戒区' : '需关注债务压力')
              : '待KMV信用模型计算',
            valColor: kmvDd != null && Number(kmvDd) >= 3.0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-[var(--text-primary)]',
            role: '违约距离与信用度',
            detail: '基于 Merton 结构化信用模型，测算企业资产总值跌穿违约点的统计标准差距离。',
            reflection: kmvDd != null
              ? `当前实测 Merton 违约距离为 ${Number(kmvDd).toFixed(2)}σ（破产警戒参考线为 3.0σ）。`
              : (probes?.credit_kmv_probe?.note || '缺少有息债务或市值/股本底账，暂缓违约距离测算。'),
          },
        ]).map((vital) => {
          return (
            <div
              key={vital.id}
              className="bg-[var(--bg-card)] border border-[var(--border-color)] rounded-lg p-2.5 relative group hover:border-slate-300 transition-all flex flex-col justify-between"
            >
              <div className="flex items-center justify-between gap-1">
                <div className="text-[10px] text-[var(--text-muted)] font-medium truncate">
                  {vital.title}
                </div>

                <InfoTooltip
                  title={`${vital.title} 详细说明`}
                  size="sm"
                  tone="slate"
                  panelClassName="w-64 p-3"
                >
                  <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                    <span className="font-bold text-xs text-[var(--text-primary)]">
                      {vital.title}
                    </span>
                    <span className="text-[9px] px-1.5 py-0.2 rounded bg-sky-50 dark:bg-slate-800 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-slate-700 font-medium shrink-0">
                      {vital.role}
                    </span>
                  </div>
                  <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                    {vital.detail}
                  </p>
                  <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-[10px] text-[var(--text-secondary)] leading-relaxed">
                    <span className="font-semibold text-[var(--text-primary)]">【参数反映情况】：</span>
                    {vital.reflection}
                  </div>
                  <div className="mt-2 pt-1.5 border-t border-[var(--border-color)]/40 flex items-center justify-between text-[10px] text-[var(--text-muted)] font-mono">
                    <span>当前读数: <strong className="text-[var(--text-primary)]">{vital.value}</strong></span>
                    <span className="text-[var(--text-secondary)] font-semibold">{vital.sub}</span>
                  </div>
                </InfoTooltip>
              </div>

              <div className={`text-xs font-black font-mono ${vital.valColor} mt-1`}>
                {vital.value}
              </div>
              <div className="text-[9px] text-[var(--text-secondary)] truncate mt-0.5">
                {vital.sub}
              </div>
            </div>
          )
        })}
      </div>

      {/* 商业简述 */}
      <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
        {indProf?.description || aiQual?.business_model}
      </p>
    </div>
  )
}
