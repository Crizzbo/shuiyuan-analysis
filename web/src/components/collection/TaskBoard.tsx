import { useState } from 'react'
import type { TaskSchedulerInfo, TaskSchedulerRun, TaskSchedulerTask } from '../../types/api'
import { formatDeviceTime, toChinese } from '../../utils/format'

/**
 * 后台任务看板。分组、任务名称、排程说明、用途全部取自后端的任务清单
 * （config/scheduler_tasks.json，经 /api/terminal/tasks 下发），本文件不写任何任务名单。
 * 新增任务只改配置，这里不用动。
 */
interface TaskBoardProps {
  info: TaskSchedulerInfo | null
  runningTaskId: string | null
  onToggleSchedule: (taskId: string, enabled: boolean) => void
  onRunTask: (task: TaskSchedulerTask, ticker?: string) => void
  onNavigateToLogsRun?: (runId: string) => void
}

const chip = 'inline-flex items-center px-2 py-0.5 rounded-md border text-xs font-semibold whitespace-nowrap'
const RUN_TONE: Record<string, string> = {
  SUCCESS: 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800',
  PARTIAL_SUCCESS: 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800',
  FAILED: 'bg-rose-50 text-rose-800 border-rose-200 dark:bg-rose-950/50 dark:text-rose-300 dark:border-rose-800',
  RUNNING: 'bg-sky-50 text-sky-800 border-sky-200 dark:bg-sky-950/50 dark:text-sky-300 dark:border-sky-800',
  QUEUED: 'bg-sky-50 text-sky-800 border-sky-200 dark:bg-sky-950/50 dark:text-sky-300 dark:border-sky-800',
}
const MUTED = 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800/70 dark:text-slate-300 dark:border-slate-700'
const button = 'px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed'

// 谁在执行任务 → 页面说明
const EXECUTOR_NOTE: Record<string, string> = {
  external: '本轮任务由系统定时任务在执行，结束后由本页面的调度接手；此时手动提交的任务会排队，由它一并执行。',
  none: '调度线程没有在运行，任务只会排队不会执行；请重启终端服务。',
}

function runMessage(run: TaskSchedulerRun): string {
  return String(run.error || run.result?.error || run.result?.message || '')
}

function TaskRow({ task, lastRun, busy, onToggleSchedule, onRunTask }: {
  task: TaskSchedulerTask
  lastRun?: TaskSchedulerRun
  busy: boolean
  onToggleSchedule: TaskBoardProps['onToggleSchedule']
  onRunTask: TaskBoardProps['onRunTask']
}) {
  const [ticker, setTicker] = useState('')
  const active = lastRun?.status === 'RUNNING' || lastRun?.status === 'QUEUED'
  return (
    <div className="px-4 py-3 border-t border-[var(--border-color)] first:border-t-0 grid grid-cols-12 gap-3 items-start">
      <div className="col-span-12 lg:col-span-5 space-y-0.5 min-w-0">
        <div className="text-sm font-bold text-[var(--text-primary)]">{task.name}</div>
        <div className="text-[13px] text-[var(--text-secondary)] leading-relaxed">{task.description}</div>
        <div className="text-xs text-[var(--text-muted)]">用于：{task.serves_stock_analysis}</div>
      </div>
      <div className="col-span-12 md:col-span-6 lg:col-span-4 space-y-1 min-w-0">
        <div className="text-[13px] text-[var(--text-secondary)]">{task.schedule}</div>
        {lastRun ? (
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[var(--text-muted)]">
            <span className={`${chip} ${RUN_TONE[lastRun.status] || MUTED}`}>{toChinese(lastRun.status)}</span>
            <span className="tabular-nums">{formatDeviceTime(lastRun.finished_at || lastRun.started_at || lastRun.created_at)}</span>
            {runMessage(lastRun) && <span className="basis-full truncate" title={runMessage(lastRun)}>{runMessage(lastRun)}</span>}
          </div>
        ) : (
          <div className="text-xs text-[var(--text-muted)]">最近没有执行记录</div>
        )}
      </div>
      <div className="col-span-12 md:col-span-6 lg:col-span-3 flex flex-wrap items-center gap-2 lg:justify-end">
        {task.needs_ticker && (
          <input
            type="text"
            value={ticker}
            onChange={(e) => setTicker(e.target.value.toUpperCase())}
            placeholder="股票代码"
            aria-label={`${task.name}的股票代码`}
            className="w-24 px-2 py-1 rounded-lg text-xs bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-primary)] uppercase"
          />
        )}
        {task.automatic ? (
          <button
            type="button"
            onClick={() => onToggleSchedule(task.id, task.enabled)}
            aria-pressed={task.enabled}
            className={`${button} ${task.enabled
              ? 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800'
              : 'bg-[var(--bg-card)] text-[var(--text-muted)] border-[var(--border-color)]'}`}
            title={task.enabled ? '点击后这项任务不再定时执行，仍可手动执行' : '点击后恢复定时执行'}
          >
            {task.enabled ? '定时：开' : '定时：停'}
          </button>
        ) : (
          <span className={`${chip} ${MUTED} font-medium`}>只手动执行</span>
        )}
        <button
          type="button"
          disabled={busy || active || (task.needs_ticker && !ticker.trim())}
          onClick={() => onRunTask(task, task.needs_ticker ? ticker : undefined)}
          className={`${button} bg-sky-50 text-sky-800 border-sky-200 hover:bg-sky-100 dark:bg-sky-950/50 dark:text-sky-300 dark:border-sky-800`}
        >
          {active ? toChinese(lastRun?.status) : '立即执行'}
        </button>
      </div>
    </div>
  )
}

export function TaskBoard({ info, runningTaskId, onToggleSchedule, onRunTask, onNavigateToLogsRun }: TaskBoardProps) {
  const [showRuns, setShowRuns] = useState(false)
  const tasks = info?.tasks || []
  const runs = info?.runs || info?.recent_runs || []
  const lastRun = new Map<string, TaskSchedulerRun>()
  for (const run of runs) if (!lastRun.has(run.task)) lastRun.set(run.task, run)
  const names = new Map(tasks.map((t) => [t.id, t.name]))
  const notes = [
    EXECUTOR_NOTE[info?.executor || ''],
    info && !info.automatic_enabled ? '自动调度总开关当前是关的，下面各项的定时设置暂不生效，任务只在手动点击时执行。' : '',
  ].filter(Boolean)
  const automatic = tasks.filter((t) => t.automatic)

  return (
    <section className="ice-panel rounded-2xl overflow-hidden">
      <header className="px-4 py-3.5 border-b border-[var(--border-color)] space-y-1">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-base font-black text-[var(--text-primary)]">后台任务</h2>
          <span className="text-xs text-[var(--text-muted)]">
            共 {tasks.length} 项，其中 {automatic.length} 项定时执行（{automatic.filter((t) => t.enabled).length} 项已开）
          </span>
        </div>
        {notes.map((note) => <p key={note} className="text-xs text-amber-700 dark:text-amber-300">{note}</p>)}
      </header>

      {(info?.groups || []).map((group) => {
        const rows = tasks.filter((t) => t.group === group.id)
        if (rows.length === 0) return null
        return (
          <div key={group.id} className="border-b border-[var(--border-color)] last:border-b-0">
            <div className="px-4 py-2 bg-[var(--surface-color)]/60 flex flex-wrap items-baseline gap-x-3">
              <span className="text-[13px] font-bold text-[var(--text-primary)]">{group.label}</span>
              <span className="text-xs text-[var(--text-muted)]">{group.hint}</span>
            </div>
            {rows.map((task) => (
              <TaskRow
                key={task.id}
                task={task}
                lastRun={lastRun.get(task.id)}
                busy={runningTaskId !== null}
                onToggleSchedule={onToggleSchedule}
                onRunTask={onRunTask}
              />
            ))}
          </div>
        )
      })}

      <div className="px-4 py-3 border-t border-[var(--border-color)]">
        <button type="button" onClick={() => setShowRuns((v) => !v)} aria-expanded={showRuns}
          className={`${button} bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)]`}>
          {showRuns ? '收起执行记录' : `最近执行记录（${runs.length}）`}
        </button>
        {showRuns && (
          <div className="mt-3 rounded-xl border border-[var(--border-color)] divide-y divide-[var(--border-color)] max-h-72 overflow-y-auto">
            {runs.length === 0 && <div className="p-4 text-center text-xs text-[var(--text-muted)]">暂无执行记录</div>}
            {runs.map((run) => (
              <div key={run.run_id} className="px-3 py-2 grid grid-cols-12 gap-2 items-baseline text-xs">
                <span className="col-span-12 md:col-span-3 font-semibold text-[var(--text-primary)]">{names.get(run.task) || run.task}</span>
                <span className="col-span-6 md:col-span-3 tabular-nums text-[var(--text-muted)]">{formatDeviceTime(run.created_at)}</span>
                <span className="col-span-6 md:col-span-2">
                  <span className={`${chip} ${RUN_TONE[run.status] || MUTED}`}>{toChinese(run.status)}</span>
                  <span className="ml-1.5 text-[var(--text-muted)]">{toChinese(run.trigger)}</span>
                </span>
                <span className="col-span-12 md:col-span-4 flex items-baseline gap-2 min-w-0 text-[var(--text-secondary)]">
                  <span className="truncate" title={runMessage(run)}>{runMessage(run)}</span>
                  {onNavigateToLogsRun && (
                    <button type="button" onClick={() => onNavigateToLogsRun(run.run_id)}
                      className="shrink-0 text-sky-700 dark:text-sky-300 hover:underline cursor-pointer">看日志</button>
                  )}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
