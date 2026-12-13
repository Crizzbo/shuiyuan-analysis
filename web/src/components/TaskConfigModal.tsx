/**
 * @deprecated 2026-12-13 起停用。本弹窗改写的任务参数（排程表达式、批量大小等）调度器从不读取，改了不生效；
 * 后端对应的保存接口已改为只读并返回错误。任务清单只在 config/scheduler_tasks.json 维护，
 * 定时开关在采集中心的任务看板里切换。保留仅供对照，不再被任何页面引用，确认后可删除。
 */
import { useCallback, useEffect, useState } from 'react'
import type { ChangeEvent } from 'react'
import type { TaskConfigItem, TerminalTasksConfigData } from '../types/api'
import { api } from '../services/api'
import { getErrorMessage, showToast } from '../utils/toast'
import { SettingsIcon } from './common'

interface TaskConfigModalProps {
  isOpen: boolean
  onClose: () => void
  selectedTaskId?: string | null
  onConfigSaved?: () => void
}

const CRON_PRESETS = [
  { label: '周二至周六 08:00 (美股收盘)', cron: '0 8 * * 2-6' },
  { label: '周一至周五 16:00 (日股收盘)', cron: '0 16 * * 1-5' },
  { label: '每小时整点脉冲', cron: '0 * * * *' },
  { label: '每 30 分钟轮询', cron: '*/30 * * * *' },
  { label: '交易日开盘前 07:00', cron: '0 7 * * 1-5' },
] as const

export function TaskConfigModal({
  isOpen,
  onClose,
  selectedTaskId,
  onConfigSaved,
}: TaskConfigModalProps) {
  const [fullConfig, setFullConfig] = useState<TerminalTasksConfigData | null>(null)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [activeTaskId, setActiveTaskId] = useState<string>('STOCK_SCREENING')
  const [jsonText, setJsonText] = useState<string>('')
  const [jsonError, setJsonError] = useState<string | null>(null)
  const [isRawJsonMode, setIsRawJsonMode] = useState<boolean>(false)
  const [newParamKey, setNewParamKey] = useState('')
  const [newParamValue, setNewParamValue] = useState('')

  const applyLoadedConfig = useCallback(
    (data: TerminalTasksConfigData) => {
      setFullConfig(data)
      const initialTask = selectedTaskId || 'STOCK_SCREENING'
      setActiveTaskId(initialTask)
      const taskCfg = data.tasks?.[initialTask]
      if (taskCfg) {
        setJsonText(JSON.stringify(taskCfg, null, 2))
      }
      setLoading(false)
    },
    [selectedTaskId]
  )

  useEffect(() => {
    if (!isOpen) return
    const controller = new AbortController()
    let active = true
    void api
      .getTaskConfig(controller.signal)
      .then((res) => {
        if (active && res.ok && res.data) {
          applyLoadedConfig(res.data)
        }
      })
      .catch((err) => {
        if (active) {
          showToast({ type: 'error', title: '加载任务配置失败', message: getErrorMessage(err) })
          setLoading(false)
        }
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [isOpen, applyLoadedConfig])

  const handleSelectTask = (taskId: string) => {
    setActiveTaskId(taskId)
    setJsonError(null)
    setNewParamKey('')
    setNewParamValue('')
    const taskCfg = fullConfig?.tasks?.[taskId]
    if (taskCfg) {
      setJsonText(JSON.stringify(taskCfg, null, 2))
    }
  }

  const updateCurrentTaskPartial = (updates: Partial<TaskConfigItem>) => {
    const prevTask = fullConfig?.tasks?.[activeTaskId]
    if (!fullConfig || !prevTask) return
    const updatedTask: TaskConfigItem = { ...prevTask, ...updates }
    setFullConfig({
      ...fullConfig,
      tasks: { ...fullConfig.tasks, [activeTaskId]: updatedTask },
    })
    setJsonText(JSON.stringify(updatedTask, null, 2))
    setJsonError(null)
  }

  const updateTaskParam = (key: string, value: unknown) => {
    const currentParams = fullConfig?.tasks?.[activeTaskId]?.params || {}
    updateCurrentTaskPartial({
      params: { ...currentParams, [key]: value },
    })
  }

  const deleteTaskParam = (key: string) => {
    const currentParams = { ...(fullConfig?.tasks?.[activeTaskId]?.params || {}) }
    delete currentParams[key]
    updateCurrentTaskPartial({ params: currentParams })
  }

  const handleAddCustomParam = () => {
    const k = newParamKey.trim()
    if (!k) {
      showToast({ type: 'warning', title: '参数名不能为空', message: '请输入自定义参数名' })
      return
    }
    const raw = newParamValue.trim()
    let val: unknown = raw
    if (raw === 'true' || raw === 'TRUE') val = true
    else if (raw === 'false' || raw === 'FALSE') val = false
    else if (!isNaN(Number(raw)) && raw !== '') val = Number(raw)

    updateTaskParam(k, val)
    setNewParamKey('')
    setNewParamValue('')
    showToast({ type: 'success', title: '已添加参数', message: `参数 [${k}] 已就绪` })
  }

  const handleJsonChange = (e: ChangeEvent<HTMLTextAreaElement>) => {
    const text = e.target.value
    setJsonText(text)
    try {
      const parsed = JSON.parse(text) as TaskConfigItem
      setJsonError(null)
      setFullConfig((prev) =>
        prev
          ? {
              ...prev,
              tasks: { ...prev.tasks, [activeTaskId]: parsed },
            }
          : prev
      )
    } catch (err) {
      setJsonError(`JSON 语法格式错误: ${getErrorMessage(err)}`)
    }
  }

  const handleSave = async () => {
    if (jsonError) {
      showToast({ type: 'error', title: '无法保存配置', message: '请先修正 JSON 语法格式错误' })
      return
    }
    try {
      setSaving(true)
      const currentTaskConfig = JSON.parse(jsonText) as TaskConfigItem
      const updatedConfig: TerminalTasksConfigData = {
        ...fullConfig,
        updated_at: new Date().toISOString(),
        tasks: {
          ...(fullConfig?.tasks || {}),
          [activeTaskId]: currentTaskConfig,
        },
      }
      const res = await api.updateTaskConfig(updatedConfig)
      if (res.ok) {
        showToast({
          type: 'success',
          title: '任务配置已保存生效',
          message: `[${currentTaskConfig.name_zh || activeTaskId}] 参数已成功保存至 config/terminal_tasks.json`,
        })
        onConfigSaved?.()
        onClose()
      } else {
        showToast({ type: 'error', title: '保存失败', message: res.error?.message || '后端拒绝更新配置' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '保存异常', message: getErrorMessage(err) })
    } finally {
      setSaving(false)
    }
  }

  if (!isOpen) return null

  const tasksMap = fullConfig?.tasks || {}
  const taskKeys = Object.keys(tasksMap)
  const currentTask: TaskConfigItem = tasksMap[activeTaskId] || {}
  const currentParams = currentTask.params || {}
  const chunkBatchVal = Number(currentParams.chunk_batch_size ?? currentParams.batch_size ?? currentParams.chunk_size ?? 50)
  const timeoutVal = Number(currentParams.timeout_seconds ?? currentParams.timeout ?? 180)
  const vixThresholdVal = Number(currentParams.vix_alert_threshold ?? 25.0)
  const fetchLimitVal = Number(currentParams.fetch_limit_per_source ?? 30)

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 backdrop-blur-sm p-4">
      <div className="bg-[var(--surface-color)] dark:bg-[#091c2d] border border-sky-200/80 dark:border-sky-500/30 rounded-2xl w-full max-w-5xl max-h-[92vh] flex flex-col shadow-2xl overflow-hidden animate-in fade-in duration-200">
        <div className="flex items-center justify-between px-6 py-4 border-b border-[var(--border-color)] bg-[var(--bg-card)]">
          <div className="flex items-center gap-3">
            <span className="p-2 rounded-xl bg-sky-100 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-sky-800/60">
              <SettingsIcon className="w-5 h-5" />
            </span>
            <div>
              <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
                <span>数据运营任务参数化配置中心</span>
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-sky-50 dark:bg-slate-800 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-mono font-medium">
                  config/terminal_tasks.json
                </span>
              </h2>
              <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                前端参数化配置与持久化：动态修改排程 Cron、并发线程数、批处理大小、超时时限与报警阈值。
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 rounded-lg flex items-center justify-center text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--surface-color)] transition-colors cursor-pointer text-base"
          >
            ✕
          </button>
        </div>

        <div className="flex-1 flex flex-col md:flex-row overflow-hidden">
          <div className="w-full md:w-64 border-r border-[var(--border-color)] bg-[var(--bg-card)]/50 p-3 overflow-y-auto space-y-1.5 shrink-0">
            <div className="text-[11px] font-semibold text-[var(--text-muted)] px-2 py-1 mb-1">
              全盘任务清单 ({taskKeys.length} 项)
            </div>
            {taskKeys.map((k) => {
              const t = tasksMap[k]
              const isSelected = k === activeTaskId
              const isCollection = t.track === 'DATA_COLLECTION'
              return (
                <button
                  type="button"
                  key={k}
                  onClick={() => handleSelectTask(k)}
                  className={`w-full text-left p-2.5 rounded-xl transition-all cursor-pointer flex flex-col gap-1 border ${
                    isSelected
                      ? 'bg-sky-50 dark:bg-sky-950/60 border-sky-400 dark:border-sky-500 text-[var(--text-primary)] shadow-xs'
                      : 'border-transparent hover:bg-[var(--surface-color)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="text-xs font-bold truncate">{t.name_zh || k}</span>
                    <span
                      className={`text-[9px] px-1.5 py-0.2 rounded font-mono shrink-0 whitespace-nowrap ${
                        isCollection
                          ? 'bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300'
                          : 'bg-sky-100 dark:bg-sky-950/60 text-sky-800 dark:text-sky-300'
                      }`}
                    >
                      {isCollection ? '采集轨' : '核对轨'}
                    </span>
                  </div>
                  <div className="text-[10px] text-[var(--text-muted)] font-mono truncate">
                    {t.schedule?.display_zh || t.schedule?.cron_expr || '按需触发'}
                  </div>
                </button>
              )
            })}
          </div>

          <div className="flex-1 flex flex-col overflow-y-auto p-5 space-y-4">
            {loading ? (
              <div className="flex-1 flex items-center justify-center p-12">
                <div className="w-6 h-6 border-2 border-sky-500 border-t-transparent rounded-full animate-spin" />
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 bg-[var(--bg-card)] rounded-xl border border-[var(--border-color)]">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-base font-bold text-[var(--text-primary)]">
                        {currentTask.name_zh || activeTaskId}
                      </span>
                      <span className="text-[10px] px-2 py-0.5 rounded font-mono bg-gray-500/15 text-[var(--text-muted)]">
                        ID: {activeTaskId}
                      </span>
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded font-bold ${
                          currentTask.enabled !== false
                            ? 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800'
                            : 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400'
                        }`}
                      >
                        {currentTask.enabled !== false ? '● 已启用' : '○ 已停用'}
                      </span>
                    </div>
                    <div className="text-xs text-[var(--text-secondary)] mt-1">{currentTask.description_zh || ''}</div>
                  </div>

                  <button
                    type="button"
                    onClick={() => setIsRawJsonMode(!isRawJsonMode)}
                    className="px-3 py-1.5 text-xs font-semibold rounded-lg border border-sky-200 dark:border-sky-800 bg-[var(--surface-color)] hover:bg-sky-50 dark:hover:bg-slate-800 text-sky-700 dark:text-sky-300 cursor-pointer transition-all shadow-2xs"
                  >
                    {isRawJsonMode ? '切换参数化表单视图' : '查看/编辑完整 JSON'}
                  </button>
                </div>

                {!isRawJsonMode ? (
                  <div className="space-y-4">
                    <div className="p-4 bg-[var(--bg-card)] rounded-xl border border-[var(--border-color)] space-y-3">
                      <div className="text-xs font-bold text-[var(--text-primary)]">1. 基础任务属性与状态控制</div>
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                        <div>
                          <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                            任务状态 (调度开关)
                          </label>
                          <button
                            type="button"
                            onClick={() => updateCurrentTaskPartial({ enabled: !currentTask.enabled })}
                            className={`w-full py-2 px-3 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center justify-center gap-1.5 border ${
                              currentTask.enabled !== false
                                ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white border-sky-600 shadow-2xs'
                                : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)]'
                            }`}
                          >
                            <span>{currentTask.enabled !== false ? '已启用 (SCHEDULED)' : '已暂停 (PAUSED)'}</span>
                          </button>
                        </div>

                        <div>
                          <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                            任务中文名称
                          </label>
                          <input
                            type="text"
                            value={currentTask.name_zh || ''}
                            onChange={(e) => updateCurrentTaskPartial({ name_zh: e.target.value })}
                            className="w-full px-3 py-2 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] focus:outline-none focus:border-sky-500 font-sans"
                          />
                        </div>

                        <div>
                          <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                            执行轨道 (Execution Track)
                          </label>
                          <select
                            value={currentTask.track || 'DATA_COLLECTION'}
                            onChange={(e) => updateCurrentTaskPartial({ track: e.target.value })}
                            className="w-full px-3 py-2 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] focus:outline-none focus:border-sky-500 font-sans"
                          >
                            <option value="DATA_COLLECTION">外部增量数据采集 (Track 2)</option>
                            <option value="LOCAL_AUDIT_SYNC">本地核对与同步任务 (Track 1)</option>
                          </select>
                        </div>
                      </div>
                    </div>

                    <div className="p-4 bg-[var(--bg-card)] rounded-xl border border-[var(--border-color)] space-y-3">
                      <div className="text-xs font-bold text-[var(--text-primary)] flex items-center justify-between">
                        <span>2. 调度计划与定时排程 (Cron Schedule)</span>
                        <span className="text-[10px] text-[var(--text-muted)] font-mono">
                          当前: {currentTask.schedule?.cron_expr || '按需'}
                        </span>
                      </div>

                      <div className="space-y-1">
                        <div className="text-[10px] text-[var(--text-muted)]">常用排程预设模板 (点击快速填入):</div>
                        <div className="flex flex-wrap gap-1.5">
                          {CRON_PRESETS.map((p) => (
                            <button
                              key={p.cron}
                              type="button"
                              onClick={() =>
                                updateCurrentTaskPartial({
                                  schedule: {
                                    ...(currentTask.schedule || {}),
                                    cron_expr: p.cron,
                                    display_zh: p.label,
                                    type: 'CRON',
                                  },
                                })
                              }
                              className="px-2.5 py-1 text-[11px] rounded-lg border border-sky-200/80 dark:border-sky-800/60 bg-[var(--surface-color)] hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 cursor-pointer transition-all shadow-2xs font-mono"
                            >
                              {p.label}
                            </button>
                          ))}
                        </div>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                        <div>
                          <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                            Cron 表达式 (标准 5 段式)
                          </label>
                          <input
                            type="text"
                            value={currentTask.schedule?.cron_expr || ''}
                            onChange={(e) =>
                              updateCurrentTaskPartial({
                                schedule: { ...(currentTask.schedule || {}), cron_expr: e.target.value },
                              })
                            }
                            placeholder="如: 0 8 * * 2-6"
                            className="w-full px-3 py-2 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] font-mono focus:outline-none focus:border-sky-500"
                          />
                        </div>

                        <div>
                          <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                            排程界面展示文案
                          </label>
                          <input
                            type="text"
                            value={currentTask.schedule?.display_zh || ''}
                            onChange={(e) =>
                              updateCurrentTaskPartial({
                                schedule: { ...(currentTask.schedule || {}), display_zh: e.target.value },
                              })
                            }
                            placeholder="如: 周二至周六 08:00 JST"
                            className="w-full px-3 py-2 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] font-sans focus:outline-none focus:border-sky-500"
                          />
                        </div>
                      </div>
                    </div>

                    <div className="p-4 bg-[var(--bg-card)] rounded-xl border border-[var(--border-color)] space-y-3">
                      <div className="flex items-center justify-between">
                        <div className="text-xs font-bold text-[var(--text-primary)]">3. 业务运行参数化配置 (Runtime Parameters)</div>
                        <span className="text-[10px] text-[var(--text-muted)] font-mono">
                          {Object.keys(currentParams).length} 项参数
                        </span>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                        {('chunk_batch_size' in currentParams || 'batch_size' in currentParams || 'chunk_size' in currentParams) && (
                          <div>
                            <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                              批处理切片规模 (Chunk Size)
                            </label>
                            <input
                              type="number"
                              value={chunkBatchVal}
                              onChange={(e) => {
                                const val = parseInt(e.target.value, 10) || 50
                                if ('chunk_batch_size' in currentParams) updateTaskParam('chunk_batch_size', val)
                                else if ('batch_size' in currentParams) updateTaskParam('batch_size', val)
                                else updateTaskParam('chunk_size', val)
                              }}
                              className="w-full px-3 py-2 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] font-mono focus:outline-none focus:border-sky-500"
                            />
                          </div>
                        )}

                        {('timeout_seconds' in currentParams || 'timeout' in currentParams) && (
                          <div>
                            <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                              执行超时时限 (秒)
                            </label>
                            <input
                              type="number"
                              value={timeoutVal}
                              onChange={(e) => updateTaskParam('timeout_seconds', parseInt(e.target.value, 10) || 180)}
                              className="w-full px-3 py-2 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] font-mono focus:outline-none focus:border-sky-500"
                            />
                          </div>
                        )}

                        {'market_filter' in currentParams && (
                          <div>
                            <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                              资产池市场筛选 (Market Filter)
                            </label>
                            <select
                              value={String(currentParams.market_filter || 'ALL')}
                              onChange={(e) => updateTaskParam('market_filter', e.target.value)}
                              className="w-full px-3 py-2 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] font-sans focus:outline-none focus:border-sky-500"
                            >
                              <option value="ALL">美日全量 (ALL)</option>
                              <option value="US">仅美股 (US)</option>
                              <option value="JP">仅日股 (JP)</option>
                            </select>
                          </div>
                        )}

                        {'auto_stream_valuation' in currentParams && (
                          <div>
                            <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                              自动流式估值走廊推演
                            </label>
                            <button
                              type="button"
                              onClick={() => updateTaskParam('auto_stream_valuation', !currentParams.auto_stream_valuation)}
                              className={`w-full py-2 px-3 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center justify-center gap-1.5 border ${
                                currentParams.auto_stream_valuation
                                  ? 'bg-sky-600 text-white border-sky-600'
                                  : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-300 dark:border-slate-700'
                              }`}
                            >
                              <span>{currentParams.auto_stream_valuation ? '● 自动推演 (开启)' : '○ 仅初筛 (关闭)'}</span>
                            </button>
                          </div>
                        )}

                        {'vix_alert_threshold' in currentParams && (
                          <div>
                            <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                              VIX 市场恐慌预警阈值
                            </label>
                            <input
                              type="number"
                              step="0.5"
                              value={vixThresholdVal}
                              onChange={(e) => updateTaskParam('vix_alert_threshold', parseFloat(e.target.value) || 25.0)}
                              className="w-full px-3 py-2 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] font-mono focus:outline-none focus:border-sky-500"
                            />
                          </div>
                        )}

                        {'fetch_limit_per_source' in currentParams && (
                          <div>
                            <label className="text-[11px] text-[var(--text-muted)] font-medium block mb-1">
                              单源抓取上限 (条)
                            </label>
                            <input
                              type="number"
                              value={fetchLimitVal}
                              onChange={(e) => updateTaskParam('fetch_limit_per_source', parseInt(e.target.value, 10) || 30)}
                              className="w-full px-3 py-2 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] font-mono focus:outline-none focus:border-sky-500"
                            />
                          </div>
                        )}
                      </div>

                      <div className="pt-2 border-t border-[var(--border-color)] space-y-2">
                        <div className="text-[11px] text-[var(--text-muted)] font-medium">全量参数细目与实时编辑:</div>
                        <div className="space-y-1.5 max-h-48 overflow-y-auto">
                          {Object.entries(currentParams).map(([k, v]) => (
                            <div
                              key={k}
                              className="flex items-center gap-2 p-2 bg-[var(--surface-color)] rounded-lg border border-[var(--border-color)] text-xs"
                            >
                              <span className="font-mono text-[var(--text-secondary)] font-bold w-44 truncate" title={k}>
                                {k}
                              </span>
                              <input
                                type="text"
                                value={typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v ?? '')}
                                onChange={(e) => {
                                  const textVal = e.target.value
                                  let finalVal: unknown = textVal
                                  if (textVal === 'true') finalVal = true
                                  else if (textVal === 'false') finalVal = false
                                  else if (!isNaN(Number(textVal)) && textVal.trim() !== '') finalVal = Number(textVal)
                                  else if (textVal.startsWith('[') || textVal.startsWith('{')) {
                                    try {
                                      finalVal = JSON.parse(textVal) as unknown
                                    } catch {
                                      // 保持字符串
                                    }
                                  }
                                  updateTaskParam(k, finalVal)
                                }}
                                className="flex-1 px-2.5 py-1 text-xs rounded border border-[var(--border-color)] bg-[var(--bg-card)] font-mono text-[var(--text-primary)] focus:outline-none focus:border-sky-500"
                              />
                              <button
                                type="button"
                                onClick={() => deleteTaskParam(k)}
                                className="text-[var(--text-muted)] hover:text-rose-600 px-1.5 py-1 rounded hover:bg-[var(--bg-card)] cursor-pointer text-xs"
                                title="删除该参数"
                              >
                                ✕
                              </button>
                            </div>
                          ))}
                        </div>
                      </div>

                      <div className="pt-2 border-t border-dashed border-[var(--border-color)] flex items-center gap-2">
                        <input
                          type="text"
                          value={newParamKey}
                          onChange={(e) => setNewParamKey(e.target.value)}
                          placeholder="新参数名 (如 max_workers)"
                          className="w-44 px-2.5 py-1 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] font-mono focus:outline-none focus:border-sky-500"
                        />
                        <input
                          type="text"
                          value={newParamValue}
                          onChange={(e) => setNewParamValue(e.target.value)}
                          placeholder="参数初始值 (如 4)"
                          className="flex-1 px-2.5 py-1 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-primary)] font-mono focus:outline-none focus:border-sky-500"
                        />
                        <button
                          type="button"
                          onClick={handleAddCustomParam}
                          className="px-3 py-1 bg-sky-600 hover:bg-sky-500 text-white rounded-lg text-xs font-bold shadow-2xs cursor-pointer transition-all"
                        >
                          + 添加参数
                        </button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="flex-1 flex flex-col space-y-2">
                    <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
                      <span>可直接在此编辑当前任务的原始 JSON 配置，保存后自动同步持久化落盘：</span>
                      {jsonError && <span className="text-rose-600 font-medium">{jsonError}</span>}
                    </div>
                    <textarea
                      value={jsonText}
                      onChange={handleJsonChange}
                      rows={16}
                      className={`w-full font-mono text-xs p-3.5 rounded-xl bg-[var(--bg-card)] border focus:outline-none transition-colors leading-relaxed ${
                        jsonError
                          ? 'border-rose-500 text-rose-600'
                          : 'border-[var(--border-color)] text-[var(--text-primary)] focus:border-sky-500'
                      }`}
                    />
                  </div>
                )}
              </>
            )}
          </div>
        </div>

        <div className="px-6 py-3.5 border-t border-[var(--border-color)] bg-[var(--bg-card)] flex items-center justify-between">
          <div className="text-xs text-[var(--text-muted)]">
            配置文件目标: <code className="font-mono text-[var(--text-secondary)]">config/terminal_tasks.json</code>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-1.5 rounded-lg border border-[var(--border-color)] text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--surface-color)] cursor-pointer"
            >
              取消
            </button>
            <button
              type="button"
              disabled={saving || !!jsonError || loading}
              onClick={() => void handleSave()}
              className="px-5 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 active:scale-95 text-white text-xs font-semibold shadow-sm cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed transition-all flex items-center gap-1.5"
            >
              {saving ? (
                <>
                  <span className="w-3 h-3 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>正在保存...</span>
                </>
              ) : (
                <span>保存任务配置</span>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
