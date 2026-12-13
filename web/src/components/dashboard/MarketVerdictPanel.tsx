import type { HolisticMarketSynthesis, MarketRegimeData } from '../../types/api'

/**
 * 大盘结论面板：结论、仓位上限、各方面的状态与依据，全部来自后端的综合研判。
 *
 * 页面不自带结论、分界与措辞；缺数据的方面照后端返回的“缺数据，未计入”显示，
 * 不显示综合分、模型代号这类内部读数。
 */

interface MarketVerdictPanelProps {
  regime?: MarketRegimeData
  synthesis?: HolisticMarketSynthesis
  onOpenNews: () => void
}

// 色调由后端给出，这里只负责把色调换成样式
const TONE_CHIP: Record<string, string> = {
  critical: 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-800',
  warning: 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800',
  accent: 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800',
  good: 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
  info: 'bg-[var(--surface-color)] text-[var(--text-muted)] border-[var(--border-color)]',
}

const chip = (tone: string) => `text-xs px-2 py-0.5 rounded border font-semibold shrink-0 ${TONE_CHIP[tone] ?? TONE_CHIP.info}`

export function MarketVerdictPanel({ regime, synthesis, onOpenNews }: MarketVerdictPanelProps) {
  if (!synthesis) {
    return (
      <div
        data-testid="market-verdict"
        className="bg-[var(--bg-card)] rounded-xl p-3.5 border border-[var(--border-color)]/60 text-xs text-[var(--text-muted)]"
      >
        大盘研判暂不可用：后端没有返回本日读数，此处不显示结论
      </div>
    )
  }

  const aspects = synthesis.pillars.filter((p) => !p.is_conclusion)
  const exposure = synthesis.suggested_equity_exposure_pct
  const missing = synthesis.missing_pillars_zh ?? []

  return (
    <div data-testid="market-verdict" className="bg-[var(--bg-card)] rounded-xl p-3.5 border border-[var(--border-color)]/60 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-bold text-[var(--text-primary)]">大盘结论：{synthesis.overall_stance_zh}</span>
          {exposure != null && <span className={chip(synthesis.stance_tone)}>股票仓位不超过 {exposure}%</span>}
        </div>
        <button
          type="button"
          onClick={onOpenNews}
          className="text-xs text-sky-700 dark:text-sky-300 hover:underline cursor-pointer font-medium"
        >
          看相关消息 &rarr;
        </button>
      </div>

      <p data-testid="market-verdict-thesis" className="text-xs text-[var(--text-secondary)] leading-relaxed">
        {synthesis.executive_thesis_zh}
      </p>

      {synthesis.divergences.length > 0 && (
        <ul className="text-xs text-amber-700 dark:text-amber-300 bg-amber-50/70 dark:bg-amber-950/30 border border-amber-200/70 dark:border-amber-800/60 rounded-lg px-2.5 py-1.5 space-y-0.5">
          {synthesis.divergences.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
        {aspects.map((p) => (
          <div
            key={p.id}
            data-testid="market-verdict-aspect"
            className="rounded-lg border border-[var(--border-color)]/60 bg-[var(--surface-color)]/70 p-2.5 space-y-1"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-[var(--text-primary)]">{p.name_zh}</span>
              <span className={chip(p.tone)}>{p.status_zh ?? p.status}</span>
            </div>
            <div className="text-xs text-[var(--text-muted)] leading-snug">{p.responsibility_zh}</div>
            <div className="text-xs text-[var(--text-secondary)] leading-snug">{p.summary_zh}</div>
            {p.available && (p.missing_zh?.length ?? 0) > 0 && (
              <div className="text-xs text-[var(--text-muted)] leading-snug">暂缺：{p.missing_zh?.join('、')}</div>
            )}
          </div>
        ))}
      </div>

      <div className="text-xs text-[var(--text-muted)] pt-2 border-t border-[var(--border-color)]/40 space-y-1">
        {synthesis.pillars_total_count != null && (
          <div>
            依据：{synthesis.pillars_total_count} 个方面中 {synthesis.pillars_used_count} 个有数据
            {missing.length > 0 ? `，${missing.join('、')}缺数据、没有计入结论` : ''}
          </div>
        )}
        {regime && (
          <div className="flex flex-wrap gap-x-4 gap-y-1 tabular-nums">
            <span>美股上涨与下跌家数之比：{regime.adr_us}</span>
            <span>日股：{regime.adr_jp}</span>
            <span>接近一年新高与新低的家数之差：{regime.net_highs_52w}</span>
          </div>
        )}
        {exposure != null && <div>风险纪律：{synthesis.stop_loss_policy_zh}</div>}
      </div>
    </div>
  )
}
