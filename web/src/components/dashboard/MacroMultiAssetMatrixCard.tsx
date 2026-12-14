import React from 'react'
import type { MacroMultiAssetItem } from '../../types/api'
import { FreshnessBadge, Sparkline } from '../common'
import { formatPct } from '../../utils/format'
import { trendText } from '../../utils/marketTone'

interface MacroMultiAssetMatrixCardProps {
  items?: MacroMultiAssetItem[]
  onSelectTicker?: (ticker: string) => void
}

export const MacroMultiAssetMatrixCard: React.FC<MacroMultiAssetMatrixCardProps> = ({
  items = [],
  onSelectTicker,
}) => {
  if (!items || items.length === 0) return null

  const readyCount = items.filter((x) => x.price != null).length

  return (
    <div className="bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl p-4 md:p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <span className="inline-flex items-center justify-center w-6 h-6 rounded-lg bg-amber-500/15 text-amber-600 dark:text-amber-400 text-xs font-bold">
            🌐
          </span>
          <div>
            <h2 className="text-sm font-bold text-[var(--text-primary)] tracking-tight">
              跨资产轮动与 ETF 定价矩阵（股 · 债 · 金 · 红利）
            </h2>
            <p className="text-xs text-[var(--text-muted)]">
              透视美股宽基、半导体算力、东证指数、长短久期美债与实物黄金实盘/归档水位，缺失标的不作估算
            </p>
          </div>
        </div>
        <span className="text-xs font-mono px-2 py-0.5 rounded-full bg-[var(--bg-secondary)] border border-[var(--border-color)] text-[var(--text-muted)]">
          已对齐 {readyCount}/{items.length} 标的
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
        {items.map((row) => {
          const isMissing = row.price == null
          const chgTone = trendText(row.change_pct)
          const momTone = trendText(row.momentum_20d_pct)

          return (
            <button
              key={row.ticker}
              type="button"
              disabled={isMissing}
              onClick={() => !isMissing && onSelectTicker?.(row.ticker)}
              className={`text-left p-3 rounded-lg border transition-all flex flex-col gap-1.5 ${
                isMissing
                  ? 'bg-[var(--bg-secondary)]/30 border-[var(--border-color)]/60 opacity-75 cursor-default'
                  : 'bg-[var(--bg-secondary)]/50 border-[var(--border-color)] hover:border-[var(--accent)]/60 hover:bg-[var(--bg-secondary)] cursor-pointer'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono font-bold text-xs text-[var(--text-primary)]">
                      {row.ticker}
                    </span>
                    <span className="text-xs px-1.5 py-0.2 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-muted)] truncate" title={row.group}>
                      {row.group}
                    </span>
                  </div>
                  <div className="text-xs font-medium text-[var(--text-secondary)] truncate mt-0.5">
                    {row.name_zh}
                  </div>
                  {/* 时效标签放在名称下面：放在价格栏会把左侧分组标签挤成“宽基与…” */}
                  <FreshnessBadge freshness={row.freshness} className="mt-1" />
                </div>
                <div className="text-right shrink-0">
                  <div className="font-mono font-bold text-xs text-[var(--text-primary)]">
                    {row.formatted_price}
                  </div>
                  <div className={`font-mono text-xs font-semibold ${chgTone}`}>
                    {row.change_pct_str}
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between gap-2 pt-1 border-t border-[var(--border-color)]/40">
                <div className="flex items-center gap-1.5 text-xs font-mono">
                  <span className={momTone}>
                    20 日 {formatPct(row.momentum_20d_pct, { digits: 1, signed: true })}
                  </span>
                  <span className="text-[var(--text-muted)]">·</span>
                  <span
                    className={
                      row.above_ma50 === true
                        ? 'text-emerald-600 dark:text-emerald-400'
                        : row.above_ma50 === false
                          ? 'text-amber-600 dark:text-amber-400'
                          : 'text-[var(--text-muted)]'
                    }
                  >
                    {row.above_ma50 === true ? '站上 50 日线' : row.above_ma50 === false ? '跌破 50 日线' : '50 日线 —'}
                  </span>
                </div>
                {row.sparkline_data && row.sparkline_data.length >= 2 ? (
                  <Sparkline
                    data={row.sparkline_data}
                    width={58}
                    height={18}
                    currencySymbol={row.symbol}
                  />
                ) : null}
              </div>
            </button>
          )
        })}
      </div>
    </div>
  )
}
