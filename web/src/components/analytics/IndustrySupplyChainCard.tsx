import type { CompanyKnowledgeContext, KnowledgeOpenTarget } from '../../types/api'
import type { CompanyAnalysisData, IndustryPeerItem } from '../../types/analytics'
import { trendText } from '../../utils/marketTone'
import { formatMoney, formatMultiple, formatNumber, formatPct } from '../../utils/format'

interface IndustrySupplyChainCardProps {
  ticker: string
  indProf?: CompanyAnalysisData['industry_profile'] | null
  peers?: IndustryPeerItem[]
  knowledgeContext?: CompanyKnowledgeContext | null
  isNonCorporate?: boolean
  onSelectTicker?: (ticker: string) => void
  onOpenKnowledge?: (target?: KnowledgeOpenTarget) => void
}

function PeerStageBadge({ stage }: { stage?: string | null }) {
  if (stage === 'PIVOT_READY') {
    return (
      <span className="text-xs px-1.5 py-0.2 rounded bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 font-semibold">
        枢轴就绪
      </span>
    )
  }
  if (stage === 'WATCHLIST') {
    return (
      <span className="text-xs px-1.5 py-0.2 rounded bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800 font-semibold">
        二阶段观察
      </span>
    )
  }
  return <span className="text-xs text-[var(--text-muted)]">常态跟踪</span>
}

export function IndustrySupplyChainCard({
  ticker,
  indProf,
  peers = [],
  knowledgeContext,
  isNonCorporate,
  onSelectTicker,
  onOpenKnowledge,
}: IndustrySupplyChainCardProps) {
  if (!indProf || isNonCorporate) return null

  const eco = indProf.economic_structure
  const sc = indProf.supply_chain_dynamics
  const guard = indProf.financial_guardrails
  const forensic = indProf.forensic_audit_rules
  const scenarios = indProf.causal_scenarios
  const vsInd = indProf.company_vs_industry
  const macroLinks = knowledgeContext?.macro_links || []

  return (
    <div id="sec-industry" className="scroll-mt-16 ice-panel rounded-2xl p-5 shadow-xs space-y-4">
      {/* 顶栏：三层产业归属与 OECD 宏观部门 */}
      <div className="flex flex-wrap items-start justify-between gap-3 pb-3 border-b border-sky-200/60 dark:border-sky-800/50">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-indigo-500" />
            <h3 className="text-sm font-bold text-[var(--text-primary)]">
              产业图谱、供应链结构与行业经济基准
            </h3>
            <span className="text-xs px-2 py-0.5 rounded-full bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 font-semibold">
              {indProf.sector_name_zh} · {indProf.industry_name_zh}
            </span>
            {indProf.sec_sic && (
              <span className="text-xs px-2 py-0.5 rounded-full bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-mono">
                SEC SIC {indProf.sec_sic}{indProf.sec_sic_desc ? ` · ${indProf.sec_sic_desc}` : ''}
              </span>
            )}
            {indProf.macro_sector_name_zh && (
              <span className="text-xs px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-[var(--text-secondary)] border border-[var(--border-color)]">
                OECD: {indProf.macro_sector_name_zh}
              </span>
            )}
          </div>
          <p className="text-xs text-[var(--text-secondary)] leading-relaxed max-w-4xl">
            {indProf.description}
          </p>
        </div>

        {onOpenKnowledge && knowledgeContext?.industry_doc && (
          <button
            type="button"
            onClick={() =>
              onOpenKnowledge({ category: 'industry', itemId: knowledgeContext.industry_doc?.id })
            }
            className="text-xs px-3 py-1.5 rounded-lg bg-indigo-50 dark:bg-indigo-950/60 hover:bg-indigo-100 dark:hover:bg-indigo-900/70 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 font-semibold cursor-pointer transition-colors shrink-0"
          >
            📚 打开 {indProf.industry_name_zh} 知识库深研
          </button>
        )}
      </div>

      {/* 核心三列：供应链定位 · 经济结构与质地对标 · 行业催化与法证排雷 */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* 1. 行业上下游结构与定价权 */}
        <div className="bg-[var(--bg-card)] rounded-xl p-4 border border-[var(--border-color)]/70 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-[var(--text-primary)]">🔗 产业链上下游与议价裁决</span>
            {eco && !eco.gross_margin_not_applicable_zh && (
              <span className="text-xs font-mono px-1.5 py-0.5 rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800">
                Hall 加价率 {formatMultiple(eco.typical_markup_ratio, { digits: 2 })}（经验值）
              </span>
            )}
          </div>

          <div className="space-y-1">
            <div className="text-xs font-semibold text-[var(--text-muted)]">上游核心瓶颈与供给约束</div>
            <ul className="space-y-1 text-xs text-[var(--text-secondary)] leading-relaxed list-disc pl-4">
              {(sc?.upstream_bottlenecks?.length ? sc.upstream_bottlenecks : indProf.moat_types).slice(0, 3).map((item, i) => (
                <li key={i}>{item}</li>
              ))}
            </ul>
          </div>

          {sc?.downstream_profile && (
            <div className="pt-2 border-t border-[var(--border-color)]/40 space-y-1">
              <div className="text-xs font-semibold text-[var(--text-muted)]">下游需求客群画像</div>
              <div className="text-xs text-[var(--text-secondary)] leading-relaxed">{sc.downstream_profile}</div>
            </div>
          )}

          {sc?.pricing_power_verdict && (
            <div className="pt-2 border-t border-[var(--border-color)]/40 space-y-1">
              <div className="text-xs font-semibold text-indigo-700 dark:text-indigo-300">定价权与成本顺价逻辑</div>
              <div className="text-xs text-[var(--text-secondary)] leading-relaxed">{sc.pricing_power_verdict}</div>
            </div>
          )}
        </div>

        {/* 2. 行业经济结构基准 vs 个股真实质地 + 法证红线 */}
        <div className="bg-[var(--bg-card)] rounded-xl p-4 border border-[var(--border-color)]/70 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-[var(--text-primary)]">⚖️ 行业经济结构与质地对标</span>
            {eco && (
              <span className="text-xs font-mono text-[var(--text-muted)]">
                资本开支: {eco.capex_intensity}
              </span>
            )}
          </div>

          {eco && (
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div className="p-2 rounded-lg bg-slate-50/70 dark:bg-slate-900/50 border border-[var(--border-color)]/50">
                {eco.gross_margin_not_applicable_zh ? (
                  <>
                    <div className="text-xs text-[var(--text-muted)]">行业毛利率</div>
                    <div className="font-semibold text-[var(--text-primary)] mt-0.5">本行业不比毛利率</div>
                    <div className="text-xs text-[var(--text-muted)] mt-0.5 leading-snug">{eco.gross_margin_not_applicable_zh}</div>
                  </>
                ) : (
                  <>
                    <div className="text-xs text-[var(--text-muted)]">行业常态毛利率区间（仅供参考）</div>
                    <div className="font-mono font-bold text-[var(--text-primary)] mt-0.5">
                      {eco.typical_gross_margin_range_pct[0]}% ~ {eco.typical_gross_margin_range_pct[1]}%
                    </div>
                    {vsInd?.gross_margin_range_basis_zh && (
                      <div className="text-xs text-[var(--text-muted)] mt-0.5 leading-snug">{vsInd.gross_margin_range_basis_zh}</div>
                    )}
                  </>
                )}
              </div>
              <div className="p-2 rounded-lg bg-slate-50/70 dark:bg-slate-900/50 border border-[var(--border-color)]/50">
                <div className="text-xs text-[var(--text-muted)]">经营杠杆属性</div>
                <div className="font-semibold text-[var(--text-primary)] mt-0.5">
                  {eco.operating_leverage_exposure}
                </div>
              </div>
            </div>
          )}

          {vsInd && (vsInd.gross_margin_verdict || vsInd.dio_verdict) && (
            <div className="p-2.5 rounded-lg bg-sky-50/60 dark:bg-sky-950/30 border border-sky-200/70 dark:border-sky-800/50 space-y-1 text-xs">
              <div className="font-bold text-sky-800 dark:text-sky-300">[{ticker}] 财报指标 vs 行业基准</div>
              {vsInd.gross_margin_verdict && (
                <div className="text-[var(--text-secondary)]">• 毛利率：{vsInd.gross_margin_verdict}</div>
              )}
              {vsInd.dio_verdict && (
                <div className="text-[var(--text-secondary)]">
                  • 存货周转：{vsInd.dio_verdict}
                  {vsInd.dio_benchmark_basis_zh && (
                    <span className="text-[var(--text-muted)]">（行业线来源：{vsInd.dio_benchmark_basis_zh}）</span>
                  )}
                </div>
              )}
            </div>
          )}

          {vsInd?.peer_comparison && vsInd.peer_comparison.rows.length > 0 && (
            <div className="p-2.5 rounded-lg bg-slate-50/70 dark:bg-slate-900/50 border border-[var(--border-color)]/50 space-y-1.5 text-xs">
              <div className="font-bold text-[var(--text-primary)]">
                [{ticker}] 与同行中位数比较
                {vsInd.peer_comparison.company_fiscal_year ? `（${vsInd.peer_comparison.company_fiscal_year} 财年）` : ''}
              </div>
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-[var(--text-muted)]">
                    <th className="text-left font-normal py-0.5">指标</th>
                    <th className="text-right font-normal py-0.5">本公司</th>
                    <th className="text-right font-normal py-0.5">同行中位数</th>
                    <th className="text-right font-normal py-0.5">高低</th>
                  </tr>
                </thead>
                <tbody>
                  {vsInd.peer_comparison.rows.map(row => (
                    <tr key={row.key} className="border-t border-[var(--border-color)]/40">
                      <td className="py-0.5 text-[var(--text-secondary)]">{row.label_zh}</td>
                      <td className="py-0.5 text-right font-mono text-[var(--text-primary)]">
                        {row.company == null ? '—' : `${formatNumber(row.company, { digits: 1 })}%`}
                      </td>
                      <td className="py-0.5 text-right font-mono text-[var(--text-primary)]">
                        {row.peer_median == null ? '—' : `${formatNumber(row.peer_median, { digits: 1 })}%`}
                      </td>
                      <td className="py-0.5 text-right text-[var(--text-secondary)]">
                        {row.position === 'ABOVE' ? '高于' : row.position === 'BELOW' ? '低于' : row.position === 'EQUAL' ? '持平' : '无法比较'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="text-[var(--text-muted)] leading-relaxed">
                {vsInd.peer_comparison.basis_zh}：{vsInd.peer_comparison.peer_tickers.join('、')}
              </div>
            </div>
          )}

          <div className="space-y-1 pt-1">
            <div className="text-xs font-semibold text-rose-700 dark:text-rose-300 flex items-center justify-between">
              <span>行业法证造假红线与核查重点</span>
              {guard && guard.dio_warning_days > 0 && (
                <span className="text-xs font-mono text-[var(--text-muted)]">
                  DIO红线 {formatNumber(guard.dio_warning_days, { digits: 0 })}天
                </span>
              )}
            </div>
            <ul className="space-y-1 text-xs text-[var(--text-secondary)] leading-relaxed list-disc pl-4">
              {(forensic?.red_flag_rules?.length ? forensic.red_flag_rules : indProf.accounting_focus).slice(0, 2).map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </div>
        </div>

        {/* 3. 核心跟踪变量、景气情景与宏观传导 */}
        <div className="bg-[var(--bg-card)] rounded-xl p-4 border border-[var(--border-color)]/70 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-[var(--text-primary)]">📡 行业景气催化与宏观传导</span>
            {indProf.causal_sensitivities?.valuation_route && (
              <span className="text-xs text-emerald-700 dark:text-emerald-300 font-medium truncate max-w-[170px]" title={indProf.causal_sensitivities.valuation_route}>
                估值路径匹配
              </span>
            )}
          </div>

          <div className="space-y-1">
            <div className="text-xs font-semibold text-[var(--text-muted)]">核心观测数据与高频指标</div>
            <ul className="space-y-1 text-xs text-[var(--text-secondary)] leading-relaxed list-disc pl-4">
              {(scenarios?.core_catalyst_dimensions?.length ? scenarios.core_catalyst_dimensions : indProf.key_drivers).slice(0, 3).map((d, i) => (
                <li key={i}>{d}</li>
              ))}
            </ul>
          </div>

          {(scenarios?.leading_bull_triggers?.[0] || indProf.causal_sensitivities?.leading_optimistic_trigger) && (
            <div className="p-2 rounded-lg bg-emerald-50/50 dark:bg-emerald-950/30 border border-emerald-200/60 dark:border-emerald-800/50 text-xs space-y-0.5">
              <div className="font-semibold text-emerald-700 dark:text-emerald-300">多头加速触发条件</div>
              <div className="text-[var(--text-secondary)] leading-relaxed">
                {scenarios?.leading_bull_triggers?.[0] || indProf.causal_sensitivities?.leading_optimistic_trigger}
              </div>
            </div>
          )}

          {(scenarios?.leading_bear_defenses?.[0] || indProf.causal_sensitivities?.leading_pessimistic_trigger) && (
            <div className="p-2 rounded-lg bg-rose-50/50 dark:bg-rose-950/30 border border-rose-200/60 dark:border-rose-800/50 text-xs space-y-0.5">
              <div className="font-semibold text-rose-700 dark:text-rose-300">行业下行防御触发条件</div>
              <div className="text-[var(--text-secondary)] leading-relaxed">
                {scenarios?.leading_bear_defenses?.[0] || indProf.causal_sensitivities?.leading_pessimistic_trigger}
              </div>
            </div>
          )}

          {macroLinks.length > 0 && (
            <div className="pt-1 border-t border-[var(--border-color)]/40 space-y-1">
              <div className="text-xs font-semibold text-[var(--text-muted)]">宏观因子传导链 (点击查详情)</div>
              <div className="flex flex-wrap gap-1.5">
                {macroLinks.slice(0, 4).map((mt, idx) => (
                  <button
                    key={`${mt.indicator}-${mt.affects}-${idx}`}
                    type="button"
                    onClick={() => onOpenKnowledge?.({ category: 'industry', itemId: knowledgeContext?.industry_doc?.id })}
                    className="text-xs px-2 py-0.5 rounded bg-amber-50/80 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800/70 hover:bg-amber-100 cursor-pointer transition-colors text-left"
                    title={`${mt.direction} · 用在${mt.used_in}`}
                  >
                    🌐 {mt.indicator} → {mt.affects}：{mt.explanation}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 同细分行业可比竞对横向矩阵 */}
      {peers.length > 0 && (
        <div className="pt-2 border-t border-[var(--border-color)]/50 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-bold text-[var(--text-primary)]">
              🏁 同细分行业可比竞对矩阵（点击一键切换深度研究）
            </span>
            <span className="text-xs text-[var(--text-muted)]">
              同归属「{indProf.industry_name_zh}」全市场筛选对比
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-8 gap-2">
            {peers.map((peer) => {
              const peerMarket = peer.currency === 'JPY' ? 'JP' : 'US'
              const chg = peer.change_percent
              return (
                <button
                  key={peer.ticker}
                  type="button"
                  onClick={() => onSelectTicker?.(peer.ticker)}
                  className="text-left p-2.5 rounded-xl bg-[var(--bg-card)] hover:bg-sky-50/80 dark:hover:bg-slate-800 border border-[var(--border-color)] hover:border-sky-400 transition-all cursor-pointer space-y-1"
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-xs font-bold font-mono text-sky-700 dark:text-sky-300">{peer.ticker}</span>
                    {peer.has_sec_filing && (
                      <span className="text-xs px-1 rounded bg-sky-100 dark:bg-sky-900/60 text-sky-700 dark:text-sky-300 font-mono">
                        SEC
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-[var(--text-muted)] truncate" title={peer.company_name}>
                    {peer.company_name}
                  </div>
                  <div className="flex items-baseline justify-between gap-1 font-mono text-xs">
                    <span className="font-semibold text-[var(--text-primary)]">
                      {formatMoney(peer.latest_price, peerMarket)}
                    </span>
                    {chg != null && (
                      <span className={`${trendText(chg)} text-xs`}>
                        {formatPct(chg, { digits: 1, signed: true })}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center justify-between gap-1 pt-0.5">
                    <PeerStageBadge stage={peer.sepa_stage} />
                    {peer.rs_rank != null && (
                      <span className="text-xs font-mono text-[var(--text-secondary)]">RS {formatNumber(peer.rs_rank, { digits: 0 })}</span>
                    )}
                  </div>
                </button>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
