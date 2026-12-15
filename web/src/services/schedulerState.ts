import type { HealthData, TaskSchedulerInfo } from '../types/api'

// 调度现状的文字说明。采集中心的任务看板与首页的任务条都用这一份，不各写一套。

// 谁在执行任务 → 页面说明
const EXECUTOR_NOTE: Record<string, string> = {
  external: '本轮任务由系统定时任务在执行，结束后由本页面的调度接手；此时手动提交的任务会排队，由它一并执行。',
  none: '调度线程没有在运行，任务只会排队不会执行；请重启终端服务。',
}

/** 需要提醒用户的调度状况；一切正常时为空。 */
export function schedulerNotes(info?: TaskSchedulerInfo | null): string[] {
  if (!info) return []
  return [
    EXECUTOR_NOTE[info.executor || ''],
    info.automatic_enabled ? '' : '自动调度总开关当前是关的，各项任务的定时设置暂不生效，任务只在手动点击时执行。',
  ].filter(Boolean)
}

/** 审计页服务状态里的一句：线程在跑不等于会定时执行，要和采集中心的“自动调度已开/已关”说法一致。 */
export function schedulerChipText(health: Pick<HealthData, 'scheduler_alive' | 'scheduler_automatic_enabled'>): string {
  if (!health.scheduler_alive) return '调度没有运行，任务不会执行'
  if (health.scheduler_automatic_enabled === true) return '自动调度已开'
  if (health.scheduler_automatic_enabled === false) return '自动调度已关，任务只在手动点击时执行'
  return '调度在运行，自动调度开关状态未知'
}

/** 一句话现状：自动调度开没开、有几项任务在执行或排队。 */
export function schedulerSummary(info?: TaskSchedulerInfo | null): string {
  if (!info) return '正在读取任务调度状态'
  const active = info.active_runs ?? []
  const running = active.filter((r) => r.status === 'RUNNING').length
  const queued = active.length - running
  const busy = active.length === 0 ? '当前没有任务在执行' : `${running} 项任务执行中${queued > 0 ? `，${queued} 项排队` : ''}`
  return `自动调度${info.automatic_enabled ? '已开' : '已关'} · ${busy}`
}
