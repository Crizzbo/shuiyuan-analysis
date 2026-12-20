import type { AutomatedValuationData, CompanyAnalysisData } from '../../types/api'
import { FinancialHistoryAndMultiplesSection } from './FinancialHistoryAndMultiplesSection'
import { ProspectusSummaryTable } from './ProspectusSummaryTable'
import { currencyCodeToSymbol, fmtStatementValue } from './statementUtils'

export function FinancialStatementsSection({
  analysis,
  facts,
  activeValuation,
  sym,
}: {
  analysis: CompanyAnalysisData
  facts?: AutomatedValuationData['underlying_facts']
  activeValuation?: AutomatedValuationData | null
  sym: string
}) {
  const audit = analysis?.quantitative_probes?.financial_audit
  const m = (audit?.metrics || {}) as Record<string, unknown>
  const hasAny = Boolean(audit?.has_audited_statement || facts)
  // 三表不是官方底账（人工整理档案）时，标题和来源都写明
  const isManual = Boolean(audit?.has_audited_statement && audit?.filing_verified === false)
  const stmtSym = currencyCodeToSymbol(audit?.currency || activeValuation?.currency, sym)

  return (
    <div id="sec-financials" className="scroll-mt-16 ice-panel rounded-2xl p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[var(--border-color)]">
        <div>
          <h3 className="text-sm font-bold text-[var(--text-primary)]">
            {isManual ? '财务三表与平账核验（人工整理资料）' : '官方财务三表底稿与平账核验 (Three-Statement Audit)'}
          </h3>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            原档来源: {facts?.source_filing || audit?.source_filing || '待补全官方披露'}
            {isManual ? '（人工整理、未与原件核对）' : ''}
            {(facts?.period_end || audit?.period) ? ` · 会计期: ${facts?.period_end || audit?.period}` : ''}
          </p>
        </div>
        <span
          className={`text-xs px-2.5 py-0.5 rounded-full font-semibold border ${
            audit?.balance_sheet_balanced === true
              ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-700'
              : audit?.balance_sheet_balanced === false
                ? 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-700'
                : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
          }`}
        >
          {audit?.balance_sheet_balanced === true
            ? '资产 = 负债 + 权益 严格平账'
            : audit?.balance_sheet_balanced === false
              ? `平账偏差 ${audit?.balance_sheet_abs_diff ?? ''}`
              : audit?.prospectus ? '招股书数据，未用于估值' : '等待三表恒等式校验'}
        </span>
      </div>

      {!hasAny && audit?.prospectus ? (
        <ProspectusSummaryTable data={audit.prospectus} />
      ) : !hasAny ? (
        <div className="p-4 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)] text-xs text-[var(--text-muted)]">
          当前标的尚未在本地归档官方三表（10-K/Q 或 EDINET 决算短信），可在【采集中心 → 待补官方财报】中搜索并导入本地官方原档。
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="ice-block rounded-xl p-3.5 space-y-2">
            <div className="text-xs font-bold text-sky-800 dark:text-sky-300 border-b border-[var(--border-color)]/70 pb-1.5">
              利润表核心科目 (Income)
            </div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">营业收入</span><span className="font-mono font-semibold">{fmtStatementValue(facts?.revenue ?? m.revenue, stmtSym)}</span></div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">毛利润 / 毛利率</span><span className="font-mono">{fmtStatementValue(m.gross_profit, stmtSym)} ({m.gross_margin_pct != null ? `${m.gross_margin_pct}%` : '—'})</span></div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">营业利润 (EBIT)</span><span className="font-mono">{fmtStatementValue(facts?.operating_income ?? m.operating_income, stmtSym)} ({m.operating_margin_pct != null ? `${m.operating_margin_pct}%` : '—'})</span></div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">归母净利润</span><span className="font-mono font-bold text-[var(--text-primary)]">{fmtStatementValue(facts?.net_income ?? m.net_income, stmtSym)}</span></div>
          </div>

          <div className="ice-block rounded-xl p-3.5 space-y-2">
            <div className="text-xs font-bold text-emerald-800 dark:text-emerald-300 border-b border-[var(--border-color)]/70 pb-1.5">
              资产负债表勾稽 (Balance Sheet)
            </div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">资产总计 (Assets)</span><span className="font-mono font-semibold">{fmtStatementValue(facts?.total_assets ?? m.total_assets, stmtSym)}</span></div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">负债合计 (Liabilities)</span><span className="font-mono">{fmtStatementValue(facts?.total_liabilities ?? m.total_liabilities, stmtSym)}</span></div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">股东权益 (Equity)</span><span className="font-mono font-bold">{fmtStatementValue(facts?.stockholders_equity ?? m.stockholders_equity, stmtSym)}</span></div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">现金 / 有息债务</span><span className="font-mono">{facts?.cash_formatted || fmtStatementValue(m.cash, stmtSym)} / {facts?.debt_formatted || fmtStatementValue(m.total_debt, stmtSym)}</span></div>
          </div>

          <div className="ice-block rounded-xl p-3.5 space-y-2">
            <div className="text-xs font-bold text-indigo-800 dark:text-indigo-300 border-b border-[var(--border-color)]/70 pb-1.5">
              现金流量表与股本 (Cash Flow)
            </div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">经营现金流 (OCF)</span><span className="font-mono">{fmtStatementValue(m.operating_cash_flow, stmtSym)}</span></div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">资本开支 (CapEx)</span><span className="font-mono">{fmtStatementValue(m.capex, stmtSym)}</span></div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">自由现金流 (FCF)</span><span className="font-mono font-bold text-sky-700 dark:text-sky-300">{facts?.free_cash_flow_formatted || fmtStatementValue(m.free_cash_flow, stmtSym)}</span></div>
            <div className="flex justify-between"><span className="text-[var(--text-secondary)]">稀释总股数</span><span className="font-mono">{facts?.shares_formatted || (m.shares != null ? String(m.shares) : '—')}</span></div>
          </div>
        </div>
      )}
      <FinancialHistoryAndMultiplesSection analysis={analysis} activeValuation={activeValuation} sym={stmtSym} />
    </div>
  )
}
