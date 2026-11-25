import type { FormEvent } from 'react'
import type { AutomatedValuationData, CompanyAnalysisData } from '../../types/api'
import { InfoCircleIcon, InfoTooltip, LightBulbIcon } from '../common'

interface DcfValuationCorridorCardProps {
  activeValuation: AutomatedValuationData | null | undefined
  analysis: CompanyAnalysisData
  curPrice: number
  sym: string
  customDiscountRate: number
  customTerminalGrowth: number
  customGrowthRates: string
  customBeta: number
  tuning: boolean
  showSensitivity: boolean
  setShowSensitivity: (show: boolean) => void
  setCustomDiscountRate: (v: number) => void
  setCustomTerminalGrowth: (v: number) => void
  setCustomGrowthRates: (v: string) => void
  setCustomBeta: (v: number) => void
  onApplySensitivity: (e: FormEvent) => void
  onResetSensitivity: () => void
}

export function DcfValuationCorridorCard({
  activeValuation,
  analysis,
  curPrice,
  sym,
  customDiscountRate,
  customTerminalGrowth,
  customGrowthRates,
  customBeta,
  tuning,
  showSensitivity,
  setShowSensitivity,
  setCustomDiscountRate,
  setCustomTerminalGrowth,
  setCustomGrowthRates,
  setCustomBeta,
  onApplySensitivity,
  onResetSensitivity,
}: DcfValuationCorridorCardProps) {
  const facts = activeValuation?.underlying_facts
  const corridor = activeValuation?.valuation_corridor
  const wacc = activeValuation?.capital_cost_wacc
  const ratios = activeValuation?.profitability_ratios
  const mos = corridor?.margin_of_safety_pct ?? 0

  if (!activeValuation || !corridor) {
    if (analysis?.asset_category === 'Broad_Or_Sector_ETF') {
      return (
        <div id="sec-dcf" className="ice-panel rounded-2xl border border-purple-200/80 dark:border-purple-500/35 bg-purple-50/70 dark:bg-purple-950/30 p-5 text-xs text-purple-900 dark:text-purple-100 space-y-2">
          <div className="flex items-center gap-2 font-bold text-sm text-purple-950 dark:text-purple-200">
            <LightBulbIcon className="w-4 h-4 shrink-0 text-purple-600 dark:text-purple-400" />
            <span>【多资产自适应说明】ETF 采用成分股聚合穿透估值模型</span>
          </div>
          <p className="leading-relaxed text-purple-800 dark:text-purple-200/90">
            标的 [{analysis.ticker}] 属于全球核心指数/行业主题 ETF 资产，其公允价值由底层成分股集合净值 (NAV) 与费率跟踪误差决定。单体企业多阶段自由现金流折现 (DCF) 模型已自适应切换至上方的《ETF 穿透深度分析》面板（包含前十大权重成分股穿透分布与宏观降息敏感度分析）。
          </p>
        </div>
      )
    }
    if (analysis?.asset_category === 'Gold_And_Commodity') {
      return (
        <div id="sec-dcf" className="ice-panel rounded-2xl border border-amber-200/80 dark:border-amber-500/35 bg-amber-50/70 dark:bg-amber-950/30 p-5 text-xs text-amber-900 dark:text-amber-100 space-y-2">
          <div className="flex items-center gap-2 font-bold text-sm text-amber-950 dark:text-amber-200">
            <LightBulbIcon className="w-4 h-4 shrink-0 text-amber-600 dark:text-amber-400" />
            <span>【多资产自适应说明】贵金属采用真实利率与实物储备定价模型</span>
          </div>
          <p className="leading-relaxed text-amber-800 dark:text-amber-200/90">
            标的 [{analysis.ticker}] 属于实物黄金/贵金属大宗商品资产，不适用企业自由现金流贴现。其公允区间由上方的《黄金与特级贵金属宏观穿透分析》承载（涵盖 10 年期 TIPS 真实利率负向弹性、全球金银比与伦敦金库实物交割标准）。
          </p>
        </div>
      )
    }
    if (analysis?.automated_valuation_issue) {
      return (
        <div id="sec-dcf" className="ice-block rounded-2xl p-4 text-xs text-[var(--text-muted)] space-y-1">
          <div className="font-semibold text-[var(--text-secondary)]">自动估值状态提示</div>
          <div>{analysis.automated_valuation_issue}</div>
        </div>
      )
    }
    return null
  }

  return (
    <div id="sec-dcf" className="ice-panel rounded-2xl p-5 space-y-5">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 pb-3 border-b border-[var(--border-color)]">
        <div>
          <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
            <span>多阶段 DCF 内在价值走廊与估值区间</span>
            <span className="text-[10px] px-2 py-0.5 rounded bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-slate-700 font-medium">
              官方财报数据代入
            </span>
          </h3>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            基于 SEC/JPX 官方三表现金流、WACC 资本成本折现率与 FRED 10Y 美债基准
          </p>
        </div>
        <span
          className={`text-xs px-3 py-1 rounded-full font-bold border font-mono ${
            mos >= 0
              ? 'bg-blue-50 dark:bg-sky-950/50 text-blue-700 dark:text-sky-300 border-blue-200 dark:border-sky-500/35'
              : 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
          }`}
        >
          {mos >= 0 ? `安全边际 +${mos.toFixed(1)}% (折价区间)` : `估值溢价 ${Math.abs(mos).toFixed(1)}% (溢价区间)`}
        </span>
      </div>

      {/* 顶层估值研判与投资逻辑 */}
      <div className="ice-block p-3.5 rounded-xl flex items-start gap-3 transition-all">
        <div className="p-1.5 rounded-lg bg-sky-50 dark:bg-sky-950/50 border border-sky-200/80 dark:border-sky-500/30 text-sky-700 dark:text-sky-300 shrink-0 mt-0.5">
          <InfoCircleIcon className="w-4 h-4" />
        </div>
        <div className="flex-1 space-y-1">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <div className="font-bold text-xs text-[var(--text-primary)]">
              估值研判与投资逻辑
            </div>
            <span className={`text-[10px] px-2 py-0.2 rounded-full font-mono font-bold ${
              mos >= 0
                ? 'bg-blue-50 dark:bg-sky-950/50 text-blue-600 dark:text-sky-300 border border-blue-200 dark:border-sky-500/35'
                : 'bg-rose-50 dark:bg-rose-950/50 text-rose-600 dark:text-rose-300 border border-rose-200 dark:border-rose-500/35'
            }`}>
              {mos >= 20
                ? '【估值研判：具备较高安全边际】'
                : mos >= 0
                ? '【估值研判：处于公允价值中枢区间】'
                : mos >= -30
                ? '【估值研判：估值温和偏高 · 缺乏安全边际】'
                : '【估值研判：现价处于历史高位溢价区间】'}
            </span>
          </div>
          <div className="text-xs text-[var(--text-secondary)] leading-relaxed">
            {corridor.valuation_verdict}
          </div>
        </div>
      </div>

      {/* 内在价值估值区间标尺 */}
      <div className="bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl p-4 space-y-3">
        <div className="flex items-center justify-between text-xs">
          <div className="flex items-center gap-2">
            <span className="font-bold text-[var(--text-primary)]">
              内在价值估值区间标尺 (Valuation Range)
            </span>
            <span className="text-[10px] text-[var(--text-muted)]">
              现价 vs 保守底价 / 中性公允 / 乐观靶心
            </span>
          </div>
          <span className={`px-2 py-0.5 rounded font-mono font-bold text-[11px] ${
            mos >= 0
              ? 'text-blue-700 dark:text-sky-300 bg-blue-50 dark:bg-sky-950/50 border border-blue-200 dark:border-sky-500/35'
              : 'text-rose-700 dark:text-rose-300 bg-rose-50 dark:bg-rose-950/50 border border-rose-200 dark:border-rose-500/35'
          }`}>
            {mos >= 0 ? `安全边际 +${mos.toFixed(1)}%` : `估值溢价 ${Math.abs(mos).toFixed(1)}%`}
          </span>
        </div>

        {/* 标尺轨道图 (自适应动态归一化刻度) */}
        {(() => {
          const pFloor = corridor.conservative_floor.value_per_share
          const pBase = corridor.base_fair_value.value_per_share
          const pOpt = corridor.optimistic_target.value_per_share
          const domainVals = [pFloor, pBase, pOpt, curPrice].filter(
            (v) => Number.isFinite(v) && v > 0,
          )
          const rawMin = domainVals.length > 0 ? Math.min(...domainVals) : 1
          const rawMax = domainVals.length > 0 ? Math.max(...domainVals) : 100
          const min = rawMin * 0.85
          const max = rawMax * 1.15
          const span = Math.max(1e-6, max - min)
          const clamp = (val: number) => Math.max(4, Math.min(96, ((val - min) / span) * 100))

          const curPos = curPrice > 0 ? clamp(curPrice) : 50
          const floorPos = clamp(pFloor)
          const basePos = clamp(pBase)
          const optPos = clamp(pOpt)

          const sortedMarkers = [
            { key: 'floor', pos: floorPos },
            { key: 'base', pos: basePos },
            { key: 'opt', pos: optPos },
          ].sort((a, b) => a.pos - b.pos)
          const rowEnds = [-100, -100, -100]
          const rowMap: Record<string, number> = {}
          for (const m of sortedMarkers) {
            let assigned = 2
            for (let r = 0; r < 3; r++) {
              if (m.pos - rowEnds[r] >= 20) {
                assigned = r
                rowEnds[r] = m.pos
                break
              }
            }
            if (assigned === 2) rowEnds[2] = m.pos
            rowMap[m.key] = assigned
          }
          const maxRow = Math.max(rowMap.floor ?? 0, rowMap.base ?? 0, rowMap.opt ?? 0)
          const rowTopClass = (r: number) =>
            r === 0 ? 'top-5' : r === 1 ? 'top-10' : 'top-[60px]'
          const alignClass = (pos: number) =>
            pos < 12 ? 'left-0 translate-x-0' : pos > 88 ? 'right-0 translate-x-0' : '-translate-x-1/2'

          return (
            <div className="pt-8 pb-6 px-3">
              <div className="relative w-full h-3 rounded-full bg-slate-200 dark:bg-slate-700/80 overflow-visible">
                {/* 保守到中性区间 (安全边际区 - 蓝) */}
                <div
                  className="absolute top-0 h-3 rounded-l-full bg-blue-100 dark:bg-sky-500/25"
                  style={{
                    left: `${Math.min(floorPos, basePos)}%`,
                    width: `${Math.max(0, Math.abs(basePos - floorPos))}%`,
                  }}
                />
                {/* 中性到乐观区间 (溢价区 - 红) */}
                <div
                  className="absolute top-0 h-3 rounded-r-full bg-rose-100 dark:bg-rose-500/25"
                  style={{
                    left: `${Math.min(basePos, optPos)}%`,
                    width: `${Math.max(0, Math.abs(optPos - basePos))}%`,
                  }}
                />

                {/* 保守标记 (蓝色底线) */}
                <div className="absolute top-0 -mt-1 w-0.5 h-5 bg-blue-500 -translate-x-1/2" style={{ left: `${floorPos}%` }}>
                  <div className={`absolute ${rowTopClass(rowMap.floor ?? 0)} ${alignClass(floorPos)} text-[10px] font-mono text-blue-600 dark:text-sky-400 whitespace-nowrap`}>
                    <div>底线 {sym}{pFloor.toFixed(1)}</div>
                  </div>
                </div>

                {/* 中性公允标记 (中性锚点) */}
                <div className="absolute top-0 -mt-1.5 w-1 h-6 bg-slate-800 dark:bg-slate-200 -translate-x-1/2" style={{ left: `${basePos}%` }}>
                  <div className={`absolute ${rowTopClass(rowMap.base ?? 0)} ${alignClass(basePos)} text-[10px] font-mono font-bold text-slate-800 dark:text-slate-100 whitespace-nowrap`}>
                    <div>公允 {sym}{pBase.toFixed(1)}</div>
                  </div>
                </div>

                {/* 乐观靶心标记 (红色靶心) */}
                <div className="absolute top-0 -mt-1 w-0.5 h-5 bg-rose-500 -translate-x-1/2" style={{ left: `${optPos}%` }}>
                  <div className={`absolute ${rowTopClass(rowMap.opt ?? 0)} ${alignClass(optPos)} text-[10px] font-mono text-rose-600 dark:text-rose-400 whitespace-nowrap`}>
                    <div>靶心 {sym}{pOpt.toFixed(1)}</div>
                  </div>
                </div>

                {/* 当前现价指示游标 (统一红涨蓝跌) */}
                {curPrice > 0 && (
                  <div className="absolute top-0 -mt-7 -translate-x-1/2 flex flex-col items-center z-10" style={{ left: `${curPos}%` }}>
                    <div className={`px-2 py-0.5 rounded font-bold font-mono text-[10px] shadow-sm flex items-center gap-1 whitespace-nowrap ${
                      mos < 0 ? 'bg-rose-600 text-white' : 'bg-blue-600 text-white'
                    }`}>
                      <span>现价</span>
                      <span>{sym}{curPrice.toFixed(2)}</span>
                    </div>
                    <div className={`w-0 h-0 border-l-[4px] border-l-transparent border-r-[4px] border-r-transparent border-t-[5px] ${
                      mos < 0 ? 'border-t-rose-600' : 'border-t-blue-600'
                    }`} />
                    <div className={`w-0.5 h-7 ${mos < 0 ? 'bg-rose-600/70' : 'bg-blue-600/70'}`} />
                  </div>
                )}
              </div>

              {/* 标尺底部三大决策分区说明 */}
              <div className={`flex items-center justify-between text-[9px] font-mono text-[var(--text-muted)] ${maxRow >= 2 ? 'pt-14' : maxRow === 1 ? 'pt-10' : 'pt-7'} border-t border-[var(--border-color)]/30 mt-4`}>
                <span className="text-blue-600 dark:text-sky-400 font-semibold flex items-center gap-1">
                  <span>◀ 深度价值区间 (具备安全边际)</span>
                </span>
                <span className="text-slate-700 dark:text-slate-300 font-semibold">
                  ● 基本面公允中枢
                </span>
                <span className="text-rose-600 dark:text-rose-400 font-semibold flex items-center gap-1">
                  <span>景气溢价区间 (估值偏高) ▶</span>
                </span>
              </div>
            </div>
          )
        })()}
      </div>

      {/* 三态情景估值卡片 */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* 保守底价 */}
        <div className="ice-block p-4 rounded-xl flex flex-col justify-between relative group">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-blue-600 dark:text-sky-400">保守底价</span>
              <div className="flex items-center gap-1.5">
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-blue-50 dark:bg-sky-950/50 text-blue-600 dark:text-sky-300 border border-blue-200 dark:border-sky-500/35 font-semibold font-mono">
                  {(corridor.conservative_floor as any).scenario_tag || '严苛防御'}
                </span>

                <InfoTooltip
                  title="保守底价情景推演说明"
                  size="sm"
                  tone="ice"
                  panelClassName="w-72 p-3.5"
                >
                  <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                    <span className="font-bold text-xs text-blue-600 dark:text-sky-400">
                      保守底价情景推演
                    </span>
                    <span className="text-[9px] px-1.5 py-0.2 rounded bg-blue-50 dark:bg-sky-950/50 text-blue-600 dark:text-sky-300 border border-blue-200 dark:border-sky-500/35 font-medium">
                      {(corridor.conservative_floor as any).scenario_tag || '严苛防御'}
                    </span>
                  </div>
                  <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                    {corridor.conservative_floor.description}
                  </p>
                  <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-[10px] text-[var(--text-secondary)] leading-relaxed">
                    <span className="font-semibold text-[var(--text-primary)]">【核心参数反映情况】：</span>
                    折现率设定为 {corridor.conservative_floor.discount_rate_pct}% 与 永续增长率设定为 {corridor.conservative_floor.terminal_growth_pct}%，反映在宏观紧缩与下游资本开支削减下的压力测试支撑底价，由账面净现金和稳态现金流托底。
                  </div>
                  <div className="mt-2.5 pt-1.5 border-t border-[var(--border-color)]/40 text-[10px] text-[var(--text-muted)] font-mono space-y-0.5">
                    <div>折现率: {corridor.conservative_floor.discount_rate_pct}% | 永续: {corridor.conservative_floor.terminal_growth_pct}%</div>
                    <div>前3年预测增长: {corridor.conservative_floor.growth_rates_pct.join('%, ')}%</div>
                  </div>
                </InfoTooltip>
              </div>
            </div>

            <div className="text-2xl font-black font-mono text-[var(--text-primary)] mt-2.5">
              {sym}{corridor.conservative_floor.value_per_share.toFixed(2)}
            </div>
          </div>

          <div className="mt-3 pt-2.5 border-t border-[var(--border-color)] text-[11px] text-[var(--text-muted)] space-y-0.5">
            <div>折现率：{corridor.conservative_floor.discount_rate_pct}%</div>
            <div>永续增长率：{corridor.conservative_floor.terminal_growth_pct}%</div>
            <div>预测增长：{corridor.conservative_floor.growth_rates_pct.join('%, ')}%</div>
          </div>
        </div>

        {/* 中性公允价 (核心估值中枢) */}
        <div className="ice-block p-4 rounded-xl border-2 border-sky-500/80 dark:border-sky-400/60 shadow-sm flex flex-col justify-between relative group">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-sky-700 dark:text-sky-300">中性公允价</span>
              <div className="flex items-center gap-1.5">
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-slate-700 font-semibold font-mono">
                  {(corridor.base_fair_value as any).scenario_tag || '公允基准'}
                </span>

                <InfoTooltip
                  title="中性公允价情景推演说明"
                  size="sm"
                  tone="ice"
                  panelClassName="w-72 p-3.5"
                >
                  <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                    <span className="font-bold text-xs text-sky-700 dark:text-sky-300">
                      中性公允价推演 (估值中枢)
                    </span>
                    <span className="text-[9px] px-1.5 py-0.2 rounded bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-slate-700 font-medium">
                      {(corridor.base_fair_value as any).scenario_tag || '公允基准'}
                    </span>
                  </div>
                  <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                    {corridor.base_fair_value.description}
                  </p>
                  <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-[10px] text-[var(--text-secondary)] leading-relaxed">
                    <span className="font-semibold text-[var(--text-primary)]">【核心参数反映情况】：</span>
                    基准折现率 {corridor.base_fair_value.discount_rate_pct}% 对应行业标准加权资本成本，永续增速 {corridor.base_fair_value.terminal_growth_pct}% 锚定全球长期名义 GDP 增速，反映基于当前三表底账和稳态护城河的内生真实价值。
                  </div>
                  <div className="mt-2.5 pt-1.5 border-t border-[var(--border-color)]/40 text-[10px] text-[var(--text-muted)] font-mono space-y-0.5">
                    <div>WACC 折现率: {corridor.base_fair_value.discount_rate_pct}% | 永续: {corridor.base_fair_value.terminal_growth_pct}%</div>
                    <div>前3年预测增长: {corridor.base_fair_value.growth_rates_pct.join('%, ')}%</div>
                  </div>
                </InfoTooltip>
              </div>
            </div>

            <div className="text-2xl font-black font-mono text-[var(--text-primary)] mt-2.5">
              {sym}{corridor.base_fair_value.value_per_share.toFixed(2)}
            </div>
          </div>

          <div className="mt-3 pt-2.5 border-t border-[var(--border-color)] text-[11px] text-[var(--text-secondary)] space-y-0.5">
            <div>WACC 折现率：{corridor.base_fair_value.discount_rate_pct}%</div>
            <div>永续增长率：{corridor.base_fair_value.terminal_growth_pct}%</div>
            <div>预测增长：{corridor.base_fair_value.growth_rates_pct.join('%, ')}%</div>
            {corridor.base_fair_value.forecast && (
              <details className="mt-1.5 text-[11px]">
                <summary className="cursor-pointer text-sky-700 dark:text-sky-300 hover:text-sky-900 dark:hover:text-sky-100 font-medium">查看 3 年期折现明细</summary>
                <ul className="mt-1 pl-2 space-y-0.5 text-[var(--text-muted)] font-mono">
                  {corridor.base_fair_value.forecast.map(row => (
                    <li key={row.year}>第 {row.year} 年 FCF: {sym}{(row.cash_flow / 1e9).toFixed(2)}B (现值: {sym}{(row.present_value / 1e9).toFixed(2)}B)</li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        </div>

        {/* 乐观靶心价 */}
        <div className="ice-block p-4 rounded-xl flex flex-col justify-between relative group">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-rose-600 dark:text-rose-400">乐观靶心价</span>
              <div className="flex items-center gap-1.5">
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-rose-50 dark:bg-rose-950/50 text-rose-600 dark:text-rose-300 border border-rose-200 dark:border-rose-500/35 font-semibold font-mono">
                  {(corridor.optimistic_target as any).scenario_tag || '景气爆发'}
                </span>

                <InfoTooltip
                  title="乐观靶心价情景推演说明"
                  size="sm"
                  tone="rose"
                  panelClassName="w-72 p-3.5"
                >
                  <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                    <span className="font-bold text-xs text-rose-600 dark:text-rose-400">
                      乐观靶心价推演
                    </span>
                    <span className="text-[9px] px-1.5 py-0.2 rounded bg-rose-50 dark:bg-rose-950/50 text-rose-600 dark:text-rose-300 border border-rose-200 dark:border-rose-500/35 font-medium">
                      {(corridor.optimistic_target as any).scenario_tag || '景气爆发'}
                    </span>
                  </div>
                  <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                    {corridor.optimistic_target.description}
                  </p>
                  <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-[10px] text-[var(--text-secondary)] leading-relaxed">
                    <span className="font-semibold text-[var(--text-primary)]">【核心参数反映情况】：</span>
                    折现率设定为 {corridor.optimistic_target.discount_rate_pct}%，永续增速设定为 {corridor.optimistic_target.terminal_growth_pct}%，前3年增速提升至 {corridor.optimistic_target.growth_rates_pct.join('%, ')}%，反映核心业务景气放量情景下的估值上限。
                  </div>
                  <div className="mt-2.5 pt-1.5 border-t border-[var(--border-color)]/40 text-[10px] text-[var(--text-muted)] font-mono space-y-0.5">
                    <div>折现率: {corridor.optimistic_target.discount_rate_pct}% | 永续: {corridor.optimistic_target.terminal_growth_pct}%</div>
                    <div>前3年预测增长: {corridor.optimistic_target.growth_rates_pct.join('%, ')}%</div>
                  </div>
                </InfoTooltip>
              </div>
            </div>

            <div className="text-2xl font-black font-mono text-rose-600 dark:text-rose-400 mt-2.5">
              {sym}{corridor.optimistic_target.value_per_share.toFixed(2)}
            </div>
          </div>

          <div className="mt-3 pt-2.5 border-t border-[var(--border-color)] text-[11px] text-[var(--text-muted)] space-y-0.5">
            <div>折现率：{corridor.optimistic_target.discount_rate_pct}%</div>
            <div>永续增长率：{corridor.optimistic_target.terminal_growth_pct}%</div>
            <div>预测增长：{corridor.optimistic_target.growth_rates_pct.join('%, ')}%</div>
          </div>
        </div>
      </div>

      {/* 敏感性动态微调折叠面板 */}
      <div className="pt-2 border-t border-[var(--border-color)]">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-xs font-bold text-[var(--text-primary)]">
              情景敏感性参数动态校准与压力测试
            </div>
            <div className="text-[11px] text-[var(--text-muted)] mt-0.5">
              支持在官方财报自动代入的基础上，微调折现率与逐年增长率进行敏感性压力测试
            </div>
          </div>
          <button
            type="button"
            onClick={() => setShowSensitivity(!showSensitivity)}
            className="px-2.5 py-1 text-xs font-medium rounded-lg border border-sky-200/80 dark:border-sky-500/30 bg-sky-50/70 dark:bg-sky-950/40 text-sky-700 dark:text-sky-300 hover:border-sky-400 cursor-pointer transition-colors"
          >
            {showSensitivity ? '收起微调面板 ▲' : '展开敏感性微调 ▼'}
          </button>
        </div>

        {showSensitivity && (
          <form onSubmit={onApplySensitivity} className="mt-3.5 p-4 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)] space-y-3.5">
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 text-xs">
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)] font-medium">基准折现率 WACC (%)</span>
                <input
                  type="number"
                  step="0.1"
                  min="4"
                  max="20"
                  value={customDiscountRate}
                  onChange={e => setCustomDiscountRate(Number(e.target.value))}
                  className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
                />
              </label>

              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)] font-medium">永续增长率 (%)</span>
                <input
                  type="number"
                  step="0.1"
                  min="0.5"
                  max="5"
                  value={customTerminalGrowth}
                  onChange={e => setCustomTerminalGrowth(Number(e.target.value))}
                  className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
                />
              </label>

              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)] font-medium">前3年逐年增长率 (%)</span>
                <input
                  type="text"
                  value={customGrowthRates}
                  onChange={e => setCustomGrowthRates(e.target.value)}
                  placeholder="例如: 18, 14, 10"
                  className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
                />
              </label>

              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)] font-medium">标的 Beta 系数</span>
                <input
                  type="number"
                  step="0.05"
                  min="0.5"
                  max="3"
                  value={customBeta}
                  onChange={e => setCustomBeta(Number(e.target.value))}
                  className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
                />
              </label>
            </div>

            <div className="flex items-center gap-3 pt-1">
              <button
                type="submit"
                disabled={tuning}
                className="px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white text-xs font-semibold cursor-pointer disabled:opacity-50 transition-all shadow-sm"
              >
                {tuning ? '重新测算中…' : '应用微调并重新测算估值走廊'}
              </button>
              <button
                type="button"
                onClick={onResetSensitivity}
                className="px-2.5 py-1.5 rounded-md border border-[var(--border-color)] text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                恢复官方原始基准
              </button>
            </div>
          </form>
        )}
      </div>

      {/* WACC 资本成本与杜邦分析两列横排 */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1">
        {/* WACC 资本成本 */}
        <div className="ice-block p-4 rounded-xl space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-[var(--border-color)]">
            <span className="text-xs font-bold text-[var(--text-primary)]">
              加权平均资本成本 (WACC)
            </span>
            <span className="text-[10px] px-1.5 py-0.5 rounded font-mono bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-slate-700">
              CAPM 模型
            </span>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">WACC 综合折现率</span>
              <span className="font-mono font-bold text-[var(--text-primary)]">
                {wacc?.wacc_pct}%
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">股权成本 (Cost of Equity)</span>
              <span className="font-mono">{wacc?.cost_of_equity_pct}%</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">税后债务成本 (Debt Cost)</span>
              <span className="font-mono">{wacc?.after_tax_cost_of_debt_pct}%</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">股权 / 债务权重</span>
              <span className="font-mono">{wacc?.equity_weight_pct}% / {wacc?.debt_weight_pct}%</span>
            </div>
          </div>
        </div>

        {/* 杜邦分析与盈利质量 */}
        <div className="ice-block p-4 rounded-xl space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-[var(--border-color)]">
            <span className="text-xs font-bold text-[var(--text-primary)]">
              杜邦分析与盈利质量透视
            </span>
            <span className="text-[10px] px-1.5 py-0.5 rounded font-mono bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-slate-700">
              官方三表披露
            </span>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">净资产收益率 (ROE)</span>
              <span className="font-mono font-bold text-sky-700 dark:text-sky-300">
                {ratios?.roe_pct != null ? `${ratios.roe_pct}%` : '—'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">总资产收益率 (ROA)</span>
              <span className="font-mono">{ratios?.roa_pct != null ? `${ratios.roa_pct}%` : '—'}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">营业利润率 (Operating Margin)</span>
              <span className="font-mono">{ratios?.operating_margin_pct != null ? `${ratios.operating_margin_pct}%` : '—'}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">现金流转化率 (FCF / NI)</span>
              <span className="font-mono">{ratios?.fcf_conversion_pct != null ? `${ratios.fcf_conversion_pct}%` : '—'}</span>
            </div>
          </div>
        </div>
      </div>

      {/* 官方财报核心数据明细卡片 */}
      {facts && (
        <div id="sec-financials" className="scroll-mt-16 pt-2 border-t border-[var(--border-color)]">
          <div className="text-xs font-bold text-[var(--text-primary)] mb-2.5">
            官方财报核心数据 (官方原档: {facts.source_filing})
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="p-2.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)]">
              <div className="text-[10px] text-[var(--text-muted)]">自由现金流 (FCF)</div>
              <div className="font-mono font-bold text-xs mt-1 text-[var(--text-primary)]">
                {facts.free_cash_flow_formatted}
              </div>
            </div>
            <div className="p-2.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)]">
              <div className="text-[10px] text-[var(--text-muted)]">稀释总股数</div>
              <div className="font-mono font-bold text-xs mt-1 text-[var(--text-primary)]">
                {facts.shares_formatted}
              </div>
            </div>
            <div className="ice-block p-2.5 rounded-lg">
              <div className="text-[10px] text-[var(--text-muted)]">现金储备 / 有息负债</div>
              <div className="font-mono font-bold text-xs mt-1 text-[var(--text-primary)] truncate">
                {facts.cash_formatted} / {facts.debt_formatted}
              </div>
            </div>
            <div className="ice-block p-2.5 rounded-lg">
              <div className="text-[10px] text-[var(--text-muted)]">净现金状态</div>
              <div className="font-medium text-xs mt-1 text-[var(--text-primary)]">
                {facts.net_cash_status}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
