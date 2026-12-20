import type { AutomatedValuationData, CompanyAnalysisData } from '../types/api'
import { formatMoney } from '../utils/format'
import { showToast } from '../utils/toast'

export function exportResearchMemo(
  analysis: CompanyAnalysisData | null,
  activeValuation: AutomatedValuationData | null | undefined,
  curPrice: number,
  sym: string
): void {
  if (!analysis) return
  const corr = valOrCorr(activeValuation)
  const indProf = analysis.industry_profile
  const quote = analysis.quote
  const generatedAt = quote?.timestamp_iso || quote?.timestamp_formatted || '实时生成'
  const mdLines = [
    `# ${analysis.ticker} (${analysis.company_name}) 买方深度投研备忘录`,
    `- **数据基准时效**: ${generatedAt}`,
    `- **当前报价**: ${formatMoney(curPrice > 0 ? curPrice : null, analysis.market)} (${quote?.freshness?.text_zh ?? '时效未知'})`,
    `- **所属市场与行业**: ${analysis.market} · ${indProf?.sector_name_zh || '—'} / ${indProf?.industry_name_zh || '—'}`,
    '',
    `## 1. ${memoValuationHeading(activeValuation?.valuation_mode)}`,
    corr
      ? `- **中性公允价值**: ${sym}${corr.base_fair_value.value_per_share.toFixed(2)} (保守底线 ${sym}${corr.conservative_floor.value_per_share.toFixed(2)} / 乐观靶心 ${sym}${corr.optimistic_target.value_per_share.toFixed(2)})`
      : `- **状态**: ${analysis.automated_valuation_issue || '未启用 DCF 估值'}`,
    activeValuation?.capital_cost_wacc
      ? `- **WACC 综合折现率**: ${activeValuation.capital_cost_wacc.wacc_pct}% (Ke ${activeValuation.capital_cost_wacc.cost_of_equity_pct}% · Beta ${activeValuation.capital_cost_wacc.beta})`
      : '',
    corr?.valuation_verdict ? `- **核心定性结论**: ${corr.valuation_verdict}` : '',
    '',
    '## 2. 商业护城河与产业链结构',
    analysis.ai_qualitative_analysis?.source_notice?.text ? `- **资料来源**: ${analysis.ai_qualitative_analysis.source_notice.text}` : '',
    `- **商业模式**: ${analysis.ai_qualitative_analysis?.business_model || '—'}`,
    `- **核心驱动与胜负手**: ${analysis.ai_qualitative_analysis?.winner_factor || '—'}`,
    `- **核心催化**: ${(analysis.ai_qualitative_analysis?.catalysts || []).join('；') || '—'}`,
    `- **Kill Switch 风险**: ${(analysis.ai_qualitative_analysis?.kill_switch_risks || []).join('；') || '—'}`,
  ]
    .filter((line) => line !== undefined)
    .join('\n')

  const blob = new Blob([mdLines], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${analysis.ticker}_research_memo.md`
  link.click()
  URL.revokeObjectURL(url)
  showToast({ type: 'success', title: '备忘录导出成功', message: `已保存 ${analysis.ticker}_research_memo.md` })
}

/** 按估值模式给章节标题，REIT 与银行保险不是现金流折现 */
function memoValuationHeading(mode: string | undefined): string {
  if (mode === 'REIT_FFO') return 'REIT P/FFO 估值区间与资本化率'
  if (mode === 'RESIDUAL_INCOME') return '剩余收益 (P/B-ROE) 估值区间与股权成本'
  if (mode === 'RELATIVE_MULTIPLES') return '相对估值倍数'
  return '多阶段 DCF 估值走廊与资本成本'
}

function valOrCorr(val: AutomatedValuationData | null | undefined) {
  return val?.valuation_corridor
}
