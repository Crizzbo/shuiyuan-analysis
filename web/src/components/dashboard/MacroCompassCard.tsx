import type { HolisticMarketSynthesis, MarketQuoteItem, MarketRegimeData, QuoteFreshness } from '../../types/api'
import { MISSING_VALUE, changeBadgeClass, directionFromFlag, formatMoney } from '../../utils/format'
import { MarketVerdictPanel } from './MarketVerdictPanel'
import {
  CompassIcon,
  FreshnessBadge,
  InfoTooltip,
  Sparkline,
  TrendUpIcon,
  TrendDownIcon,
} from '../common'

interface BenchmarkIndexItem {
  ticker: string
  nameZh: string
  desc: string
  detail: string
  param_reflection?: string
  market: string
  currency: string
  symbol: string
  change: string
  change_pct: string
  is_up: boolean | null
  data_status: string
  data_status_zh: string
  freshness?: QuoteFreshness | null
  formatted_price?: string
  sparkline_data?: number[]
  sparkline_dates?: string[]
  sparkline_basis?: string
  sparkline_period?: string
  quote: MarketQuoteItem
}

interface MacroGaugeItem {
  id: string
  nameZh: string
  value: string
  role: string
  status: string
  status_code?: string
  tone: 'warning' | 'accent' | 'info' | 'good'
  detail: string
  param_reflection?: string
  data_status?: string
  data_status_zh?: string
  freshness?: QuoteFreshness | null
}

interface MacroCompassCardProps {
  benchmarkDate?: string
  benchmarkNote?: string
  marketRegime?: MarketRegimeData
  holisticSynthesis?: HolisticMarketSynthesis
  benchmarkIndices: BenchmarkIndexItem[]
  macroGauges: MacroGaugeItem[]
  onNavigateTab: (tabId: string) => void
  onSelectTicker?: (ticker: string) => void
}

export function MacroCompassCard({
  benchmarkDate,
  benchmarkNote,
  marketRegime,
  holisticSynthesis,
  benchmarkIndices,
  macroGauges,
  onNavigateTab,
  onSelectTicker,
}: MacroCompassCardProps) {
  return (
    <div className="ice-panel rounded-xl p-5 shadow-sm space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-[var(--border-color)]/60 gap-2">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-[#0284c7] via-[#0369a1] to-[#082f49] border border-[#38bdf8]/40 flex items-center justify-center text-white shadow-xs shrink-0 relative overflow-hidden">
            <CompassIcon className="w-5 h-5 text-sky-200" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-bold text-[var(--text-primary)]">
                大盘研判
              </h2>
            </div>
            <p className="text-xs text-[var(--text-muted)] mt-0.5">
              美股与日股的大盘结论，以及它依据的指数、利率与波动读数
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs px-2.5 py-1 rounded-full bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)] font-mono">
            基准: {benchmarkDate || '日期未返回'}{benchmarkNote ? ` (${benchmarkNote})` : ''}
          </span>
        </div>
      </div>

      <MarketVerdictPanel
        regime={marketRegime}
        synthesis={holisticSynthesis}
        onOpenNews={() => onNavigateTab('intelligence')}
      />

      {/* 双市场核心基准卡片阵列 */}
      <div className="space-y-3 pt-1">
        <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-secondary)]">
          <div className="flex items-center gap-1.5">
            <span>美日核心基准指数</span>
            <span className="text-xs text-[var(--text-muted)] font-normal hidden sm:inline">
              · 点击右上角感叹号图标聚焦查看详细图表说明
            </span>
          </div>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {benchmarkIndices.map((idx) => {
            const q = idx.quote
            const dir = directionFromFlag(idx.is_up, idx.change_pct)  // 没有涨跌读数为 null：不着涨跌色；恰好为 0 为平
            const chgPct = idx.change_pct || MISSING_VALUE

            return (
              <div
                key={idx.ticker}
                role={onSelectTicker ? 'button' : undefined}
                tabIndex={onSelectTicker ? 0 : undefined}
                onClick={() => onSelectTicker?.(idx.ticker)}
                onKeyDown={(e) => {
                  if (onSelectTicker && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault()
                    onSelectTicker(idx.ticker)
                  }
                }}
                title={onSelectTicker ? `点击下钻分析 ${idx.ticker} (${idx.nameZh})` : undefined}
                className={`ice-block ${dir === 'up' ? 'flame-surge' : dir === 'down' ? 'frost-crystal' : ''} ${onSelectTicker ? 'cursor-pointer hover:ring-1 hover:ring-sky-400/60' : ''} rounded-xl p-3.5 flex flex-col justify-between transition-all group relative`}
              >
                <div>
                  {/* 时效标签带日期，卡片窄时整组换到下一行，不把右侧说明图标挤出卡片 */}
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className="font-mono font-bold text-xs text-[var(--text-primary)] group-hover:text-sky-700 dark:group-hover:text-sky-300 transition-colors">
                      {idx.ticker}
                    </span>

                    <div className="flex items-center gap-1.5 shrink-0 ml-auto">
                      <FreshnessBadge freshness={idx.freshness} />

                      <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
                        <InfoTooltip
                        title={`${idx.nameZh} 详细说明`}
                        size="md"
                        tone="slate"
                        panelClassName="w-64 p-3"
                      >
                        <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span className="font-mono font-bold text-xs text-[var(--text-primary)]">
                              {idx.ticker}
                            </span>
                            <span className="text-xs text-[var(--text-secondary)] font-medium truncate">
                              {idx.nameZh}
                            </span>
                          </div>
                          <span className="text-xs px-1.5 py-0.2 rounded bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)] font-medium shrink-0">
                            {idx.desc}
                          </span>
                        </div>
                        <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                          {idx.detail}
                        </p>
                        {idx.param_reflection && (
                          <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-xs text-[var(--text-secondary)] leading-relaxed">
                            <span className="font-semibold text-[var(--text-primary)]">【参数反映情况】：</span>
                            {idx.param_reflection}
                          </div>
                        )}
                        <div className="mt-2 pt-1.5 border-t border-[var(--border-color)]/60 flex items-center justify-between text-xs text-[var(--text-muted)] font-mono">
                          <span>市场: {idx.market}</span>
                          <span>货币: {idx.currency}</span>
                          <FreshnessBadge freshness={idx.freshness} />
                        </div>
                      </InfoTooltip>
                      </span>
                    </div>
                  </div>

                  <div className="text-xs text-[var(--text-muted)] truncate mt-1">
                    {idx.nameZh}
                  </div>

                  <div className="text-lg font-black font-mono mt-1.5 tracking-tight truncate">
                    {idx.formatted_price || q?.formatted_price || formatMoney(q?.price, idx.market)}
                  </div>

                  <div className="flex items-center justify-between gap-2 mt-1 text-xs font-mono font-bold">
                    <span className={`inline-flex items-center gap-0.5 px-2 py-0.5 rounded border shrink-0 ${
                      dir === null ? 'border-[var(--border-color)] text-[var(--text-muted)]' : `${changeBadgeClass(dir)} ${dir === 'up' ? 'font-black' : 'font-bold'}`
                    }`}>
                      {dir === 'up' ? <TrendUpIcon className="w-2.5 h-2.5 stroke-[3] text-rose-600" /> : dir === 'down' ? <TrendDownIcon className="w-2.5 h-2.5 stroke-[3] text-blue-600" /> : null}
                      <span>{chgPct}</span>
                    </span>
                    {(() => {
                      const sparkData = idx.sparkline_data && idx.sparkline_data.length >= 3
                        ? idx.sparkline_data
                        : q?.sparkline_data
                      const sparkDates = idx.sparkline_dates && idx.sparkline_dates.length >= 3
                        ? idx.sparkline_dates
                        : q?.sparkline_dates
                      return sparkData && sparkData.length >= 3 ? (
                        <div className="shrink-0 flex flex-col items-end" title={idx.sparkline_period || '走势区间未提供'}>
                          <Sparkline
                            data={sparkData}
                            dates={sparkDates}
                            currencySymbol={idx.symbol}
                            width={68}
                            height={22}
                            trend={dir === 'up' ? 'up' : dir === 'down' ? 'down' : 'neutral'}
                            showAnchor={false}
                          />
                        </div>
                      ) : null
                    })()}
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* 宏观流动性与恐慌舵手指标 */}
      <div className="space-y-2.5 pt-2 border-t border-[var(--border-color)]/50">
        <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-secondary)]">
          <div className="flex items-center gap-1.5">
            <span>宏观流动性、无风险利率与恐慌情绪指标</span>
            <span className="text-xs text-[var(--text-muted)] font-normal hidden sm:inline">
              · 点击右上角感叹号图标展开宏观影响解析
            </span>
          </div>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2.5">
          {macroGauges.map((g) => {
            return (
              <div
                key={g.id}
                className="ice-block rounded-xl p-2.5 flex flex-col justify-between hover:border-sky-300 transition-all relative group shadow-2xs"
              >
                <div>
                  <div className="flex items-center justify-between gap-1">
                    <div className="text-xs text-[var(--text-muted)] truncate font-medium">
                      {g.nameZh}
                    </div>

                    <InfoTooltip
                      title={`${g.nameZh} 详细说明`}
                      size="sm"
                      tone="ice"
                      panelClassName="w-64 p-3"
                    >
                      <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span className="font-mono font-bold text-xs text-[var(--text-primary)]">
                            {g.id}
                          </span>
                          <span className="text-xs text-[var(--text-secondary)] font-medium truncate">
                            {g.nameZh}
                          </span>
                        </div>
                        <span className="text-xs px-1.5 py-0.2 rounded bg-sky-50 dark:bg-slate-800 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-slate-700 font-medium shrink-0">
                          {g.role}
                        </span>
                      </div>
                      <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                        {g.detail}
                      </p>
                      {g.param_reflection && (
                        <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-xs text-[var(--text-secondary)] leading-relaxed">
                          <span className="font-semibold text-sky-700 dark:text-sky-300">【参数读数反映情况】：</span>
                          {g.param_reflection}
                        </div>
                      )}
                      <div className="mt-2 pt-1.5 border-t border-[var(--border-color)]/40 flex items-center justify-between text-xs text-[var(--text-muted)] font-mono">
                        <span>当前读数: <strong className="text-[var(--text-primary)]">{g.value}</strong></span>
                        <span>状态: <span className={
                          g.tone === 'warning' ? 'text-amber-500 font-semibold' :
                          g.tone === 'good' ? 'text-sky-700 dark:text-sky-300 font-semibold' :
                          'text-[var(--text-primary)] font-semibold'
                        }>{g.status}</span></span>
                      </div>
                    </InfoTooltip>
                  </div>

                  <div className="mt-1 flex items-center justify-between gap-2">
                    <span className="text-base font-black font-mono text-[var(--text-primary)] tracking-tight">{g.value}</span>
                    <span className={`text-xs px-1.5 py-0.5 rounded font-medium border whitespace-nowrap shrink-0 ${
                      g.tone === 'warning' ? 'text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/50 border-amber-200 dark:border-amber-500/35' :
                      g.tone === 'good' ? 'text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950/50 border-emerald-200 dark:border-emerald-500/35' :
                      'text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 border-slate-200 dark:border-slate-700'
                    }`}>
                      {g.status}
                    </span>
                  </div>
                </div>

                <div className="mt-1.5 pt-1 border-t border-[var(--border-color)]/40">
                  <FreshnessBadge freshness={g.freshness} className="truncate min-w-0" />
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
