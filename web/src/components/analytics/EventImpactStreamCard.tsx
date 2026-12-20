import type { CompanyAnalysisData } from '../../types/api'
import { EventCard } from '../common'
import { FLAT_TONE_BADGE, formatPct, changeToneClass } from '../../utils/format'

interface EventImpactStreamCardProps {
  eventsAnalysis: CompanyAnalysisData['events_analysis']
  onSelectTicker?: (ticker: string) => void
  onSelectEvent?: (eventId: string) => void
}

export function EventImpactStreamCard({
  eventsAnalysis,
  onSelectTicker,
  onSelectEvent,
}: EventImpactStreamCardProps) {
  return (
    <div id="sec-radar" className="ice-panel rounded-2xl p-5 space-y-4">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 pb-3 border-b border-[var(--border-color)]">
        <div className="flex items-center gap-2">
          <span className="w-2.5 h-2.5 rounded-full bg-sky-500 shadow-[0_0_8px_rgba(14,165,233,0.45)]" />
          <h3 className="text-sm font-bold text-[var(--text-primary)]">
            重要事件与业务影响 (Event Radar Impact)
          </h3>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs font-mono px-2.5 py-0.5 rounded bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-slate-700">
            已匹配 {eventsAnalysis?.matched_count ?? eventsAnalysis?.total_events_count ?? 0} 条相关消息
          </span>
          {eventsAnalysis?.sotp_impact?.estimated_enterprise_value_delta_pct !== undefined && (
            <span className={`text-xs font-mono font-bold px-2.5 py-0.5 rounded border ${
              eventsAnalysis.sotp_impact.estimated_enterprise_value_delta_pct > 0
                ? 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
                : eventsAnalysis.sotp_impact.estimated_enterprise_value_delta_pct < 0
                  ? 'bg-blue-50 dark:bg-sky-950/50 text-blue-700 dark:text-sky-300 border-blue-200 dark:border-sky-500/35'
                  : FLAT_TONE_BADGE
            }`}>
              企业价值预估变动: {eventsAnalysis.sotp_impact.estimated_enterprise_value_delta_pct > 0 ? '+' : ''}
              {formatPct(eventsAnalysis.sotp_impact.estimated_enterprise_value_delta_pct, { digits: 2 })}
            </span>
          )}
        </div>
      </div>

      {/* SOTP 分部因果冲击矩阵 */}
      {eventsAnalysis?.sotp_impact?.segment_impacts && eventsAnalysis.sotp_impact.segment_impacts.length > 0 && (
        <div className="space-y-2">
          <div className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-sky-400" />
            <span>SOTP 业务分部因果冲击测算 (SOTP Business Segment Sensitivity)</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {eventsAnalysis.sotp_impact.segment_impacts.map((seg, sIdx: number) => (
              <div key={sIdx} className="ice-block rounded-xl p-3.5 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-xs text-[var(--text-primary)]">{seg.segment_name}</span>
                  <div className="flex items-center gap-2 text-xs font-mono">
                    <span className={changeToneClass(seg.revenue_impact_pct)}>
                      营收冲击: {formatPct(seg.revenue_impact_pct, { digits: 1, signed: true })}
                    </span>
                    <span className={changeToneClass(seg.margin_impact_bps)}>
                      利润率: {seg.margin_impact_bps >= 0 ? '+' : ''}{seg.margin_impact_bps} bps
                    </span>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                  {seg.qualitative_summary}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 关联事件明细流 */}
      {eventsAnalysis?.recent_events && eventsAnalysis.recent_events.length > 0 ? (
        <div className="space-y-2.5">
          <div className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-sky-400" />
            <span>近期高关联突发事件与微观业务传导</span>
          </div>
          <div className="space-y-2">
            {eventsAnalysis.recent_events.map((evt) => (
              <EventCard
                key={evt.event_id}
                id={evt.event_id}
                title={evt.display_title || evt.title}
                severity={evt.severity}
                category={evt.category_zh}
                verification_status={evt.verification_status}
                published_at={evt.published_at}
                micro_physical_impact={evt.micro_physical_impact}
                involved_entities={evt.involved_entities}
                affected_business_segments={evt.affected_business_segments}
                onSelectTicker={onSelectTicker}
                onClick={onSelectEvent ? () => onSelectEvent(evt.event_id) : undefined}
              />
            ))}
          </div>
        </div>
      ) : (
        <div className="p-6 text-center text-xs text-[var(--text-muted)] bg-[var(--bg-card)] rounded-xl border border-[var(--border-color)]">
          消息库里没有提到这家公司的消息。
        </div>
      )}
    </div>
  )
}
