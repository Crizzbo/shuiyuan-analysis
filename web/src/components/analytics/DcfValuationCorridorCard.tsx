import { useState, type FormEvent } from 'react'
import type { AutomatedValuationData, CompanyAnalysisData, ValuationScenarioItem } from '../../types/api'
import { InfoCircleIcon, InfoTooltip, LightBulbIcon } from '../common'
import { DcfManualCalculatorForm } from './DcfManualCalculatorForm'
import { FinancialStatementsSection } from './FinancialStatementsCard'
import { ValuationRangeRuler } from './ValuationRangeRuler'
import { formatCompactMoney, formatMoney, formatMultiple, formatPct } from '../../utils/format'

/** 标明估值来自哪里：当日分析快照、实时试算，或用户调整参数后的试算 */
function ValuationSourceBadge({ analysis, isOverride }: { analysis: CompanyAnalysisData; isOverride: boolean }) {
  const src = analysis.valuation_source
  const [text, title] = isOverride
    ? ['调整参数试算', '按你输入的参数临时计算，不写入分析快照']
    : src?.kind === 'SNAPSHOT'
      ? [`分析快照 ${src.trading_date}`, `收盘后生成的当日估值，同一交易日内不再变化 · 参数版本 ${src.valuation_params_version}`]
      : ['实时试算', src?.stale_snapshot_date ? `最近快照为 ${src.stale_snapshot_date}，与当前行情交易日不符` : '该股票尚无分析快照']
  return (
    <span
      title={title}
      className="text-xs px-2 py-0.5 rounded bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)] font-medium"
    >
      {text}
    </span>
  )
}

interface DcfValuationCorridorCardProps {
  activeValuation: AutomatedValuationData | null | undefined
  analysis: CompanyAnalysisData
  curPrice: number
  sym: string
  customDiscountRate: number
  customTerminalGrowth: number
  customGrowthRates: string
  customBeta: number
  customRiskFreeRate: number
  tuning: boolean
  showSensitivity: boolean
  setShowSensitivity: (show: boolean) => void
  setCustomDiscountRate: (v: number) => void
  setCustomTerminalGrowth: (v: number) => void
  setCustomGrowthRates: (v: string) => void
  setCustomBeta: (v: number) => void
  setCustomRiskFreeRate: (v: number) => void
  onApplySensitivity: (e: FormEvent, overrideRfPct?: number) => void
  onResetSensitivity: () => void
}

interface AdaptiveAssetBannerSpec {
  borderCls: string
  titleCls: string
  iconCls: string
  textCls: string
  heading: string
  body: (ticker: string) => string
}

const ADAPTIVE_ASSET_BANNERS: Record<string, AdaptiveAssetBannerSpec> = {
  Broad_Or_Sector_ETF: {
    borderCls: 'border-purple-200/80 dark:border-purple-500/35 bg-purple-50/70 dark:bg-purple-950/30 text-purple-900 dark:text-purple-100',
    titleCls: 'text-purple-950 dark:text-purple-200',
    iconCls: 'text-purple-600 dark:text-purple-400',
    textCls: 'text-purple-800 dark:text-purple-200/90',
    heading: '【多资产自适应说明】ETF 采用成分股聚合穿透估值模型',
    body: (tk) =>
      `标的 [${tk}] 属于全球核心指数/行业主题 ETF 资产，其公允价值由底层成分股集合净值 (NAV) 与费率跟踪误差决定。单体企业多阶段自由现金流折现 (DCF) 模型已自适应切换至上方的《ETF 穿透深度分析》面板。`,
  },
  Dividend_And_Defensive: {
    borderCls: 'border-emerald-200/80 dark:border-emerald-500/35 bg-emerald-50/70 dark:bg-emerald-950/30 text-emerald-900 dark:text-emerald-100',
    titleCls: 'text-emerald-950 dark:text-emerald-200',
    iconCls: 'text-emerald-600 dark:text-emerald-400',
    textCls: 'text-emerald-800 dark:text-emerald-200/90',
    heading: '【多资产自适应说明】红利/公用主题 ETF 采用组合股息率与防御分散框架',
    body: (tk) =>
      `标的 [${tk}] 为分散持股型基金/ETF，不编制单一公司自由现金流三表，已在后端自动拦截单体公司 DCF 与舞弊折算，请以红利安全边际与费率画像评估。`,
  },
  Gold_And_Commodity: {
    borderCls: 'border-amber-200/80 dark:border-amber-500/35 bg-amber-50/70 dark:bg-amber-950/30 text-amber-900 dark:text-amber-100',
    titleCls: 'text-amber-950 dark:text-amber-200',
    iconCls: 'text-amber-600 dark:text-amber-400',
    textCls: 'text-amber-800 dark:text-amber-200/90',
    heading: '【多资产自适应说明】贵金属采用真实利率与实物储备定价模型',
    body: (tk) => `标的 [${tk}] 属于实物黄金/贵金属大宗商品资产，不适用企业自由现金流贴现。`,
  },
}

interface ScenarioCardTheme {
  key: 'conservative_floor' | 'base_fair_value' | 'optimistic_target'
  label: string
  defaultTag: string
  tooltipTitle: string
  tooltipHeading: string
  tooltipTone: 'ice' | 'rose'
  cardExtraCls?: string
  titleCls: string
  tagCls: string
  priceCls: string
  /** marketImplied：中性折现是否按当日市场整体隐含回报（已做市场校准） */
  rationale: (sc: ValuationScenarioItem, marketImplied: boolean) => string
}

/** 三种情景共用同一折现率，只改变经营结果（营收增速与现金转化，或预测 ROE） */
const SHARED_DISCOUNT_NOTE = '三种情景折现率相同，只改变经营结果。'


/**
 * 非现金流折现模式的情景说明：REIT 三情景只差资本化率（FFO 增速只是展示用），
 * 剩余收益三情景股权成本相同、只差 ROE 路径。返回 null 时走现金流折现的说明文字。
 */
function modeScenarioRationale(
  key: ScenarioCardTheme['key'],
  sc: ValuationScenarioItem,
  mode: string | undefined,
  marketImplied: boolean,
): string | null {
  if (mode === 'REIT_FFO') {
    const lead = key === 'conservative_floor' ? '按偏严的' : key === 'optimistic_target' ? '按偏松的' : '按基准'
    return `${lead}资本化率 ${sc.discount_rate_pct}% 倒推 P/FFO 倍数，再乘每股 FFO。三种情景只差资本化率，FFO 增速同为 ${sc.terminal_growth_pct}%。`
  }
  if (mode === 'RESIDUAL_INCOME') {
    const roes = `${sc.growth_rates_pct.join('%, ')}%`
    if (key === 'base_fair_value') {
      return `股权成本 ${sc.discount_rate_pct}% ${marketImplied ? '按当日市场整体隐含回报计算' : '按长期常规风险溢价计算'}，前 ${sc.growth_rates_pct.length} 年 ROE 为 ${roes}，之后向长期水平收敛，永续增速 ${sc.terminal_growth_pct}%。`
    }
    const tone = key === 'conservative_floor' ? '偏弱' : '偏强'
    return `ROE 按${tone}路径推演，前 ${sc.growth_rates_pct.length} 年为 ${roes}；股权成本 ${sc.discount_rate_pct}%、永续增速 ${sc.terminal_growth_pct}%。三种情景股权成本相同，只改变 ROE。`
  }
  return null
}

const SCENARIO_THEMES: readonly ScenarioCardTheme[] = [
  {
    key: 'conservative_floor',
    label: '保守底价',
    defaultTag: '严苛防御',
    tooltipTitle: '保守底价情景推演说明',
    tooltipHeading: '保守底价情景推演',
    tooltipTone: 'ice',
    titleCls: 'text-blue-600 dark:text-sky-400',
    tagCls: 'bg-blue-50 dark:bg-sky-950/50 text-blue-600 dark:text-sky-300 border-blue-200 dark:border-blue-500/35',
    priceCls: 'text-[var(--text-primary)]',
    rationale: (sc) =>
      `经营按偏弱情景推演，前 ${sc.growth_rates_pct.length} 年序列为 ${sc.growth_rates_pct.join('%, ')}%；折现率 ${sc.discount_rate_pct}%、永续增速 ${sc.terminal_growth_pct}%。${SHARED_DISCOUNT_NOTE}`,
  },
  {
    key: 'base_fair_value',
    label: '中性公允价',
    defaultTag: '公允基准',
    tooltipTitle: '中性公允价情景推演说明',
    tooltipHeading: '中性公允价推演 (估值中枢)',
    tooltipTone: 'ice',
    cardExtraCls: 'border-2 border-sky-500/80 dark:border-sky-400/60 shadow-sm',
    titleCls: 'text-sky-700 dark:text-sky-300',
    tagCls: 'bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border-sky-200/80 dark:border-slate-700',
    priceCls: 'text-[var(--text-primary)]',
    rationale: (sc, marketImplied) =>
      `折现率 ${sc.discount_rate_pct}% ${marketImplied ? '按当日市场整体隐含回报计算（衡量相对市场的贵贱）' : '按长期常规风险溢价计算（该市场官方财报样本不足，未做市场校准）'}，企业成熟后按 ${sc.terminal_discount_rate_pct ?? sc.discount_rate_pct}% 折现，永续增速 ${sc.terminal_growth_pct}%。`,
  },
  {
    key: 'optimistic_target',
    label: '乐观靶心价',
    defaultTag: '景气爆发',
    tooltipTitle: '乐观靶心价情景推演说明',
    tooltipHeading: '乐观靶心价推演',
    tooltipTone: 'rose',
    titleCls: 'text-rose-600 dark:text-rose-400',
    tagCls: 'bg-rose-50 dark:bg-rose-950/50 text-rose-600 dark:text-rose-300 border-rose-200 dark:border-rose-500/35',
    priceCls: 'text-rose-600 dark:text-rose-400',
    rationale: (sc) =>
      `经营按偏强情景推演，前 ${sc.growth_rates_pct.length} 年序列为 ${sc.growth_rates_pct.join('%, ')}%；折现率 ${sc.discount_rate_pct}%、永续增速 ${sc.terminal_growth_pct}%。${SHARED_DISCOUNT_NOTE}`,
  },
]

export function DcfValuationCorridorCard({
  activeValuation,
  analysis,
  curPrice,
  sym,
  customDiscountRate,
  customTerminalGrowth,
  customGrowthRates,
  customBeta,
  customRiskFreeRate,
  tuning,
  showSensitivity,
  setShowSensitivity,
  setCustomDiscountRate,
  setCustomTerminalGrowth,
  setCustomGrowthRates,
  setCustomBeta,
  setCustomRiskFreeRate,
  onApplySensitivity,
  onResetSensitivity,
}: DcfValuationCorridorCardProps) {
  const facts = activeValuation?.underlying_facts
  const corridor = activeValuation?.valuation_corridor
  const wacc = activeValuation?.capital_cost_wacc
  const ratios = activeValuation?.profitability_ratios
  const mos = corridor?.margin_of_safety_pct ?? 0
  const [showManualCalc, setShowManualCalc] = useState(false)

  if (!activeValuation || !corridor) {
    if (activeValuation && activeValuation.valuation_mode === 'RELATIVE_MULTIPLES') {
      const m = activeValuation.valuation_multiples || {}
      const pr = activeValuation.profitability_ratios || {}
      return (
        <>
          <div id="sec-dcf" className="ice-panel rounded-2xl border border-amber-300/80 dark:border-amber-600/40 bg-amber-50/40 dark:bg-amber-950/20 p-5 space-y-3.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
                  <span>{activeValuation.valuation_model_zh || '相对估值倍数'}</span>
                  <span className="text-xs px-2 py-0.5 rounded bg-amber-100 dark:bg-amber-950/70 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-700 font-mono">
                    RELATIVE_MULTIPLES
                  </span>
                </h3>
                <p className="text-[var(--text-secondary)] mt-1 leading-relaxed">
                  {activeValuation.relative_valuation_note || '自由现金流为负'}
                </p>
              </div>
              <span className="font-mono font-bold text-sm text-[var(--text-primary)]">
                现价 {formatMoney(curPrice, analysis.market)}
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              <div className="ice-block rounded-lg p-2.5">
                <div className="text-xs text-[var(--text-muted)]">
                  {m.ev_to_sales != null ? 'EV / 营业收入 (Sales)' : '市销率 (P / Sales)'}
                </div>
                <div className="font-mono font-bold text-sm text-[var(--text-primary)] mt-0.5">
                  {m.ev_to_sales != null ? formatMultiple(m.ev_to_sales, { digits: 2 }) : formatMultiple(m.p_to_sales, { digits: 2 })}
                </div>
              </div>
              <div className="ice-block rounded-lg p-2.5">
                <div className="text-xs text-[var(--text-muted)]">
                  {m.ev_to_ebit != null || m.ev_to_sales != null ? 'EV / EBIT' : '市盈率 (P/E) · 市净率 (P/B)'}
                </div>
                <div className="font-mono font-bold text-sm text-[var(--text-primary)] mt-0.5">
                  {m.ev_to_ebit != null
                    ? formatMultiple(m.ev_to_ebit, { digits: 1 })
                    : m.p_to_e != null
                      ? `${formatMultiple(m.p_to_e, { digits: 1 })} · ${formatMultiple(m.p_to_b, { digits: 2 })}`
                      : '负 EBIT'}
                </div>
              </div>
              <div className="ice-block rounded-lg p-2.5">
                <div className="text-xs text-[var(--text-muted)]">毛利率 / 营业利润率</div>
                <div className="font-mono font-bold text-sm text-[var(--text-primary)] mt-0.5">
                  {formatPct(pr.gross_margin_pct, { digits: 1 })} / {formatPct(pr.operating_margin_pct, { digits: 1 })}
                </div>
              </div>
              <div className="ice-block rounded-lg p-2.5">
                <div className="text-xs text-[var(--text-muted)]">
                  {m.p_to_fcf != null ? 'P/FCF · 自由现金流率' : 'NOPAT / 总资产'}
                </div>
                <div className="font-mono font-bold text-sm text-[var(--text-primary)] mt-0.5">
                  {m.p_to_fcf != null
                    ? `${formatMultiple(m.p_to_fcf, { digits: 1 })} · ${formatPct(m.fcf_yield_pct, { digits: 1 })}`
                    : m.nopat_to_assets_pct != null
                      ? formatPct(m.nopat_to_assets_pct, { digits: 2 })
                      : '—'}
                </div>
              </div>
            </div>
          </div>
          <FinancialStatementsSection analysis={analysis} facts={facts} activeValuation={activeValuation} sym={sym} />
        </>
      )
    }

    const bannerKey =
      analysis?.asset_category === 'Broad_Or_Sector_ETF'
        ? 'Broad_Or_Sector_ETF'
        : analysis?.asset_category === 'Dividend_And_Defensive' &&
            analysis?.quantitative_probes?.forensics_m_score_probe?.status === 'NOT_APPLICABLE_NON_CORPORATE'
          ? 'Dividend_And_Defensive'
          : analysis?.asset_category === 'Gold_And_Commodity'
            ? 'Gold_And_Commodity'
            : null
    if (bannerKey) {
      const spec = ADAPTIVE_ASSET_BANNERS[bannerKey]
      return (
        <>
          <div id="sec-dcf" className={`ice-panel rounded-2xl border p-5 text-xs space-y-2 ${spec.borderCls}`}>
            <div className={`flex items-center gap-2 font-bold text-sm ${spec.titleCls}`}>
              <LightBulbIcon className={`w-4 h-4 shrink-0 ${spec.iconCls}`} />
              <span>{spec.heading}</span>
            </div>
            <p className={`leading-relaxed ${spec.textCls}`}>{spec.body(analysis.ticker)}</p>
          </div>
          <FinancialStatementsSection analysis={analysis} sym={sym} />
        </>
      )
    }

    return (
      <>
        <div id="sec-dcf" className="ice-panel rounded-2xl p-5 text-xs space-y-4 border border-amber-200/80 dark:border-amber-600/40">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <div className="font-bold text-sm text-[var(--text-primary)]">自动估值暂缓 · 支持手动指定无风险利率或自定义参数试算</div>
              <div className="text-[var(--text-secondary)] mt-1">
                {analysis?.automated_valuation_issue || '原因未提供'}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setShowManualCalc((p) => !p)}
              className="px-3 py-1 rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] text-xs font-semibold text-sky-700 dark:text-sky-300 cursor-pointer"
            >
              {showManualCalc ? '收起独立手工计算器 ▲' : '独立手工现金流 DCF 计算器 ▼'}
            </button>
          </div>

          {analysis?.quantitative_probes?.financial_audit?.has_audited_statement && (
            <form
              onSubmit={(e) => onApplySensitivity(e, customRiskFreeRate)}
              className="p-3.5 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)] space-y-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-bold text-[var(--text-primary)]">使用已核实三表底稿 + 指定无风险利率立即触发自动 DCF 走廊:</span>
                {analysis.market === 'JP' && (
                  <button
                    type="button"
                    onClick={() => {
                      setCustomRiskFreeRate(2.7)
                      setCustomTerminalGrowth(1.5)
                    }}
                    className="px-2.5 py-0.5 rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-700 text-xs font-semibold cursor-pointer"
                  >
                    填入日本 10Y JGB 参考利率 (2.70%)
                  </button>
                )}
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)]">无风险利率 Rf (%)</span>
                  <input type="number" step="0.01" min="0.1" max="20" value={customRiskFreeRate} onChange={(e) => setCustomRiskFreeRate(Number(e.target.value))} className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs" />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)]">Beta 系数</span>
                  <input type="number" step="0.01" min="0.3" max="3" value={customBeta} onChange={(e) => setCustomBeta(Number(e.target.value))} className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs" />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)]">预测逐年增长率 (%)</span>
                  <input type="text" value={customGrowthRates} onChange={(e) => setCustomGrowthRates(e.target.value)} className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs" />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)]">永续增长率 (%)</span>
                  <input type="number" step="0.1" min="0.5" max="5" value={customTerminalGrowth} onChange={(e) => setCustomTerminalGrowth(Number(e.target.value))} className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs" />
                </label>
              </div>
              <button
                type="submit"
                disabled={tuning}
                className="px-4 py-1.5 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 text-white font-semibold cursor-pointer disabled:opacity-50"
              >
                {tuning ? '正在计算…' : '代入无风险利率生成三态 DCF 走廊'}
              </button>
            </form>
          )}

          {showManualCalc && <DcfManualCalculatorForm market={analysis.market} sym={sym} />}
        </div>
        <FinancialStatementsSection analysis={analysis} sym={sym} />
      </>
    )
  }

  const isResidualIncome = activeValuation.valuation_mode === 'RESIDUAL_INCOME'
  const isReitFfo = activeValuation.valuation_mode === 'REIT_FFO'
  const forecastHorizon = corridor.base_fair_value.growth_rates_pct.length || 5
  const marketImplied = wacc?.erp_basis === 'MARKET_IMPLIED'
  // 三表不是认可的官方来源（人工整理资料）：明示并弱化三情景价格；该估值不进日报推荐、不记入预测账本
  const filingVerified = facts?.filing_verified !== false
  const normalized = corridor.market_normalized_value
  const pctVsPrice = (v: number) => (curPrice > 0 ? formatPct((v / curPrice - 1) * 100, { digits: 1, signed: true }) : '—')

  return (
    <div id="sec-dcf" className="ice-panel rounded-2xl p-5 space-y-5">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 pb-3 border-b border-[var(--border-color)]">
        <div>
          <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2 flex-wrap">
            <span>
              {activeValuation.valuation_mode === 'REIT_FFO'
                ? 'REIT P/FFO Cap Rate 内在价值走廊与估值区间'
                : isResidualIncome
                  ? '剩余收益 (P/B-ROE) 内在价值走廊与估值区间'
                  : '多阶段 DCF 内在价值走廊与估值区间'}
            </span>
            <span className="text-xs px-2 py-0.5 rounded bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-slate-700 font-medium">
              {activeValuation.valuation_mode === 'REIT_FFO'
                ? `REIT P/FFO ${facts?.p_to_ffo ?? '—'}x · Cap Rate ${facts?.implied_cap_rate_pct ?? '—'}%`
                : filingVerified
                  ? '官方财报数据代入'
                  : '财报未经官方核实'}
            </span>
            <ValuationSourceBadge analysis={analysis} isOverride={activeValuation !== analysis.automated_valuation} />
          </h3>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            基于 {filingVerified ? `${analysis.market === 'JP' ? 'JPX/EDINET' : 'SEC EDGAR'} 官方三表现金流` : '人工整理的三表资料'}、{isReitFfo ? '资本化率' : isResidualIncome ? '股权成本' : 'WACC 资本成本'}与{' '}
            {activeValuation.underlying_facts.risk_free_rate_label ||
              (analysis.market === 'JP' ? '日本财务省 10Y 日债基准' : '10Y 美债利率基准')}
          </p>
        </div>
        <span
          className={`text-xs px-3 py-1 rounded-full font-bold border font-mono ${
            mos >= 0
              ? 'bg-blue-50 dark:bg-sky-950/50 text-blue-700 dark:text-sky-300 border-blue-200 dark:border-sky-500/35'
              : 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
          }`}
        >
          {mos >= 0 ? `安全边际 ${formatPct(mos, { digits: 1, signed: true })} (折价区间)` : `估值溢价 ${formatPct(Math.abs(mos), { digits: 1 })} (溢价区间)`}
        </span>
      </div>

      <div className="ice-block p-3.5 rounded-xl flex items-start gap-3 transition-all">
        <div className="p-1.5 rounded-lg bg-sky-50 dark:bg-sky-950/50 border border-sky-200/80 dark:border-sky-500/30 text-sky-700 dark:text-sky-300 shrink-0 mt-0.5">
          <InfoCircleIcon className="w-4 h-4" />
        </div>
        <div className="flex-1 space-y-1">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <div className="font-bold text-xs text-[var(--text-primary)]">估值研判与投资逻辑</div>
            <span
              className={`text-xs px-2 py-0.2 rounded-full font-mono font-bold ${
                facts?.debt_strain
                  ? 'bg-orange-50 dark:bg-orange-950/60 text-orange-800 dark:text-orange-300 border border-orange-300 dark:border-orange-800'
                  : mos >= 0
                  ? 'bg-blue-50 dark:bg-sky-950/50 text-blue-600 dark:text-sky-300 border border-blue-200 dark:border-sky-500/35'
                  : 'bg-rose-50 dark:bg-rose-950/50 text-rose-600 dark:text-rose-300 border border-rose-200 dark:border-rose-500/35'
              }`}
            >
              {facts?.debt_strain
                ? '【估值研判：偿债吃紧 · 合理价只供参考】'
                : mos >= 20
                ? '【估值研判：具备较高安全边际】'
                : mos >= 0
                  ? '【估值研判：处于公允价值中枢区间】'
                  : mos >= -30
                    ? '【估值研判：估值温和偏高 · 缺乏安全边际】'
                    : '【估值研判：现价处于历史高位溢价区间】'}
            </span>
          </div>
          <div className="text-xs text-[var(--text-secondary)] leading-relaxed">{corridor.valuation_verdict}</div>
          {corridor.market_implied_growth?.text && (
            <div className="text-xs text-[var(--text-primary)] leading-relaxed pt-1">
              <span className="font-bold mr-1">现价在押注什么：</span>
              {corridor.market_implied_growth.text}
            </div>
          )}
        </div>
      </div>

      {!filingVerified && (
        <div className="p-3 rounded-xl border border-amber-300/80 dark:border-amber-600/40 bg-amber-50/70 dark:bg-amber-950/30 text-xs text-amber-900 dark:text-amber-100 leading-relaxed">
          <span className="font-bold">财报未经官方来源核实：</span>
          本估值所用三表为人工整理资料（会计期 {facts?.period_end || '未注明'}，出处 {facts?.source_filing || '未注明'}），可能过时或有误，以下价格仅供参考；
          该估值不进日报推荐、不记入预测账本，待接入官方财报后重算。
        </div>
      )}

      <ValuationRangeRuler corridor={corridor} curPrice={curPrice} market={analysis.market} mos={mos} />

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {SCENARIO_THEMES.map((theme) => {
          const scenario = corridor[theme.key]
          return (
            <div
              key={theme.key}
              className={`ice-block p-4 rounded-xl flex flex-col justify-between relative group ${theme.cardExtraCls || ''}`}
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className={`text-xs font-bold ${theme.titleCls}`}>{theme.label}</span>
                  <div className="flex items-center gap-1.5">
                    <span className={`text-xs px-1.5 py-0.5 rounded border font-semibold font-mono ${theme.tagCls}`}>
                      {scenario.scenario_tag || theme.defaultTag}
                    </span>
                    <InfoTooltip title={theme.tooltipTitle} size="sm" tone={theme.tooltipTone} panelClassName="w-72 p-3.5">
                      <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                        <span className={`font-bold text-xs ${theme.titleCls}`}>{theme.tooltipHeading}</span>
                        <span className={`text-xs px-1.5 py-0.2 rounded border font-medium ${theme.tagCls}`}>
                          {scenario.scenario_tag || theme.defaultTag}
                        </span>
                      </div>
                      <p className="text-xs text-[var(--text-secondary)] leading-relaxed">{scenario.description}</p>
                      <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-xs text-[var(--text-secondary)] leading-relaxed">
                        <span className="font-semibold text-[var(--text-primary)]">【核心参数反映情况】：</span>
                        {modeScenarioRationale(theme.key, scenario, activeValuation.valuation_mode, marketImplied) ?? theme.rationale(scenario, marketImplied)}
                      </div>
                      <div className="mt-2.5 pt-1.5 border-t border-[var(--border-color)]/40 text-xs text-[var(--text-muted)] font-mono space-y-0.5">
                        <div>
                          {isReitFfo ? '资本化率' : isResidualIncome ? 'Ke' : '折现率'}: {scenario.discount_rate_pct}% | {isReitFfo ? 'FFO 增速' : '永续'}: {scenario.terminal_growth_pct}%
                        </div>
                        {!isReitFfo && (
                          <div>
                            前 {scenario.growth_rates_pct.length} 年{isResidualIncome ? ' ROE' : '预测'}: {scenario.growth_rates_pct.join('%, ')}%
                          </div>
                        )}
                      </div>
                    </InfoTooltip>
                  </div>
                </div>
                <div className={`text-2xl font-black font-mono mt-2.5 ${filingVerified ? theme.priceCls : 'text-[var(--text-muted)] opacity-60'}`}>
                  {formatMoney(scenario.value_per_share, analysis.market)}
                </div>
              </div>

              <div className="mt-3 pt-2.5 border-t border-[var(--border-color)] text-xs text-[var(--text-secondary)] space-y-0.5">
                <div>{isReitFfo ? '资本化率' : isResidualIncome ? 'Ke 股权成本' : '折现率'}：{scenario.discount_rate_pct}%</div>
                {scenario.terminal_discount_rate_pct != null && (
                  <div>成熟期折现率：{scenario.terminal_discount_rate_pct}%</div>
                )}
                <div>{isReitFfo ? 'FFO 增速' : '永续增长率'}：{scenario.terminal_growth_pct}%</div>
                {!isReitFfo && (
                  <div>{isResidualIncome ? '预测 ROE' : '预测增长'}：{scenario.growth_rates_pct.join('%, ')}%</div>
                )}
                {theme.key === 'base_fair_value' && scenario.forecast && scenario.forecast.length > 0 && (
                  <details className="mt-1.5 text-xs">
                    <summary className="cursor-pointer text-sky-700 dark:text-sky-300 hover:text-sky-900 dark:hover:text-sky-100 font-medium">
                      查看 {scenario.forecast.length} 年期折现明细
                    </summary>
                    <ul className="mt-1 pl-2 space-y-0.5 text-[var(--text-muted)] font-mono">
                      {scenario.forecast.map((row) =>
                        typeof row.cash_flow === 'number' ? (
                          <li key={row.year}>
                            第 {row.year} 年 FCF: {formatCompactMoney(row.cash_flow, sym)} (现值: {formatCompactMoney(row.present_value, sym)})
                          </li>
                        ) : (
                          <li key={row.year}>
                            第 {row.year} 年 每股净利 {formatMoney(Number(row.net_income ?? NaN), analysis.market, { digits: 2 })} · RI {formatMoney(Number(row.residual_income ?? NaN), analysis.market, { digits: 2 })} (现值: {formatMoney(Number(row.present_value ?? NaN), analysis.market, { digits: 2 })}/股)
                          </li>
                        )
                      )}
                    </ul>
                  </details>
                )}
              </div>
            </div>
          )
        })}
      </div>

      {normalized && (
        <div className="p-3 rounded-xl border border-amber-200/80 dark:border-amber-600/40 bg-amber-50/50 dark:bg-amber-950/20 text-xs text-[var(--text-secondary)] leading-relaxed">
          <span className="font-bold text-amber-800 dark:text-amber-300">{normalized.label} {formatMoney(normalized.value_per_share, analysis.market)}</span>
          （较现价 {pctVsPrice(normalized.value_per_share)}）：经营按中性情景不变，若整体市场估值回到长期常规水平（折现率 {normalized.discount_rate_pct}%），中性价约为此价。与三种情景分开列示，用来衡量市场整体估值回落的风险。
        </div>
      )}

      <div className="pt-2 border-t border-[var(--border-color)]">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-xs font-bold text-[var(--text-primary)]">情景敏感性参数动态校准与压力测试</div>
            <div className="text-xs text-[var(--text-muted)] mt-0.5">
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
          <form onSubmit={(e) => onApplySensitivity(e)} className="mt-3.5 p-4 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)] space-y-3.5">
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-5 gap-3 text-xs">
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)] font-medium">{isReitFfo ? '基准资本化率 (%)' : isResidualIncome ? '股权成本 Ke (%)' : '基准折现率 WACC (%)'}</span>
                <input type="number" step="0.1" min="3" max="25" value={customDiscountRate} onChange={(e) => setCustomDiscountRate(Number(e.target.value))} className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs text-[var(--text-primary)]" />
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)] font-medium">{isReitFfo ? 'FFO 增速 (%)' : '永续增长率 (%)'}</span>
                <input type="number" step="0.1" min="0.5" max="5" value={customTerminalGrowth} onChange={(e) => setCustomTerminalGrowth(Number(e.target.value))} className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs text-[var(--text-primary)]" />
              </label>
              {/* REIT 模型不用逐年序列，输入框不显示，免得改了没反应 */}
              {!isReitFfo && (
                <label className="flex flex-col gap-1">
                  <span className="text-[var(--text-secondary)] font-medium">前 {forecastHorizon} 年{isResidualIncome ? '逐年 ROE' : '逐年增长率'} (%)</span>
                  <input type="text" value={customGrowthRates} onChange={(e) => setCustomGrowthRates(e.target.value)} placeholder={isResidualIncome ? '例如: 12, 11.5, 11, 10.5, 10' : '例如: 18, 14, 10, 8, 6'} className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs text-[var(--text-primary)]" />
                </label>
              )}
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)] font-medium">标的 Beta 系数</span>
                <input type="number" step="0.01" min="0.5" max="3" value={customBeta} onChange={(e) => setCustomBeta(Number(e.target.value))} className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs text-[var(--text-primary)]" />
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-[var(--text-secondary)] font-medium">无风险利率 Rf (%)</span>
                <input type="number" step="0.01" min="0.1" max="15" value={customRiskFreeRate} onChange={(e) => setCustomRiskFreeRate(Number(e.target.value))} className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2.5 py-1 text-xs text-[var(--text-primary)]" />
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

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1">
        <div className="ice-block p-4 rounded-xl space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-[var(--border-color)]">
            <span className="text-xs font-bold text-[var(--text-primary)]">加权平均资本成本 (WACC)</span>
            <span
              className="text-xs px-1.5 py-0.5 rounded font-mono bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-slate-700"
              title={wacc?.beta_basis_zh || 'CAPM 模型'}
            >
              {wacc?.beta_basis?.startsWith('SHRUNK') ? `行业校准 Beta ${wacc.beta}` : `CAPM Beta ${wacc?.beta ?? '—'}`}
            </span>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">WACC 综合折现率</span>
              <span className="font-mono font-bold text-[var(--text-primary)]">{wacc?.wacc_pct}%</span>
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
            {wacc?.equity_risk_premium_pct != null && (
              <div className="flex items-center justify-between" title={wacc.erp_basis_zh}>
                <span className="text-[var(--text-secondary)]">
                  风险溢价（{wacc.erp_basis === 'MARKET_IMPLIED' ? '市场隐含' : '长期常规'}）
                </span>
                <span className="font-mono">{wacc.equity_risk_premium_pct}%</span>
              </div>
            )}
            {wacc?.long_run_wacc_pct != null && !isResidualIncome && !isReitFfo && (
              <div className="flex items-center justify-between">
                <span className="text-[var(--text-secondary)]">长期常规资本成本（保守底价用）</span>
                <span className="font-mono">{wacc.long_run_wacc_pct}%</span>
              </div>
            )}
            {wacc?.market_premium_over_long_run_pct != null && (
              <div className="pt-1.5 border-t border-[var(--border-color)]/50 text-xs text-[var(--text-muted)]">
                按长期常规回报衡量，全市场整体{wacc.market_premium_over_long_run_pct >= 0 ? '偏贵' : '偏便宜'}{' '}
                {Math.abs(wacc.market_premium_over_long_run_pct)}%；中性价衡量的是相对市场的贵贱。
              </div>
            )}
            {wacc?.beta_basis_zh && (
              <div className="pt-1.5 border-t border-[var(--border-color)]/50 text-xs text-[var(--text-muted)] flex items-center justify-between gap-2">
                <span className="truncate">{wacc.beta_basis_zh}</span>
                {wacc.realized_vol_60d_pct != null && (
                  <span className="font-mono shrink-0">60D波动率: {formatPct(wacc.realized_vol_60d_pct, { digits: 1 })}</span>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="ice-block p-4 rounded-xl space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-[var(--border-color)]">
            <span className="text-xs font-bold text-[var(--text-primary)]">杜邦分析与盈利质量透视</span>
            <span className="text-xs px-1.5 py-0.5 rounded font-mono bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-slate-700">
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

      <FinancialStatementsSection analysis={analysis} facts={facts} activeValuation={activeValuation} sym={sym} />
    </div>
  )
}
