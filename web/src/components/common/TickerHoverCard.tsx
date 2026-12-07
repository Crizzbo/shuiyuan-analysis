import React, { useState, useRef, useEffect, useLayoutEffect, useCallback } from 'react'
import { createPortal } from 'react-dom'
import { Sparkline } from './Sparkline'
import { api } from '../../services/api'
import type { TickerSparklineData } from '../../types/api'
import { extractCanonicalTicker, formatMoney, formatPct } from '../../utils/format'

const sparkCache = new Map<string, TickerSparklineData>()

export interface TickerHoverCardProps {
  ticker: string
  children: React.ReactNode
  onSelectTicker?: (ticker: string) => void
  market?: string
}

// 常用龙头基础标签（仅保留中文简称与市场属性，严禁硬编码虚假静态报价）
const TICKER_LABELS: Record<
  string,
  { name: string; market: 'US' | 'JP'; balanced: boolean; stage: string }
> = {
  NVDA: { name: '英伟达 (NVIDIA)', market: 'US', balanced: true, stage: '第二阶段跟踪' },
  AAPL: { name: '苹果公司 (Apple)', market: 'US', balanced: true, stage: '多头跟踪' },
  MSFT: { name: '微软 (Microsoft)', market: 'US', balanced: true, stage: '多头跟踪' },
  VRT: { name: '维谛技术 (Vertiv)', market: 'US', balanced: true, stage: 'AI 电力温控' },
  '8035': { name: '东京电子 (Tokyo Electron)', market: 'JP', balanced: true, stage: '半导体设备' },
  '6857': { name: '爱德万测试 (Advantest)', market: 'JP', balanced: true, stage: 'AI 测试设备' },
  '7203': { name: '丰田汽车 (Toyota)', market: 'JP', balanced: true, stage: '日本旗舰制造' },
  '9984': { name: '软银集团 (SoftBank)', market: 'JP', balanced: true, stage: 'AI 基础设施' },
  TSM: { name: '台积电 (TSMC)', market: 'US', balanced: true, stage: '先进制程代工' },
  SMCI: { name: '超微电脑 (SMCI)', market: 'US', balanced: false, stage: '待核验复核' },
}

/**
 * 纯本地轻量即时决策悬停卡片 (Contextual Ticker Hover Card)
 * 鼠标悬停 200ms 即时浮出决策底稿，无需切屏即可快速获悉现价、平账状态与主升阶段
 */
export const TickerHoverCard: React.FC<TickerHoverCardProps> = ({
  ticker,
  children,
  onSelectTicker,
  market: propMarket,
}) => {
  const [isVisible, setIsVisible] = useState(false)
  const timerRef = useRef<number | null>(null)
  const closeTimerRef = useRef<number | null>(null)
  const triggerRef = useRef<HTMLDivElement | null>(null)
  const panelRef = useRef<HTMLDivElement | null>(null)
  const cleanTicker = extractCanonicalTicker(ticker) || ticker.trim().toUpperCase()
  const [remoteSpark, setRemoteSpark] = useState<TickerSparklineData | null>(
    () => sparkCache.get(cleanTicker) ?? null,
  )

  useEffect(() => {
    if (!isVisible) return
    if (sparkCache.has(cleanTicker)) return
    const controller = new AbortController()
    api
      .getTickerSparkline(cleanTicker, controller.signal)
      .then((res) => {
        if (res.ok && res.data) {
          sparkCache.set(cleanTicker, res.data)
          setRemoteSpark(res.data)
        }
      })
      .catch(() => {
        // 忽略取消或缺失归档
      })
    return () => controller.abort()
  }, [isVisible, cleanTicker])

  const staticSnap = TICKER_LABELS[cleanTicker]
  const snap = staticSnap || {
    name: `${cleanTicker} 上市主体`,
    market: (propMarket as 'US' | 'JP') || (/^\d{4}$/.test(cleanTicker) ? 'JP' : 'US'),
    balanced: true,
    stage: '阶段待核验',
  }

  const clearTimers = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current)
      timerRef.current = null
    }
    if (closeTimerRef.current) {
      clearTimeout(closeTimerRef.current)
      closeTimerRef.current = null
    }
  }, [])

  const handleMouseEnter = () => {
    if (closeTimerRef.current) {
      clearTimeout(closeTimerRef.current)
      closeTimerRef.current = null
    }
    if (!timerRef.current && !isVisible) {
      timerRef.current = window.setTimeout(() => {
        timerRef.current = null
        setIsVisible(true)
      }, 200)
    }
  }

  const handleMouseLeave = () => {
    if (timerRef.current) {
      clearTimeout(timerRef.current)
      timerRef.current = null
    }
    closeTimerRef.current = window.setTimeout(() => {
      setIsVisible(false)
    }, 120)
  }

  useEffect(() => () => clearTimers(), [clearTimers])

  useLayoutEffect(() => {
    if (!isVisible) return
    const updatePos = () => {
      const trig = triggerRef.current
      const panel = panelRef.current
      if (!trig || !panel) return
      const rect = trig.getBoundingClientRect()
      const pr = panel.getBoundingClientRect()
      const pw = pr.width || 224
      const ph = pr.height || 180
      const margin = 12
      const gap = 8
      const navSafeTop = 72
      const vw = window.innerWidth
      const vh = window.innerHeight
      let left = rect.left + rect.width / 2 - pw / 2
      left = Math.min(Math.max(margin, left), Math.max(margin, vw - pw - margin))
      let top = rect.top - ph - gap
      if (top < navSafeTop) {
        const belowTop = rect.bottom + gap
        if (belowTop + ph <= vh - margin) {
          top = belowTop
        } else {
          top = Math.max(navSafeTop, vh - ph - margin)
        }
      }
      panel.style.left = `${Math.round(left)}px`
      panel.style.top = `${Math.round(top)}px`
      panel.style.visibility = 'visible'
    }
    updatePos()
    window.addEventListener('scroll', updatePos, true)
    window.addEventListener('resize', updatePos)
    return () => {
      window.removeEventListener('scroll', updatePos, true)
      window.removeEventListener('resize', updatePos)
    }
  }, [isVisible, cleanTicker])

  const liveSpark =
    sparkCache.get(cleanTicker) ?? (remoteSpark?.ticker === cleanTicker ? remoteSpark : null)
  const market =
    liveSpark?.market === 'JP' || liveSpark?.market === 'US' ? liveSpark.market : snap.market
  const displayPrice =
    liveSpark?.price !== null && liveSpark?.price !== undefined ? liveSpark.price : null
  const displayChangePct =
    liveSpark?.change_percent !== null && liveSpark?.change_percent !== undefined
      ? liveSpark.change_percent
      : null
  const isUp = (displayChangePct ?? 0) >= 0
  const sym = market === 'JP' ? '¥' : '$'
  const sparkData =
    liveSpark?.sparkline_data && liveSpark.sparkline_data.length >= 3
      ? liveSpark.sparkline_data
      : null
  const sparkDates =
    liveSpark?.sparkline_dates && liveSpark.sparkline_dates.length >= 3
      ? liveSpark.sparkline_dates
      : undefined

  return (
    <div
      ref={triggerRef}
      className="relative inline-flex items-center"
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
    >
      {children}

      {isVisible && typeof document !== 'undefined' && createPortal(
        <div
          ref={panelRef}
          className="fixed z-[9999] w-56 p-3 bg-white/95 dark:bg-slate-900/95 backdrop-blur-md border border-sky-300/80 dark:border-slate-700 rounded-xl shadow-xl text-left pointer-events-auto animate-in fade-in zoom-in-95 duration-150"
          style={{
            visibility: 'hidden',
            boxShadow:
              'inset 0 1px 1px rgba(255, 255, 255, 1), 0 12px 28px -6px rgba(12, 74, 110, 0.25)',
          }}
          onMouseEnter={handleMouseEnter}
          onMouseLeave={handleMouseLeave}
          onClick={(e) => e.stopPropagation()}
        >
          {/* 顶部标题与代码 */}
          <div className="flex items-center justify-between gap-1 pb-1.5 border-b border-sky-100 dark:border-slate-800">
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="font-mono font-black text-xs text-sky-950 dark:text-sky-200">{cleanTicker}</span>
              <span
                className={`text-[9px] px-1.5 py-0.2 rounded font-bold font-mono ${
                  snap.market === 'US'
                    ? 'bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800'
                    : 'bg-red-50 dark:bg-red-950/60 text-red-700 dark:text-red-300 border border-red-200 dark:border-red-800'
                }`}
              >
                {snap.market}
              </span>
            </div>
            <span
              className={`text-[9px] px-1.5 py-0.2 rounded font-semibold ${
                snap.balanced
                  ? 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800'
                  : 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800'
              }`}
            >
              {snap.balanced ? '勾稽平衡' : '待复核'}
            </span>
          </div>

          <div className="text-[11px] text-[var(--text-secondary)] font-medium truncate mt-1">
            {snap.name}
          </div>

          {/* 中部现价与微走势 */}
          <div className="flex items-center justify-between gap-2 mt-2 pt-1.5 border-t border-sky-100/60 dark:border-slate-800/80">
            <div>
              <div className="font-mono text-xs font-bold text-[var(--text-primary)]">
                {displayPrice !== null
                  ? formatMoney(displayPrice, market)
                  : '待拉取报价'}
              </div>
              <div
                className={`text-[10px] font-mono font-semibold ${
                  displayChangePct === null
                    ? 'text-[var(--text-muted)]'
                    : isUp
                      ? 'text-rose-600 dark:text-rose-400'
                      : 'text-blue-600 dark:text-sky-400'
                }`}
              >
                {displayChangePct !== null
                  ? formatPct(displayChangePct, { digits: 2, signed: true })
                  : '日K线待拉取'}
              </div>
            </div>
            {sparkData ? (
              <div className="flex flex-col items-end">
                <Sparkline
                  data={sparkData}
                  dates={sparkDates}
                  currencySymbol={sym}
                  width={68}
                  height={22}
                  trend={isUp ? 'up' : 'down'}
                  showAnchor={false}
                />
                {liveSpark?.sparkline_period && (
                  <span className="text-[8px] font-mono text-[var(--text-muted)] mt-0.5">
                    {liveSpark.sparkline_period}
                  </span>
                )}
              </div>
            ) : (
              <span className="text-[9px] font-mono text-[var(--text-muted)] px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800/70">
                暂无历史曲线
              </span>
            )}
          </div>

          {/* 底部阶段与快捷直达按钮 */}
          <div className="mt-2.5 pt-1.5 border-t border-sky-100 dark:border-slate-800 flex items-center justify-between text-[10px]">
            <span className="text-[var(--text-muted)] font-mono">{snap.stage}</span>
            {onSelectTicker && (
              <button
                type="button"
                onClick={() => {
                  onSelectTicker(cleanTicker)
                  setIsVisible(false)
                }}
                className="px-2 py-0.5 rounded bg-sky-600 hover:bg-sky-700 text-white font-medium cursor-pointer transition-colors shadow-2xs"
              >
                查看深度投研 ↵
              </button>
            )}
          </div>
        </div>,
        document.body
      )}
    </div>
  )
}
