import { useState } from 'react'
import type { AuditRuleResult, DataAnomalyItem } from '../../types/api'
import { formatNumber, isLikelyTradableTicker } from '../../utils/format'
import { CheckIcon, DatabaseIcon, LayersIcon } from '../common'
import { AUDIT_ISSUE_TYPES, issueTypeMeta, ruleStatusMeta } from './auditMeta'

export type RemediationActionType = 'ENQUEUE_REPLENISH' | 'RECOLLECT' | 'MARK_VERIFIED' | 'IGNORE' | 'RESET'

/** 一次最多列出的问题条数；超出时在表格下方说明 */
const MAX_ANOMALY_ROWS = 50
/** 市场的页面名称；不属于某个市场的问题不显示市场 */
const MARKET_ZH: Record<string, string> = { US: '美股', JP: '日股' }

interface AuditRulesAndAnomaliesPanelProps {
  selectedDimension: string
  /** 数据分类的名称，取自审计结果 */
  dimensionNames: Record<string, string>
  selectedIssueType: string
  searchQuery: string
  actionLoadingId: string | null
  displayedRules: AuditRuleResult[]
  filteredAnomalies: DataAnomalyItem[]
  resolvedCount?: number
  showResolved?: boolean
  onToggleShowResolved?: () => void
  onSelectIssueType: (issueType: string) => void
  onSearchQueryChange: (q: string) => void
  onRemediate: (item: DataAnomalyItem, action: RemediationActionType) => void
  onNavigateToAnalytics?: (ticker: string) => void
}

export function AuditRulesAndAnomaliesPanel({
  selectedDimension,
  dimensionNames,
  selectedIssueType,
  searchQuery,
  actionLoadingId,
  displayedRules,
  filteredAnomalies,
  resolvedCount = 0,
  showResolved = false,
  onToggleShowResolved,
  onSelectIssueType,
  onSearchQueryChange,
  onRemediate,
  onNavigateToAnalytics,
}: AuditRulesAndAnomaliesPanelProps) {
  const [expandedBatchIds, setExpandedBatchIds] = useState<Set<string>>(new Set())

  const toggleExpandedBatch = (itemId: string) => {
    setExpandedBatchIds((prev) => {
      const next = new Set(prev)
      if (next.has(itemId)) next.delete(itemId)
      else next.add(itemId)
      return next
    })
  }
  return (
    <>
      {/* 四、审计规则执行检视器 */}
      <div className="ice-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--border-color)]">
          <div>
            <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-sky-50 dark:bg-sky-950/50 text-sky-600 dark:text-sky-400 border border-sky-200/70 dark:border-sky-500/30">
                <DatabaseIcon className="w-4 h-4" />
              </span>
              <span>审计规则</span>
              <span className="text-xs px-2 py-0.5 rounded-full bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-secondary)] font-mono">
                {displayedRules.length} 条
              </span>
            </h2>
            <p className="text-xs text-[var(--text-muted)] mt-0.5">
              每条规则查什么、查了多少、结果如何。没有数据可查的规则记为“未查验”，不算通过。
            </p>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-xs text-[var(--text-muted)]">当前分类：</span>
            <span className="text-xs font-bold font-mono text-sky-700 dark:text-sky-300 bg-sky-50 dark:bg-sky-950/50 px-2.5 py-1 rounded-lg border border-sky-200 dark:border-sky-500/35">
              {selectedDimension === 'ALL' ? '全部分类' : dimensionNames[selectedDimension] ?? selectedDimension}
            </span>
          </div>
        </div>

        <div className="overflow-x-auto rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)]">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-color)] bg-sky-50/70 dark:bg-sky-950/40 text-xs text-[var(--text-secondary)] font-bold">
                <th className="py-2.5 px-3">规则名称</th>
                <th className="py-2.5 px-3">所属分类</th>
                <th className="py-2.5 px-3">判定标准</th>
                <th className="py-2.5 px-3 text-center">状态</th>
                <th className="py-2.5 px-3 text-right">查验数量</th>
                <th className="py-2.5 px-3 text-right">通过率</th>
                <th className="py-2.5 px-3">查验结果</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-color)]/50">
              {displayedRules.map((rule) => {
                const status = ruleStatusMeta(rule.status)
                return (
                  <tr key={rule.rule_id} className="hover:bg-sky-50/40 dark:hover:bg-sky-900/20 transition-colors">
                    <td className="py-2 px-3 font-semibold text-[var(--text-primary)] [overflow-wrap:anywhere]">{rule.name_zh}</td>
                    <td className="py-2 px-3 text-xs font-sans">
                      <span className="px-2 py-0.5 rounded bg-[var(--surface-color)] border border-[var(--border-color)] text-[var(--text-secondary)] font-medium">
                        {dimensionNames[rule.dimension] ?? rule.dimension}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-xs text-[var(--text-secondary)] [overflow-wrap:anywhere]">{rule.standard}</td>
                    <td className="py-2 px-3 text-center">
                      <span className={`text-xs px-2 py-0.5 rounded font-bold border whitespace-nowrap ${status.cls}`}>
                        {status.label}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-right font-mono text-[var(--text-secondary)]">
                      {formatNumber(rule.checked_count)}
                    </td>
                    <td className="py-2 px-3 text-right font-mono font-bold text-[var(--text-primary)]">
                      {rule.pass_rate_pct == null ? (
                        <span className="text-[var(--text-muted)]">—</span>
                      ) : (
                        <span className={rule.pass_rate_pct >= 90 ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'}>
                          {rule.pass_rate_pct}%
                        </span>
                      )}
                    </td>
                    <td className="py-2 px-3 text-xs text-[var(--text-secondary)] max-w-md [overflow-wrap:anywhere]">
                      {rule.details}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* 五、数据错乱与不全检视及前台业务处置工作台 */}
      <div className="ice-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--border-color)]">
          <div>
            <h2 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-amber-50 dark:bg-amber-950/50 text-amber-600 dark:text-amber-400 border border-amber-200/70 dark:border-amber-500/30">
                <LayersIcon className="w-4 h-4" />
              </span>
              <span>发现的问题</span>
              <span className="text-xs px-2 py-0.5 rounded-full bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-500/35 font-mono font-bold">
                {filteredAnomalies.length} 项
              </span>
            </h2>
            <p className="text-xs text-[var(--text-muted)] mt-0.5">
              可以把问题标为已核验或忽略，处置结果会保存下来；“重新采集”会提交一个联网采集任务。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-1 bg-[var(--bg-card)] border border-[var(--border-color)] rounded-lg p-0.5">
              {[{ id: 'ALL', label: '全部问题' }, ...AUDIT_ISSUE_TYPES].map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => onSelectIssueType(t.id)}
                  className={`px-2 py-1 rounded text-xs font-bold cursor-pointer transition-all ${
                    selectedIssueType === t.id
                      ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                      : 'text-[var(--text-secondary)] hover:bg-sky-50/70 dark:hover:bg-sky-900/30'
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            {onToggleShowResolved && (
              <button
                type="button"
                onClick={onToggleShowResolved}
                className={`px-2.5 py-1 rounded-lg text-xs font-semibold border cursor-pointer transition-all ${
                  showResolved
                    ? 'bg-sky-600 text-white border-sky-600'
                    : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)] hover:border-sky-400'
                }`}
                title="是否同时列出已核验或已忽略的问题（可以撤回）"
              >
                {showResolved ? `隐藏已处置 (${resolvedCount})` : `含已处置 (${resolvedCount})`}
              </button>
            )}

            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onSearchQueryChange(e.target.value)}
              placeholder="搜索标的代码 / 名称..."
              className="px-2.5 py-1 text-xs rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-sky-500 font-mono w-40"
            />
          </div>
        </div>

        {filteredAnomalies.length === 0 ? (
          <div className="p-8 text-center text-[var(--text-muted)] text-xs bg-[var(--bg-card)]/60 rounded-xl border border-dashed border-[var(--border-color)] flex items-center justify-center gap-2">
            <CheckIcon className="w-4 h-4 text-emerald-500 shrink-0" />
            <span>当前筛选条件下没有发现问题。</span>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)]">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-[var(--border-color)] bg-sky-50/70 dark:bg-sky-950/40 text-xs text-[var(--text-secondary)] font-bold">
                  <th className="py-2.5 px-3">涉及对象</th>
                  <th className="py-2.5 px-3">数据分类</th>
                  <th className="py-2.5 px-3 text-center">问题类型</th>
                  <th className="py-2.5 px-3">问题说明</th>
                  <th className="py-2.5 px-3">实际情况与要求</th>
                  <th className="py-2.5 px-3 text-center">处置状态</th>
                  <th className="py-2.5 px-3 text-center">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)]/50 font-mono">
                {filteredAnomalies.slice(0, MAX_ANOMALY_ROWS).map((item) => {
                  const isActioning = actionLoadingId === item.item_id
                  const issueType = issueTypeMeta(item.issue_type)
                  const isVerified = item.status === 'VERIFIED' || item.status === 'RESOLVED'
                  const isIgnored = item.status === 'IGNORED'
                  const isRemediated = isVerified || isIgnored
                  const canJumpTicker = Boolean(onNavigateToAnalytics) && isLikelyTradableTicker(item.ticker)
                  const affectedList = item.affected_tickers || []
                  const isExpanded = expandedBatchIds.has(item.item_id)

                  return (
                    <tr key={item.item_id} className="hover:bg-sky-50/40 dark:hover:bg-sky-900/20 transition-colors align-top">
                      <td className="py-2 px-3 font-bold text-[var(--text-primary)]">
                        <div className="flex items-center gap-1.5">
                          {canJumpTicker ? (
                            <button
                              type="button"
                              onClick={() => onNavigateToAnalytics?.(item.ticker)}
                              className="text-sky-700 dark:text-sky-300 hover:underline cursor-pointer font-bold"
                              title={`打开 ${item.ticker} 的个股分析`}
                            >
                              {item.ticker}
                            </button>
                          ) : (
                            <span>{item.ticker}</span>
                          )}
                          {MARKET_ZH[item.market] && (
                            <span className="text-xs px-1 rounded bg-sky-100 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 font-sans font-normal">
                              {MARKET_ZH[item.market]}
                            </span>
                          )}
                        </div>
                        {affectedList.length > 1 && (
                          <div className="mt-1">
                            <button
                              type="button"
                              onClick={() => toggleExpandedBatch(item.item_id)}
                              className="text-xs font-sans font-normal text-sky-600 dark:text-sky-400 hover:underline cursor-pointer"
                            >
                              {isExpanded ? `收起（${affectedList.length} 只）` : `列出涉及的标的（${affectedList.length} 只）`}
                            </button>
                            {isExpanded && (
                              <div className="flex flex-wrap gap-1 mt-1 max-w-[200px]">
                                {affectedList.slice(0, 30).map((tk) => (
                                  <button
                                    key={tk}
                                    type="button"
                                    disabled={!onNavigateToAnalytics}
                                    onClick={() => onNavigateToAnalytics?.(tk)}
                                    className="px-1.5 py-0.2 rounded text-xs bg-[var(--surface-color)] border border-[var(--border-color)] text-sky-700 dark:text-sky-300 hover:border-sky-400 cursor-pointer"
                                  >
                                    {tk}
                                  </button>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                      </td>

                      <td className="py-2 px-3 font-sans text-xs">
                        <span className="px-2 py-0.5 rounded bg-[var(--surface-color)] border border-[var(--border-color)] text-[var(--text-secondary)] font-medium">
                          {dimensionNames[item.dimension] ?? item.dimension}
                        </span>
                      </td>

                      <td className="py-2 px-3 text-center font-sans">
                        <span className={`text-xs px-2 py-0.5 rounded font-bold border whitespace-nowrap ${issueType.cls}`}>
                          {issueType.label}
                        </span>
                      </td>

                      <td className="py-2 px-3 font-sans text-[var(--text-secondary)] max-w-xs">
                        <div className="font-semibold text-[var(--text-primary)]">{item.title}</div>
                        <div className="text-xs text-[var(--text-muted)] mt-0.5">{item.description}</div>
                      </td>

                      <td className="py-2 px-3 text-xs">
                        <div className="text-rose-600 dark:text-rose-400 font-bold">{item.current_value}</div>
                        <div className="text-[var(--text-muted)] text-xs mt-0.5">要求：{item.expected_standard}</div>
                      </td>

                      <td className="py-2 px-3 text-center font-sans">
                        <span
                          className={`text-xs px-2 py-0.5 rounded font-bold border ${
                            isVerified
                              ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                              : isIgnored
                              ? 'bg-[var(--surface-color)] text-[var(--text-muted)] border-[var(--border-color)]'
                              : 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                          }`}
                        >
                          {isVerified ? '已核验' : isIgnored ? '已忽略' : '待处置'}
                        </span>
                      </td>

                      <td className="py-2 px-3 text-center font-sans">
                        <div className="flex flex-wrap items-center justify-center gap-1.5">
                          {item.remediation_action === 'RECOLLECT' && (
                            <button
                              type="button"
                              disabled={isActioning}
                              onClick={() => onRemediate(item, 'RECOLLECT')}
                              className="px-2 py-0.5 text-xs font-bold rounded bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 hover:bg-indigo-100 dark:hover:bg-indigo-900/50 border border-indigo-200 dark:border-indigo-500/35 cursor-pointer transition-all"
                              title="提交一个采集任务，联网重新读取这类数据"
                            >
                              重新采集
                            </button>
                          )}

                          {item.remediation_action === 'ENQUEUE_REPLENISH' && (
                            <button
                              type="button"
                              disabled={isActioning}
                              onClick={() => onRemediate(item, 'ENQUEUE_REPLENISH')}
                              className="px-2 py-0.5 text-xs font-bold rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 hover:bg-sky-100 dark:hover:bg-sky-900/50 border border-sky-200 dark:border-sky-500/35 cursor-pointer transition-all"
                            >
                              移入补数队列
                            </button>
                          )}

                          {!isVerified && (
                            <button
                              type="button"
                              disabled={isActioning}
                              onClick={() => onRemediate(item, 'MARK_VERIFIED')}
                              className="px-2 py-0.5 text-xs font-bold rounded bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 border border-emerald-200 dark:border-emerald-500/35 cursor-pointer transition-all"
                            >
                              标为已核验
                            </button>
                          )}

                          {!isIgnored && (
                            <button
                              type="button"
                              disabled={isActioning}
                              onClick={() => onRemediate(item, 'IGNORE')}
                              className="px-2 py-0.5 text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-slate-800 rounded cursor-pointer transition-all"
                            >
                              忽略
                            </button>
                          )}

                          {isRemediated && (
                            <button
                              type="button"
                              disabled={isActioning}
                              onClick={() => onRemediate(item, 'RESET')}
                              className="px-2 py-0.5 text-xs font-bold rounded bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 hover:bg-amber-100 border border-amber-200 dark:border-amber-500/35 cursor-pointer transition-all"
                              title="撤销处置，恢复为待处置"
                            >
                              撤回
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {filteredAnomalies.length > MAX_ANOMALY_ROWS && (
              <div className="px-3 py-2 text-xs text-[var(--text-muted)] border-t border-[var(--border-color)]">
                共 {filteredAnomalies.length} 项，这里列出前 {MAX_ANOMALY_ROWS} 项；用上方的筛选或搜索缩小范围。
              </div>
            )}
          </div>
        )}
      </div>
    </>
  )
}
