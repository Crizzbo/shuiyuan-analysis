import { useState } from 'react'
import { schedulerNotes } from '../../services/schedulerState'
import { startChain, stopChain } from '../../services/taskChain'
import type { TaskChainStep, TaskChainView, TaskSchedulerInfo } from '../../types/api'
import { formatDeviceTime, toChinese } from '../../utils/format'
import { MUTED, RUN_TONE, button, chip } from './runTone'

/**
 * 任务链卡片（如“全流程更新”）：任务清单里的几项任务按阶段先后执行。
 * 阶段、步骤与名称取自后端下发的任务链定义（config/scheduler_tasks.json 的 chains），
 * 每一步的状态、时间与说明取自该任务自己的执行记录。本文件不写步骤名单，也不按进度推断当前在哪一步。
 */
interface TaskChainCardProps {
  info: TaskSchedulerInfo | null
  onChanged: () => void
  onNavigateToLogsRun?: (runId: string) => void
}

const UNFINISHED = new Set(['QUEUED', 'RUNNING', 'WAITING'])

/** 最近一次执行的一句话现状。 */
function runSummary(chain: TaskChainView): string {
  const run = chain.latest_run
  if (!run) return '还没有执行过'
  const total = run.steps.length
  if (!run.finished_at) {
    const ended = run.steps.filter((step) => !UNFINISHED.has(step.status)).length
    return `${formatDeviceTime(run.created_at)} 开始，正在执行第 ${run.stage + 1} 阶段（共 ${chain.stages.length} 个阶段），已结束 ${ended}/${total} 步`
  }
  const succeeded = run.steps.filter((step) => step.status === 'SUCCESS').length
  return `最近一次：${formatDeviceTime(run.created_at)} 开始，${formatDeviceTime(run.finished_at)} 结束，${succeeded}/${total} 步成功`
}

function StepRow({ name, step, onNavigateToLogsRun }: {
  name: string
  step?: TaskChainStep
  onNavigateToLogsRun?: (runId: string) => void
}) {
  return (
    <div className="px-4 py-2 border-t border-[var(--border-color)] grid grid-cols-12 gap-x-3 gap-y-1 items-baseline text-[13px]">
      <span className="col-span-12 md:col-span-3 font-semibold text-[var(--text-primary)]">{name}</span>
      <span className="col-span-12 md:col-span-4 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[var(--text-muted)]">
        {step ? (
          <>
            <span className={`${chip} ${RUN_TONE[step.status] || MUTED}`}>{toChinese(step.status)}</span>
            <span className="tabular-nums">{formatDeviceTime(step.finished_at || step.started_at)}</span>
          </>
        ) : (
          <span>—</span>
        )}
      </span>
      <span className="col-span-12 md:col-span-5 flex items-baseline gap-2 min-w-0 text-xs text-[var(--text-secondary)]">
        <span className="truncate" title={step?.message}>{step?.message}</span>
        {step?.run_id && onNavigateToLogsRun && (
          <button type="button" onClick={() => onNavigateToLogsRun(step.run_id as string)}
            className="shrink-0 text-sky-700 dark:text-sky-300 hover:underline cursor-pointer">看日志</button>
        )}
      </span>
    </div>
  )
}

function ChainPanel({ chain, info, onChanged, onNavigateToLogsRun }: TaskChainCardProps & { chain: TaskChainView }) {
  const [busy, setBusy] = useState(false)
  const run = chain.latest_run
  const running = !!run && !run.finished_at
  const names = new Map((info?.tasks || []).map((task) => [task.id, task.name]))
  const steps = new Map((run?.steps || []).map((step) => [step.task, step]))

  const act = async () => {
    setBusy(true)
    try {
      const done = running && run ? await stopChain(chain, run.chain_run_id) : await startChain(chain)
      if (done) onChanged()
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="ice-panel rounded-2xl overflow-hidden" data-testid="task-chain-card">
      <header className="px-4 py-3.5 space-y-1.5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-0.5 min-w-0 flex-1">
            <h2 className="text-base font-black text-[var(--text-primary)]">{chain.name}</h2>
            <p className="text-[13px] text-[var(--text-secondary)] leading-relaxed max-w-4xl">{chain.description}</p>
          </div>
          <button type="button" disabled={busy} onClick={() => void act()}
            title={running ? '排队中的步骤取消，后面的阶段不再开始；正在执行的步骤会跑完' : undefined}
            className={running
              ? `${button} px-3 py-1.5 text-[13px] bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)] hover:border-rose-400`
              : `${button} px-3 py-1.5 text-[13px] bg-sky-600 text-white border-sky-600 hover:bg-sky-500`}>
            {running ? '停止后面的步骤' : `开始${chain.name}`}
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-muted)]">
          {run && <span className={`${chip} ${RUN_TONE[run.status] || MUTED}`}>{toChinese(run.status)}</span>}
          <span className="tabular-nums" data-testid="task-chain-summary">{runSummary(chain)}</span>
        </div>
        {schedulerNotes(info).map((note) => <p key={note} className="text-xs text-amber-700 dark:text-amber-300">{note}</p>)}
      </header>

      {chain.stages.map((stage, index) => (
        <div key={stage.label} className="border-t border-[var(--border-color)]">
          <div className="px-4 py-2 bg-[var(--surface-color)]/60 flex flex-wrap items-baseline gap-x-3">
            <span className="text-xs font-semibold text-[var(--text-muted)] tabular-nums">第 {index + 1} 阶段</span>
            <span className="text-[13px] font-bold text-[var(--text-primary)]">{stage.label}</span>
            {running && run?.stage === index && <span className="text-xs text-sky-700 dark:text-sky-300">当前阶段</span>}
          </div>
          {stage.tasks.map((task) => (
            <StepRow key={task} name={names.get(task) || task} step={steps.get(task)} onNavigateToLogsRun={onNavigateToLogsRun} />
          ))}
        </div>
      ))}
    </section>
  )
}

export function TaskChainCard(props: TaskChainCardProps) {
  return <>{(props.info?.chains || []).map((chain) => <ChainPanel key={chain.id} chain={chain} {...props} />)}</>
}
