/** 偿债吃紧结论（服务端 financial_core/engines/debt_strain.py 判定，页面只读）；null 表示不吃紧或缺数 */
export interface DebtStrain {
  label_zh: string
  interest_coverage: number
  net_debt_to_market_cap: number
  note_zh: string
}

/** 列表页估值索引记录的状态：按旧规则算出等待重算 / 三表未经官方核实 / 正常 */
export interface ValuationIndexFields {
  valuation_status?: string | null
  filing_verified?: boolean | null
  period_end?: string | null
  valued_at?: string | null
}

export type ValuationIndexState = 'STALE' | 'UNVERIFIED' | 'OK'

export function valuationIndexState(item: ValuationIndexFields): ValuationIndexState {
  if (item.valuation_status === 'STALE_RULES') return 'STALE'
  if (item.filing_verified === false) return 'UNVERIFIED'
  return 'OK'
}

/** 悬停说明：估值时间与会计期 */
export function valuationIndexNote(item: ValuationIndexFields): string {
  const parts = [
    item.valued_at ? `估值时间 ${item.valued_at.slice(0, 16).replace('T', ' ')} UTC` : null,
    item.period_end ? `财报会计期 ${item.period_end}` : null,
  ]
  return parts.filter(Boolean).join(' · ')
}
