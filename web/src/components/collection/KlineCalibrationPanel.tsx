import { useCallback, useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { KlineGapItem, MarketArchiveItem, MarketReconciliationMap } from '../../types/api'
import { getErrorMessage } from '../../utils/toast'
import { CheckIcon, InfoCircleIcon, LightBulbIcon, LoadErrorNotice, ZapIcon } from '../common'
import { MISSING_VALUE, formatNumber } from '../../utils/format'

interface KlineCalibrationPanelProps {
  reconciliation: MarketReconciliationMap | null
  marketArchives: MarketArchiveItem[]
  onCalibrationAction: (action: 'BATCH_QUEUED' | 'ALIGNED' | 'RESET') => void
  onNavigateToAnalytics?: (ticker: string) => void
}

export function KlineCalibrationPanel({
  reconciliation,
  marketArchives,
  onCalibrationAction,
  onNavigateToAnalytics,
}: KlineCalibrationPanelProps) {
  const [gapMarket, setGapMarket] = useState<'ALL' | 'US' | 'JP'>('ALL')
  const [gapType, setGapType] = useState<'ALL' | 'GAPS' | 'MISSING' | 'UNDER_200' | 'READY'>('GAPS')
  const [gapSearch, setGapSearch] = useState('')
  const [gapPage, setGapPage] = useState(1)
  const [gapLoading, setGapLoading] = useState(false)
  const [gapItems, setGapItems] = useState<KlineGapItem[]>([])
  const [gapTotal, setGapTotal] = useState(0)
  const [gapTotalPages, setGapTotalPages] = useState(1)
  const [gapError, setGapError] = useState<string | null>(null)

  const loadGaps = useCallback(
    async (signal?: AbortSignal) => {
      setGapLoading(true)
      try {
        const res = await api.getCollectionKlineGaps(
          {
            q: gapSearch.trim() || undefined,
            market: gapMarket !== 'ALL' ? gapMarket : undefined,
            gap_type: gapType,
            page: gapPage,
            page_size: 20,
          },
          signal
        )
        if (signal?.aborted) return
        if (res.ok && res.data) {
          setGapItems(res.data.items || [])
          setGapTotal(res.data.total ?? 0)
          setGapTotalPages(res.data.total_pages ?? 1)
          setGapError(null)
        } else {
          setGapError(res.error?.message || '请求没有成功')
        }
      } catch (err) {
        if (!signal?.aborted) {
          setGapError(getErrorMessage(err))
        }
      } finally {
        if (!signal?.aborted) setGapLoading(false)
      }
    },
    [gapSearch, gapMarket, gapType, gapPage]
  )

  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      void loadGaps(controller.signal)
    }, 150)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [loadGaps])
  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-emerald-200/80 dark:border-emerald-500/30 bg-emerald-50/60 dark:bg-emerald-950/25 px-3.5 py-2.5 text-xs text-[var(--text-secondary)] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <CheckIcon className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
          <span>
            <strong>全自动日线同步已接管（无需手工操作）</strong>：系统启动与每日闭市后自动优先拉取美日核心投研池及基准指数 250 日 OHLCV，并在“计算分析”与悬停浮窗读取时直接启用本地最新曲线。
          </span>
        </div>
        <button
          type="button"
          onClick={() => onCalibrationAction('BATCH_QUEUED')}
          className="px-2.5 py-1 text-xs font-semibold rounded-lg bg-sky-600 hover:bg-sky-500 text-white shadow-2xs cursor-pointer transition-all inline-flex items-center gap-1 shrink-0"
        >
          <ZapIcon className="w-3 h-3" />
          <span>立即在后台补齐美股与日股</span>
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {(['us', 'jp'] as const).map((market) => {
          const data = reconciliation?.[market]
          // 没有对账读数时各项显示“—”，不拿 0 或写死的全市场家数顶替
          const known = data != null
          const corePct = data?.core_coverage_rate_pct ?? data?.coverage_rate_pct ?? null
          const totalArchived = known ? (data?.matched_count ?? 0) + (data?.no_trade_count ?? 0) : null
          const metrics: ReadonlyArray<readonly [string, number | null | undefined]> = [
            ['核心池总数', data?.core_universe_count],
            ['核心已最新', data?.core_matched_count],
            ['全盘目标日归档', totalArchived],
            ['全市场索引', data?.universe_count],
            ['平账差额', data?.balance_diff],
          ]
          const balanced = typeof data?.is_balanced === 'boolean' ? data.is_balanced : null

          return (
            <div key={market} className="ice-block rounded-xl p-4 shadow-2xs space-y-3">
              <div className="flex justify-between items-center pb-2 border-b border-[var(--border-color)]">
                <div className="flex items-center gap-2">
                  <span className="font-bold text-sm text-[var(--text-primary)]">
                    {market === 'us' ? '美股日线时序自动保鲜' : '日股日线时序自动保鲜'}
                  </span>
                  <span className={`text-xs px-2 py-0.5 rounded border font-bold ${
                    corePct != null && corePct >= 80
                      ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200/70 dark:border-emerald-500/30'
                      : 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border-sky-200/70 dark:border-sky-500/30'
                  }`}>
                    核心覆盖 {corePct != null ? `${corePct}%` : MISSING_VALUE}
                  </span>
                </div>
                <span className="text-xs text-[var(--text-muted)] font-mono">
                  目标日: {data?.target_trading_day || '最新交易日'}
                </span>
              </div>

              <div className="grid grid-cols-5 gap-2 text-center">
                {metrics.map(([label, val]) => (
                  <div key={label} className="bg-[var(--surface-color)]/80 p-2 rounded-lg border border-[var(--border-color)]/70">
                    <div className="text-xs text-[var(--text-muted)] truncate">{label}</div>
                    <div className="text-sm font-bold font-mono text-[var(--text-primary)] mt-0.5">
                      {typeof val === 'number' ? formatNumber(val) : MISSING_VALUE}
                    </div>
                  </div>
                ))}
              </div>

              <div className="space-y-1.5 pt-1 border-t border-[var(--border-color)]/50">
                <div className="text-xs text-[var(--text-secondary)] leading-relaxed flex flex-wrap items-center justify-between gap-2">
                  <span>
                    状态: {balanced === null ? '暂无对账读数' : balanced ? '各项家数对得上' : '有股票还没对上'} · 全盘覆盖 {data?.coverage_rate_pct != null ? `${data.coverage_rate_pct}%` : MISSING_VALUE}
                  </span>
                  <span className={`text-xs font-mono inline-flex items-center gap-1 ${
                    balanced === null ? 'text-[var(--text-muted)]' : balanced ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'
                  }`}>
                    {balanced === null ? (
                      <span>平账检验: {MISSING_VALUE}</span>
                    ) : balanced ? (
                      <>
                        <CheckIcon className="w-3 h-3" />
                        <span>平账检验: 差额为0</span>
                      </>
                    ) : (
                      <>
                        <InfoCircleIcon className="w-3 h-3" />
                        <span>平账检验: 存在差额</span>
                      </>
                    )}
                  </span>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed bg-[var(--surface-color)]/70 p-2 rounded-lg border border-[var(--border-color)]/60 flex items-start gap-1.5">
                  <LightBulbIcon className="w-3.5 h-3.5 text-amber-500 shrink-0 mt-0.5" />
                  <span>
                    <strong>怎么更新</strong>：服务开着时会先补齐目标日（{data?.target_trading_day || '最新交易日'}）核心观察股票的日线，其余股票在后台分批补上。
                  </span>
                </p>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border-color)]/60">
                  <div className="text-xs text-[var(--text-muted)] font-medium">可选校准操作:</div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onCalibrationAction('ALIGNED')}
                      className="px-2.5 py-1 text-xs font-bold rounded-lg bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 border border-emerald-200 dark:border-emerald-500/35 cursor-pointer transition-all"
                    >
                      确认平账状态
                    </button>
                    <button
                      type="button"
                      onClick={() => onCalibrationAction('RESET')}
                      className="px-2 py-1 text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg cursor-pointer transition-all"
                    >
                      重新扫描
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )
        })}
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)]">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="font-bold text-[var(--text-primary)] mr-1">全市场 K 线缺口排查:</span>
            {(['GAPS', 'MISSING', 'UNDER_200', 'READY', 'ALL'] as const).map((gt) => (
              <button
                key={gt}
                type="button"
                onClick={() => {
                  setGapType(gt)
                  setGapPage(1)
                }}
                className={`px-2 py-1 rounded-lg text-xs font-bold cursor-pointer ${
                  gapType === gt
                    ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white'
                    : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border border-[var(--border-color)]'
                }`}
              >
                {gt === 'GAPS' && '存在缺口 (<200日)'}
                {gt === 'MISSING' && '零K线缺失'}
                {gt === 'UNDER_200' && '不足200日'}
                {gt === 'READY' && '已满 200 日'}
                {gt === 'ALL' && '全市场'}
              </button>
            ))}
            {(['ALL', 'US', 'JP'] as const).map((mkt) => (
              <button
                key={mkt}
                type="button"
                onClick={() => {
                  setGapMarket(mkt)
                  setGapPage(1)
                }}
                className={`px-2 py-1 rounded-lg text-xs font-bold cursor-pointer ${
                  gapMarket === mkt
                    ? 'bg-sky-700 text-white'
                    : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border border-[var(--border-color)]'
                }`}
              >
                {mkt === 'ALL' ? '全市场' : mkt}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2">
            <input
              type="text"
              value={gapSearch}
              onChange={(e) => {
                setGapSearch(e.target.value)
                setGapPage(1)
              }}
              placeholder="搜索代码 / 公司..."
              className="px-2.5 py-1 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] font-mono w-44"
            />
            <span className="text-xs text-[var(--text-muted)] font-mono">
              命中 {gapError && gapItems.length === 0 ? '—' : formatNumber(gapTotal)} 家
            </span>
          </div>
        </div>

        <LoadErrorNotice
          message={gapError}
          subject="日线缺口清单"
          hasStaleData={gapItems.length > 0}
          onRetry={() => void loadGaps()}
        />
        <div className="rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)] divide-y divide-[var(--border-color)]/50 font-mono text-xs overflow-hidden">
          {gapLoading && gapItems.length === 0 ? (
            <div className="py-6 text-center text-[var(--text-muted)] font-sans">
              正在扫描全市场 250 日 K 线归档状态...
            </div>
          ) : gapItems.length > 0 ? (
            gapItems.map((item) => (
              <div
                key={`${item.market}-${item.ticker}`}
                className="py-2 px-3 flex flex-wrap items-center justify-between gap-2 hover:bg-sky-50/40 dark:hover:bg-sky-900/20"
              >
                <div className="flex items-center gap-2 min-w-0">
                  {onNavigateToAnalytics ? (
                    <button
                      type="button"
                      onClick={() => onNavigateToAnalytics(item.ticker)}
                      className="font-bold text-sky-700 dark:text-sky-300 hover:underline cursor-pointer"
                    >
                      {item.ticker}
                    </button>
                  ) : (
                    <span className="font-bold text-[var(--text-primary)]">{item.ticker}</span>
                  )}
                  <span className="text-xs px-1.5 py-0.2 rounded bg-sky-100 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 font-sans">
                    {item.market}
                  </span>
                  <span className="text-[var(--text-secondary)] font-sans truncate max-w-[260px]" title={item.company_name}>
                    {item.company_name}
                  </span>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="text-[var(--text-secondary)]">
                    {item.bars_count} 条日线 · {item.last_date ? `最新 ${item.last_date}` : '暂无日线档案'}
                  </span>
                  <span
                    className={`text-xs px-2 py-0.5 rounded font-sans font-bold border ${
                      item.gap_status === 'READY'
                        ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                        : item.gap_status === 'UNDER_200'
                        ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                        : 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
                    }`}
                  >
                    {item.gap_status === 'READY' ? '已满 200 日' : item.gap_status === 'UNDER_200' ? '不足200日' : '完全缺失'}
                  </span>
                </div>
              </div>
            ))
          ) : marketArchives.length > 0 && !gapSearch && gapType === 'ALL' && gapMarket === 'ALL' ? (
            marketArchives.slice(0, 20).map((arch) => (
              <div key={`${arch.market}-${arch.symbol}`} className="py-1.5 px-3 flex items-center justify-between">
                <span className="font-bold text-[var(--text-primary)]">{arch.symbol}</span>
                <span className="text-[var(--text-secondary)]">{arch.market} · {arch.count} 条日线 · 最新 {arch.last_date}</span>
              </div>
            ))
          ) : (
            <div className="py-6 text-center text-[var(--text-muted)] font-sans">
              {gapError
                ? '日线缺口清单没有读到，暂时无法显示'
                : '当前筛选条件下无匹配 K 线记录，可切换“全市场”或调整关键词查看。'}
            </div>
          )}
        </div>

        {gapTotalPages > 1 && (
          <div className="flex items-center justify-between text-xs font-mono text-[var(--text-secondary)] px-1">
            <span>
              第 {gapPage} / {gapTotalPages} 页 · 共 {formatNumber(gapTotal)} 家
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={gapPage <= 1}
                onClick={() => setGapPage((p) => Math.max(1, p - 1))}
                className="px-2.5 py-1 rounded border border-[var(--border-color)] bg-[var(--bg-card)] disabled:opacity-40 cursor-pointer"
              >
                上一页
              </button>
              <button
                type="button"
                disabled={gapPage >= gapTotalPages}
                onClick={() => setGapPage((p) => Math.min(gapTotalPages, p + 1))}
                className="px-2.5 py-1 rounded border border-[var(--border-color)] bg-[var(--bg-card)] disabled:opacity-40 cursor-pointer"
              >
                下一页
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
