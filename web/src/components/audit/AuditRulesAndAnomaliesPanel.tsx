import type { AuditRuleResult, DataAnomalyItem } from '../../types/api'
import { DatabaseIcon, LayersIcon } from '../common'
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
      <div className="ice-panel rounded-2xl p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-sky-100/80">
          <div>
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <span className="p-1 rounded bg-sky-50 text-sky-600">
                <DatabaseIcon className="w-4 h-4" />
              </span>
              <span>数据合规与质检规则执行清单</span>
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-mono">
                {displayedRules.length} 项规则
              </span>
            </h2>
            <p className="text-[11px] text-slate-500 mt-0.5">
              涵盖会计恒等式勾稽、K线几何有效性、交易时段识别、传闻隔离熔断及 SHA-256 密码学链条。
            </p>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[11px] text-slate-500">当前维度:</span>
            <span className="text-xs font-bold font-mono text-sky-700 bg-sky-50 px-2.5 py-1 rounded-lg border border-sky-200">
              {selectedDimension === 'ALL' ? '全部 6 个数据分类' : AUDIT_DIM_META[selectedDimension]?.label}
            </span>
          </div>
        </div>

        <div className="overflow-x-auto rounded-xl border border-sky-100 bg-white/95">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-sky-100 bg-sky-50/50 text-[11px] text-slate-500 font-bold">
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
            <tbody className="divide-y divide-sky-50">
              {displayedRules.map((rule) => {
                const isPass = rule.status === 'PASS'
                const isWarn = rule.status === 'WARNING'
                return (
                  <tr key={rule.rule_id} className="hover:bg-sky-50/40 transition-colors">
                    <td className="py-2 px-3 font-mono font-bold text-slate-900">{rule.rule_id}</td>
                    <td className="py-2 px-3 font-semibold text-slate-800">{rule.name_zh}</td>
                    <td className="py-2 px-3 text-[11px] font-sans">
                      <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-medium">
                        {AUDIT_DIM_META[rule.dimension]?.label || rule.dimension}
                      </span>
                    </td>
                    <td className="py-2 px-3 font-mono text-[11px] text-slate-600">{rule.standard}</td>
                    <td className="py-2 px-3 text-center">
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded font-bold ${
                          isPass
                            ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                            : isWarn
                            ? 'bg-amber-50 text-amber-700 border border-amber-200'
                            : 'bg-rose-50 text-rose-700 border border-rose-200'
                        }`}
                      >
                        {isPass ? 'PASS 通过' : isWarn ? 'WARN 预警' : 'FAIL 阻断'}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-right font-mono text-slate-700">
                      {rule.checked_count.toLocaleString()}
                    </td>
                    <td className="py-2 px-3 text-right font-mono font-bold text-slate-900">
                      <span className={rule.pass_rate_pct >= 90 ? 'text-emerald-600' : 'text-amber-600'}>
                        {rule.pass_rate_pct}%
                      </span>
                    </td>
                    <td className="py-2 px-3 text-[11px] text-slate-500 max-w-xs truncate" title={rule.details}>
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
      <div className="ice-panel rounded-2xl p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-sky-100/80">
          <div>
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <span className="p-1 rounded bg-amber-50 text-amber-600">
                <LayersIcon className="w-4 h-4" />
              </span>
              <span>数据错乱与不全检视及业务处置工作台</span>
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 font-mono font-bold">
                发现 {filteredAnomalies.length} 项异动
              </span>
            </h2>
            <p className="text-[11px] text-slate-500 mt-0.5">
              可直接在表格右侧执行「移入补数队列」、「标记人工核验」或「忽略」，状态将实时持久化入底账。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="flex items-center gap-1 bg-white/90 border border-slate-200 rounded-lg p-0.5">
              {(['ALL', 'CORRUPT', 'INCOMPLETE', 'STALE', 'UNBALANCED'] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => onSelectIssueType(t)}
                  className={`px-2 py-1 rounded text-[10px] font-bold cursor-pointer transition-all ${
                    selectedIssueType === t
                      ? 'bg-sky-600 text-white'
                      : 'text-slate-600 hover:bg-slate-100'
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
              className="px-2.5 py-1 text-xs rounded-lg border border-slate-200 bg-white placeholder-slate-400 focus:outline-none focus:border-sky-500 font-mono w-40"
            />
          </div>
        </div>

        {filteredAnomalies.length === 0 ? (
          <div className="p-8 text-center text-slate-400 text-xs bg-slate-50/50 rounded-xl border border-dashed border-slate-200">
            🎉 当前所选筛选条件下无任何错乱或不全数据，各项质量指标完全合规！
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-sky-100 bg-white/95">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-sky-100 bg-sky-50/50 text-[11px] text-slate-500 font-bold">
                  <th className="py-2.5 px-3">标的代码 / 市场</th>
                  <th className="py-2.5 px-3">所属数据分类</th>
                  <th className="py-2.5 px-3 text-center">问题类型</th>
                  <th className="py-2.5 px-3">质检诊断描述</th>
                  <th className="py-2.5 px-3">实测值 vs 合规要求</th>
                  <th className="py-2.5 px-3 text-center">处置状态</th>
                  <th className="py-2.5 px-3 text-center">前台业务操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-sky-50 font-mono">
                {filteredAnomalies.slice(0, 50).map((item) => {
                  const isActioning = actionLoadingId === item.item_id
                  const isCorrupt = item.issue_type === 'CORRUPT' || item.issue_type === 'UNBALANCED'
                  const isVerified = item.status === 'VERIFIED' || item.status === 'RESOLVED'
                  const isIgnored = item.status === 'IGNORED'

                  return (
                    <tr key={item.item_id} className="hover:bg-sky-50/40 transition-colors">
                      <td className="py-2 px-3 font-bold text-slate-900">
                        <div className="flex items-center gap-1.5">
                          <span>{item.ticker}</span>
                          <span className="text-[9px] px-1 py-0.2 rounded bg-sky-100 text-sky-700 font-sans">
                            {item.market}
                          </span>
                        </div>
                      </td>

                      <td className="py-2 px-3 font-sans text-[11px]">
                        <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-medium">
                          {AUDIT_DIM_META[item.dimension]?.label || item.dimension}
                        </span>
                      </td>

                      <td className="py-2 px-3 text-center font-sans">
                        <span
                          className={`text-[10px] px-2 py-0.5 rounded font-bold ${
                            isCorrupt
                              ? 'bg-rose-50 text-rose-700 border border-rose-200'
                              : item.issue_type === 'STALE'
                              ? 'bg-amber-50 text-amber-700 border border-amber-200'
                              : 'bg-blue-50 text-blue-700 border border-blue-200'
                          }`}
                        >
                          {item.issue_type === 'CORRUPT' && '数据错乱'}
                          {item.issue_type === 'INCOMPLETE' && '字段不全'}
                          {item.issue_type === 'STALE' && '时效超期'}
                          {item.issue_type === 'UNBALANCED' && '勾稽不平'}
                          {item.issue_type === 'QUARANTINED' && '传闻隔离'}
                        </span>
                      </td>

                      <td className="py-2 px-3 font-sans text-slate-700 max-w-xs">
                        <div className="font-semibold text-slate-900">{item.title}</div>
                        <div className="text-[11px] text-slate-500 mt-0.5">{item.description}</div>
                      </td>

                      <td className="py-2 px-3 text-[11px]">
                        <div className="text-rose-600 font-bold">{item.current_value}</div>
                        <div className="text-slate-400 text-[10px] mt-0.5">标准: {item.expected_standard}</div>
                      </td>

                      <td className="py-2 px-3 text-center font-sans">
                        <span
                          className={`text-[10px] px-2 py-0.5 rounded font-bold ${
                            isVerified
                              ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                              : isIgnored
                              ? 'bg-slate-100 text-slate-500'
                              : 'bg-amber-50 text-amber-700 border border-amber-200'
                          }`}
                        >
                          {isVerified ? '✅ 已人工核验' : isIgnored ? '⚪ 已忽略' : '⏳ 待处置'}
                        </span>
                      </td>

                      <td className="py-2 px-3 text-center font-sans">
                        <div className="flex items-center justify-center gap-1.5">
                          {item.remediation_action === 'ENQUEUE_REPLENISH' && (
                            <button
                              type="button"
                              disabled={isActioning}
                              onClick={() => onRemediate(item, 'ENQUEUE_REPLENISH')}
                              className="px-2 py-0.5 text-[10px] font-bold rounded bg-sky-50 text-sky-700 hover:bg-sky-100 border border-sky-200 cursor-pointer transition-all"
                            >
                              移入补数队列
                            </button>
                          )}

                          <button
                            type="button"
                            disabled={isActioning}
                            onClick={() => onRemediate(item, 'MARK_VERIFIED')}
                            className="px-2 py-0.5 text-[10px] font-bold rounded bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200 cursor-pointer transition-all"
                          >
                            标为已核验
                          </button>

                          <button
                            type="button"
                            disabled={isActioning}
                            onClick={() => onRemediate(item, 'IGNORE')}
                            className="px-2 py-0.5 text-[10px] text-slate-400 hover:text-slate-600 hover:bg-slate-100 rounded cursor-pointer transition-all"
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
