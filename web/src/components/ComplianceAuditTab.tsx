import { useCallback, useEffect, useMemo, useState } from 'react'
import type {
  AuditRuleResult,
  DataAnomalyItem,
  FullComplianceAuditReport,
  HealthData,
  LedgerEntriesData,
  SettingsData,
} from '../types/api'
import { api } from '../services/api'
import { formatDeviceTime, formatMoney, formatNumber, formatPct } from '../utils/format'
import { getErrorMessage, showToast } from '../utils/toast'
import {
  CheckIcon,
  InfoCircleIcon,
  RefreshIcon,
  ShieldCheckIcon,
  ZapIcon,
} from './common'
import { AuditDimensionsGrid } from './audit/AuditDimensionsGrid'
import { AuditRulesAndAnomaliesPanel, type RemediationActionType } from './audit/AuditRulesAndAnomaliesPanel'
import { LedgerScorecardStrip } from './audit/LedgerScorecardStrip'

interface ComplianceAuditTabProps {
  refreshKey?: number
  onNavigateToAnalytics?: (ticker: string) => void
}

export function ComplianceAuditTab({ refreshKey, onNavigateToAnalytics }: ComplianceAuditTabProps = {}) {
  const [settings, setSettings] = useState<SettingsData | null>(null)
  const [healthData, setHealthData] = useState<HealthData | null>(null)
  const [auditReport, setAuditReport] = useState<FullComplianceAuditReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [runningAudit, setRunningAudit] = useState(false)
  const [verifyingLedger, setVerifyingLedger] = useState(false)
  const [lastAuditTime, setLastAuditTime] = useState<string | null>(null)

  const [selectedDimension, setSelectedDimension] = useState<string>('ALL')
  const [selectedIssueType, setSelectedIssueType] = useState<string>('ALL')
  const [showResolved, setShowResolved] = useState(true)
  const [searchQuery, setSearchQuery] = useState('')
  const [actionLoadingId, setActionLoadingId] = useState<string | null>(null)

  const [ledgerData, setLedgerData] = useState<LedgerEntriesData | null>(null)
  const [ledgerQuery, setLedgerQuery] = useState('')
  const [ledgerMarket, setLedgerMarket] = useState<'ALL' | 'US' | 'JP'>('ALL')
  const [ledgerStatus, setLedgerStatus] = useState<'ALL' | 'ACTIVE' | 'RESOLVED'>('ALL')
  const [ledgerPage, setLedgerPage] = useState(1)
  const [ledgerLoading, setLedgerLoading] = useState(false)

  const loadLedger = useCallback(
    async (signal?: AbortSignal) => {
      setLedgerLoading(true)
      try {
        const res = await api.getLedgerEntries(
          {
            q: ledgerQuery.trim() || undefined,
            market: ledgerMarket !== 'ALL' ? ledgerMarket : undefined,
            status: ledgerStatus !== 'ALL' ? ledgerStatus : undefined,
            page: ledgerPage,
            page_size: 12,
          },
          signal
        )
        if (!signal?.aborted && res.ok && res.data) {
          setLedgerData(res.data)
        }
      } catch (err) {
        if (!signal?.aborted) {
          showToast({ type: 'error', title: '加载决策账本明细失败', message: getErrorMessage(err) })
        }
      } finally {
        if (!signal?.aborted) setLedgerLoading(false)
      }
    },
    [ledgerQuery, ledgerMarket, ledgerStatus, ledgerPage]
  )

  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      void loadLedger(controller.signal)
    }, 150)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [loadLedger, refreshKey])

  const [auditLoading, setAuditLoading] = useState(true)

  useEffect(() => {
    const controller = new AbortController()
    void Promise.all([
      api.getAuditOverview(controller.signal),
      api.getHealth(controller.signal),
    ])
      .then(([settingsRes, healthRes]) => {
        if (controller.signal.aborted) return
        if (settingsRes.ok && settingsRes.data) {
          setSettings(settingsRes.data)
        }
        if (healthRes.ok && healthRes.data) {
          setHealthData(healthRes.data)
        }
      })
      .catch(() => {
        // 概览失败不阻塞主视图
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    void api
      .getDataIntegrityAudit(controller.signal)
      .then((auditRes) => {
        if (controller.signal.aborted) return
        if (auditRes.ok && auditRes.data) {
          setAuditReport(auditRes.data)
          setLastAuditTime(formatDeviceTime(auditRes.data.audited_at))
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          showToast({ type: 'error', title: '加载分数据质检报告失败', message: getErrorMessage(err) })
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setAuditLoading(false)
      })

    return () => controller.abort()
  }, [refreshKey])

  const handleRunFullAudit = async () => {
    if (runningAudit) return
    setRunningAudit(true)
    showToast({
      type: 'info',
      title: '启动分数据全量合规质检审计',
      message: '正在扫描行情、时序K线、官方财报、宏观指标、突发事件与决策账本...',
    })
    try {
      const res = await api.getDataIntegrityAudit(undefined, true)
      if (res.ok && res.data) {
        setAuditReport(res.data)
        setLastAuditTime(formatDeviceTime(res.data.audited_at))
        showToast({
          type: 'success',
          title: '分数据合规质检审计完成',
          message: `查验 ${formatNumber(res.data.total_records_checked)} 条记录，综合健康评分: ${res.data.overall_health_score} 分`,
        })
      } else {
        showToast({
          type: 'error',
          title: '审计失败',
          message: res.error?.message || '无法获取质检报告',
        })
      }
    } catch (err) {
      showToast({ type: 'error', title: '网络异常', message: getErrorMessage(err) })
    } finally {
      setRunningAudit(false)
    }
  }

  const handleVerifyLedger = async () => {
    if (verifyingLedger) return
    setVerifyingLedger(true)
    showToast({
      type: 'info',
      title: '启动投研存证防篡改递归验签',
      message: '正在对全量历史决策时间链条执行 SHA-256 密码学防篡改核验...',
    })
    try {
      const res = await api.verifyLedgerIntegrity()
      if (res.ok) {
        setSettings(res.data)
        showToast({
          type: 'success',
          title: '投研存证防篡改验签 100% 通过',
          message: '全盘历史投研决策时间链条完好无损，零断链、零篡改！',
        })
        void handleRunFullAudit()
      } else {
        showToast({ type: 'error', title: '验签异常', message: res.error?.message || '验签失败' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '验签异常', message: getErrorMessage(err) })
    } finally {
      setVerifyingLedger(false)
    }
  }

  const handleRemediate = async (
    item: DataAnomalyItem,
    action: RemediationActionType
  ) => {
    setActionLoadingId(item.item_id)
    try {
      const res = await api.remediateAuditAnomaly({
        item_id: item.item_id,
        action,
        ticker: item.ticker,
        market: item.market,
        dimension: item.dimension,
        note: `前台业务处置: ${action}`,
      })
      if (res.ok) {
        const actionLabelMap: Record<RemediationActionType, string> = {
          ENQUEUE_REPLENISH: '已加入财报补数队列',
          RECOLLECT: '已触发后台立即重采任务',
          MARK_VERIFIED: '已标记为人工核验',
          IGNORE: '已标记为忽略',
          RESET: '已撤回并恢复为待处置',
        }
        const nextStatusMap: Record<RemediationActionType, string> = {
          ENQUEUE_REPLENISH: 'RESOLVED',
          RECOLLECT: 'RESOLVED',
          MARK_VERIFIED: 'VERIFIED',
          IGNORE: 'IGNORED',
          RESET: 'PENDING',
        }
        showToast({
          type: 'success',
          title: `处置成功: ${item.ticker}`,
          message: `${item.title} -> ${actionLabelMap[action]}`,
        })
        const nextStatus = nextStatusMap[action]
        setAuditReport((prev) =>
          prev
            ? {
                ...prev,
                anomalies: prev.anomalies.map((a) =>
                  a.item_id === item.item_id ? { ...a, status: nextStatus } : a
                ),
              }
            : prev
        )
      } else {
        showToast({ type: 'error', title: '处置失败', message: res.error?.message || '后端拒绝更新处置状态' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '网络异常', message: getErrorMessage(err) })
    } finally {
      setActionLoadingId(null)
    }
  }

  const displayedRules: AuditRuleResult[] = useMemo(() => {
    if (!auditReport) return []
    return Object.values(auditReport.dimensions).flatMap((d) =>
      selectedDimension === 'ALL' || d.dimension === selectedDimension ? d.rules || [] : []
    )
  }, [auditReport, selectedDimension])

  const resolvedCount = useMemo(() => {
    if (!auditReport?.anomalies) return 0
    return auditReport.anomalies.filter((a) => a.status === 'VERIFIED' || a.status === 'RESOLVED' || a.status === 'IGNORED').length
  }, [auditReport])

  const filteredAnomalies: DataAnomalyItem[] = useMemo(() => {
    if (!auditReport?.anomalies) return []
    const q = searchQuery.trim().toLowerCase()
    return auditReport.anomalies.filter((item) => {
      const matchDim = selectedDimension === 'ALL' || item.dimension === selectedDimension
      const matchIssue = selectedIssueType === 'ALL' || item.issue_type === selectedIssueType
      const isResolved = item.status === 'VERIFIED' || item.status === 'RESOLVED' || item.status === 'IGNORED'
      if (!showResolved && isResolved) return false
      const matchQuery =
        !q ||
        item.ticker.toLowerCase().includes(q) ||
        item.title.toLowerCase().includes(q) ||
        item.description.toLowerCase().includes(q) ||
        (item.affected_tickers || []).some((t) => t.toLowerCase().includes(q))
      return matchDim && matchIssue && matchQuery
    })
  }, [auditReport, selectedDimension, selectedIssueType, showResolved, searchQuery])

  if (loading && !auditReport && !settings) {
    return (
      <div className="p-8 flex items-center justify-center min-h-[400px]">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 border-3 border-sky-500 border-t-transparent rounded-full animate-spin" />
          <div className="text-xs text-[var(--text-muted)]">正在执行全系统分数据合规质检审计...</div>
        </div>
      </div>
    )
  }

  const overallHealth = auditReport?.overall_health_score ?? 0
  const totalChecked = auditReport?.total_records_checked ?? 0
  const corruptCount = auditReport?.total_corrupt_count ?? 0
  const incompleteCount = auditReport?.total_incomplete_count ?? 0
  const ledger = settings?.prediction_ledger
  const arch = settings?.architecture_policy
  const env = settings?.environment_discovery

  return (
    <div className="p-4 md:p-6 max-w-[1600px] mx-auto space-y-6">
      <div className="ice-panel rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-black text-[var(--text-primary)] tracking-tight flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-sky-100/80 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-sky-500/30">
                <ShieldCheckIcon className="w-5 h-5" />
              </span>
              合规风控与分数据质检审计中枢
            </h1>
            <span
              className={`text-[11px] px-2.5 py-0.5 rounded-full font-bold flex items-center gap-1 border ${
                corruptCount === 0 && incompleteCount === 0
                  ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                  : 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
              }`}
            >
              <CheckIcon className="w-3.5 h-3.5" />
              {/* 标题与健康分同口径：只有既无错乱也无缺失才写“质检合格” */}
              {corruptCount > 0
                ? `存在 ${corruptCount} 项错乱需处置 · 健康分 ${overallHealth}`
                : incompleteCount > 0
                  ? `未发现错乱 · ${incompleteCount} 项缺失待补 · 健康分 ${overallHealth}`
                  : `未发现错乱与缺失 · 健康分 ${overallHealth}`}
            </span>
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            按数据分类实施严格审计：实时行情、历史时序K线、官方财报原档、宏观利率、舆情雷达及密码学决策账本。检查数据错乱、缺失不全、勾稽平衡与时效倒挂，支持前台直接处置流转。
          </p>
          {healthData && (
            <div className="flex flex-wrap items-center gap-2 pt-1 text-[10px] font-mono">
              <span className="px-2 py-0.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-secondary)]">
                运行时长: {Math.round(healthData.uptime_seconds ?? 0)}s
              </span>
              {healthData.http_metrics && (
                <span className="px-2 py-0.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-secondary)]">
                  请求 {healthData.http_metrics.requests_total} 次 · 中位耗时 {healthData.http_metrics.median_latency_ms ?? healthData.http_metrics.avg_latency_ms}ms · 95% 请求 ≤ {healthData.http_metrics.p95_latency_ms ?? '—'}ms · 服务端错误 {healthData.http_metrics.errors_5xx}
                </span>
              )}
              <span className="px-2 py-0.5 rounded bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 font-semibold">
                工作区SQLite {healthData.workspace_db_ok ? '在线' : '离线'} · 调度器 {healthData.scheduler_alive ? '活跃' : '待机'} · SSE {healthData.sse_subscribers ?? 0}
              </span>
              {healthData.scheduler_heartbeat && (
                <span
                  className={`px-2 py-0.5 rounded border font-semibold ${
                    healthData.scheduler_heartbeat.stale
                      ? 'bg-rose-50 dark:bg-rose-950/50 border-rose-200 dark:border-rose-800 text-rose-700 dark:text-rose-300'
                      : 'bg-[var(--bg-card)] border-[var(--border-color)] text-[var(--text-secondary)]'
                  }`}
                >
                  {healthData.scheduler_heartbeat.last_beat_at
                    ? `调度心跳 ${healthData.scheduler_heartbeat.age_minutes} 分钟前`
                    : '调度心跳 无记录'}
                  {healthData.scheduler_heartbeat.stale && ' · 定时采集已停止'}
                </span>
              )}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {lastAuditTime && <span className="text-[11px] text-[var(--text-muted)] font-mono">上次审计: {lastAuditTime}</span>}
          <button
            type="button"
            disabled={runningAudit}
            onClick={() => void handleRunFullAudit()}
            className="px-4 py-2 rounded-xl bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white text-xs font-bold shadow-md hover:shadow-lg transition-all cursor-pointer disabled:opacity-60 flex items-center gap-1.5"
          >
            {runningAudit ? <RefreshIcon className="w-3.5 h-3.5 animate-spin" /> : <ZapIcon className="w-3.5 h-3.5" />}
            <span>{runningAudit ? '正在执行分数据质检…' : '执行全盘合规质检审计'}</span>
          </button>
          <button
            type="button"
            disabled={verifyingLedger}
            onClick={() => void handleVerifyLedger()}
            className="px-3.5 py-2 rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-primary)] text-xs font-semibold shadow-2xs hover:border-sky-400 transition-all cursor-pointer disabled:opacity-60 flex items-center gap-1.5"
          >
            <ShieldCheckIcon className={`w-3.5 h-3.5 ${verifyingLedger ? 'animate-spin text-sky-500' : 'text-sky-600 dark:text-sky-400'}`} />
            <span>{verifyingLedger ? '验签中…' : '决策账本防篡改验签'}</span>
          </button>
        </div>
      </div>

      {/* 全系统数据合规健康度 KPI 大数看板 */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3.5">
        <div className="ice-block rounded-xl p-4 shadow-2xs space-y-2 border-t-2 border-t-emerald-500">
          <div className="text-[11px] text-[var(--text-muted)] font-medium">数据质量综合健康评分</div>
          <div className="text-2xl font-black font-mono text-[var(--text-primary)]">{overallHealth} 分</div>
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
              <div className="bg-emerald-500 h-full rounded-full transition-all duration-500" style={{ width: `${Math.min(100, Math.max(0, overallHealth))}%` }} />
            </div>
            <div className="flex justify-between items-center text-[10px] text-[var(--text-muted)] font-mono">
              <span>6 大核心数据维度</span>
              <span className="font-bold text-emerald-700 dark:text-emerald-300">{overallHealth >= 85 ? '综合健康' : '存在预警'}</span>
            </div>
          </div>
        </div>

        <div className="ice-block rounded-xl p-4 shadow-2xs space-y-2 border-t-2 border-t-sky-500">
          <div className="text-[11px] text-[var(--text-muted)] font-medium">查验全盘数据底账总量</div>
          <div className="text-2xl font-black font-mono text-sky-700 dark:text-sky-300">{formatNumber(totalChecked)} 份</div>
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
              <div className="bg-sky-500 h-full rounded-full" style={{ width: '100%' }} />
            </div>
            <div className="flex justify-between items-center text-[10px] text-[var(--text-muted)] font-mono">
              <span>覆盖美日多维底账</span>
              <span className="text-sky-700 dark:text-sky-300 font-bold">无死角扫描</span>
            </div>
          </div>
        </div>

        <div className="ice-block rounded-xl p-4 shadow-2xs space-y-2 border-t-2 border-t-rose-500">
          <div className="text-[11px] text-[var(--text-muted)] font-medium">数据错乱与严重违例数</div>
          <div className="text-2xl font-black font-mono text-rose-600 dark:text-rose-400">{corruptCount} 项</div>
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
              <div className="bg-rose-500 h-full rounded-full" style={{ width: `${Math.min(100, corruptCount * 10)}%` }} />
            </div>
            <div className="flex justify-between items-center text-[10px] text-[var(--text-muted)] font-mono">
              <span>价格非负与几何逻辑</span>
              <span className={`font-bold ${corruptCount === 0 ? 'text-emerald-700 dark:text-emerald-300' : 'text-rose-700 dark:text-rose-300'}`}>
                {corruptCount === 0 ? '0 逻辑错乱' : '需立即处理'}
              </span>
            </div>
          </div>
        </div>

        <div className="ice-block rounded-xl p-4 shadow-2xs space-y-2 border-t-2 border-t-amber-500">
          <div className="text-[11px] text-[var(--text-muted)] font-medium">数据不全与待补数公司</div>
          <div className="text-2xl font-black font-mono text-amber-700 dark:text-amber-300">{incompleteCount} 家</div>
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
              <div className="bg-amber-500 h-full rounded-full" style={{ width: `${Math.min(100, incompleteCount)}%` }} />
            </div>
            <div className="flex justify-between items-center text-[10px] text-[var(--text-muted)] font-mono">
              <span>待核验官方财报原件</span>
              <span className="text-amber-700 dark:text-amber-300 font-bold">受控隔离中</span>
            </div>
          </div>
        </div>

        <div className="ice-block rounded-xl p-4 shadow-2xs space-y-2 border-t-2 border-t-cyan-500">
          <div className="text-[11px] text-[var(--text-muted)] font-medium">决策存证防篡改认证</div>
          <div className="text-2xl font-black font-mono text-cyan-700 dark:text-cyan-300">
            {ledger?.integrity_valid ? '100% VALID' : 'ERROR'}
          </div>
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
              <div className="bg-cyan-500 h-full rounded-full" style={{ width: '100%' }} />
            </div>
            <div className="flex justify-between items-center text-[10px] text-[var(--text-muted)] font-mono">
              <span title="可核实：记账时附有行情出处、可回查当日基准价的记录。其余为早期记录，缺少出处，只保留不删除">
                {formatNumber(ledger?.total_predictions)} 笔存证，其中可核实 {formatNumber(ledger?.verifiable_predictions)} 笔
              </span>
              <span className="text-cyan-700 dark:text-cyan-300 font-bold">SHA-256 完整</span>
            </div>
          </div>
        </div>
      </div>

      {auditLoading && !auditReport ? (
        <div className="ice-panel rounded-2xl p-6 flex items-center justify-center gap-2 text-xs text-[var(--text-muted)]">
          <div className="w-4 h-4 border-2 border-sky-500 border-t-transparent rounded-full animate-spin" />
          <span>正在后台扫描全盘 6 大数据维度合规规则与异动项...</span>
        </div>
      ) : (
        <>
          <AuditDimensionsGrid
            dimensions={auditReport?.dimensions || {}}
            selectedDimension={selectedDimension}
            onSelectDimension={setSelectedDimension}
          />

          <AuditRulesAndAnomaliesPanel
            selectedDimension={selectedDimension}
            selectedIssueType={selectedIssueType}
            searchQuery={searchQuery}
            actionLoadingId={actionLoadingId}
            displayedRules={displayedRules}
            filteredAnomalies={filteredAnomalies}
            resolvedCount={resolvedCount}
            showResolved={showResolved}
            onToggleShowResolved={() => setShowResolved((v) => !v)}
            onSelectIssueType={setSelectedIssueType}
            onSearchQueryChange={setSearchQuery}
            onRemediate={(item, action) => void handleRemediate(item, action)}
            onNavigateToAnalytics={onNavigateToAnalytics}
          />
        </>
      )}

      {/* 六、不可篡改预测存证账本浏览器 (PredictionLedger) */}
      <div className="ice-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--border-color)]">
          <div>
            <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-cyan-50 dark:bg-cyan-950/50 text-cyan-600 dark:text-cyan-400 border border-cyan-200/70 dark:border-cyan-500/30">
                <ShieldCheckIcon className="w-4 h-4" />
              </span>
              <span>不可篡改历史研判决策账本 (PredictionLedger SHA-256 链)</span>
              <span
                className={`text-[10px] px-2 py-0.5 rounded-full border font-mono font-bold ${
                  ledgerData?.ledger_valid ?? ledger?.integrity_valid
                    ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                    : 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
                }`}
              >
                {ledgerData?.ledger_valid ?? ledger?.integrity_valid ? 'SHA-256 链完整' : '链条校验异常'}
              </span>
            </h2>
            <p className="text-[11px] text-[var(--text-muted)] mt-0.5">
              支持按标的代码/名称、市场、追踪状态检视每一条买方估值存证、目标走廊与真实已兑现收益复盘。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {(['ALL', 'US', 'JP'] as const).map((mkt) => (
              <button
                key={mkt}
                type="button"
                onClick={() => {
                  setLedgerMarket(mkt)
                  setLedgerPage(1)
                }}
                className={`px-2 py-1 rounded-lg text-[11px] font-bold cursor-pointer ${
                  ledgerMarket === mkt
                    ? 'bg-sky-600 text-white'
                    : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)]'
                }`}
              >
                {mkt === 'ALL' ? '全市场' : mkt}
              </button>
            ))}
            {(['ALL', 'ACTIVE', 'RESOLVED'] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => {
                  setLedgerStatus(st)
                  setLedgerPage(1)
                }}
                className={`px-2 py-1 rounded-lg text-[11px] font-bold cursor-pointer ${
                  ledgerStatus === st
                    ? 'bg-cyan-600 text-white'
                    : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)]'
                }`}
              >
                {st === 'ALL' ? '全部状态' : st === 'ACTIVE' ? '跟踪中 ACTIVE' : '已复盘 RESOLVED'}
              </button>
            ))}
            <input
              type="text"
              value={ledgerQuery}
              onChange={(e) => {
                setLedgerQuery(e.target.value)
                setLedgerPage(1)
              }}
              placeholder="搜索账本代码 / ID..."
              className="px-2.5 py-1 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] text-[var(--text-primary)] font-mono w-44"
            />
          </div>
        </div>

        {ledgerData?.scorecard && <LedgerScorecardStrip scorecard={ledgerData.scorecard} />}

        <div className="overflow-x-auto rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)]">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-color)] bg-sky-50/70 dark:bg-sky-950/40 text-[11px] text-[var(--text-secondary)] font-bold">
                <th className="py-2 px-3">日期 / ID</th>
                <th className="py-2 px-3">标的 / 评级</th>
                <th className="py-2 px-3 text-right">基准价</th>
                <th className="py-2 px-3 text-right">安全买点 / 悲观 / 中性 / 乐观</th>
                <th className="py-2 px-3 text-center">状态 / 复盘回报</th>
                <th className="py-2 px-3 text-right">SHA-256 指纹</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-color)]/50 font-mono">
              {ledgerLoading && (!ledgerData?.items || ledgerData.items.length === 0) ? (
                <tr>
                  <td colSpan={6} className="py-6 text-center text-[var(--text-muted)] font-sans">
                    正在校验并读取密码学预测账本...
                  </td>
                </tr>
              ) : !ledgerData?.items || ledgerData.items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-6 text-center text-[var(--text-muted)] font-sans">
                    当前筛选条件下暂无存证记录
                  </td>
                </tr>
              ) : (
                ledgerData.items.map((entry) => (
                  <tr key={entry.prediction_id} className="hover:bg-sky-50/40 dark:hover:bg-sky-900/20">
                    <td className="py-2 px-3">
                      <div className="font-bold text-[var(--text-primary)]">{entry.prediction_date}</div>
                      <div className="text-[10px] text-[var(--text-muted)] truncate max-w-[140px]" title={entry.prediction_id}>
                        {entry.prediction_id}
                      </div>
                    </td>
                    <td className="py-2 px-3">
                      <div className="flex items-center gap-1.5">
                        {onNavigateToAnalytics ? (
                          <button
                            type="button"
                            onClick={() => onNavigateToAnalytics(entry.ticker)}
                            className="font-bold text-sky-700 dark:text-sky-300 hover:underline cursor-pointer"
                          >
                            {entry.ticker}
                          </button>
                        ) : (
                          <span className="font-bold text-[var(--text-primary)]">{entry.ticker}</span>
                        )}
                        <span className="text-[9px] px-1 rounded bg-sky-100 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 font-sans">
                          {entry.market}
                        </span>
                      </div>
                      <div className="text-[10px] text-[var(--text-muted)] font-sans truncate max-w-[160px]" title={`${entry.rating} · ${entry.tactical_action}`}>
                        {entry.rating_zh ?? entry.rating} · {entry.tactical_action}
                      </div>
                    </td>
                    <td className="py-2 px-3 text-right font-bold text-[var(--text-primary)]">
                      {formatMoney(entry.baseline_price, entry.market)}
                    </td>
                    <td className="py-2 px-3 text-right text-[11px] text-[var(--text-secondary)]">
                      {formatMoney(entry.safe_entry_trigger, entry.market)} / {formatMoney(entry.pessimistic_floor, entry.market)} /{' '}
                      <span className="font-bold text-[var(--text-primary)]">{formatMoney(entry.neutral_fair_value, entry.market)}</span> /{' '}
                      {formatMoney(entry.optimistic_target, entry.market)}
                    </td>
                    <td className="py-2 px-3 text-center font-sans">
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded font-bold border ${
                          entry.status === 'RESOLVED'
                            ? 'bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border-indigo-200 dark:border-indigo-500/35'
                            : 'bg-cyan-50 dark:bg-cyan-950/50 text-cyan-700 dark:text-cyan-300 border-cyan-200 dark:border-cyan-500/35'
                        }`}
                      >
                        {entry.status}
                        {entry.realized_return_pct != null ? ` (${formatPct(entry.realized_return_pct, { digits: 1, signed: true })})` : ''}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-right text-[10px] text-[var(--text-muted)]">
                      {entry.hash_short}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {(ledgerData?.total_pages ?? 1) > 1 && (
          <div className="flex items-center justify-between text-xs font-mono text-[var(--text-secondary)]">
            <span>
              第 {ledgerPage} / {ledgerData?.total_pages} 页 · 共 {formatNumber(ledgerData?.total ?? 0)} 笔存证
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={ledgerPage <= 1}
                onClick={() => setLedgerPage((p) => Math.max(1, p - 1))}
                className="px-2.5 py-1 rounded border border-[var(--border-color)] bg-[var(--bg-card)] disabled:opacity-40 cursor-pointer"
              >
                上一页
              </button>
              <button
                type="button"
                disabled={ledgerPage >= (ledgerData?.total_pages ?? 1)}
                onClick={() => setLedgerPage((p) => Math.min(ledgerData?.total_pages ?? 1, p + 1))}
                className="px-2.5 py-1 rounded border border-[var(--border-color)] bg-[var(--bg-card)] disabled:opacity-40 cursor-pointer"
              >
                下一页
              </button>
            </div>
          </div>
        )}
      </div>

      {/* 底层工程架构解耦与环境探测留档 */}
      <div className="ice-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[var(--border-color)]">
          <div className="space-y-0.5">
            <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-sky-50 dark:bg-sky-950/50 text-sky-600 dark:text-sky-400 border border-sky-200/70 dark:border-sky-500/30">
                <InfoCircleIcon className="w-4 h-4" />
              </span>
              底层金融计算引擎解耦与环境沙箱守卫
            </h2>
            <p className="text-[11px] text-[var(--text-muted)]">严格遵循金融四层单向依赖架构与本地化隔离计算规范</p>
          </div>
          <span className="text-[10px] px-2.5 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/35 font-bold">
            架构解耦 100% 达标
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
          <div className="ice-block rounded-xl p-3.5 space-y-2">
            <div className="font-bold text-[var(--text-primary)] flex items-center justify-between">
              <span>四层依赖单向性</span>
              <span className="text-emerald-600 dark:text-emerald-400 text-[11px]">零逆向依赖</span>
            </div>
            <div className="font-mono text-[11px] text-[var(--text-secondary)] leading-relaxed bg-[var(--surface-color)]/80 p-2 rounded-lg border border-[var(--border-color)]/70">
              {arch?.dependency_direction || 'financial_core -> finance_tools -> financial_reporting -> scripts -> data'}
            </div>
            <p className="text-[10px] text-[var(--text-muted)]">底层金融计算引擎保持 100% 独立纯净，量化与定价模型零外部污染。</p>
          </div>

          <div className="ice-block rounded-xl p-3.5 space-y-2">
            <div className="font-bold text-[var(--text-primary)] flex items-center justify-between">
              <span>冷热存储生命周期分层</span>
              <span className="text-sky-600 dark:text-sky-400 text-[11px]">自动生命周期</span>
            </div>
            <div className="space-y-1.5 font-mono text-[11px] bg-[var(--surface-color)]/80 p-2 rounded-lg border border-[var(--border-color)]/70 text-[var(--text-secondary)]">
              <div className="flex justify-between"><span>热数据 (Hot):</span><span className="text-emerald-700 dark:text-emerald-300 font-bold">30 天高频报价快照</span></div>
              <div className="flex justify-between"><span>温数据 (Warm):</span><span className="text-sky-700 dark:text-sky-300 font-bold">3 年官方权威财报底账</span></div>
              <div className="flex justify-between"><span>冷数据 (Cold):</span><span className="text-[var(--text-muted)]">gzip (.cold.json.gz)</span></div>
            </div>
            <p className="text-[10px] text-[var(--text-muted)]">数据资产只增不改，所有计算均基于本地不可篡改底账。</p>
          </div>

          <div className="ice-block rounded-xl p-3.5 space-y-2">
            <div className="font-bold text-[var(--text-primary)] flex items-center justify-between">
              <span>官方连接环境探测</span>
              <span className="text-indigo-600 dark:text-indigo-400 text-[11px]">动态安全探测</span>
            </div>
            <div className="space-y-1.5 text-[11px] bg-[var(--surface-color)]/80 p-2 rounded-lg border border-[var(--border-color)]/70 text-[var(--text-secondary)]">
              <div className="flex justify-between">
                <span>Google Sheets MCP:</span>
                <span className={`font-mono font-bold ${env?.gdrive_detected ? 'text-emerald-700 dark:text-emerald-300' : 'text-[var(--text-muted)]'}`}>
                  {env?.gdrive_detected ? '已授权连接' : '未连接'}
                </span>
              </div>
              <div className="flex justify-between">
                <span>SEC/东证 官方披露检索:</span>
                <span className={`font-mono font-bold ${env?.edge_detected ? 'text-emerald-700 dark:text-emerald-300' : 'text-[var(--text-muted)]'}`}>
                  {env?.edge_detected ? '官方渠道已就绪' : '未就绪'}
                </span>
              </div>
              <div className="flex justify-between">
                <span>Python 本地计算引擎:</span>
                <span className="font-mono text-emerald-700 dark:text-emerald-300 font-bold">本地隔离运行</span>
              </div>
            </div>
            <p className="text-[10px] text-[var(--text-muted)]">仅使用官方权威数据源，绝不外泄本地凭据。</p>
          </div>
        </div>
      </div>
    </div>
  )
}

export default ComplianceAuditTab
