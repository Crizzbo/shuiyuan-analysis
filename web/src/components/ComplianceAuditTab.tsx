import { useCallback, useEffect, useMemo, useState } from 'react'
import type {
  AuditRuleResult,
  DataAnomalyItem,
  FullComplianceAuditReport,
  HealthData,
  LedgerEntriesData,
  SettingsData,
} from '../types/api'
import { api, loadErrorOf } from '../services/api'
import { schedulerChipText } from '../services/schedulerState'
import { formatDeviceTime, formatMoney, formatNumber, formatPct } from '../utils/format'
import { getErrorMessage, showToast } from '../utils/toast'
import {
  InfoCircleIcon,
  LoadErrorNotice,
  RefreshIcon,
  ShieldCheckIcon,
  ZapIcon,
} from './common'
import { AuditDimensionsGrid } from './audit/AuditDimensionsGrid'
import { AuditRulesAndAnomaliesPanel, type RemediationActionType } from './audit/AuditRulesAndAnomaliesPanel'
import { LedgerScorecardStrip } from './audit/LedgerScorecardStrip'
import { formatAuditScore, issueTypeMeta, overallStatusMeta } from './audit/auditMeta'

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
  const [ledgerError, setLedgerError] = useState<string | null>(null)
  const [auditError, setAuditError] = useState<string | null>(null)
  const [overviewError, setOverviewError] = useState<string | null>(null)
  const [reloadTick, setReloadTick] = useState(0)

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
        if (!signal?.aborted) setLedgerError(loadErrorOf(res))
      } catch (err) {
        if (!signal?.aborted) {
          setLedgerError(getErrorMessage(err))
          showToast({ type: 'error', title: '读取决策账本失败', message: getErrorMessage(err) })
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
        setOverviewError(loadErrorOf(settingsRes))
      })
      .catch((err) => {
        // 概览失败不阻塞主视图，但要提示
        if (!controller.signal.aborted) setOverviewError(getErrorMessage(err))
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
        setAuditError(loadErrorOf(auditRes))
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setAuditError(getErrorMessage(err))
          showToast({ type: 'error', title: '读取审计结果失败', message: getErrorMessage(err) })
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setAuditLoading(false)
      })

    return () => controller.abort()
  }, [refreshKey, reloadTick])

  const handleRunFullAudit = async () => {
    if (runningAudit) return
    setRunningAudit(true)
    showToast({
      type: 'info',
      title: '重新审计',
      message: '正在检查行情、日线、财报、宏观读数、消息与决策账本…',
    })
    try {
      const res = await api.getDataIntegrityAudit(undefined, true)
      if (res.ok && res.data) {
        setAuditReport(res.data)
        setLastAuditTime(formatDeviceTime(res.data.audited_at))
        showToast({
          type: 'success',
          title: '审计完成',
          message: `查验 ${formatNumber(res.data.total_records_checked)} 条记录，综合得分 ${formatAuditScore(res.data.overall_health_score)}，${overallStatusMeta(res.data.overall_status).label}`,
        })
      } else {
        showToast({
          type: 'error',
          title: '审计失败',
          message: res.error?.message || '没有拿到审计结果',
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
      title: '账本验签',
      message: '正在逐笔重算决策账本的记录指纹…',
    })
    try {
      const res = await api.verifyLedgerIntegrity()
      if (res.ok) {
        setSettings(res.data)
        showToast({
          type: 'success',
          title: '账本验签通过',
          message: '全部记录的指纹与前后衔接都对得上。',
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
          RECOLLECT: '已提交采集任务',
          MARK_VERIFIED: '已标为已核验',
          IGNORE: '已忽略',
          RESET: '已撤回，恢复为待处置',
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
          title: `已处置：${item.ticker}`,
          message: `${item.title}：${actionLabelMap[action]}`,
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
        showToast({ type: 'error', title: '处置失败', message: res.error?.message || '处置没有保存成功' })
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
          <div className="text-xs text-[var(--text-muted)]">正在读取审计结果…</div>
        </div>
      </div>
    )
  }

  const overallHealth = auditReport?.overall_health_score ?? null
  // 审计结果没读到时三项数都显示“—”，不显示成 0（0 项会被看成“数据都干净”）
  const totalChecked = auditReport?.total_records_checked ?? null
  const corruptCount = auditReport?.total_corrupt_count ?? null
  const incompleteCount = auditReport?.total_incomplete_count ?? null
  const noAuditNote = auditError ? '审计结果没有读到' : '暂无审计结果'
  const ledger = settings?.prediction_ledger
  const lifecycle = settings?.lifecycle_policy
  const env = settings?.environment_discovery
  const overall = overallStatusMeta(auditReport?.overall_status)
  const dimensionList = Object.values(auditReport?.dimensions ?? {})
  const dimensionNames = Object.fromEntries(dimensionList.map((d) => [d.dimension, d.name_zh]))
  const ruleTotal = dimensionList.reduce((sum, d) => sum + d.rule_count, 0)
  const rulePassed = dimensionList.reduce((sum, d) => sum + d.passed_rules, 0)
  const ruleUnchecked = dimensionList.reduce((sum, d) => sum + (d.unchecked_rules ?? 0), 0)

  // 汇总卡片：每一项的读数都取自审计结果或账本统计
  const summaryTiles: { label: string; value: string; note: string; valueCls: string; title?: string }[] = [
    {
      label: '综合得分',
      value: formatAuditScore(overallHealth),
      note: auditReport
        ? `${dimensionList.length} 类数据，${ruleTotal} 条规则通过 ${rulePassed} 条${ruleUnchecked > 0 ? `，${ruleUnchecked} 条未查验` : ''}`
        : noAuditNote,
      valueCls: 'text-[var(--text-primary)]',
      title: '各类数据得分的平均。一条规则通过记满分、预警记一半、不通过不记分；没有数据可查的规则不参与计分',
    },
    { label: '查验记录数', value: formatNumber(totalChecked), note: auditReport ? '各类数据合计' : noAuditNote, valueCls: 'text-sky-700 dark:text-sky-300' },
    {
      label: issueTypeMeta('CORRUPT').label,
      value: corruptCount === null ? formatNumber(null) : `${formatNumber(corruptCount)} 项`,
      note: corruptCount === null ? noAuditNote : corruptCount === 0 ? '没有发现' : '需要处理',
      valueCls: corruptCount !== null && corruptCount > 0 ? 'text-rose-600 dark:text-rose-400' : 'text-[var(--text-primary)]',
    },
    {
      label: issueTypeMeta('INCOMPLETE').label,
      value: incompleteCount === null ? formatNumber(null) : `${formatNumber(incompleteCount)} 项`,
      note: incompleteCount === null ? noAuditNote : '缺报价、缺日线、缺财报等',
      valueCls: incompleteCount !== null && incompleteCount > 0 ? 'text-amber-700 dark:text-amber-300' : 'text-[var(--text-primary)]',
    },
    {
      label: '决策账本',
      value: ledger ? (ledger.integrity_valid ? '验签通过' : '验签未通过') : '—',
      note: ledger
        ? `${formatNumber(ledger.total_predictions)} 笔记录，其中可核实 ${formatNumber(ledger.verifiable_predictions)} 笔`
        : overviewError ? '账本统计没有读到' : '暂无账本统计',
      valueCls: ledger && !ledger.integrity_valid ? 'text-rose-600 dark:text-rose-400' : 'text-cyan-700 dark:text-cyan-300',
      title: '可核实：记账时附有行情出处、可回查当日基准价的记录。其余为早期记录，缺少出处，只保留不删除',
    },
  ]

  // 服务运行情况：取自健康检查接口
  const serviceFacts: { text: string; alert?: boolean }[] = healthData
    ? [
        { text: `服务已运行 ${Math.max(1, Math.round((healthData.uptime_seconds ?? 0) / 60))} 分钟` },
        ...(healthData.http_metrics
          ? [
              {
                text: `处理请求 ${formatNumber(healthData.http_metrics.requests_total)} 次，半数在 ${healthData.http_metrics.median_latency_ms ?? healthData.http_metrics.avg_latency_ms} 毫秒内，服务端出错 ${healthData.http_metrics.errors_5xx} 次`,
                alert: healthData.http_metrics.errors_5xx > 0,
              },
            ]
          : []),
        { text: `本地数据库${healthData.workspace_db_ok ? '正常' : '无法访问'}`, alert: !healthData.workspace_db_ok },
        { text: schedulerChipText(healthData) },
        ...(healthData.scheduler_heartbeat
          ? [
              {
                text: healthData.scheduler_heartbeat.last_beat_at
                  ? `调度最近一次活动在 ${healthData.scheduler_heartbeat.age_minutes} 分钟前${healthData.scheduler_heartbeat.stale ? '，定时采集已停止' : ''}`
                  : '调度没有活动记录',
                alert: Boolean(healthData.scheduler_heartbeat.stale),
              },
            ]
          : []),
      ]
    : []

  return (
    <div className="p-4 md:p-6 max-w-[1600px] mx-auto space-y-6">
      <LoadErrorNotice message={auditError} subject="审计结果" hasStaleData={Boolean(auditReport)} onRetry={() => setReloadTick((n) => n + 1)} />
      <LoadErrorNotice message={overviewError} subject="账本与运行概况" hasStaleData={Boolean(settings)} onRetry={() => setReloadTick((n) => n + 1)} />
      <div className="ice-panel rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4" data-testid="audit-header">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-black text-[var(--text-primary)] tracking-tight flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-sky-100/80 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-sky-500/30">
                <ShieldCheckIcon className="w-5 h-5" />
              </span>
              数据质量审计
            </h1>
            {auditReport && (
              <span className={`text-xs px-2.5 py-0.5 rounded-full font-bold border ${overall.cls}`} data-testid="audit-overall-status">
                {overall.label}
              </span>
            )}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            检查各页面实际使用的数据：数值是否有效、是否过期、是否齐全、三表是否配平、决策账本是否被改动。
          </p>
          {serviceFacts.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-1 text-xs" data-testid="audit-service-facts">
              {serviceFacts.map((fact) => (
                <span
                  key={fact.text}
                  className={`px-2 py-0.5 rounded border ${
                    fact.alert
                      ? 'bg-rose-50 dark:bg-rose-950/50 border-rose-200 dark:border-rose-800 text-rose-700 dark:text-rose-300 font-semibold'
                      : 'bg-[var(--bg-card)] border-[var(--border-color)] text-[var(--text-secondary)]'
                  }`}
                >
                  {fact.text}
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {lastAuditTime && <span className="text-xs text-[var(--text-muted)]">上次审计：{lastAuditTime}</span>}
          <button
            type="button"
            disabled={runningAudit}
            onClick={() => void handleRunFullAudit()}
            className="px-4 py-2 rounded-xl bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white text-xs font-bold shadow-md hover:shadow-lg transition-all cursor-pointer disabled:opacity-60 flex items-center gap-1.5"
          >
            {runningAudit ? <RefreshIcon className="w-3.5 h-3.5 animate-spin" /> : <ZapIcon className="w-3.5 h-3.5" />}
            <span>{runningAudit ? '审计中…' : '重新审计'}</span>
          </button>
          <button
            type="button"
            disabled={verifyingLedger}
            onClick={() => void handleVerifyLedger()}
            className="px-3.5 py-2 rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-primary)] text-xs font-semibold shadow-2xs cursor-pointer disabled:opacity-60 flex items-center gap-1.5"
          >
            <ShieldCheckIcon className={`w-3.5 h-3.5 ${verifyingLedger ? 'animate-spin text-sky-500' : 'text-sky-600 dark:text-sky-400'}`} />
            <span>{verifyingLedger ? '验签中…' : '账本验签'}</span>
          </button>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3.5" data-testid="audit-summary">
        {summaryTiles.map((tile) => (
          <div key={tile.label} className="ice-block rounded-xl p-4 shadow-2xs space-y-1.5" title={tile.title} data-testid="audit-summary-tile">
            <div className="text-xs text-[var(--text-muted)] font-medium">{tile.label}</div>
            <div className={`text-2xl font-black tabular-nums ${tile.valueCls}`}>{tile.value}</div>
            <div className="text-xs text-[var(--text-muted)]">{tile.note}</div>
          </div>
        ))}
      </div>

      {auditLoading && !auditReport ? (
        <div className="ice-panel rounded-2xl p-6 flex items-center justify-center gap-2 text-xs text-[var(--text-muted)]">
          <div className="w-4 h-4 border-2 border-sky-500 border-t-transparent rounded-full animate-spin" />
          <span>正在审计各类数据…</span>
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
            dimensionNames={dimensionNames}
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
              <span>历史研判决策账本</span>
              <span
                className={`text-xs px-2 py-0.5 rounded-full border font-mono font-bold ${
                  ledgerData?.ledger_valid ?? ledger?.integrity_valid
                    ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                    : 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
                }`}
              >
                {ledgerData?.ledger_valid ?? ledger?.integrity_valid ? '验签通过' : '验签未通过'}
              </span>
            </h2>
            <p className="text-xs text-[var(--text-muted)] mt-0.5">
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
                className={`px-2 py-1 rounded-lg text-xs font-bold cursor-pointer ${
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
                className={`px-2 py-1 rounded-lg text-xs font-bold cursor-pointer ${
                  ledgerStatus === st
                    ? 'bg-cyan-600 text-white'
                    : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)]'
                }`}
              >
                {st === 'ALL' ? '全部状态' : st === 'ACTIVE' ? '跟踪中' : '已复盘'}
              </button>
            ))}
            <input
              type="text"
              value={ledgerQuery}
              onChange={(e) => {
                setLedgerQuery(e.target.value)
                setLedgerPage(1)
              }}
              placeholder="搜索代码或记录编号…"
              className="px-2.5 py-1 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] text-[var(--text-primary)] font-mono w-44"
            />
          </div>
        </div>

        <LoadErrorNotice message={ledgerError} subject="决策账本" hasStaleData={Boolean(ledgerData?.items?.length)} onRetry={() => void loadLedger()} />
        {ledgerData?.scorecard && <LedgerScorecardStrip scorecard={ledgerData.scorecard} />}

        <div className="overflow-x-auto rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)]">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-color)] bg-sky-50/70 dark:bg-sky-950/40 text-xs text-[var(--text-secondary)] font-bold">
                <th className="py-2 px-3">日期 / 记录编号</th>
                <th className="py-2 px-3">标的 / 评级</th>
                <th className="py-2 px-3 text-right">基准价</th>
                <th className="py-2 px-3 text-right">安全买点 / 悲观 / 中性 / 乐观</th>
                <th className="py-2 px-3 text-center">状态 / 复盘回报</th>
                <th className="py-2 px-3 text-right">记录指纹</th>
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
                    {ledgerError && !ledgerData?.items?.length ? '决策账本没有读到，暂时无法显示' : '当前筛选条件下暂无存证记录'}
                  </td>
                </tr>
              ) : (
                ledgerData.items.map((entry) => (
                  <tr key={entry.prediction_id} className="hover:bg-sky-50/40 dark:hover:bg-sky-900/20">
                    <td className="py-2 px-3">
                      <div className="font-bold text-[var(--text-primary)]">{entry.prediction_date}</div>
                      <div className="text-xs text-[var(--text-muted)] truncate max-w-[140px]" title={entry.prediction_id}>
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
                        <span className="text-xs px-1 rounded bg-sky-100 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 font-sans">
                          {entry.market}
                        </span>
                      </div>
                      <div className="text-xs text-[var(--text-muted)] font-sans truncate max-w-[160px]" title={`${entry.rating} · ${entry.tactical_action}`}>
                        {entry.rating_zh ?? entry.rating} · {entry.tactical_action}
                      </div>
                    </td>
                    <td className="py-2 px-3 text-right font-bold text-[var(--text-primary)]">
                      {formatMoney(entry.baseline_price, entry.market)}
                    </td>
                    <td className="py-2 px-3 text-right text-xs text-[var(--text-secondary)]">
                      {formatMoney(entry.safe_entry_trigger, entry.market)} / {formatMoney(entry.pessimistic_floor, entry.market)} /{' '}
                      <span className="font-bold text-[var(--text-primary)]">{formatMoney(entry.neutral_fair_value, entry.market)}</span> /{' '}
                      {formatMoney(entry.optimistic_target, entry.market)}
                    </td>
                    <td className="py-2 px-3 text-center font-sans">
                      <span
                        className={`text-xs px-2 py-0.5 rounded font-bold border ${
                          entry.status === 'RESOLVED'
                            ? 'bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border-indigo-200 dark:border-indigo-500/35'
                            : 'bg-cyan-50 dark:bg-cyan-950/50 text-cyan-700 dark:text-cyan-300 border-cyan-200 dark:border-cyan-500/35'
                        }`}
                      >
                        {entry.status === 'RESOLVED' ? '已复盘' : entry.status === 'ACTIVE' ? '跟踪中' : entry.status}
                        {entry.realized_return_pct != null ? ` (${formatPct(entry.realized_return_pct, { digits: 1, signed: true })})` : ''}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-right text-xs text-[var(--text-muted)]">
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

      {/* 数据保留规则与本机工具：读数取自设置接口 */}
      <div className="ice-panel rounded-2xl p-5 space-y-3" data-testid="audit-environment">
        <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
          <span className="p-1.5 rounded-lg bg-sky-50 dark:bg-sky-950/50 text-sky-600 dark:text-sky-400 border border-sky-200/70 dark:border-sky-500/30">
            <InfoCircleIcon className="w-4 h-4" />
          </span>
          数据保留规则与本机工具
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div className="ice-block rounded-xl p-3.5 space-y-1.5">
            <div className="font-bold text-[var(--text-primary)]">行情快照按存放时间分三档</div>
            {lifecycle ? (
              <ul className="space-y-1 text-[var(--text-secondary)]">
                <li>{lifecycle.hot_quote_max_age_days} 天以内：原样保留</li>
                <li>
                  {lifecycle.hot_quote_max_age_days} 天到 {lifecycle.warm_quote_max_age_days} 天：转入历史区
                </li>
                <li>更早的：压缩归档</li>
              </ul>
            ) : (
              <div className="text-[var(--text-muted)]">暂无数据</div>
            )}
          </div>
          <div className="ice-block rounded-xl p-3.5 space-y-1.5">
            <div className="font-bold text-[var(--text-primary)]">本机工具</div>
            {env ? (
              <ul className="space-y-1 text-[var(--text-secondary)]">
                <li>云盘上传工具：{env.gdrive_detected ? '已找到' : '未找到'}</li>
                <li>浏览器（查官方披露原文用）：{env.edge_detected ? '已找到' : '未找到'}</li>
              </ul>
            ) : (
              <div className="text-[var(--text-muted)]">暂无数据</div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

export default ComplianceAuditTab
