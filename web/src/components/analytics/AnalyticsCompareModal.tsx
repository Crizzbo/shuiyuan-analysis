import type { FormEvent } from 'react'
import type { AutomatedValuationData, CompanyAnalysisData } from '../../types/api'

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

export function AnalyticsCompareModal({
  analysis,
  activeValuation,
  compareData,
  compareInputTicker,
  loadingCompare,
  sym,
  curPrice,
  onChangeCompareTicker,
  onSubmitCompare,
  onClose,
}: AnalyticsCompareModalProps) {
  const wacc = activeValuation?.capital_cost_wacc
  const ratios = activeValuation?.profitability_ratios

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="ice-panel w-full max-w-3xl rounded-2xl p-5 shadow-xl space-y-4 bg-[var(--bg-card)]"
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
        {compareData && (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-[var(--border-color)] text-[var(--text-muted)]">
                  <th className="py-2 px-2">核心指标维度</th>
                  <th className="py-2 px-3 font-mono text-[var(--text-primary)]">
                    {analysis.ticker} · {analysis.company_name}
                  </th>
                  <th className="py-2 px-3 font-mono text-sky-700 dark:text-sky-300">
                    {compareData.ticker} · {compareData.company_name}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)] font-mono">
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">现价报价</td>
                  <td className="py-2 px-3">{sym}{curPrice.toFixed(2)}</td>
                  <td className="py-2 px-3">
                    {compareData.market === 'JP' ? '¥' : '$'}
                    {Number(compareData.automated_valuation?.current_price ?? compareData.quote?.price ?? 0).toFixed(2)}
                  </td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">DCF 中性公允价</td>
                  <td className="py-2 px-3">
                    {activeValuation ? `${sym}${activeValuation.valuation_corridor.base_fair_value.value_per_share.toFixed(2)}` : '—'}
                  </td>
                  <td className="py-2 px-3">
                    {compareData.automated_valuation
                      ? `${compareData.market === 'JP' ? '¥' : '$'}${compareData.automated_valuation.valuation_corridor.base_fair_value.value_per_share.toFixed(2)}`
                      : '—'}
                  </td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">安全边际 (%)</td>
                  <td className="py-2 px-3">
                    {activeValuation ? `${activeValuation.valuation_corridor.margin_of_safety_pct.toFixed(1)}%` : '—'}
                  </td>
                  <td className="py-2 px-3">
                    {compareData.automated_valuation
                      ? `${compareData.automated_valuation.valuation_corridor.margin_of_safety_pct.toFixed(1)}%`
                      : '—'}
                  </td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">WACC (%)</td>
                  <td className="py-2 px-3">{wacc?.wacc_pct != null ? `${wacc.wacc_pct.toFixed(2)}%` : '—'}</td>
                  <td className="py-2 px-3">
                    {compareData.automated_valuation?.capital_cost_wacc?.wacc_pct != null
                      ? `${compareData.automated_valuation.capital_cost_wacc.wacc_pct.toFixed(2)}%`
                      : '—'}
                  </td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">ROE / 营业利润率</td>
                  <td className="py-2 px-3">{ratios?.roe_pct ?? '—'}% / {ratios?.operating_margin_pct ?? '—'}%</td>
                  <td className="py-2 px-3">
                    {compareData.automated_valuation?.profitability_ratios?.roe_pct ?? '—'}% /{' '}
                    {compareData.automated_valuation?.profitability_ratios?.operating_margin_pct ?? '—'}%
                  </td>
                </tr>
                <tr>
                  <td className="py-2 px-2 font-sans text-[var(--text-secondary)]">FCF 转化率 (%)</td>
                  <td className="py-2 px-3">{ratios?.fcf_conversion_pct ?? '—'}%</td>
                  <td className="py-2 px-3">{compareData.automated_valuation?.profitability_ratios?.fcf_conversion_pct ?? '—'}%</td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
