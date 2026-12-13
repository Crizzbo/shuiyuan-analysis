/**
 * 全站涨跌与估值方向配色的唯一来源（对应 DESIGN.md「红涨蓝跌」）。
 *
 * - 价格、营收、动量等「方向」数值：上涨为红，下跌为蓝，持平为灰。
 * - 安全边际：现价低于公允价值（折价）为蓝，高于公允价值（溢价）为红。
 *
 * 组件不得再直接写绿/红三元表达式表示涨跌，统一调用这里的函数。
 */

const isNum = (v: number | null | undefined): v is number => typeof v === 'number' && Number.isFinite(v)

/** 文字色 */
export const TONE_TEXT = {
  rise: 'text-rose-600 dark:text-rose-400',
  fall: 'text-blue-600 dark:text-sky-400',
  flat: 'text-[var(--text-muted)]',
} as const

/** 徽章（底色 + 文字 + 边框） */
export const TONE_BADGE = {
  rise: 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-800',
  fall: 'bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-sky-300 border-blue-200 dark:border-blue-800',
  flat: 'bg-[var(--bg-card)] text-[var(--text-muted)] border-[var(--border-color)]',
} as const

export type ToneKey = keyof typeof TONE_TEXT

/** 方向数值 → 涨 / 跌 / 平 */
export function trendKey(value: number | null | undefined): ToneKey {
  if (!isNum(value) || value === 0) return 'flat'
  return value > 0 ? 'rise' : 'fall'
}

/** 安全边际百分比 → 折价为蓝（fall），溢价为红（rise） */
export function marginOfSafetyKey(mosPct: number | null | undefined): ToneKey {
  if (!isNum(mosPct) || mosPct === 0) return 'flat'
  return mosPct > 0 ? 'fall' : 'rise'
}

export const trendText = (value: number | null | undefined): string => TONE_TEXT[trendKey(value)]
export const trendBadge = (value: number | null | undefined): string => TONE_BADGE[trendKey(value)]
export const mosText = (mosPct: number | null | undefined): string => TONE_TEXT[marginOfSafetyKey(mosPct)]
export const mosBadge = (mosPct: number | null | undefined): string => TONE_BADGE[marginOfSafetyKey(mosPct)]
