import type { AutomatedValuationData, CompanyAnalysisData } from '../../types/api'
import { currencyCodeToSymbol } from './statementUtils'

function fmtMoneyCompact(val: number | null | undefined, sym: string): string {
  if (val == null || !Number.isFinite(val)) return '—'
  const abs = Math.abs(val)
  const sign = val < 0 ? '-' : ''
  if (abs >= 1e9) return `${sign}${sym}${(abs / 1e9).toFixed(2)}B`
  if (abs >= 1e6) return `${sign}${sym}${(abs / 1e6).toFixed(1)}M`
  return `${sign}${sym}${abs.toLocaleString(undefined, { maximumFractionDigits: 0 })}`
}

function fmtSignedPct(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val)) return '—'
  return `${val > 0 ? '+' : ''}${val.toFixed(1)}%`
}

interface Props {
  analysis: CompanyAnalysisData
  activeValuation: AutomatedValuationData | null | undefined
  sym: string
}

export function FinancialHistoryAndMultiplesSection({ analysis, activeValuation, sym }: Props) {
  const history = analysis?.quantitative_probes?.financial_audit?.historical_series || []
  const latestQ = analysis?.quantitative_probes?.financial_audit?.latest_quarter
  const qSym = currencyCodeToSymbol((latestQ as { currency?: string } | null | undefined)?.currency, sym)
  const histSym = currencyCodeToSymbol((history[0] as { currency?: string } | undefined)?.currency, sym)
  const mults = activeValuation?.valuation_multiples
  const diags = activeValuation?.valuation_diagnostics || []

  if (!history.length && !mults && !diags.length && !latestQ) return null

  return (
    <div className="space-y-3 pt-2 border-t border-[var(--border-color)]/60">
      {/* 0. 最新单季 10-Q/10-K 脉冲（防年报滞后） */}
      {latestQ && (
        <div className="rounded-lg border border-sky-200/80 dark:border-sky-800/70 bg-sky-50/70 dark:bg-sky-950/30 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-sky-800 dark:text-sky-300">⚡ 最新单季财报脉冲</span>
            <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-sky-100 dark:bg-sky-900/70 text-sky-700 dark:text-sky-300">
              {latestQ.frame} · {latestQ.period_end} ({latestQ.form})
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-3 font-mono">
            <span>
              单季营收 <strong className="text-[var(--text-primary)]">{fmtMoneyCompact(latestQ.revenue, qSym)}</strong>
              {latestQ.revenue_yoy_pct != null && (
                <span className={`ml-1.5 font-bold ${latestQ.revenue_yoy_pct >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}`}>
                  YoY {fmtSignedPct(latestQ.revenue_yoy_pct)}
                </span>
              )}
            </span>
            {latestQ.operating_margin_pct != null && (
              <span className="text-[var(--text-secondary)]">
                营业利润率 <strong>{latestQ.operating_margin_pct.toFixed(1)}%</strong>
              </span>
            )}
            {latestQ.net_income != null && (
              <span className={latestQ.net_income >= 0 ? 'text-[var(--text-secondary)]' : 'text-rose-600 dark:text-rose-400'}>
                单季净利 <strong>{fmtMoneyCompact(latestQ.net_income, qSym)}</strong>
              </span>
            )}
          </div>
        </div>
      )}
      {/* 1. 相对估值倍数与 ROIC vs WACC 价值创造率 */}
      {mults && (
        <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5 text-xs">
          <div className="ice-block rounded-lg p-2.5">
            <div className="text-[10px] text-[var(--text-muted)]">EV / Sales (市销)</div>
            <div className="font-mono font-bold text-sm text-[var(--text-primary)] mt-0.5">
              {mults.ev_to_sales != null ? `${mults.ev_to_sales.toFixed(2)}x` : '—'}
            </div>
          </div>
          <div className="ice-block rounded-lg p-2.5">
            <div className="text-[10px] text-[var(--text-muted)]">EV / EBIT</div>
            <div className="font-mono font-bold text-sm text-[var(--text-primary)] mt-0.5">
              {mults.ev_to_ebit != null ? `${mults.ev_to_ebit.toFixed(1)}x` : '—'}
            </div>
          </div>
          <div
            className="ice-block rounded-lg p-2.5"
            title={
              mults.sbc_adjusted && mults.stock_based_compensation
                ? `已扣除股权激励 (SBC ${fmtMoneyCompact(mults.stock_based_compensation, sym)}) 按真实股东自由现金流重算`
                : undefined
            }
          >
            <div className="text-[10px] text-[var(--text-muted)]">
              {mults.sbc_adjusted ? 'EV / 股东 FCF (扣SBC)' : 'EV / 实测 FCF'}
            </div>
            <div className="font-mono font-bold text-sm text-[var(--text-primary)] mt-0.5">
              {mults.ev_to_fcf != null ? `${mults.ev_to_fcf.toFixed(1)}x` : '—'}
            </div>
          </div>
          <div className="ice-block rounded-lg p-2.5">
            <div className="text-[10px] text-[var(--text-muted)]">FCF 自由现金流率</div>
            <div
              className={`font-mono font-bold text-sm mt-0.5 ${
                (mults.fcf_yield_pct ?? 0) >= 5
                  ? 'text-emerald-700 dark:text-emerald-300'
                  : (mults.fcf_yield_pct ?? 0) < 0
                    ? 'text-rose-700 dark:text-rose-300'
                    : 'text-[var(--text-primary)]'
              }`}
            >
              {mults.fcf_yield_pct != null ? `${mults.fcf_yield_pct.toFixed(2)}%` : '—'}
            </div>
          </div>
          <div
            className="ice-block rounded-lg p-2.5"
            title={
              mults.roic_distorted_by_buyback && mults.nopat_to_assets_pct != null
                ? `连续大额股票回购致净资产缩水，建议参照 NOPAT/总资产 ${mults.nopat_to_assets_pct.toFixed(2)}%`
                : undefined
            }
          >
            <div className="flex items-center justify-between gap-1 text-[10px] text-[var(--text-muted)]">
              <span>{mults.roic_distorted_by_buyback ? 'ROIC (回购失真)' : 'ROIC vs WACC'}</span>
              {mults.roic_distorted_by_buyback && mults.nopat_to_assets_pct != null && (
                <span className="font-mono text-[9px] px-1 rounded bg-amber-100 dark:bg-amber-950/70 text-amber-800 dark:text-amber-300">
                  ROA {mults.nopat_to_assets_pct.toFixed(1)}%
                </span>
              )}
            </div>
            <div
              className={`font-mono font-bold text-sm mt-0.5 ${
                (mults.roic_minus_wacc_pct ?? 0) >= 2
                  ? 'text-emerald-700 dark:text-emerald-300'
                  : (mults.roic_minus_wacc_pct ?? 0) < 0
                    ? 'text-rose-700 dark:text-rose-300'
                    : 'text-amber-700 dark:text-amber-300'
              }`}
            >
              {mults.roic_pct != null
                ? `${mults.roic_pct.toFixed(1)}% (${fmtSignedPct(mults.roic_minus_wacc_pct)})`
                : '—'}
            </div>
          </div>
          <div className="ice-block rounded-lg p-2.5">
            <div className="text-[10px] text-[var(--text-muted)]">净负债 / EBIT</div>
            <div
              className={`font-mono font-bold text-sm mt-0.5 ${
                (mults.net_debt_to_ebit ?? 0) > 4
                  ? 'text-rose-700 dark:text-rose-300'
                  : (mults.net_debt_to_ebit ?? 0) < 0
                    ? 'text-emerald-700 dark:text-emerald-300'
                    : 'text-[var(--text-primary)]'
              }`}
            >
              {mults.net_debt_to_ebit != null ? `${mults.net_debt_to_ebit.toFixed(1)}x` : '—'}
            </div>
          </div>
        </div>
      )}

      {/* 2. 模型精准校准提示（如负增速解除下限、无形资产摊销校准、小盘流动性溢价） */}
      {diags.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {diags.map((note, idx) => (
            <span
              key={idx}
              className="text-[11px] px-2.5 py-1 rounded-lg bg-amber-50/90 dark:bg-amber-950/40 text-amber-800 dark:text-amber-200 border border-amber-200/80 dark:border-amber-800/70"
            >
              ⚖️ {note}
            </span>
          ))}
        </div>
      )}

      {/* 3. 近 3-4 个完整财年 SEC 10-K/20-F 连续财务演进 */}
      {history.length > 0 && (
        <div className="bg-[var(--bg-card)] rounded-xl border border-[var(--border-color)]/80 overflow-hidden">
          <div className="px-3.5 py-2 border-b border-[var(--border-color)]/60 flex items-center justify-between">
            <span className="text-xs font-bold text-[var(--text-primary)]">
              多年连续财报演进轨迹 ({history.map((h) => `FY${h.fiscal_year}`).join(' → ')})
            </span>
            <span className="text-[10px] text-[var(--text-muted)]">
              直接解析自官方 SEC CompanyFacts 年度连续截面
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-[11px] text-left border-collapse">
              <thead>
                <tr className="border-b border-[var(--border-color)]/70 text-[var(--text-muted)] bg-slate-50/60 dark:bg-slate-900/40">
                  <th className="py-1.5 px-3">财年 (截止日)</th>
                  <th className="py-1.5 px-2.5">营业收入 (YoY)</th>
                  <th className="py-1.5 px-2.5">毛利率</th>
                  <th className="py-1.5 px-2.5">营业利润率</th>
                  <th className="py-1.5 px-2.5">FCF (现金流率)</th>
                  <th className="py-1.5 px-2.5">股本变化 (回购/稀释)</th>
                  <th className="py-1.5 px-2.5">ROIC</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)]/60 font-mono">
                {history.map((row) => (
                  <tr key={row.fiscal_year} className="hover:bg-sky-50/40 dark:hover:bg-sky-950/20">
                    <td className="py-1.5 px-3 font-semibold text-[var(--text-primary)]">
                      FY{row.fiscal_year}{' '}
                      <span className="text-[10px] font-normal text-[var(--text-muted)]">({row.period_end})</span>
                    </td>
                    <td className="py-1.5 px-2.5">
                      <span>{fmtMoneyCompact(row.revenue, histSym)}</span>
                      {row.revenue_yoy_pct != null && (
                        <span
                          className={`ml-1.5 text-[10px] ${
                            row.revenue_yoy_pct >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'
                          }`}
                        >
                          ({fmtSignedPct(row.revenue_yoy_pct)})
                        </span>
                      )}
                    </td>
                    <td className="py-1.5 px-2.5">
                      {row.gross_margin_pct != null ? `${row.gross_margin_pct.toFixed(1)}%` : '—'}
                    </td>
                    <td
                      className={`py-1.5 px-2.5 ${
                        (row.operating_margin_pct ?? 0) < 0 ? 'text-rose-600 dark:text-rose-400 font-semibold' : ''
                      }`}
                    >
                      {row.operating_margin_pct != null ? `${row.operating_margin_pct.toFixed(1)}%` : '—'}
                    </td>
                    <td className="py-1.5 px-2.5">
                      <span>{fmtMoneyCompact(row.free_cash_flow, histSym)}</span>
                      {row.fcf_margin_pct != null && (
                        <span className="ml-1 text-[10px] text-[var(--text-muted)]">({row.fcf_margin_pct.toFixed(1)}%)</span>
                      )}
                    </td>
                    <td className="py-1.5 px-2.5">
                      {row.shares_yoy_pct != null ? (
                        <span
                          className={
                            row.shares_yoy_pct <= -1.0
                              ? 'text-emerald-600 dark:text-emerald-400'
                              : row.shares_yoy_pct >= 3.0
                                ? 'text-amber-600 dark:text-amber-400'
                                : 'text-[var(--text-secondary)]'
                          }
                        >
                          {fmtSignedPct(row.shares_yoy_pct)}
                          {row.shares_yoy_pct <= -1.0 ? ' 回购' : row.shares_yoy_pct >= 3.0 ? ' 稀释' : ''}
                        </span>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td
                      className={`py-1.5 px-2.5 font-semibold ${
                        (row.roic_pct ?? 0) >= 12
                          ? 'text-emerald-600 dark:text-emerald-400'
                          : (row.roic_pct ?? 0) < 0
                            ? 'text-rose-600 dark:text-rose-400'
                            : 'text-[var(--text-primary)]'
                      }`}
                    >
                      {row.roic_pct != null ? `${row.roic_pct.toFixed(1)}%` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
