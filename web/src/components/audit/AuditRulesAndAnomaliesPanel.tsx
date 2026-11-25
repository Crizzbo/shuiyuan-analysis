import type { AuditRuleResult, DataAnomalyItem } from '../../types/api'
import { CheckIcon, DatabaseIcon, LayersIcon } from '../common'
import { AUDIT_DIM_META } from './auditMeta'

interface AuditRulesAndAnomaliesPanelProps {
  selectedDimension: string
  selectedIssueType: string
  searchQuery: string
  actionLoadingId: string | null
  displayedRules: AuditRuleResult[]
  filteredAnomalies: DataAnomalyItem[]
  onSelectIssueType: (issueType: string) => void
  onSearchQueryChange: (q: string) => void
  onRemediate: (item: DataAnomalyItem, action: 'ENQUEUE_REPLENISH' | 'MARK_VERIFIED' | 'IGNORE') => void
}

export function AuditRulesAndAnomaliesPanel({
  selectedDimension,
  selectedIssueType,
  searchQuery,
  actionLoadingId,
  displayedRules,
  filteredAnomalies,
  onSelectIssueType,
  onSearchQueryChange,
  onRemediate,
}: AuditRulesAndAnomaliesPanelProps) {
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
              <span>数据合规与质检规则执行清单</span>
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-secondary)] font-mono">
                {displayedRules.length} 项规则
              </span>
            </h2>
            <p className="text-[11px] text-[var(--text-muted)] mt-0.5">
              涵盖会计恒等式勾稽、K线几何有效性、交易时段识别、传闻隔离熔断及 SHA-256 密码学链条。
            </p>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[11px] text-[var(--text-muted)]">当前维度:</span>
            <span className="text-xs font-bold font-mono text-sky-700 dark:text-sky-300 bg-sky-50 dark:bg-sky-950/50 px-2.5 py-1 rounded-lg border border-sky-200 dark:border-sky-500/35">
              {selectedDimension === 'ALL' ? '全部 6 个数据分类' : AUDIT_DIM_META[selectedDimension]?.label}
            </span>
          </div>
        </div>

        <div className="overflow-x-auto rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)]">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-color)] bg-sky-50/70 dark:bg-sky-950/40 text-[11px] text-[var(--text-secondary)] font-bold">
                <th className="py-2.5 px-3">规则 ID</th>
                <th className="py-2.5 px-3">规则名称</th>
                <th className="py-2.5 px-3">所属分类</th>
                <th className="py-2.5 px-3">判定标准与约束</th>
                <th className="py-2.5 px-3 text-center">状态</th>
                <th className="py-2.5 px-3 text-right">查验样本</th>
                <th className="py-2.5 px-3 text-right">通过率</th>
                <th className="py-2.5 px-3">核验明细描述</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-color)]/50">
              {displayedRules.map((rule) => {
                const isPass = rule.status === 'PASS'
                const isWarn = rule.status === 'WARNING'
                return (
                  <tr key={rule.rule_id} className="hover:bg-sky-50/40 dark:hover:bg-sky-900/20 transition-colors">
                    <td className="py-2 px-3 font-mono font-bold text-[var(--text-primary)]">{rule.rule_id}</td>
                    <td className="py-2 px-3 font-semibold text-[var(--text-primary)]">{rule.name_zh}</td>
                    <td className="py-2 px-3 text-[11px] font-sans">
                      <span className="px-2 py-0.5 rounded bg-[var(--surface-color)] border border-[var(--border-color)] text-[var(--text-secondary)] font-medium">
                        {AUDIT_DIM_META[rule.dimension]?.label || rule.dimension}
                      </span>
                    </td>
                    <td className="py-2 px-3 font-mono text-[11px] text-[var(--text-secondary)]">{rule.standard}</td>
                    <td className="py-2 px-3 text-center">
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded font-bold border ${
                          isPass
                            ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                            : isWarn
                            ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                            : 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
                        }`}
                      >
                        {isPass ? 'PASS 通过' : isWarn ? 'WARN 预警' : 'FAIL 阻断'}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-right font-mono text-[var(--text-secondary)]">
                      {rule.checked_count.toLocaleString()}
                    </td>
                    <td className="py-2 px-3 text-right font-mono font-bold text-[var(--text-primary)]">
                      <span className={rule.pass_rate_pct >= 90 ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'}>
                        {rule.pass_rate_pct}%
                      </span>
                    </td>
                    <td className="py-2 px-3 text-[11px] text-[var(--text-muted)] max-w-xs truncate" title={rule.details}>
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
              <span>数据错乱与不全检视及业务处置工作台</span>
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-500/35 font-mono font-bold">
                发现 {filteredAnomalies.length} 项异动
              </span>
            </h2>
            <p className="text-[11px] text-[var(--text-muted)] mt-0.5">
              可直接在表格右侧执行「移入补数队列」、「标记人工核验」或「忽略」，状态将实时持久化入底账。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="flex items-center gap-1 bg-[var(--bg-card)] border border-[var(--border-color)] rounded-lg p-0.5">
              {(['ALL', 'CORRUPT', 'INCOMPLETE', 'STALE', 'UNBALANCED'] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => onSelectIssueType(t)}
                  className={`px-2 py-1 rounded text-[10px] font-bold cursor-pointer transition-all ${
                    selectedIssueType === t
                      ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                      : 'text-[var(--text-secondary)] hover:bg-sky-50/70 dark:hover:bg-sky-900/30'
                  }`}
                >
                  {t === 'ALL' && '全部问题'}
                  {t === 'CORRUPT' && '数据错乱'}
                  {t === 'INCOMPLETE' && '字段不全'}
                  {t === 'STALE' && '时效超期'}
                  {t === 'UNBALANCED' && '勾稽不平'}
                </button>
              ))}
            </div>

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
            <span>当前所选筛选条件下无任何错乱或不全数据，各项质量指标完全合规！</span>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)]">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-[var(--border-color)] bg-sky-50/70 dark:bg-sky-950/40 text-[11px] text-[var(--text-secondary)] font-bold">
                  <th className="py-2.5 px-3">标的代码 / 市场</th>
                  <th className="py-2.5 px-3">所属数据分类</th>
                  <th className="py-2.5 px-3 text-center">问题类型</th>
                  <th className="py-2.5 px-3">质检诊断描述</th>
                  <th className="py-2.5 px-3">实测值 vs 合规要求</th>
                  <th className="py-2.5 px-3 text-center">处置状态</th>
                  <th className="py-2.5 px-3 text-center">前台业务操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)]/50 font-mono">
                {filteredAnomalies.slice(0, 50).map((item) => {
                  const isActioning = actionLoadingId === item.item_id
                  const isCorrupt = item.issue_type === 'CORRUPT' || item.issue_type === 'UNBALANCED'
                  const isVerified = item.status === 'VERIFIED' || item.status === 'RESOLVED'
                  const isIgnored = item.status === 'IGNORED'

                  return (
                    <tr key={item.item_id} className="hover:bg-sky-50/40 dark:hover:bg-sky-900/20 transition-colors">
                      <td className="py-2 px-3 font-bold text-[var(--text-primary)]">
                        <div className="flex items-center gap-1.5">
                          <span>{item.ticker}</span>
                          <span className="text-[9px] px-1 py-0.2 rounded bg-sky-100 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 font-sans">
                            {item.market}
                          </span>
                        </div>
                      </td>

                      <td className="py-2 px-3 font-sans text-[11px]">
                        <span className="px-2 py-0.5 rounded bg-[var(--surface-color)] border border-[var(--border-color)] text-[var(--text-secondary)] font-medium">
                          {AUDIT_DIM_META[item.dimension]?.label || item.dimension}
                        </span>
                      </td>

                      <td className="py-2 px-3 text-center font-sans">
                        <span
                          className={`text-[10px] px-2 py-0.5 rounded font-bold border ${
                            isCorrupt
                              ? 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
                              : item.issue_type === 'STALE'
                              ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                              : 'bg-blue-50 dark:bg-sky-950/50 text-blue-700 dark:text-sky-300 border-blue-200 dark:border-sky-500/35'
                          }`}
                        >
                          {item.issue_type === 'CORRUPT' && '数据错乱'}
                          {item.issue_type === 'INCOMPLETE' && '字段不全'}
                          {item.issue_type === 'STALE' && '时效超期'}
                          {item.issue_type === 'UNBALANCED' && '勾稽不平'}
                          {item.issue_type === 'QUARANTINED' && '传闻隔离'}
                        </span>
                      </td>

                      <td className="py-2 px-3 font-sans text-[var(--text-secondary)] max-w-xs">
                        <div className="font-semibold text-[var(--text-primary)]">{item.title}</div>
                        <div className="text-[11px] text-[var(--text-muted)] mt-0.5">{item.description}</div>
                      </td>

                      <td className="py-2 px-3 text-[11px]">
                        <div className="text-rose-600 dark:text-rose-400 font-bold">{item.current_value}</div>
                        <div className="text-[var(--text-muted)] text-[10px] mt-0.5">标准: {item.expected_standard}</div>
                      </td>

                      <td className="py-2 px-3 text-center font-sans">
                        <span
                          className={`text-[10px] px-2 py-0.5 rounded font-bold border ${
                            isVerified
                              ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                              : isIgnored
                              ? 'bg-[var(--surface-color)] text-[var(--text-muted)] border-[var(--border-color)]'
                              : 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                          }`}
                        >
                          {isVerified ? '已人工核验' : isIgnored ? '已忽略' : '待处置'}
                        </span>
                      </td>

                      <td className="py-2 px-3 text-center font-sans">
                        <div className="flex items-center justify-center gap-1.5">
                          {item.remediation_action === 'ENQUEUE_REPLENISH' && (
                            <button
                              type="button"
                              disabled={isActioning}
                              onClick={() => onRemediate(item, 'ENQUEUE_REPLENISH')}
                              className="px-2 py-0.5 text-[10px] font-bold rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 hover:bg-sky-100 dark:hover:bg-sky-900/50 border border-sky-200 dark:border-sky-500/35 cursor-pointer transition-all"
                            >
                              移入补数队列
                            </button>
                          )}

                          <button
                            type="button"
                            disabled={isActioning}
                            onClick={() => onRemediate(item, 'MARK_VERIFIED')}
                            className="px-2 py-0.5 text-[10px] font-bold rounded bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 border border-emerald-200 dark:border-emerald-500/35 cursor-pointer transition-all"
                          >
                            标为已核验
                          </button>

                          <button
                            type="button"
                            disabled={isActioning}
                            onClick={() => onRemediate(item, 'IGNORE')}
                            className="px-2 py-0.5 text-[10px] text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-slate-800 rounded cursor-pointer transition-all"
                          >
                            忽略
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  )
}
