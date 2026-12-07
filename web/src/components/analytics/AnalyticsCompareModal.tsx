import type { FormEvent } from 'react'
import type { AutomatedValuationData, CompanyAnalysisData } from '../../types/api'
import { formatMultiple, formatNumber, formatPct } from '../../utils/format'

interface AnalyticsCompareModalProps {
  analysis: CompanyAnalysisData
  activeValuation: AutomatedValuationData | null | undefined
  compareData: CompanyAnalysisData | null
  compareInputTicker: string
  loadingCompare: boolean
  sym: string
  curPrice: number
  onChangeCompareTicker: (ticker: string) => void
  onSubmitCompare: (e: FormEvent) => void | Promise<void>
  onClose: () => void
}

interface CompareColumnSummary {
  priceText: string
  fairText: string
  mosText: string
  waccBetaText: string
  profitabilityText: string
  fcfConvText: string
  multiplesText: string
  roicSpreadText: string
  industryText: string
  gmDioText: string
  sepaRsText: string
  pricingText: string
  upstreamText: string
}

function buildCompareColumn(
  item: CompanyAnalysisData,
  valOverride?: AutomatedValuationData | null
): CompareColumnSummary {
  const val = valOverride ?? item.automated_valuation
  const ccy = item.market === 'JP' ? '¥' : '$'
  const price = Number(val?.current_price ?? item.quote?.price ?? 0)
  const fair = val?.valuation_corridor?.base_fair_value?.value_per_share
  const mos = val?.valuation_corridor?.margin_of_safety_pct
  const wacc = val?.capital_cost_wacc
  const ratios = val?.profitability_ratios
  const mults = val?.valuation_multiples

  const ind = item.industry_profile
  const econ = ind?.economic_structure
  const cmp = ind?.company_vs_industry
  const sc = ind?.supply_chain_dynamics
  const plan = item.trading_execution_plan
  const dioDays = cmp?.actual_dio_days ?? item.quantitative_probes?.inventory_dio_probe?.estimated_dio_days
  const gmPct = cmp?.actual_gross_margin_pct ?? ratios?.gross_margin_pct
  const upstream =
    sc?.upstream_bottlenecks && sc.upstream_bottlenecks.length > 0
      ? sc.upstream_bottlenecks.slice(0, 2).join('；')
      : item.ai_qualitative_analysis?.supply_chain_analysis?.upstream_suppliers?.core_suppliers || '—'

  return {
    priceText: price > 0 ? `${ccy}${formatNumber(price, { digits: 2 })}` : '—',
    fairText: fair != null ? `${ccy}${formatNumber(fair, { digits: 2 })}` : '—',
    mosText: formatPct(mos, { digits: 1 }),
    waccBetaText:
      wacc?.wacc_pct != null
        ? `${formatPct(wacc.wacc_pct, { digits: 2 })} / β=${formatNumber(wacc.beta, { digits: 2 })}`
        : wacc?.beta != null
          ? `β=${formatNumber(wacc.beta, { digits: 2 })}`
          : '—',
    profitabilityText: `${ratios?.roe_pct ?? '—'}% / ${ratios?.operating_margin_pct ?? '—'}%`,
    fcfConvText: `${ratios?.fcf_conversion_pct ?? '—'}%`,
    multiplesText: `EV/EBIT ${formatMultiple(mults?.ev_to_ebit, { digits: 1 })} · FCF率 ${formatPct(mults?.fcf_yield_pct, { digits: 1 })}`,
    roicSpreadText:
      mults?.roic_pct != null
        ? `ROIC ${formatPct(mults.roic_pct, { digits: 1 })} (利差 ${mults.roic_minus_wacc_pct != null ? `${mults.roic_minus_wacc_pct > 0 ? '+' : ''}${formatPct(mults.roic_minus_wacc_pct, { digits: 1 })}` : '—'})`
        : '—',
    industryText: ind
      ? `${ind.sector_name_zh} · ${ind.industry_name_zh}${ind.sec_sic ? ` [SIC ${ind.sec_sic}]` : ''}${econ?.typical_markup_ratio ? ` (Hall ${formatMultiple(econ.typical_markup_ratio, { digits: 2 })})` : ''}`
      : '—',
    gmDioText: `毛利 ${formatPct(gmPct, { digits: 1 })}${cmp?.gross_margin_verdict ? ` (${cmp.gross_margin_verdict})` : ''} · DIO ${dioDays != null ? `${Math.round(dioDays)}天` : '—'}`,
    sepaRsText: `${plan?.trend_stage_zh || item.quantitative_probes?.timing_and_ohlcv_probe?.sepa_telemetry?.trend_stage_zh || '—'} · RS ${plan?.rs_rank ?? '—'}`,
    pricingText: sc?.pricing_power_verdict || '—',
    upstreamText: upstream,
  }
}

export function AnalyticsCompareModal({
  analysis,
  activeValuation,
  compareData,
  compareInputTicker,
  loadingCompare,
  onChangeCompareTicker,
  onSubmitCompare,
  onClose,
}: AnalyticsCompareModalProps) {
  const left = buildCompareColumn(analysis, activeValuation)
  const right = compareData ? buildCompareColumn(compareData) : null

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="ice-panel w-full max-w-4xl max-h-[85vh] overflow-y-auto rounded-2xl p-5 shadow-xl space-y-4 bg-[var(--bg-card)]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-[var(--border-color)] pb-3">
          <div className="font-bold text-sm text-[var(--text-primary)]">
            双标的横向对比：{analysis.ticker} vs {compareData?.ticker || compareInputTicker}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-xs px-2 py-1 rounded border border-[var(--border-color)] text-[var(--text-secondary)] cursor-pointer"
          >
            关闭 ✕
          </button>
        </div>
        <form onSubmit={(e) => void onSubmitCompare(e)} className="flex items-center gap-2 text-xs">
          <span className="text-[var(--text-secondary)]">对比标的代码:</span>
          <input
            type="text"
            value={compareInputTicker}
            onChange={(e) => onChangeCompareTicker(e.target.value.toUpperCase())}
            placeholder="输入代码 如 AAPL / MSFT / 8035"
            className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 font-mono text-xs text-[var(--text-primary)]"
          />
          <button
            type="submit"
            disabled={loadingCompare}
            className="px-3 py-1 rounded bg-sky-600 text-white font-semibold cursor-pointer disabled:opacity-50"
          >
            {loadingCompare ? '拉取中…' : '载入对比'}
          </button>
        </form>
        {compareData && right && (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-[var(--border-color)] text-[var(--text-muted)]">
                  <th className="py-2 px-2 w-36">核心维度</th>
                  <th className="py-2 px-3 font-mono text-[var(--text-primary)]">
                    {analysis.ticker} · {analysis.company_name}
                  </th>
                  <th className="py-2 px-3 font-mono text-sky-700 dark:text-sky-300">
                    {compareData.ticker} · {compareData.company_name}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)] font-mono align-top">
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">行业与 Hall 加价</td>
                  <td className="py-2 px-3 font-sans">{left.industryText}</td>
                  <td className="py-2 px-3 font-sans">{right.industryText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">毛利对标 / DIO</td>
                  <td className="py-2 px-3 font-sans">{left.gmDioText}</td>
                  <td className="py-2 px-3 font-sans">{right.gmDioText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">现价报价</td>
                  <td className="py-2 px-3">{left.priceText}</td>
                  <td className="py-2 px-3">{right.priceText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">DCF 中性公允价</td>
                  <td className="py-2 px-3">{left.fairText}</td>
                  <td className="py-2 px-3">{right.fairText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">安全边际 (%)</td>
                  <td className="py-2 px-3">{left.mosText}</td>
                  <td className="py-2 px-3">{right.mosText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">WACC / 实测 Beta</td>
                  <td className="py-2 px-3">{left.waccBetaText}</td>
                  <td className="py-2 px-3">{right.waccBetaText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">ROE / 营业利润率</td>
                  <td className="py-2 px-3">{left.profitabilityText}</td>
                  <td className="py-2 px-3">{right.profitabilityText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">FCF 转化率 (%)</td>
                  <td className="py-2 px-3">{left.fcfConvText}</td>
                  <td className="py-2 px-3">{right.fcfConvText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">EV/EBIT · FCF 收益率</td>
                  <td className="py-2 px-3">{left.multiplesText}</td>
                  <td className="py-2 px-3">{right.multiplesText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">ROIC vs WACC 利差</td>
                  <td className="py-2 px-3">{left.roicSpreadText}</td>
                  <td className="py-2 px-3">{right.roicSpreadText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">SEPA 阶段 / RS</td>
                  <td className="py-2 px-3 font-sans">{left.sepaRsText}</td>
                  <td className="py-2 px-3 font-sans">{right.sepaRsText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">产业链定价权</td>
                  <td className="py-2 px-3 font-sans leading-relaxed">{left.pricingText}</td>
                  <td className="py-2 px-3 font-sans leading-relaxed">{right.pricingText}</td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">核心上游瓶颈</td>
                  <td className="py-2 px-3 font-sans leading-relaxed">{left.upstreamText}</td>
                  <td className="py-2 px-3 font-sans leading-relaxed">{right.upstreamText}</td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
