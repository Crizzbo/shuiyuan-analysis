import { api } from './api'
import type { TaskChainView } from '../types/api'
import { getErrorMessage, showToast } from '../utils/toast'

// 任务链（任务清单里按阶段先后执行的一组任务）的开始与停止。
// 首页任务条、采集中心的任务链卡片、命令面板都走这里，不各写一套请求与提示。

type ChainRef = Pick<TaskChainView, 'id' | 'name'>

/** 开始一条任务链；返回是否已提交。同一条链还没结束时不会重复开始。 */
export async function startChain(chain: ChainRef): Promise<boolean> {
  try {
    const res = await api.startTerminalChain(chain.id)
    if (!res.ok || !res.data) {
      showToast({ type: 'error', title: `${chain.name}没有开始`, message: res.error?.message || '任务调度服务不可用' })
      return false
    }
    showToast({
      type: res.data.started ? 'success' : 'info',
      title: res.data.started ? `已开始${chain.name}` : `${chain.name}正在执行，没有重复开始`,
      message: '每一步的状态与结果见采集中心。',
    })
    return true
  } catch (err) {
    showToast({ type: 'error', title: `${chain.name}没有开始`, message: getErrorMessage(err, '无法连接任务调度服务') })
    return false
  }
}

/** 停止一条正在执行的任务链：排队中的步骤取消，后面的阶段不再开始，已在执行的步骤会跑完。 */
export async function stopChain(chain: ChainRef, chainRunId: string): Promise<boolean> {
  try {
    const res = await api.stopTerminalChain(chainRunId)
    if (!res.ok || !res.data?.stopped) {
      showToast({ type: 'error', title: `${chain.name}没有停止`, message: res.error?.message || '这一次执行已经结束' })
      return false
    }
    showToast({ type: 'warning', title: `已停止${chain.name}`, message: '排队中的步骤已取消，正在执行的步骤会跑完。' })
    return true
  } catch (err) {
    showToast({ type: 'error', title: `${chain.name}没有停止`, message: getErrorMessage(err, '无法连接任务调度服务') })
    return false
  }
}

/** 手头没有任务清单时（命令面板）：先取一次清单，开始其中第一条任务链。 */
export async function startFirstChain(): Promise<boolean> {
  const res = await api.getTerminalTasks().catch(() => null)
  const chain = res?.ok ? res.data?.chains?.[0] : undefined
  if (!chain) {
    showToast({ type: 'error', title: '没有开始', message: '任务调度服务不可用，或任务清单里没有任务链' })
    return false
  }
  return startChain(chain)
}
