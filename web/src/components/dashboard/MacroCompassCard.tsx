import type { HolisticMarketSynthesis, MarketQuoteItem, MarketRegimeData } from '../../types/api'
import {
  CompassIcon,
  InfoTooltip,
  LightBulbIcon,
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
  is_up: boolean
  data_status: string
  data_status_zh: string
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

// 大盘研判色调由后端 regime_tone 决定（dashboard_mixin 按六维合成落档），页面不自带结论与读数。
const REGIME_TONE_BADGE: Record<string, string> = {
  critical: 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-800',
  warning: 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800',
  accent: 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800',
  good: 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
}

function getStatusBadge(status?: string) {
  switch (status) {
    case 'FRESH':
      return { text: '盘中实时', cls: 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35' }
    case 'PREVIOUS_CLOSE':
      return { text: '前收盘基准', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700' }
    case 'STALE_BLOCKED':
      return { text: '前收盘基准', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700' }
    case 'NOT_CONFIGURED':
      return { text: '待配置源', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 border-slate-200 dark:border-slate-700' }
    case 'NO_QUOTE':
      return { text: '待补行情', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 border-slate-200 dark:border-slate-700' }
    default:
      return { text: '前收盘基准', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 border-slate-200 dark:border-slate-700' }
  }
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
                全球双市场宏观罗盘与大盘体温研判
              </h2>
              <span className="text-[10px] px-2 py-0.5 rounded-full font-medium bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-mono">
                美日跨市宏观
              </span>
            </div>
            <p className="text-xs text-[var(--text-muted)] mt-0.5">
              美股与日股核心宏观流动性、波动率指数 (VIX) 与大盘情绪跨市场定价锚
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs px-2.5 py-1 rounded-full bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)] font-mono">
            基准: {benchmarkDate || '日期未返回'}{benchmarkNote ? ` (${benchmarkNote})` : ''}
          </span>
        </div>
      </div>

      {/* 买方顶层定性结论条 */}
      <div className="bg-[var(--bg-card)] rounded-xl p-3.5 border border-[var(--border-color)]/60 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          {marketRegime ? (
            <div className="flex items-center gap-2">
              <span className="text-xs font-bold text-[var(--text-primary)]">
                大盘定性：{marketRegime.regime_title}
              </span>
              <span className={`text-[10px] px-2 py-0.5 rounded font-semibold border ${REGIME_TONE_BADGE[marketRegime.regime_tone] ?? REGIME_TONE_BADGE.accent}`}>
                {marketRegime.regime_status_zh}
              </span>
            </div>
          ) : (
            <span className="text-xs text-[var(--text-muted)]">
              大盘研判暂不可用：后端没有返回本日读数，此处不显示结论
            </span>
          )}
          <button
            type="button"
            onClick={() => onNavigateTab('intelligence')}
            className="text-xs text-sky-700 dark:text-sky-300 hover:text-sky-900 dark:hover:text-sky-200 hover:underline cursor-pointer flex items-center gap-1 font-medium"
          >
            <span>驱动事件雷达</span>
            <span>&rarr;</span>
          </button>
        </div>
        {marketRegime && (
          <>
            <div className="flex items-start gap-1.5 text-xs text-[var(--text-secondary)] font-medium">
              <LightBulbIcon className="w-4 h-4 shrink-0 text-amber-600 dark:text-amber-400 mt-0.5" />
              <span>策略指引：{marketRegime.strategy_guidance}</span>
            </div>
            <div className="text-[11px] text-[var(--text-muted)] font-mono pt-1 border-t border-[var(--border-color)]/40 flex flex-wrap gap-x-4 gap-y-1">
              <span>美股涨跌比 (ADR): {marketRegime.adr_us}</span>
              <span>日股涨跌比 (ADR): {marketRegime.adr_jp}</span>
              <span>52周净新高: {marketRegime.net_highs_52w}</span>
            </div>
          </>
        )}

        {holisticSynthesis && (
          <div className="pt-2.5 mt-1 border-t border-[var(--border-color)]/50 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-bold text-[var(--text-primary)]">
                  全盘六维协同研判：{holisticSynthesis.overall_stance_zh}
                </span>
                <span className="text-[10px] px-2 py-0.5 rounded font-mono font-semibold bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800">
                  路由模型 {holisticSynthesis.recommended_strategy_model}
                </span>
                <span className="text-[10px] px-2 py-0.5 rounded font-mono font-semibold bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
                  建议权益上限 {holisticSynthesis.suggested_equity_exposure_pct}%
                </span>
              </div>
              <span className="text-[11px] font-mono text-[var(--text-muted)]">
                置信分 {holisticSynthesis.composite_score >= 0 ? '+' : ''}{holisticSynthesis.composite_score.toFixed(2)} · {holisticSynthesis.stop_loss_policy_zh}
              </span>
            </div>
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
              {holisticSynthesis.executive_thesis_zh}
            </p>
            {holisticSynthesis.divergences.length > 0 && (
              <div className="text-[11px] text-amber-700 dark:text-amber-300 bg-amber-50/70 dark:bg-amber-950/30 border border-amber-200/70 dark:border-amber-800/60 rounded-lg px-2.5 py-1.5 space-y-0.5">
                {holisticSynthesis.divergences.map((d, idx) => (
                  <div key={idx}>⚠ {d}</div>
                ))}
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
              {holisticSynthesis.pillars.map((p) => (
                <div
                  key={p.id}
                  title={p.responsibility_zh}
                  className="rounded-lg border border-[var(--border-color)]/60 bg-[var(--surface-color)]/70 p-2 space-y-0.5"
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-[11px] font-bold text-[var(--text-primary)] truncate">{p.name_zh}</span>
                    <span className="text-[10px] font-mono text-[var(--text-muted)] shrink-0">
                      {p.score >= 0 ? '+' : ''}{p.score.toFixed(2)}
                    </span>
                  </div>
                  <div className="text-[10px] text-[var(--text-muted)] leading-snug">{p.responsibility_zh}</div>
                  <div className="text-[11px] text-[var(--text-secondary)] leading-snug">{p.summary_zh}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* 双市场核心基准卡片阵列 */}
      <div className="space-y-3 pt-1">
        <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-secondary)]">
          <div className="flex items-center gap-1.5">
            <span>双市场核心基准指数 (Benchmark Indices)</span>
            <span className="text-[11px] text-[var(--text-muted)] font-normal hidden sm:inline">
              · 点击右上角感叹号图标聚焦查看详细图表说明
            </span>
          </div>
          <span className="text-[11px] text-[var(--text-muted)] font-normal">每日逐笔收盘核验为准</span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {benchmarkIndices.map((idx) => {
            const q = idx.quote
            const badge = getStatusBadge(idx.data_status || q?.data_status)
            const isUp = idx.is_up ?? true
            const chgPct = idx.change_pct || '+0.00%'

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
                className={`ice-block ${isUp ? 'flame-surge' : 'frost-crystal'} ${onSelectTicker ? 'cursor-pointer hover:ring-1 hover:ring-sky-400/60' : ''} rounded-xl p-3.5 flex flex-col justify-between transition-all group relative`}
              >
                <div>
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-mono font-bold text-xs text-[var(--text-primary)] group-hover:text-sky-700 dark:group-hover:text-sky-300 transition-colors">
                      {idx.ticker}
                    </span>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className={`text-[9px] px-1.5 py-0.2 rounded border font-medium whitespace-nowrap ${badge.cls}`}>
                        {idx.data_status_zh || badge.text}
                      </span>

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
                            <span className="text-[11px] text-[var(--text-secondary)] font-medium truncate">
                              {idx.nameZh}
                            </span>
                          </div>
                          <span className="text-[9px] px-1.5 py-0.2 rounded bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)] font-medium shrink-0">
                            {idx.desc}
                          </span>
                        </div>
                        <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                          {idx.detail}
                        </p>
                        {idx.param_reflection && (
                          <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-[10px] text-[var(--text-secondary)] leading-relaxed">
                            <span className="font-semibold text-[var(--text-primary)]">【参数反映情况】：</span>
                            {idx.param_reflection}
                          </div>
                        )}
                        <div className="mt-2 pt-1.5 border-t border-[var(--border-color)]/60 flex items-center justify-between text-[10px] text-[var(--text-muted)] font-mono">
                          <span>市场: {idx.market}</span>
                          <span>货币: {idx.currency}</span>
                          <span>时效: {idx.data_status_zh || badge.text}</span>
                        </div>
                      </InfoTooltip>
                      </span>
                    </div>
                  </div>

                  <div className="text-[11px] text-[var(--text-muted)] truncate mt-1">
                    {idx.nameZh}
                  </div>

                  <div className="text-lg font-black font-mono mt-1.5 tracking-tight truncate">
                    {idx.formatted_price || q?.formatted_price || (q?.price != null ? `${idx.symbol}${q.price}` : '—')}
                  </div>

                  <div className="flex items-center justify-between gap-2 mt-1 text-[11px] font-mono font-bold">
                    <span className={`inline-flex items-center gap-0.5 px-2 py-0.5 rounded border shrink-0 ${
                      isUp ? 'flame-badge font-black' : 'frost-badge font-bold'
                    }`}>
                      {isUp ? <TrendUpIcon className="w-2.5 h-2.5 stroke-[3] text-rose-600" /> : <TrendDownIcon className="w-2.5 h-2.5 stroke-[3] text-blue-600" />}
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
                        <div className="shrink-0 flex flex-col items-end" title={idx.sparkline_period || '近期收盘走势'}>
                          <Sparkline
                            data={sparkData}
                            dates={sparkDates}
                            currencySymbol={idx.symbol}
                            width={68}
                            height={22}
                            trend={isUp ? 'up' : 'down'}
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
            <span>宏观流动性、无风险利率与恐慌情绪指标 (Macro Liquidity & Volatility)</span>
            <span className="text-[11px] text-[var(--text-muted)] font-normal hidden sm:inline">
              · 点击右上角感叹号图标展开宏观影响解析
            </span>
          </div>
          <span className="text-[11px] text-[var(--text-muted)] font-mono font-normal">系统重要性锚点</span>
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
                    <div className="text-[10px] text-[var(--text-muted)] truncate font-medium">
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
                          <span className="text-[11px] text-[var(--text-secondary)] font-medium truncate">
                            {g.nameZh}
                          </span>
                        </div>
                        <span className="text-[9px] px-1.5 py-0.2 rounded bg-sky-50 dark:bg-slate-800 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-slate-700 font-medium shrink-0">
                          {g.role}
                        </span>
                      </div>
                      <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                        {g.detail}
                      </p>
                      {g.param_reflection && (
                        <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-[10px] text-[var(--text-secondary)] leading-relaxed">
                          <span className="font-semibold text-sky-700 dark:text-sky-300">【参数读数反映情况】：</span>
                          {g.param_reflection}
                        </div>
                      )}
                      <div className="mt-2 pt-1.5 border-t border-[var(--border-color)]/40 flex items-center justify-between text-[10px] text-[var(--text-muted)] font-mono">
                        <span>当前读数: <strong className="text-[var(--text-primary)]">{g.value}</strong></span>
                        <span>状态: <span className={
                          g.tone === 'warning' ? 'text-amber-500 font-semibold' :
                          g.tone === 'good' ? 'text-sky-700 dark:text-sky-300 font-semibold' :
                          'text-[var(--text-primary)] font-semibold'
                        }>{g.status}</span></span>
                      </div>
                    </InfoTooltip>
                  </div>

                  <div className="text-base font-black font-mono text-[var(--text-primary)] mt-1 tracking-tight">
                    {g.value}
                  </div>
                </div>

                <div className="mt-1.5 flex items-center justify-between gap-1 pt-1 border-t border-[var(--border-color)]/40">
                  <span className="text-[9px] text-[var(--text-muted)] font-mono truncate">{g.id}</span>
                  <span className={`text-[9px] px-1 py-0.2 rounded font-medium border ${
                    g.tone === 'warning' ? 'text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/50 border-amber-200 dark:border-amber-500/35' :
                    g.tone === 'good' ? 'text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950/50 border-emerald-200 dark:border-emerald-500/35' :
                    'text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 border-slate-200 dark:border-slate-700'
                  }`}>
                    {g.status}
                  </span>
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
