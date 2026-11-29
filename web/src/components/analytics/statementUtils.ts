const _CCY_SYM_MAP: Record<string, string> = {
  USD: '$',
  JPY: '¥',
  CNY: 'CN¥',
  RMB: 'CN¥',
  EUR: '€',
  GBP: '£',
  TWD: 'NT$',
  CAD: 'C$',
  MXN: 'MX$',
  HKD: 'HK$',
  CHF: 'CHF ',
  KRW: '₩',
}

export function currencyCodeToSymbol(ccy: string | null | undefined, fallbackSym: string): string {
  const k = String(ccy || '').trim().toUpperCase()
  return (k && _CCY_SYM_MAP[k]) || fallbackSym
}

export function fmtStatementValue(val: unknown, sym: string, isPercent = false): string {
  if (val === null || val === undefined || val === '') return '—'
  if (typeof val === 'number' && Number.isFinite(val)) {
    if (isPercent) return `${val.toFixed(2)}%`
    const abs = Math.abs(val)
    if (abs >= 1e9) return `${val < 0 ? '-' : ''}${sym}${(abs / 1e9).toFixed(2)}B`
    if (abs >= 1e6) return `${val < 0 ? '-' : ''}${sym}${(abs / 1e6).toFixed(2)}M`
    return `${val < 0 ? '-' : ''}${sym}${abs.toLocaleString(undefined, { maximumFractionDigits: 2 })}`
  }
  return String(val)
}
