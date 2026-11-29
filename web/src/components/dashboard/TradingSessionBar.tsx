import { useState } from 'react'
import { api } from '../../services/api'
import { getErrorMessage, showToast } from '../../utils/toast'
import { TaskDispatcherPanel } from '../TaskDispatcherPanel'
import type { TaskSchedulerInfo, TradingSessionsData } from '../../types/api'

interface TradingSessionBarProps {
  benchmarkDate?: string
  benchmarkNote?: string
  tradingSessions?: TradingSessionsData
  schedulerInfo?: TaskSchedulerInfo | null
  showDispatcher: boolean
  onToggleDispatcher: () => void
  onNavigateTab: (tabId: string) => void
  onTaskCompleted: () => Promise<void> | void
  onSelectTicker?: (ticker: string) => void
}

function sessionBadgeClass(isOpen?: boolean, tone?: string) {
  if (isOpen || tone === 'good') {
    return 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-700/60 font-semibold'
  }
  if (tone === 'accent') {
    return 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-700/60'
  }
  return 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)]'
}

export function TradingSessionBar({
  benchmarkDate,
  benchmarkNote,
  tradingSessions,
  schedulerInfo,
  showDispatcher,
  onToggleDispatcher,
  onNavigateTab,
  onTaskCompleted,
  onSelectTicker,
}: TradingSessionBarProps) {
  const [rescanning, setRescanning] = useState(false)
  const usSess = tradingSessions?.us
  const jpSess = tradingSessions?.jp
  const anyOpen = Boolean(usSess?.is_open || jpSess?.is_open)

  const handleForceDailyRescan = async () => {
    if (rescanning) return
    setRescanning(true)
    try {
      const res = await api.ensureDailyAnalysis(true)
      if (res.ok) {
        showToast({
          type: 'success',
          title: '全市场实时强制重扫已入队',
          message: res.data.message,
        })
      } else {
        showToast({
          type: 'error',
          title: '触发全市场扫描失败',
          message: res.error?.message || '未知错误',
        })
      }
    } catch (err) {
      showToast({
        type: 'error',
        title: '请求异常',
        message: getErrorMessage(err),
      })
    } finally {
      setRescanning(false)
    }
  }

  return (
    <>
      <div className="ice-panel rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs shadow-sm">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className={`w-2 h-2 rounded-full ${anyOpen ? 'bg-emerald-500' : 'bg-sky-500'} animate-pulse`} />
          <span className="font-bold text-[var(--text-primary)]">双市场交易时段状态</span>
          <span className="text-[var(--text-muted)]">|</span>
          <div className="flex flex-wrap items-center gap-3 text-[var(--text-secondary)] font-mono">
            <span className="flex items-center gap-1.5">
              <span className="text-[var(--text-muted)]">美股:</span>
              <span className={`px-1.5 py-0.2 rounded border font-sans text-[11px] ${sessionBadgeClass(usSess?.is_open, usSess?.status_tone)}`}>
                {usSess?.session_status_zh || '状态同步中'}
              </span>
            </span>
            <span className="flex items-center gap-1.5">
              <span className="text-[var(--text-muted)]">日股:</span>
              <span className={`px-1.5 py-0.2 rounded border font-sans text-[11px] ${sessionBadgeClass(jpSess?.is_open, jpSess?.status_tone)}`}>
                {jpSess?.session_status_zh || '状态同步中'}
              </span>
            </span>
            <span className="text-[var(--text-muted)] hidden sm:inline">|</span>
            <span className="text-[var(--text-muted)]">
              统计基准交易日: <span className="text-[var(--text-primary)] font-bold">{benchmarkDate || '—'}</span> ({benchmarkNote || '全量官方收盘统计'})
            </span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={rescanning}
            onClick={() => void handleForceDailyRescan()}
            className="px-2.5 py-1 rounded-lg bg-sky-50/90 dark:bg-sky-950/60 hover:bg-sky-100 dark:hover:bg-sky-900/70 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-sky-800/70 font-semibold cursor-pointer transition-all disabled:opacity-50"
            title="立即向后端调度器下发美/日闭市日线同步与全市场 SEPA/VCP 初筛"
          >
            {rescanning ? '扫描入队中...' : '强制重扫当日全市场'}
          </button>
          <button
            type="button"
            onClick={onToggleDispatcher}
            className="text-[11px] text-[var(--text-muted)] hover:text-sky-700 dark:hover:text-sky-300 cursor-pointer"
          >
            {showDispatcher ? '收起任务面板 ↑' : '后台数据任务 ↓'}
          </button>
          <button
            type="button"
            onClick={() => onNavigateTab('collection')}
            className="px-2.5 py-1 rounded-lg bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] border border-sky-200/80 dark:border-sky-800/60 hover:text-sky-700 dark:hover:text-sky-300 hover:border-sky-400 font-medium cursor-pointer transition-all"
          >
            数据中心 →
          </button>
        </div>
      </div>

      {showDispatcher && (
        <TaskDispatcherPanel
          schedulerInfo={schedulerInfo}
          onTaskCompleted={async () => {
            await onTaskCompleted()
          }}
          onManage={() => onNavigateTab('collection')}
          onSelectTicker={(ticker) => {
            onSelectTicker?.(ticker)
            onNavigateTab('analytics')
          }}
        />
      )}
    </>
  )
}
