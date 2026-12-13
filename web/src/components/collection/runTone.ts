// 任务执行状态的标签样式。任务看板与任务链卡片共用，不各写一套。
export const chip = 'inline-flex items-center px-2 py-0.5 rounded-md border text-xs font-semibold whitespace-nowrap'
export const button = 'px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed'
export const MUTED = 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800/70 dark:text-slate-300 dark:border-slate-700'
const ACTIVE = 'bg-sky-50 text-sky-800 border-sky-200 dark:bg-sky-950/50 dark:text-sky-300 dark:border-sky-800'
const WARN = 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800'
export const RUN_TONE: Record<string, string> = {
  SUCCESS: 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800',
  PARTIAL_SUCCESS: WARN,
  BLOCKED: WARN,
  FAILED: 'bg-rose-50 text-rose-800 border-rose-200 dark:bg-rose-950/50 dark:text-rose-300 dark:border-rose-800',
  RUNNING: ACTIVE,
  QUEUED: ACTIVE,
}
