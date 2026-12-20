// 个股分析页各卡片共用的配色：事实状态、读数判断、申报看法，以及小标签的外形
import type { FactTone, ReadingVerdict, ReportDateStatus } from '../../types/stockAnalysis'

export const FACT_TONE: Record<FactTone, string> = {
  AVAILABLE: 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800',
  STALE: 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800',
  MISSING: 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800/70 dark:text-slate-300 dark:border-slate-700',
}

export const VERDICT_TONE: Record<ReadingVerdict, string> = {
  GOOD: 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800',
  NEUTRAL: 'bg-sky-50 text-sky-800 border-sky-200 dark:bg-sky-950/50 dark:text-sky-300 dark:border-sky-800',
  WATCH: 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800',
  ALERT: 'bg-rose-50 text-rose-800 border-rose-200 dark:bg-rose-950/50 dark:text-rose-300 dark:border-rose-800',
  NONE: '',
}

// 申报披露事项的看法 → 配色（与读数判断同一套颜色）
export const STANCE_TONE = { alert: VERDICT_TONE.ALERT, watch: VERDICT_TONE.WATCH, neutral: FACT_TONE.MISSING }

// 推算财报日的状态 → 配色：推算日已过（应已发布、可能已发布）提醒，今后的按估计显示
export const REPORT_DATE_TONE: Record<ReportDateStatus, string> = {
  overdue: VERDICT_TONE.WATCH,
  recent: VERDICT_TONE.WATCH,
  upcoming: FACT_TONE.MISSING,
}

export const chip = 'inline-flex items-center px-2 py-0.5 rounded-md border text-xs font-semibold whitespace-nowrap'
