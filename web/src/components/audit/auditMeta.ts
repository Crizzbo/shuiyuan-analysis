/**
 * 审计页的显示表：各数据分类的图标与配色、规则状态、问题类型、总体状态的名称只在这里定义一次。
 * 分类的名称与各分类检查什么，取自审计结果本身（分类名、规则名），这里不再另写一份。
 */

export type AuditDimIconKey = 'zap' | 'trend' | 'database' | 'globe' | 'shield' | 'layers'

export interface AuditDimMeta {
  iconKey: AuditDimIconKey
  badgeCls: string
}

export const AUDIT_DIM_KEYS = ['QUOTES', 'OHLCV', 'FILINGS', 'MACRO', 'RADAR', 'LEDGER'] as const

export const AUDIT_DIM_META: Record<string, AuditDimMeta> = {
  QUOTES: { iconKey: 'zap', badgeCls: 'bg-amber-50 dark:bg-amber-950/50 text-amber-600 dark:text-amber-400 border-amber-200/80 dark:border-amber-500/30' },
  OHLCV: { iconKey: 'trend', badgeCls: 'bg-sky-50 dark:bg-sky-950/50 text-sky-600 dark:text-sky-400 border-sky-200/80 dark:border-sky-500/30' },
  FILINGS: { iconKey: 'database', badgeCls: 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-600 dark:text-emerald-400 border-emerald-200/80 dark:border-emerald-500/30' },
  MACRO: { iconKey: 'globe', badgeCls: 'bg-indigo-50 dark:bg-indigo-950/50 text-indigo-600 dark:text-indigo-400 border-indigo-200/80 dark:border-indigo-500/30' },
  RADAR: { iconKey: 'shield', badgeCls: 'bg-rose-50 dark:bg-rose-950/50 text-rose-600 dark:text-rose-400 border-rose-200/80 dark:border-rose-500/30' },
  LEDGER: { iconKey: 'layers', badgeCls: 'bg-cyan-50 dark:bg-cyan-950/50 text-cyan-600 dark:text-cyan-400 border-cyan-200/80 dark:border-cyan-500/30' },
}

const TONE_CLS = {
  good: 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35',
  warn: 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35',
  bad: 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35',
  muted: 'bg-slate-100 dark:bg-slate-900/50 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700',
} as const

export interface AuditStatusMeta {
  label: string
  cls: string
}

const UNKNOWN_STATUS: AuditStatusMeta = { label: '未知', cls: TONE_CLS.muted }

/** 单条规则的状态 */
const RULE_STATUS: Record<string, AuditStatusMeta> = {
  PASS: { label: '通过', cls: TONE_CLS.good },
  WARNING: { label: '预警', cls: TONE_CLS.warn },
  FAIL: { label: '不通过', cls: TONE_CLS.bad },
  NOT_CHECKED: { label: '未查验', cls: TONE_CLS.muted },
}

/** 一个数据分类或整份审计的状态 */
const OVERALL_STATUS: Record<string, AuditStatusMeta> = {
  HEALTHY: { label: '全部规则通过', cls: TONE_CLS.good },
  WARNING: { label: '有预警或未查验的规则', cls: TONE_CLS.warn },
  ANOMALOUS: { label: '有不通过的规则', cls: TONE_CLS.bad },
  NOT_CHECKED: { label: '未查验', cls: TONE_CLS.muted },
}

export const ruleStatusMeta = (status?: string): AuditStatusMeta => RULE_STATUS[status ?? ''] ?? UNKNOWN_STATUS
export const overallStatusMeta = (status?: string): AuditStatusMeta => OVERALL_STATUS[status ?? ''] ?? UNKNOWN_STATUS

/** 问题类型：筛选项与表格里的标签共用 */
export const AUDIT_ISSUE_TYPES = [
  { id: 'CORRUPT', label: '数据错误', cls: TONE_CLS.bad },
  { id: 'UNBALANCED', label: '三表不平', cls: TONE_CLS.bad },
  { id: 'INCOMPLETE', label: '数据不全', cls: TONE_CLS.warn },
  { id: 'STALE', label: '数据过期', cls: TONE_CLS.warn },
] as const

export const issueTypeMeta = (id?: string): AuditStatusMeta =>
  AUDIT_ISSUE_TYPES.find((t) => t.id === id) ?? UNKNOWN_STATUS

/** 得分的显示：没有得分（没有规则查验过）时不写成 0 分 */
export const formatAuditScore = (score?: number | null): string => (score == null ? '未查验' : `${score} 分`)
