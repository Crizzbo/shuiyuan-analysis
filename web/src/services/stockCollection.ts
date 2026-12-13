import { api } from './api'
import { toChinese } from '../utils/format'
import { getErrorMessage, showToast } from '../utils/toast'

// 单只股票补数：一次补齐报价、日线、官方财报并做三表核对（后端任务清单里的“单只股票补数”）。
// 全站只有这一个入口：个股页、候选列表、首页任务条都调用它，提示文字与完成判断不各写一份。
const STOCK_REFRESH_TASK = 'STOCK_DOSSIER_COLLECT'

/** 提交单只股票补数并等到结束；过程与结果用提示条告知。返回是否完成，调用方据此刷新页面。 */
export async function collectStockData(ticker: string): Promise<boolean> {
  const symbol = ticker.trim().toUpperCase()
  if (!symbol) {
    showToast({ type: 'warning', title: '请输入股票代码', message: '例如 NVDA、AAPL、8035' })
    return false
  }
  showToast({
    type: 'info',
    title: `正在更新 ${symbol} 的数据`,
    message: '补齐报价、日线与官方财报并做三表核对，完成后页面自动刷新。',
  })
  try {
    const res = await api.runTerminalTask(STOCK_REFRESH_TASK, symbol)
    if (!res.ok || !res.data.run_id) {
      showToast({ type: 'error', title: `${symbol} 数据更新没有提交成功`, message: res.error?.message || '任务调度没有接受这次请求' })
      return false
    }
    const run = await api.waitForTerminalTask(res.data.run_id)
    const done = run.status === 'SUCCESS'
    showToast({
      type: done ? 'success' : run.status === 'FAILED' ? 'error' : 'warning',
      title: `${symbol} 数据更新：${toChinese(run.status)}`,
      message: run.result?.message || (done ? '已刷新这只股票的分析结果。' : '详情见采集中心的任务记录。'),
    })
    return done
  } catch (err) {
    showToast({ type: 'error', title: `${symbol} 数据更新请求异常`, message: getErrorMessage(err) })
    return false
  }
}
