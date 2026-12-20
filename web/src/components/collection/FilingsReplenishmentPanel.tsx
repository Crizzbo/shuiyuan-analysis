import { useCallback, useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { ReplenishmentTaskItem } from '../../types/api'
import { getErrorMessage, showToast } from '../../utils/toast'
import { LoadErrorNotice } from '../common'

type ReplenishmentFilter = 'ALL' | 'PENDING' | 'PRIORITIZED' | 'VERIFIED' | 'COMPLETED' | 'IGNORED'
type MarketFilter = 'ALL' | 'US' | 'JP'

interface FilingsReplenishmentPanelProps {
  pendingReplenishment: ReplenishmentTaskItem[]
  totalPending: number
  secOfficialFiles: number
  updatingTicker: string | null
  onUpdateStatus: (ticker: string, newStatus: string, market?: string) => void
  onNavigateToAnalytics?: (ticker: string) => void
  onImportSuccess?: () => void
}

export function FilingsReplenishmentPanel({
  pendingReplenishment,
  totalPending,
  secOfficialFiles,
  updatingTicker,
  onUpdateStatus,
  onNavigateToAnalytics,
  onImportSuccess,
}: FilingsReplenishmentPanelProps) {
  const [filter, setFilter] = useState<ReplenishmentFilter>('ALL')
  const [marketFilter, setMarketFilter] = useState<MarketFilter>('ALL')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [pagedItems, setPagedItems] = useState<ReplenishmentTaskItem[]>(pendingReplenishment)
  const [totalItems, setTotalItems] = useState(pendingReplenishment.length)
  const [totalPages, setTotalPages] = useState(1)
  const [livePendingCount, setLivePendingCount] = useState(totalPending)

  const [importOpen, setImportOpen] = useState(false)
  const [importMode, setImportMode] = useState<'file' | 'facts'>('file')
  const [importTicker, setImportTicker] = useState('')
  const [importMarket, setImportMarket] = useState<'US' | 'JP'>('US')
  const [relativePath, setRelativePath] = useState('')
  const [sourceUrl, setSourceUrl] = useState('')
  const [publishedDate, setPublishedDate] = useState('')
  const [verificationNotes, setVerificationNotes] = useState('')
  const [fiscalPeriod, setFiscalPeriod] = useState('FY2025')
  const [factsForm, setFactsForm] = useState({
    revenue: '',
    net_income: '',
    total_assets: '',
    total_liabilities: '',
    shareholders_equity: '',
    cash_and_equivalents: '',
    total_debt: '',
    operating_cash_flow: '',
    free_cash_flow: '',
  })
  const [submittingImport, setSubmittingImport] = useState(false)
  const [listError, setListError] = useState<string | null>(null)

  const loadPaged = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true)
      try {
        const res = await api.getCollectionReplenishment(
          {
            q: search.trim() || undefined,
            market: marketFilter !== 'ALL' ? marketFilter : undefined,
            status: filter !== 'ALL' ? filter : undefined,
            page,
            page_size: 25,
          },
          signal
        )
        if (signal?.aborted) return
        setListError(res.ok && res.data ? null : res.error?.message || '请求没有成功')
        if (res.ok && res.data) {
          setPagedItems(res.data.items as ReplenishmentTaskItem[])
          setTotalItems(res.data.total ?? res.data.items.length)
          setTotalPages(res.data.total_pages ?? 1)
          if (typeof res.data.pending_count === 'number') {
            setLivePendingCount(res.data.pending_count)
          }
        }
      } catch (err) {
        if (!signal?.aborted) {
          setListError(getErrorMessage(err))
        }
      } finally {
        if (!signal?.aborted) setLoading(false)
      }
    },
    [search, marketFilter, filter, page]
  )

  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      void loadPaged(controller.signal)
    }, 150)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [loadPaged])

  const handleRowStatusUpdate = (ticker: string, newStatus: string, market?: string) => {
    onUpdateStatus(ticker, newStatus, market)
    window.setTimeout(() => {
      void loadPaged()
    }, 350)
  }

  const openImportForRow = (item?: ReplenishmentTaskItem) => {
    setImportTicker(item?.ticker || '')
    setImportMarket(item?.market === 'JP' ? 'JP' : 'US')
    setSourceUrl(item?.official_search_url || '')
    setImportOpen(true)
  }

  const handleSubmitImport = async () => {
    const tk = importTicker.trim().toUpperCase()
    if (!tk) {
      showToast({ type: 'warning', title: '请输入标的代码', message: '如 AAPL / 8035' })
      return
    }
    if (importMode === 'file' && !relativePath.trim()) {
      showToast({ type: 'warning', title: '请输入项目内相对路径', message: '例：data/browser-search/originals/xxx.pdf' })
      return
    }
    setSubmittingImport(true)
    try {
      let factsPayload: Record<string, unknown> | undefined
      if (importMode === 'facts') {
        factsPayload = { fiscal_period: fiscalPeriod.trim() || 'FY2025' }
        for (const [k, v] of Object.entries(factsForm)) {
          if (v.trim() !== '') {
            const num = Number(v.trim())
            if (Number.isNaN(num)) {
              showToast({ type: 'warning', title: '数值格式错误', message: `字段 ${k} 必须是数字（例如 1250000000）` })
              setSubmittingImport(false)
              return
            }
            factsPayload[k] = num
          }
        }
      }
      const res = await api.importCollectionSource({
        ticker: tk,
        market: importMarket,
        mode: importMode,
        relative_path: importMode === 'file' ? relativePath.trim() : undefined,
        source_url: sourceUrl.trim() || undefined,
        published_date: publishedDate.trim() || undefined,
        verification_notes: verificationNotes.trim() || undefined,
        facts: factsPayload,
      })
      if (res.ok) {
        showToast({
          type: 'success',
          title: `导入归档成功: ${tk}`,
          message: importMode === 'file' ? '官方原档已通过规则核验并入库' : '三表结构化事实已通过平账校验并入库',
        })
        setImportOpen(false)
        setRelativePath('')
        void loadPaged()
        onImportSuccess?.()
      } else {
        showToast({
          type: 'error',
          title: '导入核验未通过',
          message: res.error?.message || '导入未通过核验',
        })
      }
    } catch (err) {
      showToast({ type: 'error', title: '导入请求异常', message: getErrorMessage(err) })
    } finally {
      setSubmittingImport(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="ice-block rounded-xl p-3 text-center">
          <div className="text-xs text-[var(--text-muted)]">待核验官方财报公司</div>
          <div className="text-xl font-black font-mono text-amber-600 dark:text-amber-400 mt-0.5">{livePendingCount} 家</div>
        </div>
        <div className="ice-block rounded-xl p-3 text-center">
          <div className="text-xs text-[var(--text-muted)]">已存档官方权威年报/季报</div>
          <div className="text-xl font-black font-mono text-emerald-600 dark:text-emerald-400 mt-0.5">{secOfficialFiles} 份</div>
        </div>
        <div className="ice-block rounded-xl p-3 flex flex-col items-center justify-center gap-1.5">
          <div className="text-xs text-[var(--text-muted)]">本地已下载原档 / 三表事实快捷入库</div>
          <button
            type="button"
            onClick={() => openImportForRow()}
            className="px-3 py-1 rounded-lg text-xs font-bold bg-sky-600 hover:bg-sky-500 text-white shadow-2xs cursor-pointer transition-colors"
          >
            + 导入本地监管原档 / 三表
          </button>
        </div>
      </div>

      {importOpen && (
        <div className="ice-block rounded-xl p-4 border border-sky-300/70 dark:border-sky-500/40 bg-sky-50/40 dark:bg-sky-950/20 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border-color)]">
            <div className="flex items-center gap-2">
              <span className="text-xs font-bold text-[var(--text-primary)]">官方原档与三表事实合规格入库</span>
              <div className="inline-flex rounded-lg p-0.5 bg-[var(--surface-color)] border border-[var(--border-color)] text-xs">
                <button
                  type="button"
                  onClick={() => setImportMode('file')}
                  className={`px-2 py-0.5 rounded font-bold cursor-pointer ${importMode === 'file' ? 'bg-sky-600 text-white' : 'text-[var(--text-secondary)]'}`}
                >
                  项目相对路径 (.pdf/.zip/.json)
                </button>
                <button
                  type="button"
                  onClick={() => setImportMode('facts')}
                  className={`px-2 py-0.5 rounded font-bold cursor-pointer ${importMode === 'facts' ? 'bg-sky-600 text-white' : 'text-[var(--text-secondary)]'}`}
                >
                  结构化三表事实 (平账入库)
                </button>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setImportOpen(false)}
              className="text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              关闭
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
            <input
              type="text"
              value={importTicker}
              onChange={(e) => setImportTicker(e.target.value.toUpperCase())}
              placeholder="代码 (如 AAPL / 8035)"
              className="px-2.5 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] font-mono text-[var(--text-primary)]"
            />
            <select
              value={importMarket}
              onChange={(e) => setImportMarket(e.target.value as 'US' | 'JP')}
              className="px-2.5 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)]"
            >
              <option value="US">美股（美国证监会披露）</option>
              <option value="JP">日股（东京证券交易所与金融厅披露）</option>
            </select>
            <input
              type="text"
              value={publishedDate}
              onChange={(e) => setPublishedDate(e.target.value)}
              placeholder="披露日期，如 2026-03-31"
              className="px-2.5 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] font-mono text-[var(--text-primary)]"
            />
            <input
              type="text"
              value={sourceUrl}
              onChange={(e) => setSourceUrl(e.target.value)}
              placeholder="官方披露网页地址"
              className="px-2.5 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)]"
            />
          </div>

          {importMode === 'file' ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
              <input
                type="text"
                value={relativePath}
                onChange={(e) => setRelativePath(e.target.value)}
                placeholder="项目内的文件位置，如 data/browser-search/originals/8035.pdf"
                className="px-2.5 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] font-mono text-[var(--text-primary)]"
              />
              <input
                type="text"
                value={verificationNotes}
                onChange={(e) => setVerificationNotes(e.target.value)}
                placeholder="核验说明 (可选，说明披露来源与核对页码)"
                className="px-2.5 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)]"
              />
            </div>
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs font-mono">
              <input
                type="text"
                value={fiscalPeriod}
                onChange={(e) => setFiscalPeriod(e.target.value)}
                placeholder="财报年度，如 2025 财年"
                className="px-2 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)]"
              />
              {(
                [
                  ['revenue', '营业收入'],
                  ['net_income', '净利润'],
                  ['total_assets', '总资产'],
                  ['total_liabilities', '总负债'],
                  ['shareholders_equity', '股东权益'],
                  ['cash_and_equivalents', '现金及等价物'],
                  ['total_debt', '有息债务'],
                  ['operating_cash_flow', '经营现金流'],
                  ['free_cash_flow', '自由现金流'],
                ] as const
              ).map(([field, label]) => (
                <input
                  key={field}
                  type="text"
                  value={factsForm[field]}
                  onChange={(e) => setFactsForm((prev) => ({ ...prev, [field]: e.target.value }))}
                  placeholder={label}
                  className="px-2 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)]"
                />
              ))}
            </div>
          )}

          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>只接受项目内的文件，登记前会核对总资产是否等于总负债加股东权益</span>
            <button
              type="button"
              disabled={submittingImport}
              onClick={() => void handleSubmitImport()}
              className="px-3.5 py-1.5 rounded-lg text-xs font-bold bg-emerald-600 hover:bg-emerald-500 text-white cursor-pointer disabled:opacity-50"
            >
              {submittingImport ? '正在校验入库...' : '确认校验并导入归档'}
            </button>
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 p-3 bg-[var(--bg-card)] rounded-xl border border-[var(--border-color)]">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-[var(--text-muted)] font-medium">市场:</span>
          {(['ALL', 'US', 'JP'] as const).map((mkt) => (
            <button
              key={mkt}
              type="button"
              onClick={() => {
                setMarketFilter(mkt)
                setPage(1)
              }}
              className={`px-2 py-1 rounded-lg text-xs font-bold cursor-pointer ${
                marketFilter === mkt
                  ? 'bg-sky-600 text-white'
                  : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border border-[var(--border-color)]'
              }`}
            >
              {mkt === 'ALL' ? '全部' : mkt}
            </button>
          ))}
          <span className="text-[var(--text-muted)] font-medium ml-2">状态:</span>
          {(['ALL', 'PENDING', 'PRIORITIZED', 'VERIFIED', 'COMPLETED', 'IGNORED'] as const).map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => {
                setFilter(st)
                setPage(1)
              }}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold cursor-pointer transition-all ${
                filter === st
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-2xs'
                  : 'bg-[var(--surface-color)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] border border-[var(--border-color)]'
              }`}
            >
              {st === 'ALL' && '全部'}
              {st === 'PENDING' && '待补充'}
              {st === 'PRIORITIZED' && '高优先'}
              {st === 'VERIFIED' && '已核验'}
              {st === 'COMPLETED' && '已补齐'}
              {st === 'IGNORED' && '已忽略'}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value)
              setPage(1)
            }}
            placeholder="搜索代码、公司或美国证监会编号…"
            className="px-2.5 py-1 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] placeholder-[var(--text-muted)] font-mono focus:outline-none focus:border-sky-500 w-48"
          />
          <span className="text-xs text-[var(--text-muted)] font-mono">
            共 {listError && pagedItems.length === 0 ? '—' : totalItems} 条
          </span>
        </div>
      </div>

      <LoadErrorNotice
        message={listError}
        subject="补财报清单"
        hasStaleData={pagedItems.length > 0}
        onRetry={() => void loadPaged()}
      />
      <div className="overflow-x-auto rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)] shadow-2xs">
        <table className="w-full text-left text-xs border-collapse">
          <thead>
            <tr className="border-b border-[var(--border-color)] bg-sky-50/70 dark:bg-sky-950/40 text-xs text-[var(--text-secondary)] font-bold">
              <th className="py-2.5 px-3">标的代码 / 市场</th>
              <th className="py-2.5 px-3">公司全称</th>
              <th className="py-2.5 px-3">目标官方财报类型</th>
              <th className="py-2.5 px-3 text-center">业务采集状态</th>
              <th className="py-2.5 px-3 text-center">前台状态流转与导入</th>
              <th className="py-2.5 px-3 text-right">官方披露</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-color)]/50 font-mono">
            {loading && pagedItems.length === 0 ? (
              <tr>
                <td colSpan={6} className="py-6 text-center text-[var(--text-muted)] font-sans">
                  正在检索全量财报补数队列...
                </td>
              </tr>
            ) : pagedItems.length === 0 ? (
              <tr>
                <td colSpan={6} className="py-6 text-center text-[var(--text-muted)] font-sans">
                  {listError ? '补财报清单没有读到，暂时无法显示' : '当前筛选条件下暂无待补数记录'}
                </td>
              </tr>
            ) : (
              pagedItems.map((item) => {
                const isUpdating = updatingTicker === item.ticker
                const st = item.status || 'PENDING'
                return (
                  <tr key={`${item.market}-${item.ticker}`} className="hover:bg-sky-50/40 dark:hover:bg-sky-900/20 transition-colors">
                    <td className="py-2.5 px-3 font-bold text-[var(--text-primary)]">
                      <span className="flex items-center gap-1.5">
                        {onNavigateToAnalytics ? (
                          <button
                            type="button"
                            onClick={() => onNavigateToAnalytics(item.ticker)}
                            className="text-sky-700 dark:text-sky-300 hover:underline cursor-pointer font-bold"
                            title={`跳转到计算分析查看 ${item.ticker}`}
                          >
                            {item.ticker}
                          </button>
                        ) : (
                          <span>{item.ticker}</span>
                        )}
                        <span className="text-xs px-1 py-0.2 rounded bg-sky-100 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 font-sans">
                          {item.market}
                        </span>
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-[var(--text-primary)] font-sans max-w-[200px] truncate" title={item.company_name}>
                      {item.company_name}
                    </td>
                    <td className="py-2.5 px-3 text-[var(--text-secondary)] font-sans text-xs max-w-[220px] truncate" title={item.target_filing}>
                      {item.target_filing}
                    </td>
                    <td className="py-2.5 px-3 text-center font-sans">
                      <span
                        className={`text-xs px-2 py-0.5 rounded font-bold border ${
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
                      <div className="flex flex-wrap items-center justify-center gap-1">
                        <button
                          type="button"
                          onClick={() => openImportForRow(item)}
                          className="px-2 py-0.5 text-xs font-bold rounded bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 hover:bg-indigo-100 dark:hover:bg-indigo-900/50 border border-indigo-200 dark:border-indigo-500/35 cursor-pointer transition-all"
                          title="为此标的导入本地已核实的监管原档或三表事实"
                        >
                          导入入库
                        </button>
                        <button
                          type="button"
                          disabled={isUpdating}
                          onClick={() => handleRowStatusUpdate(item.ticker, 'PRIORITIZED', item.market)}
                          className="px-2 py-0.5 text-xs font-bold rounded bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 hover:bg-rose-100 dark:hover:bg-rose-900/50 border border-rose-200 dark:border-rose-500/35 cursor-pointer transition-all"
                        >
                          设高优
                        </button>
                        <button
                          type="button"
                          disabled={isUpdating}
                          onClick={() => handleRowStatusUpdate(item.ticker, 'VERIFIED', item.market)}
                          className="px-2 py-0.5 text-xs font-bold rounded bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 border border-emerald-200 dark:border-emerald-500/35 cursor-pointer transition-all"
                        >
                          标核验
                        </button>
                        <button
                          type="button"
                          disabled={isUpdating}
                          onClick={() => handleRowStatusUpdate(item.ticker, 'COMPLETED', item.market)}
                          className="px-2 py-0.5 text-xs font-bold rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 hover:bg-sky-100 dark:hover:bg-sky-900/50 border border-sky-200 dark:border-sky-500/35 cursor-pointer transition-all"
                        >
                          标补齐
                        </button>
                        <button
                          type="button"
                          disabled={isUpdating}
                          onClick={() => handleRowStatusUpdate(item.ticker, 'IGNORED', item.market)}
                          className="px-1.5 py-0.5 text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-slate-800 rounded cursor-pointer transition-all"
                        >
                          忽略
                        </button>
                      </div>
                    </td>
                    <td className="py-2.5 px-3 text-right">
                      {item.official_search_url ? (
                        <a
                          href={item.official_search_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-xs text-sky-600 dark:text-sky-400 hover:text-sky-800 dark:hover:text-sky-200 underline font-sans font-medium"
                        >
                          检索入口 &gt;
                        </a>
                      ) : (
                        <span className="text-xs text-[var(--text-muted)]">--</span>
                      )}
                    </td>
                  </tr>
                )
              })
            )}
          </tbody>
        </table>
      </div>

      {totalPages > 1 && (
        <div className="flex items-center justify-between text-xs font-mono text-[var(--text-secondary)] px-1">
          <span>
            第 {page} / {totalPages} 页 · 共 {totalItems} 条记录
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="px-2.5 py-1 rounded border border-[var(--border-color)] bg-[var(--bg-card)] disabled:opacity-40 cursor-pointer"
            >
              上一页
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="px-2.5 py-1 rounded border border-[var(--border-color)] bg-[var(--bg-card)] disabled:opacity-40 cursor-pointer"
            >
              下一页
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
