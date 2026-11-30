import React, { useState } from 'react'
import { api } from '../../services/api'
import type { AutomatedValuationData, PositionSizingPlan, TradingExecutionPlanData } from '../../types/api'

interface TradeExecutionPlannerCardProps {
  ticker: string
  market: string
  sym: string
  plan?: TradingExecutionPlanData | null
  valuation?: AutomatedValuationData | null
  onPositionRecorded?: () => void
}

function fmtMoney(v: number | null | undefined, sym: string, isJp: boolean): string {
  if (v == null || !Number.isFinite(v)) return '—'
  return isJp
    ? `${sym}${Math.round(v).toLocaleString()}`
    : `${sym}${v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

const TradeExecutionPlannerBody: React.FC<{
  ticker: string
  market: string
  sym: string
  plan: TradingExecutionPlanData
  valuation?: AutomatedValuationData | null
  onPositionRecorded?: () => void
}> = ({ ticker, market, sym, plan, valuation, onPositionRecorded }) => {
  const isJp = market === 'JP'
  const lv = plan.price_levels!
  const ch = plan.chandelier_exit

  const [profile, setProfile] = useState<'Standard_Institutional' | 'Aggressive_Small_Cap'>('Standard_Institutional')
  const [capital, setCapital] = useState<number>(isJp ? 10_000_000 : 100_000)
  const [riskPct, setRiskPct] = useState<number>(1.0)
  const [entryPx, setEntryPx] = useState<number>(
    lv.is_within_buy_range ? lv.current_price : lv.pivot_price
  )
  const [stopPx, setStopPx] = useState<number>(lv.hard_stop_loss_price)
  const [targetPx, setTargetPx] = useState<number>(lv.target_profit_price)
  const [sizingResult, setSizingResult] = useState<PositionSizingPlan | null>(
    plan.default_sizing?.institutional || null
  )
  const [sizingError, setSizingError] = useState<string | null>(null)
  const [calculating, setCalculating] = useState(false)
  const [recordingPos, setRecordingPos] = useState(false)
  const [recordFeedback, setRecordFeedback] = useState<string | null>(null)

  const handleSwitchProfile = (nextProfile: 'Standard_Institutional' | 'Aggressive_Small_Cap') => {
    setProfile(nextProfile)
    setEntryPx(lv.is_within_buy_range ? lv.current_price : lv.pivot_price)
    setStopPx(nextProfile === 'Aggressive_Small_Cap' ? lv.aggressive_stop_price : lv.hard_stop_loss_price)
    setTargetPx(nextProfile === 'Aggressive_Small_Cap' ? lv.aggressive_target_price : lv.target_profit_price)
    setSizingResult(
      nextProfile === 'Aggressive_Small_Cap'
        ? plan.default_sizing?.aggressive || null
        : plan.default_sizing?.institutional || null
    )
    setSizingError(null)
    setRecordFeedback(null)
  }

  const handleRecalculate = async (e?: React.FormEvent) => {
    if (e) e.preventDefault()
    setCalculating(true)
    setSizingError(null)
    setRecordFeedback(null)
    try {
      const res = await api.calculatePositionSize({
        account_capital: capital,
        risk_budget_pct: riskPct,
        entry_price: entryPx,
        stop_price: stopPx,
        target_price: targetPx > entryPx ? targetPx : undefined,
        market,
        profile,
      })
      if (res.ok) {
        setSizingResult(res.data)
      } else {
        setSizingError(res.error?.message || '仓位参数非法，请核对价格与风控比例')
      }
    } catch (err) {
      setSizingError(err instanceof Error ? err.message : '计算请求异常')
    } finally {
      setCalculating(false)
    }
  }

  const handleRecordPosition = async () => {
    if (!sizingResult || !sizingResult.is_executable || sizingResult.shares <= 0) return
    setRecordingPos(true)
    setRecordFeedback(null)
    try {
      const res = await api.mutateTraderPositions({
        action: 'open',
        ticker,
        market,
        shares: sizingResult.shares,
        entry_price: entryPx,
        stop_price: stopPx,
        target_price: targetPx > entryPx ? targetPx : null,
        profile,
        risk_budget_pct: riskPct,
        note: `${plan.buy_signal_zh || plan.buy_signal} · ${plan.vcp_footprint || ''}`.trim(),
      })
      if (res.ok) {
        setRecordFeedback(
          `已登记 ${ticker} ${sizingResult.shares.toLocaleString()} 股至实盘跟踪台账 (止损 ${fmtMoney(stopPx, sym, isJp)})`
        )
        onPositionRecorded?.()
      } else {
        setSizingError(res.error?.message || '登记持仓失败')
      }
    } catch (err) {
      setSizingError(err instanceof Error ? err.message : '登记请求失败')
    } finally {
      setRecordingPos(false)
    }
  }

  const sigBadgeCls =
    plan.buy_signal === 'Pivot_Triggered'
      ? 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-300 dark:border-rose-700'
      : plan.buy_signal === 'Extended_Overbought'
        ? 'bg-orange-50 dark:bg-orange-950/60 text-orange-700 dark:text-orange-300 border-orange-300 dark:border-orange-700'
        : plan.buy_signal === 'Watchlist_Forming' || plan.buy_signal === 'Squat_Reversal_Watch'
          ? 'bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border-amber-300 dark:border-amber-700'
          : 'bg-slate-100 dark:bg-slate-800 text-[var(--text-secondary)] border-[var(--border-color)]'

  return (
    <div id="sec-trade-plan" className="scroll-mt-16 ice-panel rounded-2xl p-5 shadow-xs space-y-4">
      {/* 顶栏 */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-sky-200/60 dark:border-sky-800/50">
        <div className="flex flex-wrap items-center gap-2">
          <span className="w-2.5 h-2.5 rounded-full bg-rose-500 shadow-[0_0_8px_rgba(244,63,94,0.45)]" />
          <h3 className="text-sm font-bold text-[var(--text-primary)]">
            选股交易执行计划 · 8项趋势门禁与实盘仓位风控台
          </h3>
          <span className={`text-[10px] px-2 py-0.5 rounded-full border font-bold ${sigBadgeCls}`}>
            {plan.buy_signal_zh || plan.buy_signal}
          </span>
          {plan.vcp_footprint && (
            <span className="text-[10px] px-2 py-0.5 rounded font-mono bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800">
              VCP: {plan.vcp_footprint} · RS {plan.rs_rank ?? '—'}
            </span>
          )}
        </div>
        <span className="text-[11px] font-mono text-[var(--text-muted)]">
          交易所手数单位: {isJp ? '100股/手 (JPX 単元株)' : '1股起买 (US)'}
        </span>
      </div>

      {/* 价值 × 技术双维入场可行性总控横幅 */}
      {valuation && (
        <div className="rounded-xl p-3 border border-sky-200/70 dark:border-sky-800/60 bg-sky-50/50 dark:bg-sky-950/25 flex flex-wrap items-center justify-between gap-2 text-xs">
          {valuation.valuation_corridor?.base_fair_value ? (
            (() => {
              const cor = valuation.valuation_corridor!
              const fv = cor.base_fair_value.value_per_share
              const floorV = cor.conservative_floor.value_per_share
              const mosV = cor.margin_of_safety_pct
              const techOk = lv.is_within_buy_range || plan.buy_signal === 'Pivot_Triggered'
              const valOk = mosV >= 10
              return (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`text-[10px] px-2 py-0.5 rounded font-bold border ${
                        techOk && valOk
                          ? 'bg-emerald-100 dark:bg-emerald-950/70 text-emerald-800 dark:text-emerald-200 border-emerald-300 dark:border-emerald-700'
                          : valOk || techOk
                            ? 'bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border-amber-300 dark:border-amber-700'
                            : 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-800'
                      }`}
                    >
                      {techOk && valOk
                        ? '双共振可执行 (低估 × 买区)'
                        : valOk
                          ? '低估待右侧信号'
                          : techOk
                            ? '趋势破位但估值偏高'
                            : '双维观望'}
                    </span>
                    <span className="font-mono text-[11px] text-[var(--text-secondary)]">
                      中性锚 {fmtMoney(fv, sym, isJp)} · 底线 {fmtMoney(floorV, sym, isJp)} · MoS{' '}
                      <strong className={mosV >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}>
                        {mosV >= 0 ? '+' : ''}{mosV.toFixed(1)}%
                      </strong>
                    </span>
                  </div>
                  <span className="text-[10px] text-[var(--text-muted)] font-mono">
                    {valuation.valuation_mode === 'REIT_FFO' ? 'REIT P/FFO 锚' : 'DCF/ROE 估值锚'} × 枢轴 {fmtMoney(lv.pivot_price, sym, isJp)}
                  </span>
                </>
              )
            })()
          ) : (
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-[var(--text-secondary)]">
              <span className="px-2 py-0.5 rounded bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 font-bold text-[10px]">
                相对估值参考
              </span>
              <span>
                {valuation.valuation_multiples?.ev_to_sales != null
                  ? `EV/Sales ${valuation.valuation_multiples.ev_to_sales.toFixed(2)}x · EV/EBIT ${valuation.valuation_multiples.ev_to_ebit != null ? `${valuation.valuation_multiples.ev_to_ebit.toFixed(1)}x` : '负 EBIT'}`
                  : `P/E ${valuation.valuation_multiples?.p_to_e != null ? `${valuation.valuation_multiples.p_to_e.toFixed(1)}x` : '—'} · P/FCF ${valuation.valuation_multiples?.p_to_fcf != null ? `${valuation.valuation_multiples.p_to_fcf.toFixed(1)}x` : '—'}`}{' '}
                · 请严守硬止损边界执行趋势交易
              </span>
            </div>
          )}
        </div>
      )}

      {/* 两栏布局：左侧 8项趋势门禁 + 价位纪律 | 右侧交互仓位计算器 */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        {/* 左栏：趋势模板 8 项清单 + 关键价格与 Chandelier 止盈 */}
        <div className="xl:col-span-6 space-y-3.5">
          <div className="ice-block rounded-xl p-3.5 space-y-2.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-bold text-[var(--text-primary)]">
                SEPA 8 项趋势模板核验 ({plan.trend_passed_count ?? 0}/{plan.trend_total_count ?? 8})
              </span>
              <span
                className={`text-[10px] px-2 py-0.5 rounded font-semibold border ${
                  plan.trend_template_passed
                    ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-700'
                    : 'bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-700'
                }`}
              >
                {plan.trend_stage_zh}
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-[11px]">
              {(plan.trend_criteria_checks || []).map((chk) => (
                <div
                  key={chk.key}
                  className={`flex items-start gap-1.5 px-2 py-1.5 rounded-lg border leading-snug ${
                    chk.passed
                      ? 'bg-emerald-50/60 dark:bg-emerald-950/25 border-emerald-200/70 dark:border-emerald-800/50 text-emerald-800 dark:text-emerald-200'
                      : 'bg-slate-50/70 dark:bg-slate-900/50 border-[var(--border-color)] text-[var(--text-muted)]'
                  }`}
                >
                  <span className="font-mono font-bold shrink-0 mt-0.2">{chk.passed ? '✓' : '✕'}</span>
                  <span>{chk.label}</span>
                </div>
              ))}
            </div>
          </div>

          {/* 交易纪律关键价位矩阵 + Chandelier 22D 移动止盈 */}
          <div className="ice-block rounded-xl p-3.5 space-y-2.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-bold text-[var(--text-primary)]">战术交易边界与 Chandelier 移动止盈</span>
              <span className="text-[10px] font-mono text-[var(--text-muted)]">
                距枢轴: {lv.current_to_pivot_pct >= 0 ? '+' : ''}{lv.current_to_pivot_pct}%
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs font-mono">
              <div className="p-2 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
                <div className="text-[10px] font-sans text-[var(--text-muted)]">枢轴买点 (Pivot)</div>
                <div className="font-bold text-sky-700 dark:text-sky-300 mt-0.5">{fmtMoney(lv.pivot_price, sym, isJp)}</div>
              </div>
              <div className="p-2 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
                <div className="text-[10px] font-sans text-[var(--text-muted)]">+5% 追高警示上限</div>
                <div className="font-bold text-amber-600 dark:text-amber-400 mt-0.5">{fmtMoney(lv.extended_limit_price, sym, isJp)}</div>
              </div>
              <div className="p-2 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
                <div className="text-[10px] font-sans text-[var(--text-muted)]">SEPA 刚性止损线</div>
                <div className="font-bold text-rose-600 dark:text-rose-400 mt-0.5">
                  {fmtMoney(profile === 'Aggressive_Small_Cap' ? lv.aggressive_stop_price : lv.hard_stop_loss_price, sym, isJp)}
                </div>
              </div>
              <div className="p-2 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
                <div className="text-[10px] font-sans text-[var(--text-muted)]">Chandelier 22D 止盈</div>
                <div className="font-bold text-emerald-700 dark:text-emerald-300 mt-0.5">
                  {ch ? fmtMoney(ch.ratchet_stop_price, sym, isJp) : '—'}
                </div>
              </div>
              <div className="p-2 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
                <div className="text-[10px] font-sans text-[var(--text-muted)]">3R 保本触发价</div>
                <div className="font-bold text-[var(--text-primary)] mt-0.5">{fmtMoney(lv.breakeven_trigger_price, sym, isJp)}</div>
              </div>
              <div className="p-2 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
                <div className="text-[10px] font-sans text-[var(--text-muted)]">盈亏比目标靶心</div>
                <div className="font-bold text-emerald-600 dark:text-emerald-400 mt-0.5">
                  {fmtMoney(profile === 'Aggressive_Small_Cap' ? lv.aggressive_target_price : lv.target_profit_price, sym, isJp)}
                </div>
              </div>
            </div>
            {ch && (
              <div className="text-[11px] text-[var(--text-secondary)] pt-1 border-t border-[var(--border-color)]/40">
                吊灯棘轮追踪 (HH22 {fmtMoney(ch.highest_high_period, sym, isJp)} − 3×ATR {fmtMoney(ch.atr_period, sym, isJp)}):{' '}
                <strong className={ch.is_triggered ? 'text-rose-600 dark:text-rose-400' : 'text-emerald-700 dark:text-emerald-300'}>
                  {ch.is_triggered ? '已击穿移动止盈线（触发锁利平仓）' : `缓冲垫 +${ch.profit_cushion_pct}%（持仓守利中）`}
                </strong>
              </div>
            )}
            <p className="text-[11px] text-[var(--text-secondary)] bg-sky-50/70 dark:bg-sky-950/30 p-2.5 rounded-lg border border-sky-200/70 dark:border-sky-800/50 leading-relaxed">
              {plan.narrative_zh || plan.directive_zh}
            </p>
          </div>
        </div>

        {/* 右栏：交互式仓位与风险手数计算器 */}
        <div className="xl:col-span-6 ice-block rounded-xl p-4 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-bold text-[var(--text-primary)]">实盘仓位与下单手数计算器 (Position Sizer)</span>
            <div className="flex items-center gap-1 bg-[var(--bg-card)] p-0.5 rounded-lg border border-[var(--border-color)] text-[10px]">
              <button
                type="button"
                onClick={() => handleSwitchProfile('Standard_Institutional')}
                className={`px-2 py-0.5 rounded font-semibold cursor-pointer ${
                  profile === 'Standard_Institutional' ? 'bg-sky-600 text-white' : 'text-[var(--text-secondary)]'
                }`}
              >
                机构稳健 (7%/3R)
              </button>
              <button
                type="button"
                onClick={() => handleSwitchProfile('Aggressive_Small_Cap')}
                className={`px-2 py-0.5 rounded font-semibold cursor-pointer ${
                  profile === 'Aggressive_Small_Cap' ? 'bg-rose-600 text-white' : 'text-[var(--text-secondary)]'
                }`}
              >
                紧凑高爆 (3.5%/6R)
              </button>
            </div>
          </div>

          <form onSubmit={handleRecalculate} className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs">
            <div>
              <label className="block text-[10px] text-[var(--text-muted)] mb-1">账户总资金 ({sym})</label>
              <input
                type="number"
                min="100"
                step="any"
                value={capital}
                onChange={(e) => setCapital(Number(e.target.value))}
                className="w-full px-2 py-1.5 rounded-lg font-mono bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-primary)]"
              />
            </div>
            <div>
              <label className="block text-[10px] text-[var(--text-muted)] mb-1">单笔风险 (%)</label>
              <input
                type="number"
                min="0.1"
                max="20"
                step="0.1"
                value={riskPct}
                onChange={(e) => setRiskPct(Number(e.target.value))}
                className="w-full px-2 py-1.5 rounded-lg font-mono bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-primary)]"
              />
            </div>
            <div>
              <label className="block text-[10px] text-[var(--text-muted)] mb-1 flex items-center justify-between">
                <span>计划入场价</span>
                <button
                  type="button"
                  onClick={() => setEntryPx(lv.current_price)}
                  className="text-sky-600 hover:underline cursor-pointer"
                >
                  填现价
                </button>
              </label>
              <input
                type="number"
                min="0.01"
                step="any"
                value={entryPx}
                onChange={(e) => setEntryPx(Number(e.target.value))}
                className="w-full px-2 py-1.5 rounded-lg font-mono bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-primary)]"
              />
            </div>
            <div>
              <label className="block text-[10px] text-[var(--text-muted)] mb-1 flex items-center justify-between">
                <span>止损价</span>
                <button
                  type="button"
                  onClick={() => setStopPx(ch?.ratchet_stop_price || lv.hard_stop_loss_price)}
                  className="text-rose-600 hover:underline cursor-pointer"
                >
                  填止损
                </button>
              </label>
              <input
                type="number"
                min="0"
                step="any"
                value={stopPx}
                onChange={(e) => setStopPx(Number(e.target.value))}
                className="w-full px-2 py-1.5 rounded-lg font-mono bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-primary)]"
              />
            </div>
            <div className="col-span-2 sm:col-span-1">
              <label className="block text-[10px] text-[var(--text-muted)] mb-1 flex items-center justify-between">
                <span>止盈靶心</span>
                <span className="flex items-center gap-1">
                  {[2, 3, 5].map((rm) => (
                    <button
                      key={`r-${rm}`}
                      type="button"
                      onClick={() => {
                        if (entryPx > stopPx) {
                          setTargetPx(Number((entryPx + rm * (entryPx - stopPx)).toFixed(2)))
                        }
                      }}
                      className="text-emerald-600 dark:text-emerald-400 hover:underline cursor-pointer font-mono"
                    >
                      {rm}R
                    </button>
                  ))}
                </span>
              </label>
              <input
                type="number"
                min="0"
                step="any"
                value={targetPx}
                onChange={(e) => setTargetPx(Number(e.target.value))}
                className="w-full px-2 py-1.5 rounded-lg font-mono bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-primary)]"
              />
            </div>

            <div className="col-span-2 sm:col-span-5 flex flex-wrap items-center justify-between gap-2 pt-0.5">
              <div className="flex items-center gap-1.5 text-[10px]">
                <span className="text-[var(--text-muted)]">风险快捷:</span>
                {[0.5, 1.0, 1.5, 2.0].map((rp) => (
                  <button
                    key={rp}
                    type="button"
                    onClick={() => setRiskPct(rp)}
                    className={`px-2 py-0.5 rounded border font-mono cursor-pointer ${
                      riskPct === rp
                        ? 'bg-sky-600 text-white border-sky-600'
                        : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)]'
                    }`}
                  >
                    {rp}%
                  </button>
                ))}
              </div>
              <button
                type="submit"
                disabled={calculating}
                className="px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white font-semibold cursor-pointer disabled:opacity-50"
              >
                {calculating ? '测算中…' : '重算下单股数与风险敞口'}
              </button>
            </div>
          </form>

          {sizingError && (
            <div className="p-2.5 rounded-lg bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-xs text-rose-700 dark:text-rose-300">
              {sizingError}
            </div>
          )}

          {sizingResult && (
            <div className="space-y-3 pt-2 border-t border-[var(--border-color)]/50">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 font-mono">
                <div className="p-2.5 rounded-xl bg-[var(--bg-card)] border border-sky-300/70 dark:border-sky-700/60">
                  <div className="text-[10px] font-sans text-[var(--text-muted)]">建议下单数量</div>
                  <div className="text-base font-black text-sky-700 dark:text-sky-300 mt-0.5">
                    {sizingResult.shares.toLocaleString()} 股
                  </div>
                  <div className="text-[10px] text-[var(--text-muted)]">
                    {isJp ? `${sizingResult.lots} 手 (100股/手)` : 'US 整数股'}
                  </div>
                </div>
                <div className="p-2.5 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)]">
                  <div className="text-[10px] font-sans text-[var(--text-muted)]">建仓市值 / 仓位</div>
                  <div className="text-sm font-black text-[var(--text-primary)] mt-0.5">
                    {fmtMoney(sizingResult.position_value, sym, isJp)}
                  </div>
                  <div className="text-[10px] text-[var(--text-muted)]">占比 {sizingResult.position_weight_pct}%</div>
                </div>
                <div className="p-2.5 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)]">
                  <div className="text-[10px] font-sans text-[var(--text-muted)]">最大止损亏损额</div>
                  <div className="text-sm font-black text-rose-600 dark:text-rose-400 mt-0.5">
                    −{fmtMoney(sizingResult.actual_risk_amount, sym, isJp)}
                  </div>
                  <div className="text-[10px] text-[var(--text-muted)]">
                    风险 {sizingResult.actual_risk_pct}% (止损-{sizingResult.stop_distance_pct}%)
                  </div>
                </div>
                <div className="p-2.5 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)]">
                  <div className="text-[10px] font-sans text-[var(--text-muted)]">预期收益 / 盈亏比</div>
                  <div className="text-sm font-black text-emerald-600 dark:text-emerald-400 mt-0.5">
                    +{fmtMoney(sizingResult.expected_profit_amount, sym, isJp)}
                  </div>
                  <div className="text-[10px] text-[var(--text-muted)]">盈亏比 {sizingResult.reward_risk_ratio}:1</div>
                </div>
              </div>

              {sizingResult.blocked_reason && (
                <div className="p-2.5 rounded-lg bg-amber-50 dark:bg-amber-950/35 border border-amber-200 dark:border-amber-800 text-[11px] text-amber-800 dark:text-amber-200">
                  ⚠️ {sizingResult.blocked_reason}
                </div>
              )}

              {sizingResult.holistic_regime_budget && (
                <div className="p-2.5 rounded-lg bg-sky-50/70 dark:bg-sky-950/30 border border-sky-200/80 dark:border-sky-800/60 text-[11px] text-[var(--text-secondary)] flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-bold text-[var(--text-primary)]">全盘六维仓位预算约束：</span>
                    <span>
                      {sizingResult.holistic_regime_budget.overall_stance_zh || sizingResult.holistic_regime_budget.overall_stance}
                      {' · '}模型 <span className="font-mono font-semibold">{sizingResult.holistic_regime_budget.recommended_strategy_model}</span>
                      {' · '}建议全盘权益上限 <span className="font-mono font-bold text-sky-700 dark:text-sky-300">{sizingResult.holistic_regime_budget.suggested_equity_exposure_pct}%</span>
                      （约 {fmtMoney(sizingResult.holistic_regime_budget.regime_equity_cap_amount, sym, isJp)}）
                    </span>
                  </div>
                  {sizingResult.position_weight_pct > sizingResult.holistic_regime_budget.suggested_equity_exposure_pct && (
                    <span className="text-[10px] px-2 py-0.5 rounded font-semibold bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800">
                      单笔仓位 ({sizingResult.position_weight_pct}%) 超出全盘上限，建议缩减手数
                    </span>
                  )}
                </div>
              )}

              {sizingResult.tranches && sizingResult.tranches.length > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-sans font-semibold text-[var(--text-secondary)]">分批建仓路线:</span>
                    {sizingResult.tranches.map((tr) => (
                      <span
                        key={tr.stage}
                        className="px-2 py-0.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-primary)]"
                      >
                        {tr.stage} @ {fmtMoney(tr.trigger_price, sym, isJp)} · <strong>{tr.shares}股</strong>
                      </span>
                    ))}
                  </div>
                  {sizingResult.is_executable && sizingResult.shares > 0 && (
                    <button
                      type="button"
                      disabled={recordingPos}
                      onClick={() => void handleRecordPosition()}
                      className="px-3 py-1 rounded-lg font-sans text-[11px] font-semibold bg-emerald-600 hover:bg-emerald-500 text-white cursor-pointer disabled:opacity-50 transition-colors shrink-0"
                    >
                      {recordingPos ? '记账中…' : '+ 记入实盘跟踪账本'}
                    </button>
                  )}
                </div>
              )}

              {recordFeedback && (
                <div className="p-2 rounded-lg bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-[11px] text-emerald-700 dark:text-emerald-300 font-semibold">
                  ✓ {recordFeedback}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

export const TradeExecutionPlannerCard: React.FC<TradeExecutionPlannerCardProps> = ({
  ticker,
  market,
  sym,
  plan,
  valuation,
  onPositionRecorded,
}) => {
  if (!plan || plan.status !== 'READY' || !plan.price_levels) {
    return null
  }
  return (
    <TradeExecutionPlannerBody
      key={`${ticker}:${plan.as_of_date}`}
      ticker={ticker}
      market={market}
      sym={sym}
      plan={plan}
      valuation={valuation}
      onPositionRecorded={onPositionRecorded}
    />
  )
}

export default TradeExecutionPlannerCard
