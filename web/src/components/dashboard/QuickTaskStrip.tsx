import { useState } from 'react'
import { api } from '../../services/api'
import { schedulerNotes, schedulerSummary } from '../../services/schedulerState'
import { collectStockData } from '../../services/stockCollection'
import { startChain } from '../../services/taskChain'
import type { TaskSchedulerInfo } from '../../types/api'
import { getErrorMessage, showToast } from '../../utils/toast'

/**
 * 首页的后台任务条：只放三件随手要做的事——更新一只股票的数据、开始任务链（如全流程更新）、开关自动调度。
 * 现状文字取自调度接口的真实状态。各项任务的清单、排程与执行记录只在采集中心的任务看板里，不在这里再列一份。
 */
interface QuickTaskStripProps {
  schedulerInfo?: TaskSchedulerInfo | null
  onTaskCompleted: () => Promise<void> | void
  onManage: () => void
  onSelectTicker?: (ticker: string) => void
}

const button = 'px-3 py-1.5 rounded-lg text-[13px] font-semibold border cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed transition-colors'
const primary = `${button} bg-sky-600 text-white border-sky-600 hover:bg-sky-500`
const plain = `${button} bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)] hover:border-sky-400`

export function QuickTaskStrip({ schedulerInfo, onTaskCompleted, onManage, onSelectTicker }: QuickTaskStripProps) {
  const [ticker, setTicker] = useState('')
  const [collecting, setCollecting] = useState(false)
  const [busy, setBusy] = useState(false)
  const automatic = schedulerInfo?.automatic_enabled ?? false
  const notes = schedulerNotes(schedulerInfo)
  const chain = schedulerInfo?.chains?.[0]
  const chainRunning = !!chain?.latest_run && !chain.latest_run.finished_at

  const collect = async () => {
    const symbol = ticker.trim().toUpperCase()
    if (collecting) return
    setCollecting(true)
    try {
      if (!(await collectStockData(symbol))) return
      await onTaskCompleted()
      onSelectTicker?.(symbol)
    } finally {
      setCollecting(false)
    }
  }

  // 开始任务链（与采集中心的任务链卡片同一入口）
  const runChain = async () => {
    if (!chain) return
    setBusy(true)
    try {
      if (await startChain(chain)) await onTaskCompleted()
    } finally {
      setBusy(false)
    }
  }

  const toggleAutomatic = async () => {
    setBusy(true)
    try {
      const result = await api.setTerminalAutomatic(!automatic)
      if (!result.ok) {
        showToast({ type: 'error', title: '操作没有成功', message: result.error?.message || '任务调度服务不可用' })
        return
      }
      showToast({ type: 'success', title: `自动调度已${automatic ? '关闭' : '打开'}`, message: '' })
      await onTaskCompleted()
    } catch (err) {
      showToast({ type: 'error', title: '操作没有成功', message: getErrorMessage(err, '无法连接任务调度服务') })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="ice-panel rounded-2xl p-4 space-y-2.5" data-testid="quick-task-strip">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-0.5 min-w-0">
          <div className="text-sm font-bold text-[var(--text-primary)]">后台数据任务</div>
          <div className="text-[13px] text-[var(--text-secondary)]">{schedulerSummary(schedulerInfo)}</div>
        </div>

        <form
          className="flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            void collect()
          }}
        >
          <input
            type="text"
            value={ticker}
            onChange={(e) => setTicker(e.target.value.toUpperCase())}
            placeholder="股票代码，如 NVDA、8035"
            aria-label="要更新数据的股票代码"
            className="w-44 text-[13px] font-mono rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] px-3 py-1.5 text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-sky-400"
          />
          <button type="submit" disabled={collecting || !ticker.trim()} className={primary}
            title="补齐报价、日线与官方财报并做三表核对，完成后打开这只股票的个股分析">
            {collecting ? '正在更新…' : '更新这只股票的数据'}
          </button>
        </form>

        <div className="flex flex-wrap items-center gap-2">
          {chain && (
            <button type="button" disabled={busy || chainRunning} onClick={() => void runChain()} className={plain} title={chain.description}>
              {chainRunning ? `${chain.name}执行中` : `开始${chain.name}`}
            </button>
          )}
          <button type="button" role="switch" aria-checked={automatic}
            disabled={busy || !schedulerInfo?.automatic_available} onClick={() => void toggleAutomatic()}
            title={schedulerInfo && !schedulerInfo.automatic_available ? '本服务以只手动执行的方式启动，不能打开自动调度' : undefined}
            className={automatic ? `${button} bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border-sky-300 dark:border-sky-700` : plain}>
            自动调度：{automatic ? '已开' : '已关'}
          </button>
          <button type="button" onClick={onManage} className={plain}>全部任务与执行记录</button>
        </div>
      </div>
      {notes.map((note) => <p key={note} className="text-xs text-amber-700 dark:text-amber-300">{note}</p>)}
    </div>
  )
}
