import type { QuoteFreshness } from '../../types/api'

// 行情时效标签：只显示后端按 config/quote_freshness_labels.json 生成的文字；后端没给时写“时效未知”。
const TONE_CLASS: Record<string, string> = {
  live: 'text-emerald-700 dark:text-emerald-300 border-emerald-300/70 bg-emerald-50 dark:bg-emerald-950/40',
  baseline: 'text-[var(--text-secondary)] border-[var(--border-color)] bg-[var(--bg-card)]',
  stale: 'text-amber-700 dark:text-amber-300 border-amber-300/70 bg-amber-50 dark:bg-amber-950/40',
  missing: 'text-[var(--text-muted)] border-dashed border-[var(--border-color)]',
}

interface FreshnessBadgeProps {
  freshness?: QuoteFreshness | null
  className?: string
}

export function FreshnessBadge({ freshness, className = '' }: FreshnessBadgeProps) {
  const text = freshness?.text_zh ?? '时效未知'
  return (
    <span
      data-freshness={freshness?.status ?? 'UNKNOWN'}
      title={`行情时效：${text}`}
      className={`inline-block text-[9px] leading-none px-1 py-0.5 rounded border font-sans whitespace-nowrap ${
        TONE_CLASS[freshness?.tone ?? 'missing'] ?? TONE_CLASS.missing
      } ${className}`}
    >
      {text}
    </span>
  )
}
