export type AuditDimIconKey = 'zap' | 'trend' | 'database' | 'globe' | 'shield' | 'layers'

export interface AuditDimMeta {
  label: string
  iconKey: AuditDimIconKey
  desc: string
  badgeCls: string
}

export const AUDIT_DIM_KEYS = ['QUOTES', 'OHLCV', 'FILINGS', 'MACRO', 'RADAR', 'LEDGER'] as const

export const AUDIT_DIM_META: Record<string, AuditDimMeta> = {
  QUOTES: {
    label: '实时与收盘行情',
    iconKey: 'zap',
    desc: '现价有效性、交易时段识别、时效超期拦截、核心池覆盖',
    badgeCls: 'bg-amber-50 dark:bg-amber-950/50 text-amber-600 dark:text-amber-400 border-amber-200/80 dark:border-amber-500/30',
  },
  OHLCV: {
    label: '历史日线与K线时序',
    iconKey: 'trend',
    desc: 'K线几何有效性 (High>=Low)、成交量非负、时序连续度、美日全盘平账',
    badgeCls: 'bg-sky-50 dark:bg-sky-950/50 text-sky-600 dark:text-sky-400 border-sky-200/80 dark:border-sky-500/30',
  },
  FILINGS: {
    label: '官方权威财报底稿',
    iconKey: 'database',
    desc: '资产负债表刚性平衡 (A=L+E)、三表核心科目完整度、待核验清单追踪',
    badgeCls: 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-600 dark:text-emerald-400 border-emerald-200/80 dark:border-emerald-500/30',
  },
  MACRO: {
    label: '宏观基准与利率走廊',
    iconKey: 'globe',
    desc: '10Y-2Y 美债利差合理性、标普 VIX 恐慌极值合理性、宏观时效合规',
    badgeCls: 'bg-indigo-50 dark:bg-indigo-950/50 text-indigo-600 dark:text-indigo-400 border-indigo-200/80 dark:border-indigo-500/30',
  },
  RADAR: {
    label: '突发事件与舆情雷达',
    iconKey: 'shield',
    desc: '未核实传闻 100% 隔离熔断、官方披露原文溯源、受波及实体抽取',
    badgeCls: 'bg-rose-50 dark:bg-rose-950/50 text-rose-600 dark:text-rose-400 border-rose-200/80 dark:border-rose-500/30',
  },
  LEDGER: {
    label: '历史投研决策存证',
    iconKey: 'layers',
    desc: 'SHA-256 递归验签防篡改、时间单调时钟防回退、点位不可篡改',
    badgeCls: 'bg-cyan-50 dark:bg-cyan-950/50 text-cyan-600 dark:text-cyan-400 border-cyan-200/80 dark:border-cyan-500/30',
  },
}
