import type { DashboardSummaryData, EventItem, MarketStatisticsData } from '../../types/api'
import {
  FilterIcon,
  ZapIcon,
  InfoTooltip,
  EventCard,
} from '../common'

import type { AnalyticsFilterPreset } from '../../App'
import { MISSING_VALUE, formatDeviceTime, formatMultiple, formatNumber, formatPct } from '../../utils/format'

interface SepaFunnelAndSentimentCardProps {
  funnel: MarketStatisticsData['sepa_funnel']
  sentiment: MarketStatisticsData['capital_and_sentiment']
  eventsSummary?: DashboardSummaryData['events_summary']
  onSelectEvent: (eventId: string) => void
  onNavigateTab: (tabId: string) => void
  onSelectTicker?: (ticker: string) => void
  onNavigateAnalyticsPreset?: (preset: Omit<AnalyticsFilterPreset, 'version'>) => void
}

export function SepaFunnelAndSentimentCard({
  funnel,
  sentiment,
  eventsSummary,
  onSelectEvent,
  onNavigateTab,
  onSelectTicker,
  onNavigateAnalyticsPreset,
}: SepaFunnelAndSentimentCardProps) {
  return (
    <div className="lg:col-span-4 space-y-5">
      {/* 1. SEPA 主升浪趋势形态统计漏斗 */}
      <div className="ice-panel rounded-xl p-4 shadow-sm space-y-3.5">
        <div className="flex items-center justify-between pb-2.5 border-b border-[var(--border-color)]/60">
          <div className="flex items-center gap-2">
            <FilterIcon className="w-4 h-4 text-sky-600 dark:text-sky-400" />
            <h3 className="text-xs font-bold text-[var(--text-primary)]">
              全市场走势与形态筛选
            </h3>
          </div>
          <span className="text-xs text-[var(--text-muted)]">
            {funnel.screened ? `筛选时间 ${formatDeviceTime(funnel.screened_at)}` : ''}
          </span>
        </div>

        {/* 没有筛选结果时如实说明，不把各阶段显示成 0 */}
        {!funnel.screened && (
          <p data-testid="funnel-not-screened" className="text-xs text-[var(--text-secondary)] leading-relaxed">
            还没有全市场筛选结果。筛选在“趋势与形态初筛”任务执行后生成，可在采集中心的任务清单里执行。
          </p>
        )}
        {funnel.screened && (() => {
          const tot = funnel.total_screened || 1
          // 占全盘比例；全盘扫描数为 0 时不给比例
          const share = (n: number | null, digits = 1) =>
            n != null && funnel.total_screened > 0 ? formatPct((n / funnel.total_screened) * 100, { digits }) : MISSING_VALUE
          const bar = (n: number | null, scale: number, floor: number) =>
            n == null ? '0%' : `${Math.min(100, Math.max(floor, (n / tot) * 100 * scale))}%`
          const rsStage = funnel.rs_threshold != null
            ? `相对强度 ${formatNumber(funnel.rs_threshold, { digits: 0 })} 分以上`
            : '相对强度达标'
          const stages = [
            { stage: '参与筛选的股票', count: funnel.total_screened, pct: '100%', barW: '100%', preset: { sepaStage: 'ALL' as const } },
            {
              stage: '站上 200 日牛熊线',
              count: funnel.stage_1_base_building,
              pct: share(funnel.stage_1_base_building),
              barW: bar(funnel.stage_1_base_building, 3, 5),
              preset: { sepaStage: 'STAGE2' as const },
            },
            {
              stage: '第二阶段主升浪结构',
              count: funnel.stage_2_trend_aligned,
              pct: share(funnel.stage_2_trend_aligned),
              barW: bar(funnel.stage_2_trend_aligned, 5, 5),
              preset: { sepaStage: 'WATCHLIST' as const },
            },
            {
              stage: rsStage,
              count: funnel.stage_3_near_high,
              pct: share(funnel.stage_3_near_high),
              barW: bar(funnel.stage_3_near_high, 8, 4),
              preset: { sepaStage: 'STAGE2' as const },
            },
            {
              stage: '波动收缩、临近突破',
              count: funnel.stage_4_vcp_candidates,
              pct: share(funnel.stage_4_vcp_candidates, 2),
              barW: bar(funnel.stage_4_vcp_candidates, 40, 3),
              preset: { sepaStage: 'PIVOT_READY' as const },
            },
          ]
          return (
            <div className="space-y-1.5">
              {stages.map((f, i) => (
                <button
                  key={f.stage}
                  type="button"
                  onClick={() => {
                    if (onNavigateAnalyticsPreset) {
                      onNavigateAnalyticsPreset(f.preset)
                    } else {
                      onNavigateTab('analytics')
                    }
                  }}
                  title={`下钻筛选：${f.stage}`}
                  className="w-full text-left space-y-1 p-1.5 -mx-1.5 rounded-lg hover:bg-sky-50/70 dark:hover:bg-sky-900/25 cursor-pointer transition-colors group"
                >
                  <div className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-1.5">
                      <span className={`w-4 h-4 rounded-full flex items-center justify-center text-xs font-bold ${
                        i === 4
                          ? 'bg-gradient-to-r from-amber-500 to-rose-600 text-white shadow-xs'
                          : 'bg-sky-100 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300'
                      }`}>
                        {i + 1}
                      </span>
                      <span className={`font-medium group-hover:text-sky-700 dark:group-hover:text-sky-300 ${i === 4 ? 'text-rose-600 dark:text-rose-400 font-bold' : 'text-[var(--text-secondary)]'}`}>
                        {f.stage}
                      </span>
                    </div>
                    <span className="font-mono font-bold text-[var(--text-primary)]">
                      {f.count == null ? MISSING_VALUE : formatNumber(f.count)} 家 <span className="text-[var(--text-muted)] text-xs">({f.pct})</span> <span className="text-sky-600 dark:text-sky-400 opacity-0 group-hover:opacity-100">&rarr;</span>
                    </span>
                  </div>
                  <div className="w-full bg-slate-200/80 dark:bg-slate-800 h-1.5 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${
                        i === 4
                          ? 'bg-gradient-to-r from-amber-500 to-rose-600'
                          : i === 0
                          ? 'bg-slate-300 dark:bg-slate-700'
                          : i === 1
                          ? 'bg-sky-300 dark:bg-sky-800'
                          : i === 2
                          ? 'bg-sky-500 dark:bg-sky-600'
                          : 'bg-sky-600 dark:bg-sky-500'
                      }`}
                      style={{ width: f.barW }}
                    />
                  </div>
                </button>
              ))}
            </div>
          )
        })()}

        {/* 顶尖 VCP 突破候选个股卡片直达 */}
        <div className="space-y-2 pt-2 border-t border-[var(--border-color)]/60">
          <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-secondary)]">
            <span>临近突破的候选股票（{funnel.top_candidates.length} 只）</span>
            <span className="text-xs text-sky-700 dark:text-sky-300 font-medium">点击进入分析 &rarr;</span>
          </div>
          <div className="space-y-2">
            {funnel.top_candidates.map((c) => (
              <div
                key={c.ticker}
                onClick={() => {
                  onSelectTicker?.(c.ticker)
                  onNavigateTab('analytics')
                }}
                className="ice-block flame-surge rounded-xl p-3 cursor-pointer transition-all flex items-center justify-between gap-3 group shadow-xs hover:shadow-md"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono font-bold text-xs text-[var(--text-primary)] group-hover:text-sky-700 dark:group-hover:text-sky-300 transition-colors">
                      {c.ticker}
                    </span>
                    <span className="text-xs px-1.5 py-0.2 rounded font-medium bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800">
                      {c.vcp_contraction_stages}次收缩 VCP
                    </span>
                    <span className="text-xs text-[var(--text-secondary)] font-medium truncate">
                      {c.name_zh}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-muted)] truncate mt-1">
                    催化: {c.catalyst_driver}
                  </p>
                </div>

                <div className="text-right shrink-0 font-mono">
                  <div className="font-bold text-xs text-[var(--text-primary)]">
                    {c.price}
                  </div>
                  <div className={`text-xs font-bold ${c.chg_pct?.startsWith('-') ? 'text-blue-600' : 'text-rose-600'}`}>
                    {c.chg_pct}
                  </div>
                  <div className="text-xs text-[var(--text-muted)] mt-0.5">
                    突破线: {c.pivot_price}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* 2. 宏观资金能级与期权市场情绪 */}
      <div className="ice-panel rounded-xl p-4 shadow-sm space-y-3">
        <div className="flex items-center justify-between pb-2 border-b border-[var(--border-color)]/60">
          <div className="flex items-center gap-2">
            <ZapIcon className="w-4 h-4 text-slate-700" />
            <h3 className="text-xs font-bold text-[var(--text-primary)]">
              宏观资金能级与期权情绪
            </h3>
          </div>
          <span className="text-xs text-[var(--text-muted)] font-mono">量能与真实市场温度</span>
        </div>

        <div className="grid grid-cols-2 gap-2.5">
          {(() => {
            const backendCards = Array.isArray(sentiment?.cards) && sentiment.cards.length > 0 ? sentiment.cards : null
            const pcrVal = sentiment?.put_call_ratio
            const volVal = sentiment?.volume_expansion_ratio
            const cards = backendCards
              ? backendCards.map((c) => ({
                  id: c.id,
                  title: c.title,
                  value: c.value ?? '—',
                  sub: c.sub || '—',
                  valColor: c.val_color || 'text-[var(--text-primary)]',
                  detail: c.detail || '',
                  param_reflection: c.status_zh ? `当前状态：${c.status_zh}（${c.sub || '—'}）` : '',
                }))
              : [
                  {
                    id: 'fg',
                    title: '恐慌贪婪指数',
                    value: '—',
                    sub: '暂无可靠来源',
                    valColor: 'text-slate-500',
                    detail: '恐慌贪婪指数没有免费、免配置的官方来源，系统未接入，不用恐慌指数换算替代。',
                    param_reflection: '暂无可靠来源',
                  },
                  {
                    id: 'pcr',
                    title: '期权看跌/看涨比',
                    value: formatNumber(pcrVal, { digits: 2 }),
                    sub: sentiment?.put_call_signal || '未接入数据源',
                    valColor: typeof pcrVal === 'number' ? 'text-blue-600' : 'text-slate-500',
                    detail: '需要交易所的期权看跌/看涨成交汇总数据，系统未接入，不用近似值代替。',
                    param_reflection: typeof pcrVal === 'number' ? `当前看跌/看涨比 ${formatNumber(pcrVal, { digits: 2 })}` : '未接入期权数据，暂不显示。',
                  },
                  {
                    id: 'inflow',
                    title: '主力机构资金净流入',
                    value: sentiment?.institutional_net_inflow_str || '—',
                    sub: '未接入大单资金流源',
                    valColor: 'text-slate-500',
                    detail: '机构大单与场外资金的净流向需要逐笔成交的席位数据，系统未接入。',
                    param_reflection: '未接入席位资金数据，暂不显示。',
                  },
                  {
                    id: 'volume',
                    title: '全盘真实量能倍率',
                    value: formatMultiple(volVal, { digits: 2 }),
                    sub: sentiment?.volume_verdict || '待补齐日线',
                    valColor: typeof volVal === 'number' ? 'text-[var(--text-primary)]' : 'text-slate-500',
                    detail: '用已归档日线的全部股票计算：最新成交量与前 50 个交易日平均成交量之比的平均值。',
                    param_reflection: typeof volVal === 'number' ? `实算均量倍率 ${formatMultiple(volVal, { digits: 2 })}（样本 ${sentiment?.volume_sample_count ?? '—'} 只）` : '待补齐日线成交量归档。',
                  },
                ]
            return cards.map((item) => {
            return (
              <div
                key={item.id}
                className="ice-block rounded-xl p-2.5 text-center relative group shadow-2xs hover:border-sky-300 transition-all"
              >
                <div className="flex items-center justify-between gap-1 mb-1">
                  <div className="text-xs text-[var(--text-muted)] truncate font-medium text-left">
                    {item.title}
                  </div>

                  <InfoTooltip
                    title={`${item.title} 详细说明`}
                    size="sm"
                    tone="ice"
                    panelClassName="w-60 p-3"
                  >
                    <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                      <span className="font-bold text-xs text-[var(--text-primary)]">
                        {item.title}
                      </span>
                    </div>
                    <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                      {item.detail}
                    </p>
                    {item.param_reflection && (
                      <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-xs text-[var(--text-secondary)] leading-relaxed">
                        <span className="font-semibold text-sky-700 dark:text-sky-300">【参数反映情况】：</span>
                        {item.param_reflection}
                      </div>
                    )}
                    <div className="mt-2 pt-1.5 border-t border-[var(--border-color)]/40 flex items-center justify-between text-xs text-[var(--text-muted)] font-mono">
                      <span>读数: <strong className="text-[var(--text-primary)]">{item.value}</strong></span>
                      <span>定性: <span className="text-sky-700 dark:text-sky-300 font-semibold">{item.sub}</span></span>
                    </div>
                  </InfoTooltip>
                </div>

                <div className={`text-lg font-black font-mono ${item.valColor} mt-0.5`}>
                  {item.value}
                </div>
                <div className="text-xs text-[var(--text-secondary)] mt-0.5 font-medium truncate">
                  {item.sub}
                </div>
              </div>
            )
          })
          })()}
        </div>
      </div>

      {/* 3. 权威事件情报雷达 */}
      <div className="ice-panel rounded-xl p-4 shadow-sm space-y-3">
        <div className="flex items-center justify-between pb-2.5 border-b border-[var(--border-color)]/60">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-rose-500" />
            <h3 className="text-xs font-bold text-[var(--text-primary)]">
              最新消息（消息库共 {eventsSummary?.total_events || 0} 条）
            </h3>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => onNavigateTab('intelligence')}
              className="text-xs text-sky-700 dark:text-sky-300 hover:underline cursor-pointer font-medium"
            >
              全部 &rarr;
            </button>
          </div>
        </div>

        <div className="space-y-2.5">
          {eventsSummary?.top_events && eventsSummary.top_events.length > 0 ? (
            eventsSummary.top_events.slice(0, 4).map((ev: EventItem) => (
              <EventCard
                key={ev.event_id}
                id={ev.event_id}
                title={ev.display_title || ev.title}
                severity={ev.severity}
                verification_status={ev.verification_status}
                is_quarantined_rumor={ev.is_quarantined_rumor}
                published_at={ev.published_at}
                source_name={ev.source_name}
                source_publisher={ev.source_publisher}
                category={ev.category_zh || ev.category}
                micro_physical_impact={ev.micro_physical_impact}
                involved_entities={ev.involved_entities}
                affected_business_segments={ev.affected_business_segments}
                onClick={() => {
                  onSelectEvent(ev.event_id)
                  onNavigateTab('intelligence')
                }}
                onSelectTicker={onSelectTicker}
              />
            ))
          ) : (
            <div className="text-center py-6 text-xs text-[var(--text-muted)]">
              消息库里还没有消息
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
