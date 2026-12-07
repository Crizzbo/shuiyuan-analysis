import type { CompanyAnalysisData, CompanyKnowledgeContext } from '../../types/api'

// 档案缺某项时如实写明未覆盖，不代写结论（此前会补上“供应商深度绑定、健康可控”等未经核实的判断）。
const NOT_COVERED_ZH = '公司深度档案暂未覆盖此项'

interface MoatAndSupplyChainCardProps {
  aiQual: CompanyAnalysisData['ai_qualitative_analysis'] | null | undefined
  knowledgeContext?: CompanyKnowledgeContext | null
  onOpenKnowledge?: (target?: { query?: string; category?: string; docPath?: string }) => void
}

export function MoatAndSupplyChainCard({
  aiQual,
  knowledgeContext,
  onOpenKnowledge,
}: MoatAndSupplyChainCardProps) {
  const upSup = aiQual?.supply_chain_analysis?.upstream_suppliers
  const downCust = aiQual?.supply_chain_analysis?.downstream_customers
  const catalysts: string[] = Array.isArray(aiQual?.catalysts) ? aiQual.catalysts : []
  const killRisks: string[] = Array.isArray(aiQual?.kill_switch_risks) ? aiQual.kill_switch_risks : []
  const finDeep = aiQual?.financial_statement_deep_dive
  const basisNotice = aiQual?.basis_notice
  const sourceNotice = aiQual?.source_notice

  return (
    <div id="sec-moat" className="scroll-mt-16 grid grid-cols-1 xl:grid-cols-12 gap-5">
      {sourceNotice?.text && (
        <div className="xl:col-span-12 text-xs leading-relaxed px-4 py-2.5 rounded-xl border border-amber-300/70 dark:border-amber-600/50 bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-200">
          <span className="font-bold mr-1.5">资料来源提示</span>
          {sourceNotice.text}
        </div>
      )}
      {basisNotice?.text && (
        <div className="xl:col-span-12 text-xs leading-relaxed px-4 py-2.5 rounded-xl border border-amber-300/70 dark:border-amber-600/50 bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-200">
          <span className="font-bold mr-1.5">撰写口径提示</span>
          {basisNotice.text}
        </div>
      )}
      {/* 左侧 7 列：商业模式、营收拆解、竞争格局与五大护城河 */}
      <div className="xl:col-span-7 ice-panel rounded-2xl p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-sky-200/60 dark:border-sky-800/50">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-sky-500" />
            <h3 className="text-sm font-bold text-[var(--text-primary)]">
              公司商业模式、营收结构与五大护城河壁垒
            </h3>
          </div>
          {onOpenKnowledge && (knowledgeContext?.business_models?.length || knowledgeContext?.key_metrics?.length) ? (
            <div className="flex flex-wrap items-center gap-1.5">
              {knowledgeContext?.business_models?.map((bm) => (
                <button
                  key={bm.bm_id}
                  type="button"
                  onClick={() =>
                    onOpenKnowledge({
                      category: 'business_model',
                      docPath: bm.doc_path || bm.id,
                    })
                  }
                  className="text-[10px] px-2 py-0.5 rounded-full bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 hover:bg-sky-100 font-semibold cursor-pointer transition-colors"
                >
                  🧩 模式: {bm.name}
                </button>
              ))}
              {knowledgeContext?.key_metrics?.slice(0, 3).map((km) => (
                <button
                  key={km.metric_id}
                  type="button"
                  title={`${km.definition}${km.comparability_notes ? ` | ${km.comparability_notes}` : ''}`}
                  onClick={() =>
                    onOpenKnowledge({
                      category: 'metric',
                      query: km.metric_id,
                    })
                  }
                  className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 hover:bg-emerald-100 font-mono cursor-pointer transition-colors"
                >
                  📐 {km.name}
                </button>
              ))}
            </div>
          ) : null}
        </div>

        {/* 核心商业模式 + 营收拆解 */}
        <div className="space-y-2.5">
          <div>
            <div className="text-xs font-semibold text-[var(--text-secondary)] mb-1">盈利模式与业务架构</div>
            <div className="text-xs text-[var(--text-secondary)] leading-relaxed bg-[var(--bg-card)] p-3.5 rounded-lg border border-[var(--border-color)]/60">
              {aiQual?.business_model || <span className="text-[var(--text-muted)]">{NOT_COVERED_ZH}</span>}
            </div>
          </div>

          {aiQual?.revenue_mix && (
            <div>
              <div className="text-xs font-semibold text-[var(--text-secondary)] mb-1">业务线与营收结构拆分</div>
              <div className="text-xs text-[var(--text-secondary)] leading-relaxed bg-[var(--bg-card)] p-3.5 rounded-lg border border-[var(--border-color)]/60">
                {aiQual.revenue_mix}
              </div>
            </div>
          )}

          {(aiQual?.market_share_and_crn || aiQual?.tam_and_cagr || aiQual?.winner_factor) && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
              {aiQual?.market_share_and_crn && (
                <div className="bg-[var(--bg-card)] rounded-lg p-3 border border-[var(--border-color)]/50 text-xs">
                  <div className="font-semibold text-[var(--text-primary)]">市场份额与竞争格局</div>
                  <div className="text-[11px] text-[var(--text-muted)] mt-1 leading-relaxed">
                    {aiQual.market_share_and_crn}
                  </div>
                </div>
              )}
              {aiQual?.tam_and_cagr && (
                <div className="bg-[var(--bg-card)] rounded-lg p-3 border border-[var(--border-color)]/50 text-xs">
                  <div className="font-semibold text-[var(--text-primary)]">赛道空间 (TAM / CAGR)</div>
                  <div className="text-[11px] text-[var(--text-muted)] mt-1 leading-relaxed">
                    {aiQual.tam_and_cagr}
                  </div>
                </div>
              )}
              {aiQual?.winner_factor && (
                <div className="bg-[var(--bg-card)] rounded-lg p-3 border border-[var(--border-color)]/50 text-xs">
                  <div className="font-semibold text-sky-700 dark:text-sky-300">产业终局胜负手</div>
                  <div className="text-[11px] text-[var(--text-muted)] mt-1 leading-relaxed">
                    {aiQual.winner_factor}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* 五大护城河支柱 */}
        {aiQual?.moat_analysis && (
          <div className="space-y-2 pt-1">
            <div className="text-xs font-semibold text-[var(--text-secondary)]">五大护城河关键支柱</div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {[
                ['网络效应', aiQual.moat_analysis.network_effects],
                ['客户转换成本', aiQual.moat_analysis.switching_costs],
                ['规模与成本优势', aiQual.moat_analysis.cost_advantage_and_scale],
                ['无形资产与专利', aiQual.moat_analysis.intangible_assets],
                ['再投资效率与资本回报', aiQual.moat_analysis.reinvestment_efficiency],
              ]
                .filter(([, text]) => Boolean(text))
                .map(([label, text], idx) => (
                  <div
                    key={label}
                    className={`bg-[var(--bg-card)] rounded-lg p-3 border border-[var(--border-color)]/50 text-xs ${
                      idx === 4 ? 'md:col-span-2' : ''
                    }`}
                  >
                    <div className="font-semibold text-[var(--text-primary)]">{label}</div>
                    <div className="text-[11px] text-[var(--text-muted)] mt-1 leading-relaxed">{text}</div>
                  </div>
                ))}
            </div>
          </div>
        )}
      </div>

      {/* 右侧 5 列：企业级上下游供应链全息 + 财报质地与 Kill Switch */}
      <div className="xl:col-span-5 ice-panel rounded-2xl p-5 shadow-xs space-y-3.5">
        <div className="flex items-center gap-2 pb-3 border-b border-sky-200/60 dark:border-sky-800/50">
          <span className="w-2 h-2 rounded-full bg-rose-500" />
          <h3 className="text-sm font-bold text-[var(--text-primary)]">
            企业级供应链集中度与核心催化 / Kill Switch
          </h3>
        </div>

        {/* 上游供应端穿透 */}
        <div className="bg-[var(--bg-card)] p-3.5 rounded-lg border border-[var(--border-color)]/60 space-y-2 text-xs">
          <div className="font-bold text-[var(--text-primary)] flex items-center justify-between">
            <span>上游核心供应商与卡脖子风险</span>
            <span className="text-[10px] text-rose-600 dark:text-rose-400 font-mono">供给约束</span>
          </div>
          <div className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
            {upSup?.core_suppliers || <span className="text-[var(--text-muted)]">{NOT_COVERED_ZH}</span>}
          </div>
          {upSup?.supplier_concentration && (
            <div className="text-[11px] text-[var(--text-muted)] pt-1 border-t border-[var(--border-color)]/40">
              <span className="font-semibold text-[var(--text-secondary)]">集中度：</span>
              {upSup.supplier_concentration}
            </div>
          )}
          {upSup?.supply_chain_risks && (
            <div className="text-[11px] text-rose-700/90 dark:text-rose-300/90">
              <span className="font-semibold">风险暴露：</span>
              {upSup.supply_chain_risks}
            </div>
          )}
        </div>

        {/* 下游客户端穿透 */}
        <div className="bg-[var(--bg-card)] p-3.5 rounded-lg border border-[var(--border-color)]/60 space-y-2 text-xs">
          <div className="font-bold text-[var(--text-primary)] flex items-center justify-between">
            <span>下游客户结构与集中度</span>
            <span className="text-[10px] text-sky-600 dark:text-sky-400 font-mono">议价与回款</span>
          </div>
          <div className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
            {downCust?.customer_structure || <span className="text-[var(--text-muted)]">{NOT_COVERED_ZH}</span>}
          </div>
          {downCust?.top5_customer_concentration && (
            <div className="text-[11px] text-[var(--text-muted)] pt-1 border-t border-[var(--border-color)]/40">
              <span className="font-semibold text-[var(--text-secondary)]">大客户依赖：</span>
              {downCust.top5_customer_concentration}
            </div>
          )}
          {downCust?.default_and_churn_risks && (
            <div className="text-[11px] text-amber-700/90 dark:text-amber-300/90">
              <span className="font-semibold">流失/信用风险：</span>
              {downCust.default_and_churn_risks}
            </div>
          )}
        </div>

        {/* 财报质地结论 */}
        {finDeep && (
          <div className="bg-[var(--bg-card)] p-3.5 rounded-lg border border-[var(--border-color)]/60 space-y-1 text-[11px] text-[var(--text-secondary)]">
            <div className="font-bold text-xs text-[var(--text-primary)] mb-1">财报内生质地与库存周期定位</div>
            {finDeep.profitability_quality && <div>• 盈利质量：{finDeep.profitability_quality}</div>}
            {finDeep.net_cash_status && <div>• 资产负债：{finDeep.net_cash_status}</div>}
            {finDeep.inventory_cycle_position && <div>• 库存周期：{finDeep.inventory_cycle_position}</div>}
          </div>
        )}

        {/* 核心催化 vs Kill Switch */}
        {(catalysts.length > 0 || killRisks.length > 0) && (
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-1 gap-2.5 text-[11px]">
            {catalysts.length > 0 && (
              <div className="p-3 rounded-lg bg-emerald-50/50 dark:bg-emerald-950/25 border border-emerald-200/60 dark:border-emerald-800/50 space-y-1">
                <div className="font-bold text-emerald-700 dark:text-emerald-300">🚀 正向核心催化剂</div>
                <ul className="space-y-1 list-disc pl-4 text-[var(--text-secondary)]">
                  {catalysts.slice(0, 3).map((c, i) => (
                    <li key={i}>{c}</li>
                  ))}
                </ul>
              </div>
            )}
            {killRisks.length > 0 && (
              <div className="p-3 rounded-lg bg-rose-50/50 dark:bg-rose-950/25 border border-rose-200/60 dark:border-rose-800/50 space-y-1">
                <div className="font-bold text-rose-700 dark:text-rose-300">🛑 逻辑证伪 Kill Switch 风险</div>
                <ul className="space-y-1 list-disc pl-4 text-[var(--text-secondary)]">
                  {killRisks.slice(0, 3).map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
