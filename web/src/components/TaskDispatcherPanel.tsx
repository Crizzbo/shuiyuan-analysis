import { useState } from 'react'
import { api } from '../services/api'
import type { TaskSchedulerInfo } from '../types/api'
import { getErrorMessage, showToast } from '../utils/toast'

interface Props {
  schedulerInfo?: TaskSchedulerInfo | null
  onTaskCompleted: () => Promise<void>
  onManage: () => void
  onSelectTicker?: (ticker: string) => void
}

const QUICK_TICKERS = [
  { ticker: 'NVDA', label: '英伟达 (算力龙头)', market: 'US' },
  { ticker: 'AAPL', label: '苹果 (消费电子)', market: 'US' },
  { ticker: 'MSFT', label: '微软 (企业智能云)', market: 'US' },
  { ticker: '8035', label: '东京电子 (半导体制造设备)', market: 'JP' },
  { ticker: '6857', label: '爱德万 (芯片测试设备)', market: 'JP' },
  { ticker: 'TSM', label: '台积电 (先进制程代工)', market: 'US' },
  { ticker: 'GOOGL', label: '谷歌 (基础大模型与云)', market: 'US' },
]

export function TaskDispatcherPanel({ schedulerInfo, onTaskCompleted, onManage, onSelectTicker }: Props) {
  const [busy, setBusy] = useState(false)
  const [runningTaskId, setRunningTaskId] = useState<string | null>(null)
  const [customTicker, setCustomTicker] = useState('NVDA')
  const [singleStockBusy, setSingleStockBusy] = useState(false)
  const [expanded, setExpanded] = useState(false)

  const active = schedulerInfo?.active_runs ?? []
  const automatic = schedulerInfo?.automatic_enabled ?? false

  // 全量批处理 / 自动调度总控
  async function submitMaster(action: 'start' | 'automatic') {
    setBusy(true)
    try {
      const result = action === 'start' ? await api.startTerminalBatch() : await api.setTerminalAutomatic(!automatic)
      if (!result.ok) {
        showToast({ type: 'error', title: '操作失败', message: result.error?.message || '调度服务不可用' })
        return
      }
      showToast({
        type: 'success',
        title: action === 'start' ? '已提交本地全量核对与数据采集' : '已更新自动调度',
        message: action === 'start' && 'run_id' in result.data ? `运行编号 ${result.data.run_id.slice(0, 8)}` : '',
      })
      await onTaskCompleted()
    } catch (error) {
      showToast({ type: 'error', title: '操作失败', message: error instanceof Error ? error.message : '无法连接调度服务' })
    } finally {
      setBusy(false)
    }
  }

  // 单个基石任务触发
  async function submitSingleTask(taskId: string, taskName: string) {
    if (runningTaskId) return
    setRunningTaskId(taskId)
    showToast({
      type: 'info',
      title: `正在启动任务: ${taskName}`,
      message: '任务已提交至终端后台线程池执行...',
    })
    try {
      const res = await api.runTerminalTask(taskId)
      if (res.ok) {
        showToast({
          type: 'success',
          title: `任务已就绪: ${taskName}`,
          message: `运行编号 ${res.data.run_id?.slice(0, 8) || 'RUNNING'}`,
        })
        await onTaskCompleted()
      } else {
        showToast({
          type: 'error',
          title: '任务执行未成功',
          message: res.error?.message || '调度器未能执行该任务',
        })
      }
    } catch (err: unknown) {
      showToast({
        type: 'error',
        title: '请求异常',
        message: getErrorMessage(err),
      })
    } finally {
      setRunningTaskId(null)
    }
  }

  // 指定个股全维度一键数据拉取与财报勾稽核验
  async function handleCollectSingleStock(tickerToRun: string) {
    const symbol = tickerToRun.trim().toUpperCase()
    if (!symbol) {
      showToast({ type: 'warning', title: '请输入股票代码', message: '如 NVDA, AAPL, MSFT, 8035, 6857 等' })
      return
    }
    setSingleStockBusy(true)
    showToast({
      type: 'info',
      title: `启动标的 [${symbol}] 全维度数据拉取`,
      message: '正在拉取最新行情、核验官方三表底稿、计算250日均线并刷新DCF估值走廊...',
    })
    try {
      const res = await api.runTerminalTask('STOCK_DOSSIER_COLLECT', symbol)
      if (res.ok && res.data.run_id) {
        const run = await api.waitForTerminalTask(res.data.run_id)
        if (run.status !== 'SUCCESS') {
          showToast({
            type: run.status === 'FAILED' ? 'error' : 'warning',
            title: `标的 [${symbol}] 任务状态 ${run.status}`,
            message: run.result?.message || '请查看任务记录',
          })
          return
        }
        showToast({
          type: 'success',
          title: `标的 [${symbol}] 数据更新任务完成`,
          message: run.result?.message || `Run ID: ${run.run_id.slice(0, 8)}`,
        })
        await onTaskCompleted()
        if (onSelectTicker) {
          onSelectTicker(symbol)
        }
      } else {
        showToast({
          type: 'error',
          title: '单票数据拉取失败',
          message: res.error?.message || '无法获取该标的数据',
        })
      }
    } catch (err: unknown) {
      showToast({
        type: 'error',
        title: '请求异常',
        message: getErrorMessage(err),
      })
    } finally {
      setSingleStockBusy(false)
    }
  }

  const isTaskRunning = (taskId: string) => {
    return runningTaskId === taskId || active.some(r => r.task === taskId && (r.status === 'RUNNING' || r.status === 'QUEUED'))
  }

  const CORE_CHANNELS = [
    {
      id: 'QUOTE_COLLECT',
      title: '最新行情与时效核验',
      tag: '现价维度',
      desc: '获取标的最新现价与收盘基准，执行 24 小时行情时效核验，为 DCF 估值提供基准现价。',
      actionLabel: '立即拉取',
      runningLabel: '拉取中…',
      toastName: '最新行情与时效核验',
    },
    {
      id: 'FINANCE_CALC',
      title: '官方三表底稿与报表勾稽',
      tag: '财报维度',
      desc: 'SEC 10-K / 东证决算短信底稿核验 (资产=负债+权益)，核算 FCF 与净负债。',
      actionLabel: '立即核算',
      runningLabel: '核算中…',
      toastName: '官方三表底稿与报表勾稽',
    },
    {
      id: 'STOCK_SCREENING',
      title: 'SEPA 趋势与形态初筛',
      tag: '形态维度',
      desc: '基于价量时序执行 Minervini 趋势模板与 VCP 波动收缩形态过滤，筛选上升趋势标的。',
      actionLabel: '执行初筛',
      runningLabel: '初筛中…',
      toastName: 'SEPA主升浪初筛',
    },
    {
      id: 'INDICATOR_UPDATE',
      title: '宏观折现率与标的 WACC',
      tag: '资本成本',
      desc: '接入 10Y 美债基准与期限利差，动态测算标的专属 WACC 资本成本与多阶段折现率。',
      actionLabel: '刷新参数',
      runningLabel: '更新中…',
      toastName: '宏观折现率更新',
    },
    {
      id: 'OFFICIAL_NEWS',
      title: '官方资讯与微观事件雷达',
      tag: '催化剂维度',
      desc: 'SEC / FED 官方资讯分时归档，提炼供应链传导与个股营运利润 ΔEBIT 冲击。',
      actionLabel: '提取公告',
      runningLabel: '抽取中…',
      toastName: '官方资讯与事件雷达',
    },
  ] as const

  return (
    <div className="ice-panel rounded-2xl p-4 shadow-xs space-y-3.5">
      {/* 顶部总控条 */}
      <div className={`flex flex-wrap items-center justify-between gap-3 ${expanded ? 'pb-3 border-b border-sky-200/60 dark:border-sky-800/50' : ''}`}>
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-sky-500 animate-pulse" />
            <span className="font-bold text-xs text-[var(--text-primary)]">
              投研数据调度中枢
            </span>
          </div>
          <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-medium">
            分时调度已开启 · 10大任务通道正常
          </span>
        </div>

        {/* 紧凑单票输入 */}
        <div className="flex items-center gap-1.5">
          <input
            type="text"
            value={customTicker}
            onChange={e => setCustomTicker(e.target.value.toUpperCase())}
            placeholder="代码 (如 NVDA, 8035)..."
            className="w-28 text-xs font-mono font-bold rounded-lg border border-sky-200/80 dark:border-sky-800/60 bg-[var(--bg-card)] px-2.5 py-1 text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-sky-500"
          />
          <button
            type="button"
            disabled={singleStockBusy}
            onClick={() => void handleCollectSingleStock(customTicker)}
            className="px-3 py-1 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white text-xs font-semibold cursor-pointer disabled:opacity-50 transition-all flex items-center gap-1 shadow-xs"
          >
            {singleStockBusy ? (
              <>
                <div className="w-2.5 h-2.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                <span>拉取中…</span>
              </>
            ) : (
              <span>单票拉取</span>
            )}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy || !schedulerInfo}
            onClick={() => void submitMaster('start')}
            className="px-3 py-1 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white text-xs font-semibold cursor-pointer disabled:opacity-50 transition-all flex items-center gap-1 shadow-xs"
          >
            <span>全量核对</span>
          </button>

          <button
            type="button"
            role="switch"
            aria-checked={automatic}
            disabled={busy || !schedulerInfo?.automatic_available}
            onClick={() => void submitMaster('automatic')}
            className={`px-2.5 py-1 rounded-lg border text-xs font-semibold cursor-pointer disabled:opacity-50 transition-all ${
              automatic
                ? 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border-sky-300 dark:border-sky-700 hover:bg-sky-100'
                : 'bg-[var(--bg-card)] text-[var(--text-muted)] border-[var(--border-color)] hover:text-[var(--text-primary)]'
            }`}
          >
            自动调度: {automatic ? '已开' : '已关'}
          </button>

          <button
            type="button"
            onClick={() => setExpanded(!expanded)}
            className="text-xs text-sky-700 dark:text-sky-300 hover:underline font-medium px-1.5 py-1 cursor-pointer"
          >
            {expanded ? '收起详情 ▲' : '展开基石调度 ▼'}
          </button>

          <button
            type="button"
            onClick={onManage}
            className="text-xs text-[var(--text-muted)] hover:text-sky-700 dark:hover:text-sky-300 px-1.5 py-1 cursor-pointer"
          >
            数据中心 →
          </button>
        </div>
      </div>

      {expanded && (
        <div className="space-y-4 pt-1">
          {/* 重点一：指定标的数据拉取与报表核验 */}
          <div className="ice-block rounded-xl p-4 space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-sm font-bold text-[var(--text-primary)]">
                  指定标的数据拉取与报表核验
                </span>
                <span className="text-xs text-[var(--text-muted)]">
                  一键同步：基准报价 · 官方财报平衡 · 250日均线 · 现金流折现 (DCF)
                </span>
              </div>
              <div className="text-[11px] text-[var(--text-muted)] font-mono">
                支持美股 (SEC) 与日股 (东证) 任意有效标的
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={customTicker}
                onChange={e => setCustomTicker(e.target.value.toUpperCase())}
                placeholder="输入代码 (如 NVDA, AAPL, MSFT, 8035, 6857)..."
                className="w-48 text-xs font-mono font-bold rounded-lg border border-sky-200/80 dark:border-sky-800/60 bg-[var(--surface-color)] px-3 py-1.5 text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-sky-500"
              />

              <button
                type="button"
                disabled={singleStockBusy}
                onClick={() => void handleCollectSingleStock(customTicker)}
                className="px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white text-xs font-semibold cursor-pointer disabled:opacity-50 transition-all flex items-center gap-1.5 shadow-xs"
              >
                {singleStockBusy ? (
                  <>
                    <div className="w-3 h-3 border-2 border-white border-t-transparent rounded-full animate-spin" />
                    <span>正在拉取与核验 {customTicker}...</span>
                  </>
                ) : (
                  <span>立即拉取与核验</span>
                )}
              </button>

              <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--text-muted)] pl-2">
                <span>快捷标的：</span>
                {QUICK_TICKERS.map(item => (
                  <button
                    key={item.ticker}
                    type="button"
                    onClick={() => {
                      setCustomTicker(item.ticker)
                      void handleCollectSingleStock(item.ticker)
                    }}
                    className="px-2 py-0.5 rounded-md bg-[var(--surface-color)] hover:bg-sky-50 dark:hover:bg-slate-800 border border-sky-200/70 dark:border-sky-800/60 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 cursor-pointer transition-all font-mono"
                  >
                    {item.ticker}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* 重点二：核心数据通道与维护任务 */}
          <div>
            <div className="flex items-center justify-between pb-2">
              <span className="text-xs font-bold text-[var(--text-secondary)]">
                核心数据通道与维护任务（可分别独立触发更新）
              </span>
              <span className="text-[11px] text-[var(--text-muted)] font-mono">
                {active.length > 0 ? `当前 ${active.length} 项任务执行中` : '所有数据通道就绪'}
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {CORE_CHANNELS.map((ch) => (
                <div key={ch.id} className="ice-block rounded-xl p-3 flex flex-col justify-between gap-2">
                  <div>
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
                        <span className="w-1.5 h-1.5 rounded-full bg-sky-500" />
                        <span>{ch.title}</span>
                      </span>
                      <span className="text-[10px] px-1.5 py-0.2 rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800">
                        {ch.tag}
                      </span>
                    </div>
                    <p className="text-[11px] text-[var(--text-muted)] mt-1 line-clamp-2">
                      {ch.desc}
                    </p>
                  </div>
                  <div className="flex items-center justify-between pt-1.5 border-t border-sky-200/50 dark:border-sky-800/40 text-[10px]">
                    <span className="text-[var(--text-muted)] font-mono">{ch.id}</span>
                    <button
                      type="button"
                      disabled={isTaskRunning(ch.id)}
                      onClick={() => void submitSingleTask(ch.id, ch.toastName)}
                      className="px-2.5 py-1 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white font-semibold cursor-pointer disabled:opacity-50 transition-all shadow-2xs"
                    >
                      {isTaskRunning(ch.id) ? ch.runningLabel : ch.actionLabel}
                    </button>
                  </div>
                </div>
              ))}

              {/* 双市场 250 日历史日K量价快捷卡 */}
              <div className="ice-block rounded-xl p-3 flex flex-col justify-between gap-2">
                <div>
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
                      <span className="w-1.5 h-1.5 rounded-full bg-sky-500" />
                      <span>250日历史日K量价</span>
                    </span>
                    <span className="text-[10px] px-1.5 py-0.2 rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800">
                      量价维度
                    </span>
                  </div>
                  <p className="text-[11px] text-[var(--text-muted)] mt-1 line-clamp-2">
                    归档 250 天历史日线 OHLCV，计算 50/150/200 日均线与成交量变化。
                  </p>
                </div>
                <div className="flex items-center justify-between pt-1.5 border-t border-sky-200/50 dark:border-sky-800/40 text-[10px]">
                  <span className="text-[var(--text-muted)] font-mono">US/JP_DAILY</span>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      disabled={isTaskRunning('US_DAILY')}
                      onClick={() => void submitSingleTask('US_DAILY', '美股日K量价')}
                      className="px-2.5 py-1 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white font-semibold cursor-pointer disabled:opacity-50 transition-all shadow-2xs"
                    >
                      {isTaskRunning('US_DAILY') ? '美股…' : '美股日K'}
                    </button>
                    <button
                      type="button"
                      disabled={isTaskRunning('JP_DAILY')}
                      onClick={() => void submitSingleTask('JP_DAILY', '日股日K量价')}
                      className="px-2.5 py-1 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white font-semibold cursor-pointer disabled:opacity-50 transition-all shadow-2xs"
                    >
                      {isTaskRunning('JP_DAILY') ? '日股…' : '日股日K'}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
