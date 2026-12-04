import { useCallback, useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { CandidatesData } from '../../types/api'
import type { AnalyticsFilterPreset } from '../../App'
import { getErrorMessage, showToast } from '../../utils/toast'
import { mosText, trendText } from '../../utils/marketTone'
import { ValuationIndexPill } from '../common'
import { valuationIndexNote, valuationIndexState } from '../../utils/valuationIndex'

interface SepaValueBreakoutBoardProps {
  refreshKey?: number
  onSelectTicker?: (ticker: string) => void
  onNavigateAnalyticsPreset?: (preset: Omit<AnalyticsFilterPreset, 'version'>) => void
}

const BUDGET_PRESETS = [
  { label: '不限预算', value: null },
  { label: '≤5万¥', value: 50000 },
  { label: '≤10万¥', value: 100000 },
] as const

export function SepaValueBreakoutBoard({
  refreshKey = 0,
  onSelectTicker,
  onNavigateAnalyticsPreset,
}: SepaValueBreakoutBoardProps) {
  const [market, setMarket] = useState<'ALL' | 'US' | 'JP'>('ALL')
  const [maxBudgetJpy, setMaxBudgetJpy] = useState<number | null>(null)
  const [valueOnly, setValueOnly] = useState(true)
  const [loading, setLoading] = useState(true)
  const [refreshingIdx, setRefreshingIdx] = useState(false)
  const [data, setData] = useState<CandidatesData | null>(null)

  const fetchBoard = useCallback(
    () =>
      api.getAnalyticsCandidates(market, 12, 1, '', 'ALL', undefined, {
        valueOnly,
        sortBy: 'value_quality',
        maxBudgetJpy,
      }),
    [market, maxBudgetJpy, valueOnly]
  )

  useEffect(() => {
    const controller = new AbortController()
    void api
      .getAnalyticsCandidates(market, 12, 1, '', 'ALL', controller.signal, {
        valueOnly,
        sortBy: 'value_quality',
        maxBudgetJpy,
      })
      .then((res) => {
        if (!controller.signal.aborted) setData(res.data)
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          showToast({ type: 'error', title: '加载价值共振榜单失败', message: getErrorMessage(err) })
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [market, maxBudgetJpy, valueOnly, refreshKey])

  const handleRebuildIndex = async () => {
    setRefreshingIdx(true)
    try {
      const res = await api.refreshValueIndex()
      showToast({
        type: 'success',
        title: '估值共振索引已刷新',
        message: `已重新核验 ${res.data.total_indexed} 家官方财报标的`,
      })
      const refreshed = await fetchBoard()
      setData(refreshed.data)
    } catch (err) {
      showToast({ type: 'error', title: '刷新估值索引失败', message: getErrorMessage(err) })
    } finally {
      setRefreshingIdx(false)
    }
  }

  const rows = data?.candidates || []

  return (
    <section className="glass-panel rounded-xl p-4 sm:p-5 space-y-3" aria-label="SEPA突破与价值估值共振优选榜">
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm sm:text-base font-bold text-[var(--text-primary)]">
              💎 全市场「SEPA 突破 × 基本面低估与高 ROIC」共振优选榜
            </h2>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 border border-teal-200 dark:border-teal-800">
              入选 {data?.value_quality_count ?? data?.total ?? 0} 档 · 索引 {data?.value_index_size ?? 0} 档
            </span>
          </div>
          <p className="text-[11px] text-[var(--text-muted)] mt-0.5">
            严格过滤：SEC SIC 精准行业分类 · 官方三表严格平账 · 安全边际 &gt; 0% · ROIC 跑赢 WACC · VCP 收敛与枢轴突破距离同步监控
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {(['ALL', 'US', 'JP'] as const).map((mkt) => (
            <button
              key={mkt}
              type="button"
              onClick={() => setMarket(mkt)}
              className={`px-2 py-1 text-[11px] font-semibold rounded border cursor-pointer transition-all ${
                market === mkt
                  ? 'bg-sky-600 text-white border-sky-600'
                  : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-sky-600'
              }`}
            >
              {mkt === 'ALL' ? '美日全市场' : mkt === 'US' ? '美股 US' : '日股 JP'}
            </button>
          ))}

          {BUDGET_PRESETS.map((b) => (
            <button
              key={b.label}
              type="button"
              onClick={() => setMaxBudgetJpy(b.value)}
              className={`px-2 py-1 text-[11px] font-semibold rounded border cursor-pointer transition-all ${
                maxBudgetJpy === b.value
                  ? 'bg-indigo-600 text-white border-indigo-600'
                  : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-indigo-600'
              }`}
            >
              {b.label}
            </button>
          ))}

          <button
            type="button"
            onClick={() => setValueOnly((v) => !v)}
            className={`px-2 py-1 text-[11px] font-semibold rounded border cursor-pointer transition-all ${
              valueOnly
                ? 'bg-teal-600 text-white border-teal-600'
                : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)]'
            }`}
          >
            {valueOnly ? '仅看低估共振' : '显示全部已估值'}
          </button>

          <button
            type="button"
            disabled={refreshingIdx}
            onClick={() => void handleRebuildIndex()}
            className="px-2.5 py-1 text-[11px] font-semibold rounded border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer disabled:opacity-50"
          >
            {refreshingIdx ? '重算中...' : '刷新估值榜'}
          </button>

          {onNavigateAnalyticsPreset && (
            <>
              <button
                type="button"
                onClick={() =>
                  onNavigateAnalyticsPreset({
                    market,
                    qYoyOnly: true,
                    sortBy: 'q_yoy_desc',
                  })
                }
                className="px-2.5 py-1 text-[11px] font-semibold rounded bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800 hover:bg-amber-100 cursor-pointer"
              >
                ⚡ 单季加速≥10% →
              </button>
              <button
                type="button"
                onClick={() =>
                  onNavigateAnalyticsPreset({
                    market,
                    valueOnly,
                    sortBy: 'value_quality',
                  })
                }
                className="px-2.5 py-1 text-[11px] font-semibold rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 hover:bg-sky-100 cursor-pointer"
              >
                选股器展开 →
              </button>
            </>
          )}
        </div>
      </div>

      {loading && rows.length === 0 ? (
        <div className="py-8 text-center text-xs text-[var(--text-muted)]">正在载入全市场 SEPA 与基本面估值共振排名...</div>
      ) : rows.length === 0 ? (
        <div className="py-6 text-center text-xs text-[var(--text-muted)] border border-dashed border-[var(--border-color)] rounded-lg">
          当前筛选条件 ({market} · {maxBudgetJpy ? `≤¥${maxBudgetJpy.toLocaleString()}` : '不限预算'}) 暂无同时满足低估且突破就绪的标的，可切换至“美股 US”或点击右上角“刷新估值榜”
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-color)] text-[11px] text-[var(--text-muted)] text-left">
                <th className="py-2 pr-3 font-semibold">代码 / 公司 / 官方行业 (SIC)</th>
                <th className="py-2 px-2 font-semibold text-right">最新报价</th>
                <th className="py-2 px-2 font-semibold text-right">中性 DCF</th>
                <th className="py-2 px-2 font-semibold text-right">安全边际</th>
                <th className="py-2 px-2 font-semibold text-right">EV / EBIT</th>
                <th className="py-2 px-2 font-semibold text-right">FCF 收益率</th>
                <th className="py-2 px-2 font-semibold text-right">⚡ 单季 YoY%</th>
                <th className="py-2 px-2 font-semibold text-right">ROIC (超额)</th>
                <th className="py-2 px-2 font-semibold text-right">RS / 距枢轴</th>
                <th className="py-2 pl-2 font-semibold text-right">基本面评级</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => {
                const sym = item.currency === 'JPY' ? '¥' : '$'
                const mos = item.margin_of_safety_pct
                const indexState = valuationIndexState(item)
                return (
                  <tr
                    key={`${item.market}-${item.ticker}`}
                    onClick={() => onSelectTicker?.(item.ticker)}
                    className="border-b border-[var(--border-color)]/45 hover:bg-sky-50/40 dark:hover:bg-sky-950/30 cursor-pointer transition-colors"
                  >
                    <td className="py-2 pr-3">
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono font-bold text-[var(--text-primary)]">{item.ticker}</span>
                        <span className="text-[10px] px-1 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-muted)] font-mono">
                          {item.market}
                        </span>
                        {item.sepa_stage === 'PIVOT_READY' && (
                          <span className="text-[9px] px-1 rounded bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800 font-semibold">
                            枢轴就绪
                          </span>
                        )}
                        <span className="text-[11px] text-[var(--text-secondary)] truncate max-w-[165px]">
                          {item.company_name}
                        </span>
                      </div>
                      <div className="text-[10px] text-[var(--text-muted)] mt-0.5">
                        {item.industry_name_zh || '待分类'}
                        {item.sec_sic ? ` · SIC ${item.sec_sic}` : ''}
                        {item.affordable_shares != null && item.affordable_shares > 0
                          ? ` · 当前预算可买 ${item.affordable_shares} 股 (约¥${Math.round(item.min_entry_cost_jpy || 0).toLocaleString()})`
                          : ''}
                      </div>
                    </td>
                    <td className="py-2 px-2 text-right font-mono font-semibold text-[var(--text-primary)]">
                      {item.latest_price != null ? `${sym}${Number(item.latest_price).toLocaleString(undefined, { maximumFractionDigits: 2 })}` : '—'}
                    </td>
                    <td
                      title={valuationIndexNote(item) || undefined}
                      className={`py-2 px-2 text-right font-mono font-semibold ${indexState === 'OK' ? 'text-teal-700 dark:text-teal-300' : 'text-[var(--text-muted)]'}`}
                    >
                      {indexState === 'STALE'
                        ? <ValuationIndexPill item={item} className="text-[10px]" />
                        : item.fair_value != null ? `${sym}${Number(item.fair_value).toLocaleString(undefined, { maximumFractionDigits: 2 })}` : '—'}
                      {indexState === 'UNVERIFIED' && <div><ValuationIndexPill item={item} className="text-[9px]" /></div>}
                    </td>
                    <td className={`py-2 px-2 text-right font-mono font-bold ${indexState === 'OK' ? mosText(mos) : 'text-[var(--text-muted)]'}`}>
                      {mos != null ? `${mos >= 0 ? '+' : ''}${mos.toFixed(1)}%` : '—'}
                    </td>
                    <td className="py-2 px-2 text-right font-mono text-[var(--text-secondary)]">
                      {item.ev_to_ebit != null ? `${item.ev_to_ebit.toFixed(1)}x` : '—'}
                    </td>
                    <td className="py-2 px-2 text-right font-mono text-[var(--text-secondary)]">
                      {item.fcf_yield_pct != null ? `${item.fcf_yield_pct.toFixed(1)}%` : '—'}
                    </td>
                    <td className="py-2 px-2 text-right font-mono">
                      {item.latest_quarter_yoy_pct != null ? (
                        <span
                          title={item.latest_quarter_frame ? `10-Q ${item.latest_quarter_frame}` : undefined}
                          className={
                            item.latest_quarter_yoy_pct >= 10
                              ? `${trendText(item.latest_quarter_yoy_pct)} font-bold`
                              : item.latest_quarter_yoy_pct < 0
                                ? trendText(item.latest_quarter_yoy_pct)
                                : 'text-[var(--text-secondary)]'
                          }
                        >
                          {item.latest_quarter_yoy_pct >= 0 ? '+' : ''}
                          {item.latest_quarter_yoy_pct.toFixed(1)}%
                        </span>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="py-2 px-2 text-right font-mono">
                      {item.roic_pct != null ? (
                        <span className={(item.roic_minus_wacc_pct ?? 0) > 0 ? 'text-emerald-600 dark:text-emerald-400 font-semibold' : 'text-[var(--text-muted)]'}>
                          {item.roic_pct.toFixed(1)}%
                          {item.roic_minus_wacc_pct != null ? ` (${item.roic_minus_wacc_pct >= 0 ? '+' : ''}${item.roic_minus_wacc_pct.toFixed(1)}%)` : ''}
                        </span>
                      ) : '—'}
                    </td>
                    <td className="py-2 px-2 text-right font-mono text-[11px] text-[var(--text-secondary)]">
                      {item.rs_rank != null ? `RS ${Math.round(item.rs_rank)}` : '—'}
                      {item.dist_to_pivot_pct != null ? ` · ${item.dist_to_pivot_pct >= 0 ? '+' : ''}${item.dist_to_pivot_pct.toFixed(1)}%` : ''}
                    </td>
                    <td className="py-2 pl-2 text-right">
                      {item.fundamental_rating && (
                        <span className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-semibold border ${
                          item.fundamental_rating === '买入'
                            ? 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800'
                            : item.fundamental_rating === '审慎增持'
                            ? 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800'
                            : 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800'
                        }`}>
                          {item.fundamental_rating}
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
