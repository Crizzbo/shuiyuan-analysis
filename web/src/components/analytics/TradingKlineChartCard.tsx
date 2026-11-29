import React, { useMemo, useState } from 'react'
import type { OhlcvBarItem, TraderPositionContext, TradingExecutionPlanData } from '../../types/api'

interface TradingKlineChartCardProps {
  ticker: string
  market: string
  sym: string
  ohlcvProbe?: {
    status: string
    ohlcv_bars?: OhlcvBarItem[]
    has_ohlc?: boolean
    has_volume?: boolean
    total_bars?: number
    technical_summary?: {
      as_of_date?: string
      latest_close?: number
      ma20?: number | null
      ma50?: number | null
      ma150?: number | null
      ma200?: number | null
      latest_vol_ratio?: number | null
      period_high?: number
      period_low?: number
      atr14_pct?: number | null
    }
    sepa_telemetry?: {
      pivot_price?: number
      vcp_contraction_footprint?: string
      is_stage_2?: boolean
    }
    archive_period?: string
    currency?: string
    note?: string
  } | null
  executionPlan?: TradingExecutionPlanData | null
  traderContext?: TraderPositionContext | null
}

type RangeKey = '1M' | '3M' | '6M' | '1Y'

const RANGE_COUNT: Record<RangeKey, number> = {
  '1M': 22,
  '3M': 63,
  '6M': 126,
  '1Y': 250,
}

function fmtPx(v: number | null | undefined, sym: string, isJp: boolean): string {
  if (v == null || !Number.isFinite(v)) return '—'
  return isJp ? `${sym}${Math.round(v).toLocaleString()}` : `${sym}${v.toFixed(2)}`
}

function fmtVol(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v) || v <= 0) return '—'
  if (v >= 1e8) return `${(v / 1e8).toFixed(2)}亿`
  if (v >= 1e6) return `${(v / 1e6).toFixed(2)}M`
  if (v >= 1e4) return `${(v / 1e4).toFixed(1)}万`
  return Math.round(v).toLocaleString()
}

export const TradingKlineChartCard: React.FC<TradingKlineChartCardProps> = ({
  ticker,
  market,
  sym,
  ohlcvProbe,
  executionPlan,
  traderContext,
}) => {
  const allBars = useMemo(() => ohlcvProbe?.ohlcv_bars || [], [ohlcvProbe?.ohlcv_bars])
  const [rangeKey, setRangeKey] = useState<RangeKey>('3M')
  const [showMAs, setShowMAs] = useState(true)
  const [showTradeLevels, setShowTradeLevels] = useState(true)
  const [hoverIdx, setHoverIdx] = useState<number | null>(null)

  const isJp = market === 'JP'
  const visibleBars = useMemo(() => {
    const cnt = RANGE_COUNT[rangeKey]
    return allBars.length <= cnt ? allBars : allBars.slice(-cnt)
  }, [allBars, rangeKey])

  const svgW = 860
  const priceH = 260
  const volH = 68
  const padL = 14
  const padR = 68
  const padT = 14
  const padB = 18
  const plotW = svgW - padL - padR

  const levels = executionPlan?.price_levels

  const geom = useMemo(() => {
    if (visibleBars.length < 2) return null

    const lows = visibleBars.map((b) => b.low)
    const highs = visibleBars.map((b) => b.high)
    if (showMAs) {
      for (const b of visibleBars) {
        if (b.ma20) { highs.push(b.ma20); lows.push(b.ma20) }
        if (b.ma50) { highs.push(b.ma50); lows.push(b.ma50) }
        if (b.ma150) { highs.push(b.ma150); lows.push(b.ma150) }
        if (b.ma200) { highs.push(b.ma200); lows.push(b.ma200) }
      }
    }
    const pMinRaw = Math.min(...lows)
    const pMaxRaw = Math.max(...highs)
    const pPad = Math.max((pMaxRaw - pMinRaw) * 0.06, pMaxRaw * 0.01)
    const yMin = pMinRaw - pPad
    const yMax = pMaxRaw + pPad
    const ySpan = Math.max(1e-6, yMax - yMin)

    const toY = (px: number) => padT + (1 - (px - yMin) / ySpan) * (priceH - padT - padB)
    const stepX = plotW / Math.max(1, visibleBars.length)
    const toX = (i: number) => padL + (i + 0.5) * stepX
    const candleW = Math.max(2, Math.min(9, stepX * 0.62))

    const maxVol = Math.max(1, ...visibleBars.map((b) => b.volume || 0), ...visibleBars.map((b) => b.vol_ma50 || 0))
    const volTop = 6
    const volInnerH = volH - 12
    const toVolY = (v: number) => volTop + (1 - Math.min(1, v / maxVol)) * volInnerH

    const buildMaPath = (key: 'ma20' | 'ma50' | 'ma150' | 'ma200') => {
      let d = ''
      visibleBars.forEach((b, i) => {
        const val = b[key]
        if (typeof val === 'number' && Number.isFinite(val)) {
          const cmd = d ? 'L' : 'M'
          d += `${cmd} ${toX(i).toFixed(1)} ${toY(val).toFixed(1)} `
        }
      })
      return d.trim()
    }

    const volMaPath = (() => {
      let d = ''
      visibleBars.forEach((b, i) => {
        if (typeof b.vol_ma50 === 'number' && Number.isFinite(b.vol_ma50) && b.vol_ma50 > 0) {
          const cmd = d ? 'L' : 'M'
          d += `${cmd} ${toX(i).toFixed(1)} ${toVolY(b.vol_ma50).toFixed(1)} `
        }
      })
      return d.trim()
    })()

    const refLines: Array<{ label: string; price: number; color: string; dash: string; rawY: number; pillY: number }> = []
    if (showTradeLevels) {
      const candLines: Array<{ label: string; price: number | null | undefined; color: string; dash: string }> = [
        { label: '追高上限 +5%', price: levels?.extended_limit_price, color: '#f59e0b', dash: '4 3' },
        { label: 'Pivot 突破枢轴', price: levels?.pivot_price ?? ohlcvProbe?.sepa_telemetry?.pivot_price, color: '#0ea5e9', dash: '5 3' },
        { label: 'Chandelier 止盈', price: levels?.chandelier_stop_price, color: '#10b981', dash: '3 3' },
        { label: 'SEPA 硬止损', price: levels?.hard_stop_loss_price, color: '#f43f5e', dash: '4 3' },
      ]
      const primaryPos = traderContext?.open_positions?.[0]
      if (primaryPos) {
        candLines.push(
          { label: '实盘成本', price: primaryPos.entry_price, color: '#6366f1', dash: '2 2' },
          { label: '持仓止损', price: primaryPos.stop_price, color: '#dc2626', dash: 'none' }
        )
        if (primaryPos.target_price != null) {
          candLines.push({ label: '持仓目标', price: primaryPos.target_price, color: '#059669', dash: '5 2' })
        }
      }
      if (traderContext?.watchlist_alert?.alert_above != null) {
        candLines.push({ label: '盯盘上限', price: traderContext.watchlist_alert.alert_above, color: '#d97706', dash: '2 3' })
      }
      if (traderContext?.watchlist_alert?.alert_below != null) {
        candLines.push({ label: '盯盘下限', price: traderContext.watchlist_alert.alert_below, color: '#7c3aed', dash: '2 3' })
      }
      for (const rl of candLines) {
        if (typeof rl.price === 'number' && Number.isFinite(rl.price) && rl.price >= yMin && rl.price <= yMax) {
          const ry = Math.max(padT + 8, Math.min(priceH - padB - 8, toY(rl.price)))
          refLines.push({ label: rl.label, price: rl.price, color: rl.color, dash: rl.dash, rawY: ry, pillY: ry })
        }
      }
      // 自上而下避让：防止右侧价格浮标彼此重叠
      refLines.sort((a, b) => a.rawY - b.rawY)
      const minGap = 17
      for (let i = 1; i < refLines.length; i++) {
        if (refLines[i].pillY - refLines[i - 1].pillY < minGap) {
          refLines[i].pillY = refLines[i - 1].pillY + minGap
        }
      }
      const maxPillY = priceH - padB - 8
      if (refLines.length > 0 && refLines[refLines.length - 1].pillY > maxPillY) {
        refLines[refLines.length - 1].pillY = maxPillY
        for (let i = refLines.length - 2; i >= 0; i--) {
          if (refLines[i + 1].pillY - refLines[i].pillY < minGap) {
            refLines[i].pillY = Math.max(padT + 8, refLines[i + 1].pillY - minGap)
          }
        }
      }
    }

    const gridTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => {
      const priceVal = yMin + t * ySpan
      const y = toY(priceVal)
      const occluded = refLines.some((rl) => Math.abs(rl.pillY - y) < 15)
      return { y, priceVal, showLabel: !occluded }
    })

    return {
      yMin,
      yMax,
      stepX,
      candleW,
      toX,
      toY,
      toVolY,
      ma20Path: buildMaPath('ma20'),
      ma50Path: buildMaPath('ma50'),
      ma150Path: buildMaPath('ma150'),
      ma200Path: buildMaPath('ma200'),
      volMaPath,
      closeLinePath: visibleBars.map((b, i) => `${i === 0 ? 'M' : 'L'} ${toX(i).toFixed(1)} ${toY(b.close).toFixed(1)}`).join(' '),
      gridTicks,
      refLines,
    }
  }, [visibleBars, showMAs, showTradeLevels, levels, ohlcvProbe?.sepa_telemetry?.pivot_price, traderContext, plotW])

  const activeIdx = hoverIdx !== null && hoverIdx >= 0 && hoverIdx < visibleBars.length ? hoverIdx : visibleBars.length - 1
  const activeBar = visibleBars[activeIdx]
  const prevBar = activeIdx > 0 ? visibleBars[activeIdx - 1] : null
  const activeChgPct =
    activeBar && prevBar && prevBar.close > 0 ? ((activeBar.close - prevBar.close) / prevBar.close) * 100 : null

  const summary = ohlcvProbe?.technical_summary

  return (
    <div id="sec-kline" className="scroll-mt-16 ice-panel rounded-2xl p-5 shadow-xs space-y-3.5">
      {/* 顶栏标题与控制开关 */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-sky-200/60 dark:border-sky-800/50">
        <div className="flex flex-wrap items-center gap-2">
          <span className="w-2.5 h-2.5 rounded-full bg-sky-500 shadow-[0_0_8px_rgba(14,165,233,0.45)]" />
          <h3 className="text-sm font-bold text-[var(--text-primary)]">
            看盘主图 · {ticker} 日线 OHLCV 与均线交易结构
          </h3>
          <span className="text-[10px] px-2 py-0.5 rounded font-mono bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800">
            {ohlcvProbe?.has_ohlc ? '完整 OHLCV 蜡烛线' : allBars.length > 0 ? '归档收盘走势线' : '待同步日线'}
          </span>
          {summary?.atr14_pct != null && (
            <span className="text-[10px] px-2 py-0.5 rounded font-mono bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)]">
              ATR(14): {summary.atr14_pct}%
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="flex items-center bg-[var(--bg-card)] border border-[var(--border-color)] rounded-lg p-0.5">
            {(['1M', '3M', '6M', '1Y'] as RangeKey[]).map((rk) => (
              <button
                key={rk}
                type="button"
                onClick={() => {
                  setRangeKey(rk)
                  setHoverIdx(null)
                }}
                className={`px-2 py-0.5 rounded text-[11px] font-mono font-bold cursor-pointer transition-all ${
                  rangeKey === rk
                    ? 'bg-sky-600 text-white shadow-2xs'
                    : 'text-[var(--text-secondary)] hover:text-sky-600'
                }`}
              >
                {rk}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setShowMAs((p) => !p)}
            className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border cursor-pointer transition-colors ${
              showMAs
                ? 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border-sky-300 dark:border-sky-700'
                : 'bg-[var(--bg-card)] text-[var(--text-muted)] border-[var(--border-color)]'
            }`}
          >
            均线 MA
          </button>

          <button
            type="button"
            onClick={() => setShowTradeLevels((p) => !p)}
            className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border cursor-pointer transition-colors ${
              showTradeLevels
                ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border-amber-300 dark:border-amber-700'
                : 'bg-[var(--bg-card)] text-[var(--text-muted)] border-[var(--border-color)]'
            }`}
          >
            枢轴/止损线
          </button>
        </div>
      </div>

      {/* 十字星交互 OHLCV HUD 实时读数条 */}
      {activeBar ? (
        <div className="rounded-xl px-3.5 py-2 bg-[var(--bg-card)]/90 border border-[var(--border-color)] flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-[11px] font-mono">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-bold text-[var(--text-primary)]">{activeBar.date}</span>
            <span>开 <strong className="text-[var(--text-primary)]">{fmtPx(activeBar.open, sym, isJp)}</strong></span>
            <span>高 <strong className="text-rose-600 dark:text-rose-400">{fmtPx(activeBar.high, sym, isJp)}</strong></span>
            <span>低 <strong className="text-blue-600 dark:text-sky-400">{fmtPx(activeBar.low, sym, isJp)}</strong></span>
            <span>收 <strong className="text-[var(--text-primary)]">{fmtPx(activeBar.close, sym, isJp)}</strong></span>
            {activeChgPct !== null && (
              <span className={activeChgPct >= 0 ? 'text-rose-600 dark:text-rose-400 font-bold' : 'text-blue-600 dark:text-sky-400 font-bold'}>
                {activeChgPct >= 0 ? '+' : ''}{activeChgPct.toFixed(2)}%
              </span>
            )}
            <span>量 <strong>{fmtVol(activeBar.volume)}</strong></span>
            {activeBar.vol_ratio != null && (
              <span
                className={`px-1.5 py-0.2 rounded text-[10px] font-bold ${
                  activeBar.vol_ratio >= 1.5
                    ? 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-700'
                    : activeBar.vol_ratio <= 0.55
                      ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-700'
                      : 'text-[var(--text-muted)]'
                }`}
              >
                量比 {activeBar.vol_ratio.toFixed(2)}x
              </span>
            )}
          </div>
          {showMAs && (
            <div className="flex flex-wrap items-center gap-2.5 text-[10px]">
              <span className="text-amber-600 dark:text-amber-400">MA20 {fmtPx(activeBar.ma20, sym, isJp)}</span>
              <span className="text-sky-600 dark:text-sky-400">MA50 {fmtPx(activeBar.ma50, sym, isJp)}</span>
              <span className="text-purple-600 dark:text-purple-400">MA150 {fmtPx(activeBar.ma150, sym, isJp)}</span>
              <span className="text-rose-600 dark:text-rose-400">MA200 {fmtPx(activeBar.ma200, sym, isJp)}</span>
            </div>
          )}
        </div>
      ) : null}

      {/* SVG K线 + 成交量主看盘画布 */}
      {!geom ? (
        <div className="h-52 rounded-xl border border-dashed border-[var(--border-color)] flex flex-col items-center justify-center text-xs text-[var(--text-muted)] gap-1.5">
          <span>暂无本地 250 日 OHLCV 日线归档</span>
          <span className="text-[11px]">请点击右上「调度更新」或到「采集中心」同步日线，即可渲染交互 K 线与均线系统</span>
        </div>
      ) : (
        <div className="relative select-none rounded-xl bg-[var(--bg-card)]/60 border border-[var(--border-color)]/80 p-2">
          <svg
            viewBox={`0 0 ${svgW} ${priceH + volH + 10}`}
            className="w-full h-auto block"
            onMouseMove={(e) => {
              const rect = e.currentTarget.getBoundingClientRect()
              if (rect.width <= 0) return
              const relX = ((e.clientX - rect.left) / rect.width) * svgW
              const idx = Math.floor((relX - padL) / geom.stepX)
              if (idx >= 0 && idx < visibleBars.length) {
                setHoverIdx(idx)
              }
            }}
            onMouseLeave={() => setHoverIdx(null)}
          >
            {/* 价格网格与右轴刻度 */}
            {geom.gridTicks.map((gt, gi) => (
              <g key={gi}>
                <line
                  x1={padL}
                  y1={gt.y}
                  x2={svgW - padR}
                  y2={gt.y}
                  stroke="currentColor"
                  className="text-slate-300/45 dark:text-slate-700/60"
                  strokeDasharray="2 3"
                  strokeWidth="1"
                />
                {gt.showLabel && (
                  <text
                    x={svgW - padR + 6}
                    y={gt.y + 3}
                    fontSize="10"
                    fontFamily="ui-monospace, SFMono-Regular, monospace"
                    className="fill-slate-500 dark:fill-slate-400"
                  >
                    {fmtPx(gt.priceVal, sym, isJp)}
                  </text>
                )}
              </g>
            ))}

            {/* 交易关键参考水平线 (Pivot / +5% / Stop / Chandelier) */}
            {geom.refLines.map((rl) => {
              const ry = rl.rawY
              const py = rl.pillY
              return (
                <g key={rl.label}>
                  <line
                    x1={padL}
                    y1={ry}
                    x2={svgW - padR}
                    y2={ry}
                    stroke={rl.color}
                    strokeWidth="1.2"
                    strokeDasharray={rl.dash}
                    opacity="0.85"
                  />
                  {Math.abs(py - ry) > 1 && (
                    <line
                      x1={svgW - padR}
                      y1={ry}
                      x2={svgW - padR + 3}
                      y2={py}
                      stroke={rl.color}
                      strokeWidth="1"
                      opacity="0.75"
                    />
                  )}
                  <rect
                    x={svgW - padR + 2}
                    y={py - 8}
                    width={padR - 4}
                    height="15"
                    rx="3"
                    fill={rl.color}
                    opacity="0.92"
                  />
                  <text
                    x={svgW - padR + 5}
                    y={py + 3}
                    fontSize="9"
                    fontWeight="bold"
                    fontFamily="ui-monospace, SFMono-Regular, monospace"
                    fill="#ffffff"
                  >
                    {fmtPx(rl.price, sym, isJp)}
                  </text>
                </g>
              )
            })}

            {/* K线蜡烛或收盘线 */}
            {ohlcvProbe?.has_ohlc ? (
              visibleBars.map((bar, idx) => {
                const cx = geom.toX(idx)
                const yHi = geom.toY(bar.high)
                const yLo = geom.toY(bar.low)
                const yOp = geom.toY(bar.open)
                const yCl = geom.toY(bar.close)
                const isUp = bar.close >= bar.open
                const color = isUp ? '#dc2626' : '#2563eb'
                const bodyTop = Math.min(yOp, yCl)
                const bodyH = Math.max(1.5, Math.abs(yCl - yOp))
                return (
                  <g key={bar.date} opacity={hoverIdx === idx ? 1 : 0.92}>
                    <line x1={cx} y1={yHi} x2={cx} y2={yLo} stroke={color} strokeWidth="1.1" />
                    <rect
                      x={cx - geom.candleW / 2}
                      y={bodyTop}
                      width={geom.candleW}
                      height={bodyH}
                      fill={color}
                      rx="0.6"
                    />
                  </g>
                )
              })
            ) : (
              <path
                d={geom.closeLinePath}
                fill="none"
                stroke="#0ea5e9"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            )}

            {/* 移动平均线 MA20 / MA50 / MA150 / MA200 */}
            {showMAs && (
              <g fill="none" strokeLinecap="round" strokeLinejoin="round">
                {geom.ma200Path && <path d={geom.ma200Path} stroke="#e11d48" strokeWidth="1.5" opacity="0.82" />}
                {geom.ma150Path && <path d={geom.ma150Path} stroke="#9333ea" strokeWidth="1.3" opacity="0.78" />}
                {geom.ma50Path && <path d={geom.ma50Path} stroke="#0284c7" strokeWidth="1.6" opacity="0.9" />}
                {geom.ma20Path && <path d={geom.ma20Path} stroke="#d97706" strokeWidth="1.2" opacity="0.82" />}
              </g>
            )}

            {/* 成交量副图 */}
            <g transform={`translate(0, ${priceH + 4})`}>
              <line
                x1={padL}
                y1={0}
                x2={svgW - padR}
                y2={0}
                stroke="currentColor"
                className="text-slate-300/60 dark:text-slate-700/70"
                strokeWidth="1"
              />
              {ohlcvProbe?.has_volume &&
                visibleBars.map((bar, idx) => {
                  const cx = geom.toX(idx)
                  const vy = geom.toVolY(bar.volume)
                  const vh = Math.max(1, volH - 6 - vy)
                  const isUp = bar.close >= bar.open
                  const isDry = (bar.vol_ratio ?? 1) <= 0.55
                  const isSurge = (bar.vol_ratio ?? 1) >= 1.5
                  const vColor = isSurge
                    ? '#f43f5e'
                    : isDry
                      ? '#10b981'
                      : isUp
                        ? 'rgba(220, 38, 38, 0.55)'
                        : 'rgba(37, 99, 235, 0.55)'
                  return (
                    <rect
                      key={`v-${bar.date}`}
                      x={cx - geom.candleW / 2}
                      y={vy}
                      width={geom.candleW}
                      height={vh}
                      fill={vColor}
                      rx="0.5"
                    />
                  )
                })}
              {geom.volMaPath && (
                <path d={geom.volMaPath} fill="none" stroke="#f59e0b" strokeWidth="1.2" strokeDasharray="3 2" />
              )}
              <text
                x={svgW - padR + 6}
                y={16}
                fontSize="9"
                fontFamily="ui-monospace, SFMono-Regular, monospace"
                className="fill-slate-400"
              >
                成交量
              </text>
              {visibleBars.length >= 2 && (
                <>
                  <text x={padL} y={volH + 3} fontSize="9" fontFamily="ui-monospace" className="fill-slate-400">
                    {visibleBars[0].date}
                  </text>
                  <text
                    x={svgW - padR - 64}
                    y={volH + 3}
                    fontSize="9"
                    fontFamily="ui-monospace"
                    className="fill-slate-400"
                  >
                    {visibleBars[visibleBars.length - 1].date}
                  </text>
                </>
              )}
            </g>

            {/* 十字星准线 */}
            {hoverIdx !== null && activeBar && (
              <g pointerEvents="none">
                <line
                  x1={geom.toX(hoverIdx)}
                  y1={padT}
                  x2={geom.toX(hoverIdx)}
                  y2={priceH + volH}
                  stroke="#0ea5e9"
                  strokeWidth="1"
                  strokeDasharray="3 3"
                />
                <line
                  x1={padL}
                  y1={geom.toY(activeBar.close)}
                  x2={svgW - padR}
                  y2={geom.toY(activeBar.close)}
                  stroke="#0ea5e9"
                  strokeWidth="1"
                  strokeDasharray="3 3"
                />
                <circle cx={geom.toX(hoverIdx)} cy={geom.toY(activeBar.close)} r="3.5" fill="#0ea5e9" stroke="#fff" strokeWidth="1.2" />
              </g>
            )}
          </svg>
        </div>
      )}

      {/* 底部图例与周期说明 */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-[var(--text-muted)]">
        <div className="flex flex-wrap items-center gap-3 font-mono">
          {showTradeLevels && (
            <>
              <span className="text-sky-600 dark:text-sky-400">━ 枢轴买点 (Pivot)</span>
              <span className="text-amber-600 dark:text-amber-400">━ +5% 追高上线</span>
              <span className="text-emerald-600 dark:text-emerald-400">━ Chandelier 移动止盈</span>
              <span className="text-rose-600 dark:text-rose-400">━ SEPA 止损底线</span>
              {traderContext?.open_positions?.[0] && (
                <span className="text-indigo-600 dark:text-indigo-400 font-semibold">
                  ━ 实盘成本 {fmtPx(traderContext.open_positions[0].entry_price, sym, isJp)} · 持仓止损 {fmtPx(traderContext.open_positions[0].stop_price, sym, isJp)}
                  {traderContext.open_positions[0].r_multiple != null
                    ? ` (${traderContext.open_positions[0].r_multiple >= 0 ? '+' : ''}${traderContext.open_positions[0].r_multiple}R)`
                    : ''}
                </span>
              )}
            </>
          )}
          {ohlcvProbe?.has_volume && (
            <span>｜ 量柱：红绿标注放量 (≥1.5x) / 地量 (≤0.55x) · 黄虚线 MA50 均量</span>
          )}
        </div>
        <span className="font-mono">{ohlcvProbe?.archive_period || `${visibleBars.length} 交易日`}</span>
      </div>
    </div>
  )
}

export default TradingKlineChartCard
