import { useMemo, useState } from 'react'
import type { ReplenishmentTaskItem } from '../../types/api'

type ReplenishmentFilter = 'ALL' | 'PENDING' | 'PRIORITIZED' | 'VERIFIED' | 'COMPLETED' | 'IGNORED'

interface FilingsReplenishmentPanelProps {
  pendingReplenishment: ReplenishmentTaskItem[]
  totalPending: number
  secOfficialFiles: number
  updatingTicker: string | null
  onUpdateStatus: (ticker: string, newStatus: string, market?: string) => void
}

export function FilingsReplenishmentPanel({
  pendingReplenishment,
  totalPending,
  secOfficialFiles,
  updatingTicker,
  onUpdateStatus,
}: FilingsReplenishmentPanelProps) {
  const [filter, setFilter] = useState<ReplenishmentFilter>('ALL')
  const [search, setSearch] = useState('')

  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase()
    return pendingReplenishment.filter((item) => {
      const itemStatus = item.status || 'PENDING'
      const matchStatus = filter === 'ALL' || itemStatus === filter
      const matchQuery =
        !q ||
        item.ticker.toLowerCase().includes(q) ||
        (item.company_name || '').toLowerCase().includes(q)
      return matchStatus && matchQuery
    })
  }, [pendingReplenishment, filter, search])

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="ice-block rounded-xl p-3 text-center">
          <div className="text-[10px] text-[var(--text-muted)]">待核验官方财报公司</div>
          <div className="text-xl font-black font-mono text-amber-600 dark:text-amber-400 mt-0.5">{totalPending} 家</div>
        </div>
        <div className="ice-block rounded-xl p-3 text-center">
          <div className="text-[10px] text-[var(--text-muted)]">已存档官方权威年报/季报</div>
          <div className="text-xl font-black font-mono text-emerald-600 dark:text-emerald-400 mt-0.5">{secOfficialFiles} 份</div>
        </div>
        <div className="ice-block rounded-xl p-3 text-center">
          <div className="text-[10px] text-[var(--text-muted)]">数据采集安全策略</div>
          <div className="text-xs font-bold text-[var(--text-primary)] mt-1">直连监管披露中心核验下载 (真实原文)</div>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 p-3 bg-[var(--bg-card)] rounded-xl border border-[var(--border-color)]">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-[var(--text-muted)] font-medium">状态筛选:</span>
          {(['ALL', 'PENDING', 'PRIORITIZED', 'VERIFIED', 'COMPLETED', 'IGNORED'] as const).map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setFilter(st)}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-bold cursor-pointer transition-all ${
                filter === st
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-2xs'
                  : 'bg-[var(--surface-color)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] border border-[var(--border-color)]'
              }`}
            >
              {st === 'ALL' && `全部 (${pendingReplenishment.length})`}
              {st === 'PENDING' && `待补充 (${pendingReplenishment.filter((i) => (i.status || 'PENDING') === 'PENDING').length})`}
              {st === 'PRIORITIZED' && `高优先 (${pendingReplenishment.filter((i) => i.status === 'PRIORITIZED').length})`}
              {st === 'VERIFIED' && `已核验 (${pendingReplenishment.filter((i) => i.status === 'VERIFIED').length})`}
              {st === 'COMPLETED' && `已补齐 (${pendingReplenishment.filter((i) => i.status === 'COMPLETED').length})`}
              {st === 'IGNORED' && `已忽略 (${pendingReplenishment.filter((i) => i.status === 'IGNORED').length})`}
            </button>
          ))}
        </div>

        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="搜索待补代码 / 公司..."
          className="px-2.5 py-1 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] placeholder-[var(--text-muted)] font-mono focus:outline-none focus:border-sky-500 w-44"
        />
      </div>

      <div className="overflow-x-auto rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)] shadow-2xs">
        <table className="w-full text-left text-xs border-collapse">
          <thead>
            <tr className="border-b border-[var(--border-color)] bg-sky-50/70 dark:bg-sky-950/40 text-[11px] text-[var(--text-secondary)] font-bold">
              <th className="py-2.5 px-3">标的代码 / 市场</th>
              <th className="py-2.5 px-3">公司全称</th>
              <th className="py-2.5 px-3">目标官方财报类型</th>
              <th className="py-2.5 px-3 text-center">业务采集状态</th>
              <th className="py-2.5 px-3 text-center">前台状态流转操作</th>
              <th className="py-2.5 px-3 text-right">官方披露</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-color)]/50 font-mono">
            {filteredItems.slice(0, 30).map((item) => {
              const isUpdating = updatingTicker === item.ticker
              const st = item.status || 'PENDING'
              return (
                <tr key={item.ticker} className="hover:bg-sky-50/40 dark:hover:bg-sky-900/20 transition-colors">
                  <td className="py-2.5 px-3 font-bold text-[var(--text-primary)]">
                    <span className="flex items-center gap-1.5">
                      <span>{item.ticker}</span>
                      <span className="text-[9px] px-1 py-0.2 rounded bg-sky-100 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 font-sans">
                        {item.market}
                      </span>
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-[var(--text-primary)] font-sans max-w-[200px] truncate" title={item.company_name}>
                    {item.company_name}
                  </td>
                  <td className="py-2.5 px-3 text-[var(--text-secondary)] font-sans text-[11px] max-w-[220px] truncate" title={item.target_filing}>
                    {item.target_filing}
                  </td>
                  <td className="py-2.5 px-3 text-center font-sans">
                    <span
                      className={`text-[10px] px-2 py-0.5 rounded font-bold border ${
                        st === 'PRIORITIZED'
                          ? 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
                          : st === 'VERIFIED'
                          ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                          : st === 'COMPLETED'
                          ? 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-500/35'
                          : st === 'IGNORED'
                          ? 'bg-[var(--surface-color)] text-[var(--text-muted)] border-[var(--border-color)]'
                          : 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                      }`}
                    >
                      {st === 'PENDING' && '待补充'}
                      {st === 'PRIORITIZED' && '高优先补数'}
                      {st === 'VERIFIED' && '已人工核验'}
                      {st === 'COMPLETED' && '已补齐原档'}
                      {st === 'IGNORED' && '已忽略'}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-center font-sans">
                    <div className="flex items-center justify-center gap-1.5">
                      <button
                        type="button"
                        disabled={isUpdating}
                        onClick={() => onUpdateStatus(item.ticker, 'PRIORITIZED', item.market)}
                        className="px-2 py-0.5 text-[10px] font-bold rounded bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 hover:bg-rose-100 dark:hover:bg-rose-900/50 border border-rose-200 dark:border-rose-500/35 cursor-pointer transition-all"
                        title="提升为最高优先级，优先入账"
                      >
                        设高优
                      </button>
                      <button
                        type="button"
                        disabled={isUpdating}
                        onClick={() => onUpdateStatus(item.ticker, 'VERIFIED', item.market)}
                        className="px-2 py-0.5 text-[10px] font-bold rounded bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 border border-emerald-200 dark:border-emerald-500/35 cursor-pointer transition-all"
                        title="标记已在官方渠道核对"
                      >
                        标核验
                      </button>
                      <button
                        type="button"
                        disabled={isUpdating}
                        onClick={() => onUpdateStatus(item.ticker, 'COMPLETED', item.market)}
                        className="px-2 py-0.5 text-[10px] font-bold rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 hover:bg-sky-100 dark:hover:bg-sky-900/50 border border-sky-200 dark:border-sky-500/35 cursor-pointer transition-all"
                        title="标记财报已完整补充入库"
                      >
                        标补齐
                      </button>
                      <button
                        type="button"
                        disabled={isUpdating}
                        onClick={() => onUpdateStatus(item.ticker, 'IGNORED', item.market)}
                        className="px-1.5 py-0.5 text-[10px] text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-slate-800 rounded cursor-pointer transition-all"
                        title="暂不纳入本次重点覆盖"
                      >
                        忽略
                      </button>
                    </div>
                  </td>
                  <td className="py-2.5 px-3 text-right">
                    <a
                      href={item.official_search_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[11px] text-sky-600 dark:text-sky-400 hover:text-sky-800 dark:hover:text-sky-200 underline font-sans font-medium"
                    >
                      检索入口 &gt;
                    </a>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
