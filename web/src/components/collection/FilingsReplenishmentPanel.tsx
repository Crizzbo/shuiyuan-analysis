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
      <div className="grid grid-cols-3 gap-3">
        <div className="ice-block rounded-xl p-3 text-center">
          <div className="text-[10px] text-slate-500">待核验官方财报公司</div>
          <div className="text-xl font-black font-mono text-amber-600 mt-0.5">{totalPending} 家</div>
        </div>
        <div className="ice-block rounded-xl p-3 text-center">
          <div className="text-[10px] text-slate-500">已存档官方权威年报/季报</div>
          <div className="text-xl font-black font-mono text-emerald-600 mt-0.5">{secOfficialFiles} 份</div>
        </div>
        <div className="ice-block rounded-xl p-3 text-center">
          <div className="text-[10px] text-slate-500">数据采集安全策略</div>
          <div className="text-xs font-bold text-slate-700 mt-1">直连监管披露中心核验下载 (真实原文)</div>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 p-3 bg-white/80 rounded-xl border border-sky-100">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-slate-500 font-medium">状态筛选:</span>
          {(['ALL', 'PENDING', 'PRIORITIZED', 'VERIFIED', 'COMPLETED', 'IGNORED'] as const).map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setFilter(st)}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-bold cursor-pointer transition-all ${
                filter === st
                  ? 'bg-sky-600 text-white shadow-2xs'
                  : 'bg-white hover:bg-sky-50 text-slate-600 border border-slate-200'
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
          className="px-2.5 py-1 text-xs rounded-lg border border-slate-200 bg-white font-mono focus:outline-none focus:border-sky-500 w-44"
        />
      </div>

      <div className="overflow-x-auto rounded-xl border border-sky-100 bg-white/95 shadow-2xs">
        <table className="w-full text-left text-xs border-collapse">
          <thead>
            <tr className="border-b border-sky-100 bg-sky-50/50 text-[11px] text-slate-500 font-bold">
              <th className="py-2.5 px-3">标的代码 / 市场</th>
              <th className="py-2.5 px-3">公司全称</th>
              <th className="py-2.5 px-3">目标官方财报类型</th>
              <th className="py-2.5 px-3 text-center">业务采集状态</th>
              <th className="py-2.5 px-3 text-center">前台状态流转操作</th>
              <th className="py-2.5 px-3 text-right">官方披露</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-sky-50 font-mono">
            {filteredItems.slice(0, 30).map((item) => {
              const isUpdating = updatingTicker === item.ticker
              const st = item.status || 'PENDING'
              return (
                <tr key={item.ticker} className="hover:bg-sky-50/40 transition-colors">
                  <td className="py-2.5 px-3 font-bold text-slate-900">
                    <span className="flex items-center gap-1.5">
                      <span>{item.ticker}</span>
                      <span className="text-[9px] px-1 py-0.2 rounded bg-sky-100 text-sky-700 font-sans">
                        {item.market}
                      </span>
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-slate-700 font-sans max-w-[200px] truncate" title={item.company_name}>
                    {item.company_name}
                  </td>
                  <td className="py-2.5 px-3 text-slate-600 font-sans text-[11px] max-w-[220px] truncate" title={item.target_filing}>
                    {item.target_filing}
                  </td>
                  <td className="py-2.5 px-3 text-center font-sans">
                    <span
                      className={`text-[10px] px-2 py-0.5 rounded font-bold ${
                        st === 'PRIORITIZED'
                          ? 'bg-rose-50 text-rose-700 border border-rose-200'
                          : st === 'VERIFIED'
                          ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                          : st === 'COMPLETED'
                          ? 'bg-sky-50 text-sky-700 border border-sky-200'
                          : st === 'IGNORED'
                          ? 'bg-slate-100 text-slate-500'
                          : 'bg-amber-50 text-amber-700 border border-amber-200'
                      }`}
                    >
                      {st === 'PENDING' && '⏳ 待补充'}
                      {st === 'PRIORITIZED' && '🔥 高优先补数'}
                      {st === 'VERIFIED' && '✅ 已人工核验'}
                      {st === 'COMPLETED' && '🎯 已补齐原档'}
                      {st === 'IGNORED' && '⚪ 已忽略'}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-center font-sans">
                    <div className="flex items-center justify-center gap-1.5">
                      <button
                        type="button"
                        disabled={isUpdating}
                        onClick={() => onUpdateStatus(item.ticker, 'PRIORITIZED', item.market)}
                        className="px-2 py-0.5 text-[10px] font-bold rounded bg-rose-50 text-rose-700 hover:bg-rose-100 border border-rose-200 cursor-pointer transition-all"
                        title="提升为最高优先级，优先入账"
                      >
                        设高优
                      </button>
                      <button
                        type="button"
                        disabled={isUpdating}
                        onClick={() => onUpdateStatus(item.ticker, 'VERIFIED', item.market)}
                        className="px-2 py-0.5 text-[10px] font-bold rounded bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200 cursor-pointer transition-all"
                        title="标记已在官方渠道核对"
                      >
                        标核验
                      </button>
                      <button
                        type="button"
                        disabled={isUpdating}
                        onClick={() => onUpdateStatus(item.ticker, 'COMPLETED', item.market)}
                        className="px-2 py-0.5 text-[10px] font-bold rounded bg-sky-50 text-sky-700 hover:bg-sky-100 border border-sky-200 cursor-pointer transition-all"
                        title="标记财报已完整补充入库"
                      >
                        标补齐
                      </button>
                      <button
                        type="button"
                        disabled={isUpdating}
                        onClick={() => onUpdateStatus(item.ticker, 'IGNORED', item.market)}
                        className="px-1.5 py-0.5 text-[10px] text-slate-400 hover:text-slate-600 hover:bg-slate-100 rounded cursor-pointer transition-all"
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
                      className="text-[11px] text-sky-600 hover:text-sky-800 underline font-sans font-medium"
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
