import { useCallback, useEffect, useMemo, useState } from 'react'
import type { LogItem, LogFileContentData, LogFileInfo } from '../types/api'
import { api } from '../services/api'
import { Pagination } from './Pagination'
import { formatDeviceTime, formatNumber, toChinese } from '../utils/format'
import { getErrorMessage, showToast } from '../utils/toast'
import { RefreshIcon, TerminalIcon, XIcon } from './common'

interface LogsTabProps {
  realtimeLogs?: LogItem[]
  refreshKey?: number
  presetRunId?: string | null
  onClearPresetRunId?: () => void
}

const MODULE_PRESETS: Array<{ id: string; label: string }> = [
  { id: 'ALL', label: '全部模块' },
  { id: 'event_radar', label: '事件雷达' },
  { id: 'evidence_verification', label: '公报核验' },
  { id: 'terminal_scheduler', label: '任务调度' },
  { id: 'terminal_service', label: '终端服务' },
  { id: 'alert_dispatcher', label: '告警分发' },
  { id: 'market_quotes', label: '行情归档' },
  { id: 'pipeline_orchestrator', label: '信息流水线' },
]

const MODULE_ZH_MAP: Record<string, string> = {
  event_radar: '事件雷达',
  evidence_verification: '公报核验',
  terminal_scheduler: '任务调度',
  terminal_service: '终端服务',
  alert_dispatcher: '告警分发',
  market_quotes: '行情归档',
  pipeline_orchestrator: '信息流水线',
  screening_engine: '选股初筛',
  audit_ledger: '预测账本审计',
  filing_audit: '三表核对',
  quant_valuation: '量化估值',
  system_core: '系统核心',
}

const MODULE_COLOR_MAP: Record<string, string> = {
  event_radar: 'bg-sky-950/70 text-sky-300 border-sky-700/50',
  evidence_verification: 'bg-slate-800/70 text-slate-300 border-slate-600/60',
  terminal_scheduler: 'bg-cyan-950/70 text-cyan-300 border-cyan-700/50',
  terminal_service: 'bg-slate-800/70 text-slate-300 border-slate-600/60',
  alert_dispatcher: 'bg-rose-950/70 text-rose-300 border-rose-800/60',
  market_quotes: 'bg-amber-950/70 text-amber-300 border-amber-800/60',
  pipeline_orchestrator: 'bg-slate-800/70 text-slate-300 border-slate-600/60',
  screening_engine: 'bg-sky-950/70 text-sky-300 border-sky-700/50',
  audit_ledger: 'bg-amber-950/70 text-amber-300 border-amber-800/60',
}

export function LogsTab({ realtimeLogs = [], refreshKey, presetRunId, onClearPresetRunId }: LogsTabProps) {
  const [logs, setLogs] = useState<LogItem[]>([])
  const [levelFilter, setLevelFilter] = useState('ALL')
  const [moduleFilter, setModuleFilter] = useState('ALL')
  const [availableModules, setAvailableModules] = useState<string[]>([])
  const [logFiles, setLogFiles] = useState<LogFileInfo[]>([])
  const [searchQuery, setSearchQuery] = useState(presetRunId || '')
  const [appliedQuery, setAppliedQuery] = useState(presetRunId || '')
  const [limit, setLimit] = useState(1000)
  const [currentPage, setCurrentPage] = useState(1)
  const pageSize = 40
  const [loading, setLoading] = useState(true)

  const [pauseLive, setPauseLive] = useState(false)
  const [frozenRealtimeLogs, setFrozenRealtimeLogs] = useState<LogItem[]>([])

  const [previewFile, setPreviewFile] = useState<LogFileContentData | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)

  useEffect(() => {
    if (!presetRunId) return
    const timer = window.setTimeout(() => {
      setSearchQuery(presetRunId)
      setAppliedQuery(presetRunId)
      setLevelFilter('ALL')
      setModuleFilter('ALL')
      setCurrentPage(1)
      onClearPresetRunId?.()
    }, 0)
    return () => window.clearTimeout(timer)
  }, [presetRunId, onClearPresetRunId])

  const applyLogsResponse = useCallback((res: Awaited<ReturnType<typeof api.getLogs>>) => {
    if (res.ok) {
      setLogs(res.data.logs)
      if (res.data.available_modules) {
        setAvailableModules(res.data.available_modules)
      }
      if (res.data.log_files) {
        setLogFiles(res.data.log_files)
      }
    }
  }, [])

  const loadLogs = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const res = await api.getLogs(
          {
            level: levelFilter,
            module: moduleFilter !== 'ALL' ? moduleFilter : undefined,
            q: appliedQuery || undefined,
            limit,
          },
          signal
        )
        if (!signal?.aborted) applyLogsResponse(res)
      } catch {
        // 忽略取消
      } finally {
        if (!signal?.aborted) setLoading(false)
      }
    },
    [levelFilter, moduleFilter, appliedQuery, limit, applyLogsResponse]
  )

  useEffect(() => {
    const controller = new AbortController()
    void api
      .getLogs(
        {
          level: levelFilter,
          module: moduleFilter !== 'ALL' ? moduleFilter : undefined,
          q: appliedQuery || undefined,
          limit,
        },
        controller.signal
      )
      .then((res) => {
        if (!controller.signal.aborted) applyLogsResponse(res)
      })
      .catch(() => {
        // 忽略取消
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [levelFilter, moduleFilter, appliedQuery, limit, applyLogsResponse])

  useEffect(() => {
    if (!refreshKey) return
    const controller = new AbortController()
    const timer = window.setTimeout(() => void loadLogs(controller.signal), 250)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [refreshKey, loadLogs])

  const activeRealtime = pauseLive ? frozenRealtimeLogs : realtimeLogs

  // 合并实时推流日志
  const combinedLogs = useMemo(() => {
    const query = appliedQuery.toLowerCase()
    const entries = new Map([...logs, ...activeRealtime].map((log) => [log.log_id, log]))
    return [...entries.values()]
      .filter((log) => {
        const matchLevel = levelFilter === 'ALL' || log.level === levelFilter
        const matchModule = moduleFilter === 'ALL' || log.module?.toLowerCase() === moduleFilter.toLowerCase()
        const matchQuery =
          !query ||
          [log.message, log.module, log.run_id, log.task].some((value) => value?.toLowerCase().includes(query))
        return matchLevel && matchModule && matchQuery
      })
      .sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp))
  }, [activeRealtime, logs, levelFilter, moduleFilter, appliedQuery])

  const totalItems = combinedLogs.length
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize))
  const pagedLogs = useMemo(() => {
    const start = (currentPage - 1) * pageSize
    return combinedLogs.slice(start, start + pageSize)
  }, [combinedLogs, currentPage, pageSize])

  // 计算模块合集：预置模块 + 后端动态发现模块
  const allModuleOptions = useMemo(() => {
    const seen = new Set(MODULE_PRESETS.map((m) => m.id))
    const extra = availableModules
      .filter((m) => !seen.has(m))
      .map((m) => ({ id: m, label: MODULE_ZH_MAP[m] || m }))
    return [...MODULE_PRESETS, ...extra]
  }, [availableModules])

  const handleOpenDiskFile = async (file: LogFileInfo) => {
    if (!file.exists) {
      showToast({ type: 'info', title: '文件尚未生成', message: `${file.filename} 尚无落盘记录` })
      return
    }
    setPreviewLoading(true)
    try {
      const res = await api.getLogFile(file.filename, 400)
      if (res.ok && res.data) {
        setPreviewFile(res.data)
      } else {
        showToast({ type: 'error', title: '读取日志文件失败', message: res.error?.message || '无法读取磁盘日志' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '读取日志文件异常', message: getErrorMessage(err) })
    } finally {
      setPreviewLoading(false)
    }
  }

  const handleDownloadText = (filename: string, content: string) => {
    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
  }

  const handleExportCurrentLogs = () => {
    const lines = combinedLogs.map(
      (l) => `[${l.timestamp}] [${l.level}] [${l.module}]${l.run_id ? ` [run:${l.run_id}]` : ''} ${l.message}`
    )
    handleDownloadText(`watersource-logs-${new Date().toISOString().slice(0, 10)}.txt`, lines.join('\n'))
    showToast({ type: 'success', title: '已导出日志文本', message: `共导出 ${combinedLogs.length} 条筛选后记录` })
  }

  return (
    <div className="p-4 md:p-6 max-w-[1600px] mx-auto space-y-5">
      {/* 顶部主题指挥横幅 */}
      <div className="ice-panel rounded-2xl p-5 shadow-xs flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start sm:items-center gap-3.5 min-w-0">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-[#0284c7] via-[#0369a1] to-[#082f49] border border-[#38bdf8]/40 flex items-center justify-center text-white shadow-xs shrink-0">
            <TerminalIcon className="w-5 h-5 text-sky-200" />
          </div>
          <div className="space-y-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-black text-[var(--text-primary)] tracking-tight">
                系统日志与实时运维审计台
              </h1>
              <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-bold font-mono">
                data/logs/ · 10MB 轮转
              </span>
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              集中查看终端服务、调度任务、事件雷达、公报核验与预警分发的物理落盘日志及 SSE 实时推流（支持点击磁盘日志卡片直接检视源码原档）。
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 font-mono text-xs shrink-0">
          <button
            type="button"
            onClick={() => {
              if (!pauseLive) {
                setFrozenRealtimeLogs(realtimeLogs)
                setPauseLive(true)
              } else {
                setPauseLive(false)
              }
            }}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-[11px] font-semibold cursor-pointer transition-colors ${
              pauseLive
                ? 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-700/60'
                : 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800'
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${pauseLive ? 'bg-amber-500' : 'bg-sky-500 animate-pulse'}`} />
            {pauseLive ? '推流已暂停 (点击恢复)' : 'SSE 实时推流就绪 (点击暂停)'}
          </button>
          <button
            type="button"
            onClick={() => void loadLogs()}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)] hover:border-sky-400 text-[11px] font-semibold text-[var(--text-primary)] cursor-pointer"
          >
            <RefreshIcon className="w-3.5 h-3.5 text-sky-500" />
            <span>手动刷新</span>
          </button>
          <button
            type="button"
            onClick={handleExportCurrentLogs}
            className="px-2.5 py-1.5 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)] hover:border-sky-400 text-[11px] font-semibold text-[var(--text-primary)] cursor-pointer"
          >
            导出文本 (.txt)
          </button>
        </div>
      </div>

      {/* 1. 物理专属落盘日志文件状态总览 (可点击预览与下载) */}
      {logFiles.length > 0 && (
        <div className="ice-panel rounded-2xl p-4 shadow-xs">
          <div className="flex items-center justify-between pb-2.5 mb-3 border-b border-sky-200/60 dark:border-sky-800/50">
            <div className="flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-sky-500" />
              <h3 className="text-xs font-bold text-[var(--text-primary)]">
                物理专属日志文件落盘体系 (点击卡片查看磁盘末尾 400 行原文 / 下载)
              </h3>
            </div>
            <span className="text-[11px] text-[var(--text-muted)] font-mono">
              共挂载 {logFiles.length} 个专属分流通道
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-2.5">
            {logFiles.map((f) => (
              <button
                key={f.filename}
                type="button"
                onClick={() => void handleOpenDiskFile(f)}
                className={`ice-block rounded-xl p-2.5 text-left flex flex-col justify-between transition-all cursor-pointer ${
                  previewFile?.filename === f.filename
                    ? 'ring-2 ring-sky-500 border-sky-400'
                    : 'hover:border-sky-400/70'
                }`}
                title={`点击预览磁盘日志文件: ${f.path}`}
              >
                <div className="text-[11px] font-bold font-mono text-sky-700 dark:text-sky-300 truncate">
                  {f.filename}
                </div>
                <div className="flex items-center justify-between mt-1.5 text-[10px]">
                  <span className="text-[var(--text-muted)] font-mono">{f.size_formatted}</span>
                  <span
                    className={`px-1.5 py-0.2 rounded font-medium ${
                      f.exists
                        ? 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800'
                        : 'bg-[var(--bg-card)] text-[var(--text-muted)] border border-[var(--border-color)]'
                    }`}
                  >
                    {f.exists ? '查看原档' : '待初始化'}
                  </span>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* 磁盘原档日志在线预览抽屉 */}
      {(previewLoading || previewFile) && (
        <div className="bg-[#06111a] border border-sky-400/40 rounded-2xl p-4 font-mono text-xs shadow-md space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-sky-900/70">
            <div className="flex items-center gap-2 text-sky-300">
              <span className="font-bold">{previewFile?.filename || '正在读取磁盘原档...'}</span>
              {previewFile && (
                <span className="text-[11px] text-slate-400">
                  显示末尾 {previewFile.lines.length} 行 · 文件总计 {previewFile.total_lines} 行 · {formatNumber(previewFile.size_bytes / 1024, { digits: 1 })} KB
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              {previewFile && (
                <button
                  type="button"
                  onClick={() => handleDownloadText(previewFile.filename, previewFile.lines.join('\n'))}
                  className="px-2.5 py-1 rounded bg-sky-700 hover:bg-sky-600 text-white text-[11px] font-sans font-bold cursor-pointer"
                >
                  下载当前片段 (.log)
                </button>
              )}
              <button
                type="button"
                onClick={() => setPreviewFile(null)}
                className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] inline-flex items-center gap-1 cursor-pointer"
              >
                <XIcon className="w-3 h-3" />
                <span>关闭原档预览</span>
              </button>
            </div>
          </div>
          {previewLoading ? (
            <div className="py-6 text-center text-slate-400">正在加载物理磁盘文件...</div>
          ) : (
            <pre className="max-h-72 overflow-y-auto text-[11px] leading-relaxed text-slate-200 whitespace-pre-wrap break-all">
              {previewFile?.lines.join('\n') || '(空文件)'}
            </pre>
          )}
        </div>
      )}

      {/* 2. 头部过滤控制栏 (级别 + 专属模块 + 检索) */}
      <div className="ice-panel rounded-2xl p-4 space-y-3 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* 日志级别筛选 */}
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-[var(--text-muted)] font-medium">日志级别:</span>
            {[
              { id: 'ALL', label: '全部级别' },
              { id: 'INFO', label: '信息' },
              { id: 'WARN', label: '预警' },
              { id: 'ERROR', label: '异常' },
            ].map((lvl) => (
              <button
                type="button"
                key={lvl.id}
                onClick={() => {
                  setLevelFilter(lvl.id)
                  setCurrentPage(1)
                }}
                className={`px-3 py-1 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                  levelFilter === lvl.id
                    ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                    : 'bg-[var(--bg-card)]/90 text-[var(--text-secondary)] hover:bg-sky-50 dark:hover:bg-slate-800 border border-sky-200/70 dark:border-sky-800/60'
                }`}
              >
                {lvl.label}
              </button>
            ))}

            <select
              value={limit}
              onChange={(e) => {
                setLimit(Number(e.target.value))
                setCurrentPage(1)
              }}
              title="每次从磁盘拉取的最新日志条数上限"
              className="ml-2 bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)] rounded-lg px-2 py-1 text-xs font-mono"
            >
              <option value={500}>近 500 条</option>
              <option value={1000}>近 1000 条</option>
              <option value={2000}>近 2000 条</option>
            </select>
          </div>

          {/* 关键字搜索框 */}
          <div className="flex items-center gap-2">
            <input
              type="text"
              placeholder="搜索日志消息、模块、线程或运行编号..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  setAppliedQuery(searchQuery.trim())
                  setCurrentPage(1)
                }
              }}
              className="bg-[var(--bg-card)] text-[var(--text-primary)] border border-sky-200/80 dark:border-sky-800/60 rounded-lg px-3 py-1.5 text-xs w-64 focus:outline-none focus:border-sky-500 hover:border-sky-300"
            />
            <button
              type="button"
              onClick={() => {
                setAppliedQuery(searchQuery.trim())
                setCurrentPage(1)
              }}
              className="px-3.5 py-1.5 bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white rounded-lg text-xs font-semibold cursor-pointer shadow-xs transition-all"
            >
              筛选
            </button>
            <button
              type="button"
              onClick={() => {
                setSearchQuery('')
                setAppliedQuery('')
                setLevelFilter('ALL')
                setModuleFilter('ALL')
                setCurrentPage(1)
              }}
              className="px-2.5 py-1.5 bg-[var(--bg-card)] text-[var(--text-secondary)] rounded-lg text-xs hover:bg-sky-50 dark:hover:bg-slate-800 border border-sky-200/70 dark:border-sky-800/60 cursor-pointer transition-all"
            >
              重置
            </button>
          </div>
        </div>

        {/* 专属模块 (Module) 快捷切档药丸 */}
        <div className="flex flex-wrap items-center gap-1.5 pt-2.5 border-t border-sky-200/60 dark:border-sky-800/50 text-xs">
          <span className="text-[11px] text-[var(--text-muted)] mr-1">专属模块:</span>
          {allModuleOptions.map((mod) => (
            <button
              type="button"
              key={mod.id}
              onClick={() => {
                setModuleFilter(mod.id)
                setCurrentPage(1)
              }}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-all cursor-pointer ${
                moduleFilter === mod.id
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                  : 'bg-[var(--bg-card)]/90 text-[var(--text-secondary)] border border-sky-200/70 dark:border-sky-800/60 hover:border-sky-400 hover:text-sky-700 dark:hover:text-sky-300'
              }`}
            >
              <span>{mod.label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* 3. 极夜玄冰风格控制台日志流水 */}
      <div className="bg-[#06111a] border border-sky-500/25 rounded-2xl p-4 font-mono text-xs shadow-inner min-h-[500px] max-h-[70vh] overflow-y-auto">
        <div className="flex items-center justify-between pb-3 border-b border-sky-900/60 text-[11px] text-slate-400 mb-2">
          <span>系统运行日志（共收录 {combinedLogs.length} 条记录）</span>
          <span className={`flex items-center gap-1.5 ${pauseLive ? 'text-amber-400' : 'text-sky-400'}`}>
            <span className={`w-2 h-2 rounded-full ${pauseLive ? 'bg-amber-400' : 'bg-sky-400 animate-pulse'}`} />
            {pauseLive ? 'SSE 实时追流已暂停' : 'SSE 实时推流已就绪'}
          </span>
        </div>

        {loading && logs.length === 0 ? (
          <div className="text-slate-400 py-12 text-center flex items-center justify-center gap-2">
            <span className="w-3.5 h-3.5 border-2 border-sky-500 border-t-transparent rounded-full animate-spin" />
            正在调取各专属模块日志审计流...
          </div>
        ) : pagedLogs.length === 0 ? (
          <div className="text-slate-400 py-12 text-center">
            暂无匹配条件的日志记录
          </div>
        ) : (
          <div className="space-y-1.5">
            {pagedLogs.map((log) => {
              const modCls = MODULE_COLOR_MAP[log.module] || 'bg-slate-800/60 text-slate-300 border-slate-700/50'
              return (
                <div
                  key={log.log_id}
                  className="flex items-start gap-2.5 py-1 border-b border-sky-950/60 hover:bg-sky-950/40 px-2 rounded leading-relaxed transition-colors"
                >
                  <span className="text-slate-500 shrink-0 text-[11px] font-mono">
                    {formatDeviceTime(log.timestamp)}
                  </span>
                  <span
                    className={`px-1.5 py-0.2 rounded text-[10px] font-bold shrink-0 ${
                      log.level === 'ERROR'
                        ? 'bg-rose-950/70 text-rose-300 border border-rose-800/60'
                        : log.level === 'WARN'
                        ? 'bg-amber-950/70 text-amber-300 border border-amber-800/60'
                        : 'bg-sky-950/70 text-sky-300 border border-sky-800/60'
                    }`}
                  >
                    {{ INFO: '信息', WARN: '预警', ERROR: '异常' }[log.level] ?? log.level}
                  </span>
                  {/* 模块标签：支持点击快速切档到该模块 */}
                  <button
                    type="button"
                    onClick={() => setModuleFilter(log.module)}
                    className={`px-1.5 py-0.2 rounded text-[10px] font-semibold border shrink-0 cursor-pointer hover:opacity-80 transition-opacity ${modCls}`}
                    title={`点击仅查看 ${MODULE_ZH_MAP[log.module] || log.module} 模块专属日志`}
                  >
                    {log.task ? (log.task_name || toChinese(log.task)) : (MODULE_ZH_MAP[log.module] || log.module)}
                  </button>
                  <span className="min-w-0 text-slate-200 break-words flex-1">
                    {log.status && <span className="text-slate-400 font-semibold">{toChinese(log.status)} · </span>}
                    {log.message}
                    {log.run_id && (
                      <button
                        type="button"
                        className="ml-2 text-sky-400 hover:text-sky-300 underline font-mono text-[10px] cursor-pointer"
                        title={`点击筛选该运行批次: ${log.run_id}`}
                        onClick={() => {
                          setSearchQuery(log.run_id!)
                          setAppliedQuery(log.run_id!)
                        }}
                      >
                        运行 {log.run_id.slice(0, 8)}
                      </button>
                    )}
                  </span>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* 4. 分页控制 */}
      <Pagination
        currentPage={currentPage}
        totalPages={totalPages}
        totalItems={totalItems}
        pageSize={pageSize}
        onPageChange={setCurrentPage}
      />
    </div>
  )
}
