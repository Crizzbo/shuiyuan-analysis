import React, { useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { TradePositionItem, TraderWorkspaceSummary, WatchlistMonitorItem } from '../../types/api'
import { getErrorMessage, showToast } from '../../utils/toast'
import { ConfirmButton, FreshnessBadge, Sparkline, ValuationIndexPill } from '../common'
import { currencySymbol, formatMoney, formatNumber, formatPct } from '../../utils/format'
import { valuationIndexNote, valuationIndexState } from '../../utils/valuationIndex'
import { mosBadge } from '../../utils/marketTone'

// 平仓参考价：有当前价用当前价，否则用买入价；确认按钮显示的价格与实际提交共用此函数。
const closePrice = (pos: TradePositionItem) =>
  pos.current_price && pos.current_price > 0 ? pos.current_price : pos.entry_price

interface WatchlistMonitorCardProps {
  watchlist: string[]
  recentTickers?: string[]
  refreshKey?: number
  onSelectTicker?: (ticker: string) => void
  onToggleWatchlist?: (ticker: string) => void
}

const ALERT_BADGE: Record<string, string> = {
  DUAL_RESONANCE_TRIGGER: 'bg-gradient-to-r from-emerald-100 to-rose-100 dark:from-emerald-950/90 dark:to-rose-950/90 text-emerald-900 dark:text-emerald-200 border-emerald-500 dark:border-emerald-500 shadow-sm',
  PRICE_ALERT_ABOVE: 'bg-rose-100 dark:bg-rose-950/80 text-rose-800 dark:text-rose-200 border-rose-400 dark:border-rose-600 animate-pulse',
  PRICE_ALERT_BELOW: 'bg-indigo-100 dark:bg-indigo-950/80 text-indigo-800 dark:text-indigo-200 border-indigo-400 dark:border-indigo-600 animate-pulse',
  PIVOT_BUY_ZONE: 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-300 dark:border-rose-700',
  APPROACHING_PIVOT: 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border-amber-300 dark:border-amber-700',
  EXTENDED_GT_5PCT: 'bg-orange-50 dark:bg-orange-950/60 text-orange-700 dark:text-orange-300 border-orange-300 dark:border-orange-700',
  BELOW_MA50_WARN: 'bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-sky-300 border-blue-200 dark:border-blue-800',
  CHANNEL_UPTREND: 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
  CHANNEL_CONSOLIDATING: 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800',
  MULTI_ASSET_WATCH: 'bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 border-purple-200 dark:border-purple-800',
  WATCH: 'bg-slate-100 dark:bg-slate-800 text-[var(--text-secondary)] border-[var(--border-color)]',
}

const POS_ALERT_BADGE: Record<string, string> = {
  STOP_BREACHED: 'bg-rose-100 dark:bg-rose-950/70 text-rose-800 dark:text-rose-300 border-rose-300 dark:border-rose-700',
  CHANDELIER_BREACHED: 'bg-orange-100 dark:bg-orange-950/70 text-orange-800 dark:text-orange-300 border-orange-300 dark:border-orange-700',
  TARGET_REACHED: 'bg-emerald-100 dark:bg-emerald-950/70 text-emerald-800 dark:text-emerald-300 border-emerald-300 dark:border-emerald-700',
  IN_PROFIT: 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800',
  HOLD: 'bg-slate-100 dark:bg-slate-800 text-[var(--text-secondary)] border-[var(--border-color)]',
  CLOSED: 'bg-slate-100 dark:bg-slate-900 text-[var(--text-muted)] border-[var(--border-color)]',
}

export const WatchlistMonitorCard: React.FC<WatchlistMonitorCardProps> = ({
  watchlist,
  recentTickers = [],
  refreshKey,
  onSelectTicker,
  onToggleWatchlist,
}) => {
  const [items, setItems] = useState<WatchlistMonitorItem[]>([])
  const [positions, setPositions] = useState<TradePositionItem[]>([])
  const [wsSummary, setWsSummary] = useState<TraderWorkspaceSummary | null>(null)
  const [loadedKey, setLoadedKey] = useState<string>('')
  const [expanded, setExpanded] = useState(true)
  const [showClosedJournal, setShowClosedJournal] = useState(false)
  const [quickInput, setQuickInput] = useState('')
  const [alertEditTicker, setAlertEditTicker] = useState<string | null>(null)
  const [alertAboveInput, setAlertAboveInput] = useState<string>('')
  const [alertBelowInput, setAlertBelowInput] = useState<string>('')
  const [monitorRefreshSeq, setMonitorRefreshSeq] = useState(0)

  const targetsKey = `${watchlist.slice(0, 20).join(',')}|${refreshKey ?? 0}|${monitorRefreshSeq}`

  useEffect(() => {
    const targets = Array.from(new Set([...watchlist])).slice(0, 20)
    const controller = new AbortController()
    const keySnap = `${targets.join(',')}|${refreshKey ?? 0}|${monitorRefreshSeq}`

    void Promise.all([
      targets.length > 0
        ? api.getWatchlistMonitor(targets, controller.signal)
        : Promise.resolve(null),
      api.getTraderWorkspace(controller.signal),
    ])
      .then(([monRes, wsRes]) => {
        if (controller.signal.aborted) return
        if (monRes && monRes.ok && Array.isArray(monRes.data?.items)) {
          setItems(monRes.data.items)
        } else if (targets.length === 0) {
          setItems([])
        }
        if (wsRes.ok && wsRes.data) {
          setPositions(Array.isArray(wsRes.data.positions) ? wsRes.data.positions : [])
          setWsSummary(wsRes.data.summary || null)
        }
        setLoadedKey(keySnap)
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadedKey(keySnap)
      })
    return () => controller.abort()
  }, [watchlist, refreshKey, monitorRefreshSeq])

  const loading = watchlist.length > 0 && loadedKey !== targetsKey && items.length === 0
  const visibleItems = watchlist.length === 0 ? [] : items
  const openPositions = positions.filter((p) => p.status === 'OPEN')
  const closedPositions = positions.filter((p) => p.status === 'CLOSED')

  const handleAddOrJump = (e: React.FormEvent, addToWatch: boolean) => {
    e.preventDefault()
    const clean = quickInput.trim().toUpperCase().replace(/^TYO:/, '').replace(/\.T$/, '')
    if (!clean) return
    setQuickInput('')
    if (addToWatch && !watchlist.includes(clean)) {
      onToggleWatchlist?.(clean)
    } else {
      onSelectTicker?.(clean)
    }
  }

  const handleSaveAlerts = async (e: React.FormEvent, ticker: string) => {
    e.preventDefault()
    const above = alertAboveInput.trim() ? Number(alertAboveInput.trim()) : null
    const below = alertBelowInput.trim() ? Number(alertBelowInput.trim()) : null
    if (above !== null && below !== null && above <= below) {
      showToast({ type: 'error', title: '预警阈值无效', message: '突破上限必须严格高于跌破下限' })
      return
    }
    try {
      const res = await api.mutateTraderWatchlist({
        action: 'alerts',
        ticker,
        alert_above: above && Number.isFinite(above) && above > 0 ? above : null,
        alert_below: below && Number.isFinite(below) && below > 0 ? below : null,
      })
      if (!res.ok) {
        showToast({ type: 'error', title: '保存价格预警失败', message: res.error?.message || '请检查输入数值' })
        return
      }
      showToast({ type: 'success', title: `${ticker} 价格预警已更新`, message: '打开或刷新自选盯盘时，按最新收盘价比对是否突破上限或跌破下限' })
      setAlertEditTicker(null)
      setMonitorRefreshSeq((s) => s + 1)
    } catch (err) {
      showToast({ type: 'error', title: '保存预警请求失败', message: getErrorMessage(err) })
    }
  }

  const handleClosePosition = async (pos: TradePositionItem) => {
    const exitPx = closePrice(pos)
    try {
      const res = await api.mutateTraderPositions({
        action: 'close',
        position_id: pos.position_id,
        exit_price: exitPx,
      })
      if (res.ok && res.data) {
        setPositions(Array.isArray(res.data.positions) ? res.data.positions : [])
        setWsSummary(res.data.summary || null)
        showToast({ type: 'success', title: `${pos.ticker} 已记录平仓`, message: `平仓价 ${formatMoney(exitPx, pos.market)}，已移入已平仓记录` })
      } else {
        showToast({ type: 'error', title: '平仓记录失败', message: res.error?.message || '请重试' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '平仓请求失败', message: getErrorMessage(err) })
    }
  }

  const handleDeletePosition = async (positionId: string) => {
    try {
      const res = await api.mutateTraderPositions({
        action: 'delete',
        position_id: positionId,
      })
      if (res.ok && res.data) {
        setPositions(Array.isArray(res.data.positions) ? res.data.positions : [])
        setWsSummary(res.data.summary || null)
        showToast({ type: 'success', title: '持仓记录已删除', message: '持仓统计已按删除后的记录重算' })
      } else {
        showToast({ type: 'error', title: '删除持仓失败', message: res.error?.message || '请重试' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '删除请求失败', message: getErrorMessage(err) })
    }
  }

  const handleExportWorkspace = async () => {
    try {
      const res = await api.exportTraderWorkspace()
      if (!res.ok) {
        showToast({ type: 'error', title: '导出备份失败', message: res.error?.message || '请重试' })
        return
      }
      const blob = new Blob([JSON.stringify(res.data, null, 2)], { type: 'application/json;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'watersource_trader_workspace_backup.json'
      a.click()
      URL.revokeObjectURL(url)
      showToast({ type: 'success', title: '交易工作区备份已导出', message: '已保存自选股、预警阈值与持仓台账 JSON 备份' })
    } catch (err) {
      showToast({ type: 'error', title: '导出工作区失败', message: getErrorMessage(err) })
    }
  }

  return (
    <div className="ice-panel rounded-xl px-4 py-3 space-y-2.5 text-xs shadow-2xs">
      {/* 顶行：自选池头部、快速加自选与最近访问 */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <button
            type="button"
            onClick={() => setExpanded((p) => !p)}
            className="font-bold text-[var(--text-primary)] flex items-center gap-1.5 cursor-pointer hover:text-sky-600 transition-colors"
          >
            <span className="text-amber-500">★</span>
            <span>自选盯盘看盘台 ({watchlist.length})</span>
            {openPositions.length > 0 && (
              <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 font-mono">
                持仓 {openPositions.length}
              </span>
            )}
            {closedPositions.length > 0 && (
              <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-slate-100 dark:bg-slate-800 text-[var(--text-secondary)] border border-[var(--border-color)] font-mono">
                复盘 {closedPositions.length} 笔
              </span>
            )}
            <span className="text-[10px] font-mono text-[var(--text-muted)]">
              {expanded ? '收起 ▲' : '展开监控 ▼'}
            </span>
          </button>

          {!expanded &&
            watchlist.slice(0, 6).map((tk) => (
              <button
                key={`wl-pill-${tk}`}
                type="button"
                onClick={() => onSelectTicker?.(tk)}
                className="px-2 py-0.5 rounded-md font-mono font-bold text-[11px] bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-700/60 hover:bg-amber-100 cursor-pointer"
              >
                {tk}
              </button>
            ))}

          {recentTickers.filter((tk) => !watchlist.includes(tk)).slice(0, 4).length > 0 && (
            <div className="hidden md:flex items-center gap-1.5 text-[11px]">
              <span className="text-[var(--text-muted)]">| 最近:</span>
              {recentTickers
                .filter((tk) => !watchlist.includes(tk))
                .slice(0, 4)
                .map((tk) => (
                  <button
                    key={`rec-${tk}`}
                    type="button"
                    onClick={() => onSelectTicker?.(tk)}
                    className="px-1.5 py-0.5 rounded font-mono font-semibold bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)] hover:border-sky-300 hover:text-sky-600 cursor-pointer transition-colors"
                  >
                    {tk}
                  </button>
                ))}
            </div>
          )}
        </div>

        <form onSubmit={(e) => handleAddOrJump(e, false)} className="flex items-center gap-1.5 shrink-0">
          <input
            type="text"
            value={quickInput}
            onChange={(e) => setQuickInput(e.target.value)}
            placeholder="输入代码 (NVDA / 8035)..."
            className="w-36 sm:w-44 px-2.5 py-1 rounded-lg text-[11px] font-mono bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none focus:border-sky-400"
          />
          {onToggleWatchlist && (
            <button
              type="button"
              onClick={(e) => handleAddOrJump(e, true)}
              className="px-2 py-1 rounded-lg text-[11px] font-semibold bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-700 hover:bg-amber-100 cursor-pointer transition-colors"
              title="加入自选盯盘列表"
            >
              + 自选
            </button>
          )}
          <button
            type="submit"
            className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-sky-600 hover:bg-sky-500 text-white cursor-pointer transition-colors"
          >
            看盘 →
          </button>
        </form>
      </div>

      {/* 展开后的自选盯盘看盘网格 */}
      {expanded && (
        <div className="pt-2 border-t border-[var(--border-color)]/50 space-y-2.5">
          {watchlist.length === 0 ? (
            <div className="py-3 text-center text-[11px] text-[var(--text-muted)]">
              自选盯盘列表为空：输入股票代码并点击「+ 自选」或在个股页点击 ☆ 标星即可加入盯盘。
            </div>
          ) : loading ? (
            <div className="py-3 text-center text-[11px] text-[var(--text-muted)]">正在读取自选行情…</div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
              {visibleItems.map((row) => {
                const isUp = (row.change_percent ?? 0) >= 0
                const pxStr = formatMoney(row.price, row.market)
                const pivStr = formatMoney(row.pivot_price, row.market)
                const editingAlert = alertEditTicker === row.ticker
                return (
                  <div
                    key={row.ticker}
                    onClick={() => {
                      if (!editingAlert) onSelectTicker?.(row.ticker)
                    }}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !editingAlert) onSelectTicker?.(row.ticker)
                    }}
                    className={`ice-block rounded-xl p-2.5 cursor-pointer transition-all flex flex-col justify-between gap-1.5 group relative ${
                      row.alert_triggered
                        ? 'border-rose-400 dark:border-rose-600 ring-1 ring-rose-400/50'
                        : 'hover:border-sky-400'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-1">
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono font-black text-xs text-[var(--text-primary)] group-hover:text-sky-600 transition-colors">
                            {row.ticker}
                          </span>
                          <span className="text-[9px] px-1 py-0.2 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-muted)] font-mono">
                            {row.market}
                          </span>
                        </div>
                        <div className="text-[10px] text-[var(--text-muted)] truncate max-w-[125px]">
                          {row.company_name}
                        </div>
                      </div>
                      <div className="text-right font-mono shrink-0">
                        <div className="text-xs font-bold text-[var(--text-primary)]">{pxStr}</div>
                        <div
                          className={`text-[10px] font-bold ${
                            row.change_percent == null
                              ? 'text-[var(--text-muted)]'
                              : isUp
                                ? 'text-rose-600 dark:text-rose-400'
                                : 'text-blue-600 dark:text-sky-400'
                          }`}
                        >
                          {formatPct(row.change_percent, { digits: 2, signed: true })}
                        </div>
                      </div>
                    </div>

                    <FreshnessBadge freshness={row.freshness} className="self-start" />

                    <div className="flex items-center justify-between gap-2">
                      {row.sparkline_data && row.sparkline_data.length >= 2 ? (
                        <Sparkline data={row.sparkline_data} width={78} height={22} currencySymbol={currencySymbol(row.market)} />
                      ) : (
                        <span className="text-xs text-[var(--text-muted)]" data-testid="watchlist-history-note">
                          {row.daily_history_as_of && row.daily_history_current === false
                            ? `日线止于 ${row.daily_history_as_of}，未算走势`
                            : '没有日线'}
                        </span>
                      )}
                      <div className="text-right font-mono text-[10px]">
                        <div className="text-[var(--text-muted)]">
                          {row.pivot_price == null ? '暂无参考价' : `${row.pivot_basis === 'screening' ? '枢轴' : '近60日最高'} ${pivStr}`}
                        </div>
                        <div
                          className={
                            row.dist_to_pivot_pct == null
                              ? 'text-[var(--text-muted)]'
                              : row.dist_to_pivot_pct >= -3 && row.dist_to_pivot_pct <= 5
                                ? 'text-rose-600 dark:text-rose-400 font-bold'
                                : 'text-[var(--text-secondary)]'
                          }
                        >
                          {row.dist_to_pivot_pct == null
                            ? row.above_ma50 === true
                              ? '站上MA50'
                              : row.above_ma50 === false
                                ? '破MA50'
                                : '—'
                            : `距 ${formatPct(row.dist_to_pivot_pct, { signed: true })}`}
                        </div>
                      </div>
                    </div>

                    {editingAlert && (
                      <form
                        onSubmit={(e) => void handleSaveAlerts(e, row.ticker)}
                        onClick={(e) => e.stopPropagation()}
                        className="p-1.5 rounded-lg bg-[var(--bg-card)] border border-sky-300 dark:border-sky-700 space-y-1 text-[10px] font-mono"
                      >
                        <div className="grid grid-cols-2 gap-1">
                          <input
                            type="number"
                            step="any"
                            placeholder="上线 ≥"
                            value={alertAboveInput}
                            onChange={(e) => setAlertAboveInput(e.target.value)}
                            className="w-full px-1 py-0.5 rounded border border-[var(--border-color)] bg-transparent text-[var(--text-primary)]"
                          />
                          <input
                            type="number"
                            step="any"
                            placeholder="下限 ≤"
                            value={alertBelowInput}
                            onChange={(e) => setAlertBelowInput(e.target.value)}
                            className="w-full px-1 py-0.5 rounded border border-[var(--border-color)] bg-transparent text-[var(--text-primary)]"
                          />
                        </div>
                        <div className="flex justify-end gap-1 font-sans">
                          <button
                            type="button"
                            onClick={() => setAlertEditTicker(null)}
                            className="px-1.5 py-0.5 rounded border border-[var(--border-color)] text-[var(--text-muted)] cursor-pointer"
                          >
                            取消
                          </button>
                          <button
                            type="submit"
                            className="px-1.5 py-0.5 rounded bg-sky-600 text-white font-semibold cursor-pointer"
                          >
                            保存预警
                          </button>
                        </div>
                      </form>
                    )}

                    <div className="flex items-center justify-between gap-1 pt-1 border-t border-[var(--border-color)]/40">
                      <div className="flex items-center gap-1 flex-wrap min-w-0">
                        <span className={`text-[9px] px-1.5 py-0.2 rounded border font-semibold ${ALERT_BADGE[row.alert_tag] || ALERT_BADGE.WATCH}`}>
                          {row.alert_zh}
                        </span>
                        <ValuationIndexPill item={row} className="text-[9px]" />
                        {row.margin_of_safety_pct != null && Number.isFinite(row.margin_of_safety_pct) && (
                          <span
                            title={`估值基准 ${formatMoney(row.fair_value, row.market)} · ROIC ${formatPct(row.roic_pct)} · ${valuationIndexNote(row)}`}
                            className={`text-[9px] font-mono px-1 py-0.2 rounded border ${
                              valuationIndexState(row) !== 'UNVERIFIED' && (row.margin_of_safety_pct >= 15 || row.margin_of_safety_pct < -15)
                                ? mosBadge(row.margin_of_safety_pct)
                                  : 'bg-slate-50 dark:bg-slate-800/70 text-[var(--text-muted)] border-[var(--border-color)]'
                            }`}
                          >
                            MoS {formatPct(row.margin_of_safety_pct, { digits: 0, signed: true })}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-0.5 shrink-0">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation()
                            if (editingAlert) {
                              setAlertEditTicker(null)
                            } else {
                              setAlertEditTicker(row.ticker)
                              setAlertAboveInput(row.alert_above ? String(row.alert_above) : '')
                              setAlertBelowInput(row.alert_below ? String(row.alert_below) : '')
                            }
                          }}
                          title="设定价格上下限预警"
                          className={`text-[10px] px-1 cursor-pointer ${
                            row.alert_above || row.alert_below
                              ? 'text-amber-500 font-bold'
                              : 'text-[var(--text-muted)] hover:text-sky-600'
                          }`}
                        >
                          🔔
                        </button>
                        {onToggleWatchlist && (
                          <ConfirmButton
                            label="×"
                            confirmLabel="确认移出"
                            title={`把 ${row.ticker} 移出自选盯盘`}
                            onConfirm={() => onToggleWatchlist(row.ticker)}
                            className="text-[10px] text-[var(--text-muted)] hover:text-rose-600 px-1 cursor-pointer"
                          />
                        )}
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          )}

          {/* 实盘跟踪持仓台账与闭环复盘绩效面板 */}
          {(openPositions.length > 0 || closedPositions.length > 0) && (
            <div className="pt-2 border-t border-[var(--border-color)]/40 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-bold text-[var(--text-primary)]">
                    持仓记录 ({openPositions.length} 笔持有中)
                  </span>
                  {closedPositions.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setShowClosedJournal((v) => !v)}
                      className="px-2 py-0.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)] hover:border-sky-400 text-[10px] font-mono text-[var(--text-secondary)] cursor-pointer"
                    >
                      {showClosedJournal ? '收起已平仓复盘 ▲' : `查看已平仓复盘 (${closedPositions.length}笔) ▼`}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void handleExportWorkspace()}
                    className="px-2 py-0.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)] hover:border-sky-400 text-[10px] text-[var(--text-secondary)] cursor-pointer"
                  >
                    导出工作区备份
                  </button>
                </div>

                {wsSummary && (
                  <div className="flex flex-wrap items-center gap-3 font-mono text-[10px] text-[var(--text-secondary)]">
                    {wsSummary.win_rate_pct != null && (
                      <span className="text-emerald-700 dark:text-emerald-300 font-bold">
                        胜率 {formatPct(wsSummary.win_rate_pct)} · 均R {formatNumber(wsSummary.avg_r_multiple, { digits: 2 })}R
                      </span>
                    )}
                    {wsSummary.us.deployed_capital > 0 && (
                      <span>
                        美股已投入 {formatMoney(wsSummary.us.deployed_capital, 'US', { digits: 0 })} · 止损风险 {formatMoney(wsSummary.us.risk_at_stop, 'US', { digits: 0 })}
                      </span>
                    )}
                    {wsSummary.jp.deployed_capital > 0 && (
                      <span>
                        日股已投入 {formatMoney(wsSummary.jp.deployed_capital, 'JP')} · 止损风险 {formatMoney(wsSummary.jp.risk_at_stop, 'JP')}
                      </span>
                    )}
                  </div>
                )}
              </div>

              {openPositions.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
                  {openPositions.map((pos) => {
                    const isProfit = (pos.unrealized_pnl ?? 0) >= 0
                    return (
                      <div
                        key={pos.position_id}
                        onClick={() => onSelectTicker?.(pos.ticker)}
                        role="button"
                        tabIndex={0}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') onSelectTicker?.(pos.ticker)
                        }}
                        className="ice-block rounded-lg px-3 py-2 flex items-center justify-between gap-2 cursor-pointer hover:border-sky-400 transition-colors"
                      >
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex items-center gap-1.5 font-mono">
                            <span className="font-bold text-[var(--text-primary)]">{pos.ticker}</span>
                            <span className="text-[10px] text-[var(--text-secondary)]">
                              {formatNumber(pos.shares)}股
                            </span>
                            <span className={`text-[9px] px-1.5 py-0.2 rounded border font-sans font-semibold ${POS_ALERT_BADGE[pos.alert_tag] || POS_ALERT_BADGE.HOLD}`}>
                              {pos.alert_zh}
                            </span>
                          </div>
                          <div className="text-[10px] font-mono text-[var(--text-muted)]">
                            成本 {formatMoney(pos.entry_price, pos.market)} → 现价 {formatMoney(pos.current_price, pos.market)} · 止损 {formatMoney(pos.stop_price, pos.market)}
                            {pos.chandelier_stop_price ? ` · 22D ${formatMoney(pos.chandelier_stop_price, pos.market)}` : ''}
                          </div>
                        </div>
                        <div className="text-right font-mono shrink-0 flex items-center gap-2">
                          <div>
                            <div className={`text-xs font-bold ${isProfit ? 'text-rose-600 dark:text-rose-400' : 'text-blue-600 dark:text-sky-400'}`}>
                              {formatMoney(pos.unrealized_pnl, pos.market, { signed: true })}
                            </div>
                            <div className="text-[10px] text-[var(--text-muted)]">
                              {pos.r_multiple != null ? `${formatNumber(pos.r_multiple, { digits: 2, signed: true })}R` : '—'}
                            </div>
                          </div>
                          <ConfirmButton
                            label="平仓"
                            confirmLabel={`按 ${formatMoney(closePrice(pos), pos.market)} 平仓？`}
                            title={`${pos.ticker} 按当前市价平仓归档`}
                            onConfirm={() => void handleClosePosition(pos)}
                            className="px-2 py-0.5 rounded text-[10px] font-sans bg-[var(--bg-card)] border border-[var(--border-color)] hover:border-rose-400 hover:text-rose-600 cursor-pointer"
                          />
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}

              {showClosedJournal && closedPositions.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 pt-1">
                  {closedPositions.map((pos) => {
                    const isWin = (pos.unrealized_pnl ?? 0) > 0
                    return (
                      <div
                        key={pos.position_id}
                        className="rounded-lg px-3 py-2 bg-[var(--bg-card)]/70 border border-[var(--border-color)] flex items-center justify-between gap-2 text-[10px] font-mono"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className="font-bold text-[var(--text-primary)]">{pos.ticker}</span>
                            <span>{formatNumber(pos.shares)}股</span>
                            <span className="text-[var(--text-muted)]">已平仓</span>
                          </div>
                          <div className="text-[var(--text-muted)]">
                            {formatMoney(pos.entry_price, pos.market)} → {formatMoney(pos.exit_price, pos.market)}
                          </div>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <div className="text-right">
                            <div className={`font-bold ${isWin ? 'text-rose-600 dark:text-rose-400' : 'text-blue-600 dark:text-sky-400'}`}>
                              {formatMoney(pos.unrealized_pnl, pos.market, { signed: true })}
                            </div>
                            <div className="text-[var(--text-muted)]">
                              {pos.r_multiple != null ? `${formatNumber(pos.r_multiple, { digits: 2, signed: true })}R` : '—'}
                            </div>
                          </div>
                          <ConfirmButton
                            label="删除"
                            confirmLabel="确认删除"
                            title={`删除 ${pos.ticker} 这条已平仓记录，删除后不能恢复`}
                            onConfirm={() => void handleDeletePosition(pos.position_id)}
                            className="px-1.5 py-0.5 rounded font-sans border border-[var(--border-color)] hover:border-rose-400 hover:text-rose-600 text-[var(--text-muted)] cursor-pointer"
                          />
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default WatchlistMonitorCard
