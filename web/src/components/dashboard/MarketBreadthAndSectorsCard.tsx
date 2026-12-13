import type { MarketStatisticsData } from '../../types/api'
import type { BreadthTone } from '../../types/dashboard'
import { formatNumber } from '../../utils/format'
import {
  BarChartIcon,
  InfoTooltip,
  TickerHoverCard,
  TrendUpIcon,
  TrendDownIcon,
} from '../common'

interface MarketBreadthAndSectorsCardProps {
  usAD: MarketStatisticsData['advance_decline']['us']
  jpAD: MarketStatisticsData['advance_decline']['jp']
  histogram: MarketStatisticsData['advance_decline']['histogram']
  distributionShape?: MarketStatisticsData['advance_decline']['distribution_shape']
  sectors: MarketStatisticsData['sectors']
  ma: MarketStatisticsData['ma_penetration']
  onSelectTicker?: (ticker: string) => void
}

// 解读的色调由后端按读数落档给出（config/market_breadth_params.json），页面只负责着色
const TONE_BAR: Record<BreadthTone, string> = {
  positive: 'bg-gradient-to-r from-sky-500 to-blue-600',
  neutral: 'bg-slate-400',
  negative: 'bg-amber-500',
  hot: 'bg-rose-500',
}
const TONE_TEXT: Record<BreadthTone, string> = {
  positive: 'text-sky-700 dark:text-sky-300',
  neutral: 'text-[var(--text-secondary)]',
  negative: 'text-amber-600 dark:text-amber-400',
  hot: 'text-rose-600 dark:text-rose-400',
}
const TONE_BADGE: Record<BreadthTone, string> = {
  positive: 'bg-sky-500/10 text-sky-600 dark:text-sky-300 border-sky-500/30',
  neutral: 'bg-slate-500/10 text-[var(--text-secondary)] border-slate-500/30',
  negative: 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/30',
  hot: 'bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/30',
}

export function MarketBreadthAndSectorsCard({
  usAD,
  jpAD,
  histogram,
  distributionShape,
  sectors,
  ma,
  onSelectTicker,
}: MarketBreadthAndSectorsCardProps) {
  return (
    <div className="space-y-5">
      {/* 2. 全市场每日股票涨跌分布统计 (Market Advance-Decline Breadth & Return Histogram) */}
      <div className="ice-panel rounded-xl p-5 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-[var(--border-color)]/60 gap-2">
          <div className="flex items-center gap-2.5">
            <BarChartIcon className="w-5 h-5 text-slate-700" />
            <div>
              <h2 className="text-base font-bold text-[var(--text-primary)]">
                全市场每日股票涨跌分布统计
              </h2>
              <p className="text-xs text-[var(--text-muted)] mt-0.5">
                按当日有行情的股票统计上涨、下跌家数与涨跌幅分布；没有行情的股票不在统计内
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 text-xs font-mono text-[var(--text-muted)]">
            <span className="whitespace-nowrap">全市场中位数涨幅:</span>
            <div className="flex items-center gap-1.5 font-bold">
              <span className={`px-2 py-0.5 rounded border ${
                !usAD.median_return_pct.startsWith('-')
                  ? 'text-rose-600 dark:text-rose-300 bg-rose-50 dark:bg-rose-950/50 border-rose-200 dark:border-rose-500/35'
                  : 'text-blue-600 dark:text-sky-300 bg-blue-50 dark:bg-sky-950/50 border-blue-200 dark:border-sky-500/35'
              }`}>
                美股 {usAD.median_return_pct}
              </span>
              <span className={`px-2 py-0.5 rounded border ${
                !jpAD.median_return_pct.startsWith('-')
                  ? 'text-rose-600 dark:text-rose-300 bg-rose-50 dark:bg-rose-950/50 border-rose-200 dark:border-rose-500/35'
                  : 'text-blue-600 dark:text-sky-300 bg-blue-50 dark:bg-sky-950/50 border-blue-200 dark:border-sky-500/35'
              }`}>
                日股 {jpAD.median_return_pct}
              </span>
            </div>
          </div>
        </div>

        {/* 双市场涨跌数量与比例进度条 */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {/* 美股 ADR */}
          <div className="bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl p-3.5 space-y-2.5 shadow-sm">
            <div className="flex items-center justify-between text-xs">
              <span className="font-bold text-[var(--text-primary)] flex items-center gap-1.5">
                <span className="px-1.5 py-0.2 rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-sky-500/35 font-mono text-[10px] font-bold">US</span>
                <span>美股当日涨跌统计（{formatNumber(usAD.advancers + usAD.decliners + usAD.unchanged, { digits: 0 })} 只有行情）</span>
              </span>
              <span className={`font-mono font-bold ${usAD.ad_ratio == null ? 'text-[var(--text-muted)]' : usAD.ad_ratio >= 1.0 ? 'text-rose-600 dark:text-rose-400' : 'text-blue-600 dark:text-sky-400'}`}>
                涨跌比: {usAD.ad_ratio ?? '暂无'}
              </span>
            </div>
            {/* 比例条 (红涨蓝跌) */}
            <div className="h-3 w-full bg-slate-200 dark:bg-slate-800 rounded-full overflow-hidden flex">
              <div
                style={{ width: `${usAD.advancers_pct}%` }}
                className="bg-rose-500 h-full transition-all"
                title={`上涨: ${usAD.advancers} 家 (${usAD.advancers_pct}%)`}
              />
              <div
                style={{ width: `${100 - usAD.advancers_pct - usAD.decliners_pct}%` }}
                className="bg-slate-300 dark:bg-slate-600 h-full transition-all"
                title={`平盘: ${usAD.unchanged} 家`}
              />
              <div
                style={{ width: `${usAD.decliners_pct}%` }}
                className="bg-blue-500 h-full transition-all"
                title={`下跌: ${usAD.decliners} 家 (${usAD.decliners_pct}%)`}
              />
            </div>
            <div className="flex items-center justify-between text-[11px] font-mono text-[var(--text-muted)] pt-0.5">
              <span className="text-rose-600 dark:text-rose-400 font-semibold inline-flex items-center gap-1">
                <TrendUpIcon className="w-2.5 h-2.5 stroke-[3] text-rose-600 dark:text-rose-400" />
                <span>上涨 {formatNumber(usAD.advancers)} ({usAD.advancers_pct}%)</span>
              </span>
              <span className="text-[var(--text-muted)]">━ 平盘 {formatNumber(usAD.unchanged)}</span>
              <span className="text-blue-600 dark:text-sky-400 font-semibold inline-flex items-center gap-1">
                <TrendDownIcon className="w-2.5 h-2.5 stroke-[3] text-blue-600 dark:text-sky-400" />
                <span>下跌 {formatNumber(usAD.decliners)} ({usAD.decliners_pct}%)</span>
              </span>
            </div>
            <div className="text-[10px] text-[var(--text-secondary)] bg-[var(--surface-color)] px-2.5 py-1 rounded border border-[var(--border-color)]/50 flex justify-between">
              <span>定性：{usAD.regime}</span>
              <span className="font-mono">中位数涨幅: {usAD.median_return_pct}</span>
            </div>
          </div>

          {/* 日股 ADR */}
          <div className="bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl p-3.5 space-y-2.5 shadow-sm">
            <div className="flex items-center justify-between text-xs">
              <span className="font-bold text-[var(--text-primary)] flex items-center gap-1.5">
                <span className="px-1.5 py-0.2 rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-sky-500/35 font-mono text-[10px] font-bold">JP</span>
                <span>日股当日涨跌统计（{formatNumber(jpAD.advancers + jpAD.decliners + jpAD.unchanged, { digits: 0 })} 只有行情）</span>
              </span>
              <span className={`font-mono font-bold ${jpAD.ad_ratio == null ? 'text-[var(--text-muted)]' : jpAD.ad_ratio >= 1.0 ? 'text-rose-600 dark:text-rose-400' : 'text-blue-600 dark:text-sky-400'}`}>
                涨跌比: {jpAD.ad_ratio ?? '暂无'}
              </span>
            </div>
            {/* 比例条 (红涨蓝跌) */}
            <div className="h-3 w-full bg-slate-200 dark:bg-slate-800 rounded-full overflow-hidden flex">
              <div
                style={{ width: `${jpAD.advancers_pct}%` }}
                className="bg-rose-500 h-full transition-all"
                title={`上涨: ${jpAD.advancers} 家 (${jpAD.advancers_pct}%)`}
              />
              <div
                style={{ width: `${100 - jpAD.advancers_pct - jpAD.decliners_pct}%` }}
                className="bg-slate-300 dark:bg-slate-600 h-full transition-all"
                title={`平盘: ${jpAD.unchanged} 家`}
              />
              <div
                style={{ width: `${jpAD.decliners_pct}%` }}
                className="bg-blue-500 h-full transition-all"
                title={`下跌: ${jpAD.decliners} 家 (${jpAD.decliners_pct}%)`}
              />
            </div>
            <div className="flex items-center justify-between text-[11px] font-mono text-[var(--text-muted)] pt-0.5">
              <span className="text-rose-600 dark:text-rose-400 font-semibold inline-flex items-center gap-1">
                <TrendUpIcon className="w-2.5 h-2.5 stroke-[3] text-rose-600 dark:text-rose-400" />
                <span>上涨 {formatNumber(jpAD.advancers)} ({jpAD.advancers_pct}%)</span>
              </span>
              <span className="text-[var(--text-muted)]">━ 平盘 {formatNumber(jpAD.unchanged)}</span>
              <span className="text-blue-600 dark:text-sky-400 font-semibold inline-flex items-center gap-1">
                <TrendDownIcon className="w-2.5 h-2.5 stroke-[3] text-blue-600 dark:text-sky-400" />
                <span>下跌 {formatNumber(jpAD.decliners)} ({jpAD.decliners_pct}%)</span>
              </span>
            </div>
            <div className="text-[10px] text-[var(--text-secondary)] bg-[var(--surface-color)] px-2.5 py-1 rounded border border-[var(--border-color)]/50 flex justify-between">
              <span>定性：{jpAD.regime}</span>
              <span className="font-mono">中位数涨幅: {jpAD.median_return_pct}</span>
            </div>
          </div>
        </div>

        {/* 7-分档每日涨跌分布直方图 */}
        <div className="space-y-2 pt-2 border-t border-[var(--border-color)]/50">
          <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-secondary)]">
            <span>全市场个股当日涨跌幅分布</span>
            <span className="text-[11px] text-[var(--text-muted)] font-normal">
              {distributionShape
                ? `${distributionShape.label}（${formatNumber(distributionShape.sample_count)} 只）`
                : '样本不足，暂不判断分布形状'}
            </span>
          </div>
          <div className="grid grid-cols-7 gap-2 pt-1">
            {(() => {
              const maxBucketPct = Math.max(1, ...histogram.map((b) => b.pct || 0))
              return histogram.map((bucket) => {
                const isUp = bucket.tone === 'up'
                const barColor = isUp ? 'bg-rose-500' : 'bg-blue-500'
                const textColor = isUp ? 'text-rose-600 dark:text-rose-400' : 'text-blue-600 dark:text-sky-400'
                const barHeightPct =
                  bucket.pct <= 0 ? 4 : Math.max(12, Math.round((bucket.pct / maxBucketPct) * 100))
                return (
                  <div
                    key={bucket.range}
                    className="bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl p-2.5 flex flex-col justify-between items-center text-center hover:border-slate-300 transition-all"
                  >
                    <div className="text-[10px] text-[var(--text-muted)] font-mono font-semibold truncate w-full">
                      {bucket.range}
                    </div>
                    <div className="w-full flex items-end justify-center h-16 py-1">
                      <div
                        className={`w-4/5 rounded-t-md transition-all duration-500 ${barColor}`}
                        style={{ height: `${barHeightPct}%` }}
                        title={`${bucket.range}: ${bucket.count} 家 (${bucket.pct}%)`}
                      />
                    </div>
                    <div className="w-full pt-1 border-t border-[var(--border-color)]/40">
                      <div className={`text-xs font-mono font-black ${textColor}`}>
                        {bucket.pct}%
                      </div>
                      <div className="text-[9px] text-[var(--text-muted)] font-mono truncate">
                        {formatNumber(bucket.count)} 家
                      </div>
                    </div>
                  </div>
                )
              })
            })()}
          </div>
        </div>
      </div>

      {/* 3. 重点标的分组当日表现（分组名单在 config/dashboard_watch_groups.json） */}
      <div className="ice-panel rounded-xl p-5 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-[var(--border-color)]/60 gap-2">
          <div className="flex items-center gap-2.5">
            <BarChartIcon className="w-5 h-5 text-slate-700" />
            <div>
              <h2 className="text-base font-bold text-[var(--text-primary)]">
                重点标的分组当日表现
              </h2>
              <p className="text-xs text-[var(--text-muted)] mt-0.5">
                人工挑选的重点标的分组，按组内当日平均涨跌幅排序；每组只统计有行情的成员，不代表整个行业
              </p>
            </div>
          </div>
          <span className="text-xs text-[var(--text-muted)] font-mono">
            共 {sectors.length} 组
          </span>
        </div>

        <div className="space-y-2">
          {sectors.map((sec) => (
            <div
              key={sec.id}
              className={`ice-block ${sec.is_up == null ? '' : sec.is_up ? 'flame-surge' : 'frost-crystal'} rounded-xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3 transition-all shadow-2xs`}
            >
              {/* 左：排名与板块名称 */}
              <div className="flex items-center gap-3 min-w-[200px]">
                <span className={`w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-bold font-mono ${
                  sec.strength_rank <= 3
                    ? 'bg-gradient-to-br from-sky-600 to-blue-600 text-white shadow-2xs'
                    : 'bg-[var(--surface-color)] text-[var(--text-muted)] border border-[var(--border-color)]'
                }`}>
                  {sec.strength_rank}
                </span>
                <div>
                  <div className="text-xs font-bold text-[var(--text-primary)]">
                    {sec.name_zh}
                  </div>
                  <div className="flex items-center flex-wrap gap-1 mt-0.5 text-[10px] text-[var(--text-muted)] font-mono">
                    <span>涨幅靠前（{sec.sample_count ?? 0}/{sec.member_count ?? 0} 只有行情）:</span>
                    {(() => {
                      const tickers: string[] = Array.isArray(sec.top_driver_tickers) && sec.top_driver_tickers.length > 0
                        ? sec.top_driver_tickers
                        : String(sec.top_driver || '').split(',').map((s: string) => s.trim()).filter(Boolean)
                      if (tickers.length === 0) {
                        return <span className="text-[var(--text-secondary)]">暂无行情</span>
                      }
                      return tickers.map((tk: string) => (
                        <TickerHoverCard key={tk} ticker={tk} onSelectTicker={onSelectTicker}>
                          <button
                            type="button"
                            onClick={() => onSelectTicker?.(tk)}
                            className="px-1.5 py-0.2 rounded bg-slate-100 dark:bg-slate-800/80 hover:bg-sky-50 dark:hover:bg-sky-900/50 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-slate-200/80 dark:border-slate-700/70 font-semibold transition-colors cursor-pointer"
                          >
                            {tk}
                          </button>
                        </TickerHoverCard>
                      ))
                    })()}
                  </div>
                </div>
              </div>

              {/* 中：上涨个股比例微进度条 */}
              <div className="hidden md:flex items-center gap-2 min-w-[150px]">
                <span className="text-[10px] text-[var(--text-muted)] font-mono shrink-0">上涨率:</span>
                <div className="w-24 bg-slate-200 dark:bg-slate-800 h-2 rounded-full overflow-hidden">
                  <div
                    className="bg-rose-500 h-full rounded-full"
                    style={{ width: `${sec.advancers_pct ?? 0}%` }}
                  />
                </div>
                <span className="text-[10px] text-[var(--text-secondary)] font-mono">
                  {sec.advancers_pct == null ? '—' : `${sec.advancers_pct}%`}
                </span>
              </div>

              {/* 右：成交量倍率与涨跌幅 (红涨蓝跌) */}
              <div className="flex items-center gap-4 text-right">
                <div className="text-right">
                  <div className="text-[9px] text-[var(--text-muted)]">量能倍率</div>
                  <div className="text-xs font-mono font-semibold text-[var(--text-primary)]">
                    {typeof sec.volume_ratio === 'number' ? `${formatNumber(sec.volume_ratio, { digits: 2 })}x` : '—'}
                  </div>
                </div>
                <div className="min-w-[80px] text-right">
                  <span className={`inline-block px-2.5 py-1 rounded-lg text-xs font-black font-mono border ${
                    sec.is_up == null
                      ? 'border-[var(--border-color)] text-[var(--text-muted)] font-normal'
                      : sec.is_up ? 'flame-badge font-black' : 'frost-badge font-bold'
                  }`}>
                    {sec.return_formatted}
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 4. 市场多周期均线渗透与 52 周新高净扩展 (MA Penetration & High-Low Index) */}
      <div className="ice-panel rounded-xl p-5 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-[var(--border-color)]/60 gap-2">
          <div className="flex items-center gap-2.5">
            <BarChartIcon className="w-5 h-5 text-emerald-500" />
            <div>
              <h2 className="text-base font-bold text-[var(--text-primary)]">
                全市场多周期均线渗透与 52 周新高净扩展
              </h2>
              <p className="text-xs text-[var(--text-muted)] mt-0.5">
                全市场 20/50/150/200 日关键均线站上率与创 52 周新高/新低多空力量对照
              </p>
            </div>
          </div>
          <span className={`text-xs px-2.5 py-1 rounded-full border font-semibold ${TONE_BADGE[ma.high_low.tone ?? 'neutral']}`}>
            {ma.high_low.regime}
          </span>
        </div>

        {/* 四大均线渗透条 */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {(ma.tiers ?? []).map((item) => {
            return (
              <div
                key={item.id}
                className="bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl p-3 space-y-2 relative group shadow-sm hover:border-slate-300 transition-all"
              >
                <div className="flex items-center justify-between gap-1">
                  <div className="text-[11px] text-[var(--text-muted)] font-medium truncate">
                    {item.title}
                  </div>

                  <InfoTooltip
                    title={`${item.title} 详细说明`}
                    size="sm"
                    tone="ice"
                    panelClassName="w-64 p-3"
                  >
                    <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                      <span className="font-bold text-xs text-[var(--text-primary)]">
                        {item.title}
                      </span>
                      <span className="text-[9px] px-1.5 py-0.2 rounded bg-sky-50 dark:bg-slate-800 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-slate-700 font-medium shrink-0">
                        {item.role}
                      </span>
                    </div>
                    <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                      {item.definition_zh}
                    </p>
                    <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-[10px] text-[var(--text-secondary)] leading-relaxed">
                      <span className="font-semibold text-sky-700 dark:text-sky-300">【当前读数】：</span>
                      {item.reflection_zh}
                    </div>
                    <div className="mt-2 pt-1.5 border-t border-[var(--border-color)]/40 flex items-center justify-between text-[10px] text-[var(--text-muted)] font-mono">
                      <span>样本: <strong className="text-[var(--text-primary)]">{item.eligible_count} 只</strong></span>
                      <span className={`font-semibold ${TONE_TEXT[item.tone]}`}>{item.status_zh}</span>
                    </div>
                  </InfoTooltip>
                </div>

                <div className="flex items-baseline justify-between gap-1">
                  <span className="text-xl font-black font-mono text-[var(--text-primary)]">
                    {item.pct != null ? `${item.pct}%` : '—'}
                  </span>
                  <span className={`text-[10px] font-semibold truncate ${TONE_TEXT[item.tone]}`}>{item.status_zh}</span>
                </div>
                <div className="w-full bg-slate-200/80 dark:bg-slate-800 h-2 rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${TONE_BAR[item.tone]}`}
                    style={{ width: `${item.pct ?? 0}%` }}
                  />
                </div>
              </div>
            )
          })}
        </div>

        {/* 52周新高净扩展指标 */}
        <div className="bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <TrendUpIcon className="w-5 h-5 text-rose-500" />
            <div>
              <div className="flex items-center gap-1.5">
                <span className="text-xs font-bold text-[var(--text-primary)]">
                  52 周新高 vs 52 周新低净扩展 (Net New Highs)
                </span>

                <InfoTooltip
                  title="52周新高净扩展指标详细说明"
                  size="sm"
                  tone="ice"
                  panelClassName="w-72 p-3"
                >
                  <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                    <span className="font-bold text-xs text-[var(--text-primary)]">
                      52 周新高净扩展
                    </span>
                    <span className={`text-[9px] px-1.5 py-0.2 rounded border font-medium shrink-0 ${TONE_BADGE[ma.high_low.tone ?? 'neutral']}`}>
                      {ma.high_low.role ?? '新高新低对比'}
                    </span>
                  </div>
                  <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                    {ma.high_low.definition_zh}
                  </p>
                  <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-[10px] text-[var(--text-secondary)] leading-relaxed">
                    <span className="font-semibold text-sky-700 dark:text-sky-300">【当前读数】：</span>
                    {ma.high_low.reflection_zh}
                  </div>
                  <div className="mt-2 pt-1.5 border-t border-[var(--border-color)]/40 flex items-center justify-between text-[10px] text-[var(--text-muted)] font-mono">
                    <span>样本: {ma.high_low.eligible_count ?? '—'} 只</span>
                    <span>净差: {ma.high_low.net_expansion >= 0 ? '+' : ''}{ma.high_low.net_expansion}</span>
                  </div>
                </InfoTooltip>
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-0.5">
                双市场广度指标 · 新高 vs 新低净差监测
              </div>
            </div>
          </div>
          <div className="flex items-center gap-4 font-mono">
            <div className="text-center">
              <div className="text-[9px] text-[var(--text-muted)]">52周新高</div>
              <div className="text-sm font-black text-rose-600">+{ma.high_low.new_52w_highs} 席</div>
            </div>
            <div className="text-center">
              <div className="text-[9px] text-[var(--text-muted)]">52周新低</div>
              <div className="text-sm font-black text-blue-600">-{ma.high_low.new_52w_lows} 席</div>
            </div>
            <div className="text-center pl-3 border-l border-[var(--border-color)]">
              <div className="text-[9px] text-[var(--text-muted)]">净扩展指数</div>
              <div className={`text-base font-black ${ma.high_low.net_expansion >= 0 ? 'text-rose-600' : 'text-blue-600'}`}>
                {ma.high_low.net_expansion >= 0 ? '+' : ''}{ma.high_low.net_expansion} 席
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
