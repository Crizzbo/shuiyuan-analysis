import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { api, ensureOk } from '../../services/api'
import type { CandidatesData } from '../../types/api'
import type { AnalyticsFilterPreset } from '../../App'
import { getErrorMessage, showToast } from '../../utils/toast'
import { mosText, trendText } from '../../utils/marketTone'
import { DebtStrainPill, LoadErrorNotice, ValuationIndexPill } from '../common'
import { formatMoney, formatMultiple, formatPct } from '../../utils/format'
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

/** 一组分段按钮：左侧小标签，右侧连在一起的按钮，选中项统一用天蓝色 */
function SegmentGroup({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center gap-1.5" role="group" aria-label={label}>
      <span className="text-xs text-[var(--text-muted)]">{label}</span>
      <div className="inline-flex rounded-md border border-[var(--border-color)] bg-[var(--surface-color)] p-0.5">{children}</div>
    </div>
  )
}

function SegmentButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={`px-2 py-0.5 text-xs font-semibold rounded cursor-pointer transition-colors whitespace-nowrap ${
        active ? 'bg-sky-600 text-white' : 'text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300'
      }`}
    >
      {children}
    </button>
  )
}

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
  const [boardError, setBoardError] = useState<string | null>(null)
  const [reloadTick, setReloadTick] = useState(0)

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
      .then(ensureOk)
      .then((board) => {
        if (controller.signal.aborted) return
        setData(board)
        setBoardError(null)
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setBoardError(getErrorMessage(err))
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [market, maxBudgetJpy, valueOnly, refreshKey, reloadTick])

  const handleRebuildIndex = async () => {
    setRefreshingIdx(true)
    try {
      const indexed = ensureOk(await api.refreshValueIndex())
      showToast({
        type: 'success',
        title: '估值榜已刷新',
        message: `已按官方财报重新测算 ${indexed.total_indexed} 家公司`,
      })
      setData(ensureOk(await fetchBoard()))
      setBoardError(null)
    } catch (err) {
      showToast({ type: 'error', title: '估值榜刷新失败', message: getErrorMessage(err) })
    } finally {
      setRefreshingIdx(false)
    }
  }

  const rows = data?.candidates || []

  return (
    <section className="glass-panel rounded-xl p-4 sm:p-5 space-y-3" aria-label="趋势突破与估值共振候选榜">
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm sm:text-base font-bold text-[var(--text-primary)]">
              价值低估且走势接近突破的股票
            </h2>
            <span className="px-2 py-0.5 rounded-full text-xs font-mono font-semibold bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300 border border-teal-200 dark:border-teal-800">
              入选 {data ? `${data.value_quality_count ?? data.total ?? 0} 只` : '—'} · 已测算估值 {data ? `${data.value_index_size ?? 0} 只` : '—'}
            </span>
          </div>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            同时满足两个条件的股票：按官方财报测算的价值高于现价，且走势与形态接近突破
          </p>
        </div>
      </div>

      {/* 筛选条：市场、预算、筛选三组分段按钮，选中态统一一种颜色；刷新与跳转放在右侧 */}
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2" data-testid="sepa-board-controls">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <SegmentGroup label="市场">
            {(['ALL', 'US', 'JP'] as const).map((mkt) => (
              <SegmentButton key={mkt} active={market === mkt} onClick={() => setMarket(mkt)}>
                {mkt === 'ALL' ? '美日全市场' : mkt === 'US' ? '美股' : '日股'}
              </SegmentButton>
            ))}
          </SegmentGroup>
          <SegmentGroup label="预算">
            {BUDGET_PRESETS.map((b) => (
              <SegmentButton key={b.label} active={maxBudgetJpy === b.value} onClick={() => setMaxBudgetJpy(b.value)}>
                {b.label}
              </SegmentButton>
            ))}
          </SegmentGroup>
          <SegmentGroup label="筛选">
            <SegmentButton active={valueOnly} onClick={() => setValueOnly(true)}>
              只看低估且接近突破
            </SegmentButton>
            <SegmentButton active={!valueOnly} onClick={() => setValueOnly(false)}>
              全部已测算估值
            </SegmentButton>
          </SegmentGroup>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            disabled={refreshingIdx}
            onClick={() => void handleRebuildIndex()}
            className="px-2.5 py-1 text-xs font-semibold rounded-md border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer disabled:opacity-50"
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
                title="到计算分析页，列出最新一季营收同比增长不低于 10% 的股票"
                className="px-2.5 py-1 text-xs font-semibold rounded-md border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 cursor-pointer"
              >
                最新一季营收增≥10% →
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
                title="到计算分析页，用同样的条件查看完整名单"
                className="px-2.5 py-1 text-xs font-semibold rounded-md border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 cursor-pointer"
              >
                在选股器里看全部 →
              </button>
            </>
          )}
        </div>
      </div>

      <LoadErrorNotice message={boardError} subject="候选榜" hasStaleData={rows.length > 0} onRetry={() => setReloadTick((n) => n + 1)} />
      {loading && rows.length === 0 ? (
        <div className="py-8 text-center text-xs text-[var(--text-muted)]">正在读取估值与走势筛选结果…</div>
      ) : boardError && !data ? null : rows.length === 0 ? (
        <div className="py-6 text-center text-xs text-[var(--text-muted)] border border-dashed border-[var(--border-color)] rounded-lg">
          {(data?.value_index_size ?? 0) === 0
            ? '还没有测算过估值，暂时无法筛选。点右侧的“刷新估值榜”，用本地已归档的官方财报测算。'
            : `已测算估值的 ${data?.value_index_size} 只股票里，当前条件（${market} · ${maxBudgetJpy ? `不超过 ${formatMoney(maxBudgetJpy, 'JP')}` : '不限预算'}）下没有同时满足价值低估与走势接近突破的。`}
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-color)] text-xs text-[var(--text-muted)] text-left">
                <th className="py-2 pr-3 font-semibold">代码 / 公司 / 官方行业</th>
                <th className="py-2 px-2 font-semibold text-right">最新报价</th>
                <th className="py-2 px-2 font-semibold text-right">中性情景估值</th>
                <th className="py-2 px-2 font-semibold text-right">安全边际</th>
                <th className="py-2 px-2 font-semibold text-right">企业价值 / 营业利润</th>
                <th className="py-2 px-2 font-semibold text-right">自由现金流收益率</th>
                <th className="py-2 px-2 font-semibold text-right">单季营收同比</th>
                <th className="py-2 px-2 font-semibold text-right">投入资本回报率（超额）</th>
                <th className="py-2 px-2 font-semibold text-right">相对强度 / 距突破位</th>
                <th className="py-2 pl-2 font-semibold text-right">基本面评级</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => {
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
                        <span className="text-xs px-1 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-muted)] font-mono">
                          {item.market}
                        </span>
                        {item.sepa_stage === 'PIVOT_READY' && (
                          <span className="text-xs px-1 rounded bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800 font-semibold">
                            枢轴就绪
                          </span>
                        )}
                        <DebtStrainPill strain={item.debt_strain} className="text-xs" />
                        <span className="text-xs text-[var(--text-secondary)] truncate max-w-[165px]">
                          {item.company_name}
                        </span>
                      </div>
                      <div className="text-xs text-[var(--text-muted)] mt-0.5">
                        {item.industry_name_zh || '待分类'}
                        {item.sec_sic ? ` · SIC ${item.sec_sic}` : ''}
                        {item.affordable_shares != null && item.affordable_shares > 0
                          ? ` · 当前预算可买 ${item.affordable_shares} 股 (约${formatMoney(item.min_entry_cost_jpy, 'JP')})`
                          : ''}
                      </div>
                    </td>
                    <td className="py-2 px-2 text-right font-mono font-semibold text-[var(--text-primary)]">
                      {formatMoney(item.latest_price, item.market)}
                    </td>
                    <td
                      title={valuationIndexNote(item) || undefined}
                      className={`py-2 px-2 text-right font-mono font-semibold ${indexState === 'OK' ? 'text-teal-700 dark:text-teal-300' : 'text-[var(--text-muted)]'}`}
                    >
                      {indexState === 'STALE'
                        ? <ValuationIndexPill item={item} className="text-xs" />
                        : formatMoney(item.fair_value, item.market)}
                      {indexState === 'UNVERIFIED' && <div><ValuationIndexPill item={item} className="text-xs" /></div>}
                    </td>
                    <td className={`py-2 px-2 text-right font-mono font-bold ${indexState === 'OK' && !item.debt_strain ? mosText(mos) : 'text-[var(--text-muted)]'}`}>
                      {formatPct(mos, { digits: 1, signed: true })}
                    </td>
                    <td className="py-2 px-2 text-right font-mono text-[var(--text-secondary)]">
                      {formatMultiple(item.ev_to_ebit)}
                    </td>
                    <td className="py-2 px-2 text-right font-mono text-[var(--text-secondary)]">
                      {formatPct(item.fcf_yield_pct)}
                    </td>
                    <td className="py-2 px-2 text-right font-mono">
                      {item.latest_quarter_yoy_pct != null ? (
                        <span
                          title={item.latest_quarter_frame ? `季报 ${item.latest_quarter_frame}` : undefined}
                          className={
                            item.latest_quarter_yoy_pct >= 10
                              ? `${trendText(item.latest_quarter_yoy_pct)} font-bold`
                              : item.latest_quarter_yoy_pct < 0
                                ? trendText(item.latest_quarter_yoy_pct)
                                : 'text-[var(--text-secondary)]'
                          }
                        >
                          {formatPct(item.latest_quarter_yoy_pct, { signed: true })}
                        </span>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="py-2 px-2 text-right font-mono">
                      {item.roic_pct != null ? (
                        <span className={(item.roic_minus_wacc_pct ?? 0) > 0 ? 'text-emerald-600 dark:text-emerald-400 font-semibold' : 'text-[var(--text-muted)]'}>
                          {formatPct(item.roic_pct)}
                          {item.roic_minus_wacc_pct != null ? ` (${formatPct(item.roic_minus_wacc_pct, { signed: true })})` : ''}
                        </span>
                      ) : '—'}
                    </td>
                    <td className="py-2 px-2 text-right font-mono text-xs text-[var(--text-secondary)]">
                      {item.rs_rank != null ? `RS ${Math.round(item.rs_rank)}` : '—'}
                      {item.dist_to_pivot_pct != null ? ` · ${formatPct(item.dist_to_pivot_pct, { signed: true })}` : ''}
                    </td>
                    <td className="py-2 pl-2 text-right">
                      {item.fundamental_rating && (
                        <span className={`inline-block px-1.5 py-0.5 rounded text-xs font-semibold border ${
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
