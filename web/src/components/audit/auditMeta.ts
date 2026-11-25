export interface AuditDimMeta {
  label: string
  icon: string
  desc: string
  color: string
}

export const AUDIT_DIM_KEYS = ['QUOTES', 'OHLCV', 'FILINGS', 'MACRO', 'RADAR', 'LEDGER'] as const

export const AUDIT_DIM_META: Record<string, AuditDimMeta> = {
  QUOTES: {
    label: '实时与收盘行情',
    icon: '⚡',
    desc: '现价有效性、交易时段识别、时效超期拦截、核心池覆盖',
    color: 'from-amber-500/10 to-amber-500/5 text-amber-700 border-amber-200',
  },
  OHLCV: {
    label: '历史日线与K线时序',
    icon: '📈',
    desc: 'K线几何有效性 (High>=Low)、成交量非负、时序连续度、美日全盘平账',
    color: 'from-sky-500/10 to-sky-500/5 text-sky-700 border-sky-200',
  },
  FILINGS: {
    label: '官方权威财报底稿',
    icon: '📑',
    desc: '资产负债表刚性平衡 (A=L+E)、三表核心科目完整度、待核验清单追踪',
    color: 'from-emerald-500/10 to-emerald-500/5 text-emerald-700 border-emerald-200',
  },
  MACRO: {
    label: '宏观基准与利率走廊',
    icon: '🌐',
    desc: '10Y-2Y 美债利差合理性、标普 VIX 恐慌极值合理性、宏观时效合规',
    color: 'from-indigo-500/10 to-indigo-500/5 text-indigo-700 border-indigo-200',
  },
  RADAR: {
    label: '突发事件与舆情雷达',
    icon: '🛡️',
    desc: '未核实传闻 100% 隔离熔断、官方披露原文溯源、受波及实体抽取',
    color: 'from-rose-500/10 to-rose-500/5 text-rose-700 border-rose-200',
  },
  LEDGER: {
    label: '历史投研决策存证',
    icon: '🔐',
    desc: 'SHA-256 递归验签防篡改、时间单调时钟防回退、点位不可篡改',
    color: 'from-cyan-500/10 to-cyan-500/5 text-cyan-700 border-cyan-200',
  },
}
