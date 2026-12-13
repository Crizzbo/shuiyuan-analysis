import type { LedgerScorecard } from '../../types/api'
import { formatPct } from '../../utils/format'
import { trendText } from '../../utils/marketTone'

const fmtPct = (v: number | null, signed = false) => formatPct(v, { digits: signed ? 2 : 1, signed })

/** 复盘成绩条：只统计买入价能对上当日归档收盘价的复盘记录，并说明其余记录为何不计入 */
export function LedgerScorecardStrip({ scorecard: sc }: { scorecard: LedgerScorecard }) {
  const metrics: { label: string; value: string; tone?: string }[] = [
    { label: '上涨比例', value: fmtPct(sc.win_rate_pct) },
    { label: '平均超额收益', value: fmtPct(sc.excess_alpha_mean_pct, true), tone: trendText(sc.excess_alpha_mean_pct) },
    { label: '超额收益中位数', value: fmtPct(sc.excess_alpha_median_pct, true), tone: trendText(sc.excess_alpha_median_pct) },
    { label: '落在估值区间内', value: fmtPct(sc.corridor_hit_rate_pct) },
  ]
  return (
    <div className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)] p-3 space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-xs font-bold text-[var(--text-primary)]">复盘成绩</span>
        <span className="text-[11px] text-[var(--text-muted)]">
          仅计入买入价可核实的 {sc.verified_reviews} / {sc.total_reviews} 条复盘（与当日归档收盘价偏差不超过{' '}
          {sc.baseline_tolerance_pct}%）
        </span>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        {metrics.map((m) => (
          <div key={m.label} className="rounded-lg border border-[var(--border-color)] px-3 py-2">
            <div className="text-[10px] text-[var(--text-muted)]">{m.label}</div>
            <div className={`text-sm font-bold font-mono ${m.tone ?? 'text-[var(--text-primary)]'}`}>{m.value}</div>
          </div>
        ))}
      </div>
      {sc.excluded.length > 0 && (
        <div className="text-[11px] text-[var(--text-secondary)]">
          未计入：
          {sc.excluded.map((e, i) => (
            <span key={e.reason}>
              {i > 0 && '；'}
              {e.reason_zh} {e.count} 条
            </span>
          ))}
        </div>
      )}
    </div>
  )
}
