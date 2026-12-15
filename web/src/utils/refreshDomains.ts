/**
 * 后台推送按“哪类数据变了”刷新页面。
 * 推送里的 domains 由后端 config/terminal_refresh_domains.json 按任务的数据维度生成；各页只在用到的数据变了时重新拉取。
 * 推送没写 domains（手动任务、旧版推送）或写的类别都不认识时，按“全部数据可能变了”处理。新增数据类别须与后端配置同步。
 */
export const REFRESH_DOMAINS = [
  'quotes',
  'valuation',
  'daily_bars',
  'screening',
  'macro',
  'events',
  'filings',
  'briefing',
  'audit',
] as const
export type RefreshDomain = (typeof REFRESH_DOMAINS)[number]
export type RefreshCounters = Record<RefreshDomain, number>

/** 各页依赖的数据类别；'all' 表示任何后台任务完成都刷新（采集中心与日志本身就是看任务进度的）。 */
export const PAGE_REFRESH_DOMAINS = {
  dashboard: ['quotes', 'valuation', 'daily_bars', 'screening', 'macro', 'events', 'briefing'],
  intelligence: ['events'],
  collection: 'all',
  analytics: ['quotes', 'valuation', 'daily_bars', 'screening', 'filings', 'events'],
  logs: 'all',
  settings: ['audit'],
  params: ['valuation'],
} as const satisfies Record<string, readonly RefreshDomain[] | 'all'>
export type RefreshPage = keyof typeof PAGE_REFRESH_DOMAINS

export function emptyCounters(): RefreshCounters {
  return Object.fromEntries(REFRESH_DOMAINS.map((d) => [d, 0])) as RefreshCounters
}

/** 推送里的 domains：只认识的类别生效；没给或全不认识时返回全部类别。 */
export function parseDomains(raw: unknown): RefreshDomain[] {
  const known = Array.isArray(raw)
    ? raw.filter((d): d is RefreshDomain => (REFRESH_DOMAINS as readonly string[]).includes(d))
    : []
  return known.length ? known : [...REFRESH_DOMAINS]
}

export function bumpCounters(prev: RefreshCounters, domains: Iterable<RefreshDomain>): RefreshCounters {
  const next = { ...prev }
  for (const d of domains) next[d] += 1
  return next
}

/** 某页的刷新计数：所依赖类别的计数之和，任一类别变了它就变，页面据此重新拉取。 */
export function pageRefreshKey(page: RefreshPage, counters: RefreshCounters): number {
  const deps = PAGE_REFRESH_DOMAINS[page]
  const list: readonly RefreshDomain[] = deps === 'all' ? REFRESH_DOMAINS : deps
  return list.reduce((sum, d) => sum + counters[d], 0)
}
