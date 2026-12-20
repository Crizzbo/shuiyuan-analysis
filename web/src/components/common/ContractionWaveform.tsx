import React, { useId, useMemo } from 'react'
import { changeDirection, formatPct, formatPrice, changeToneClass } from '../../utils/format'

export interface ContractionWaveformProps {
  contractions?: Array<{ drop_pct: number; duration_days: number }>
  priceSeries?: number[]
  priceDates?: string[]
  archivePeriod?: string
  currencySymbol?: string
  status?: string
  pivotPrice?: number | null
  currentPrice?: number | null
  vcpCode?: string | null
  isStage2?: boolean
  className?: string
}

/**
 * 0-Dependency 纯轻量 OHLCV 真实走势与 VCP 形态结构图
 * 优先渲染真实多日收盘价格曲线；绝不虚构固定正向突破波浪，缺失 K 线时诚实呈现待补数提示
 */
export const ContractionWaveform: React.FC<ContractionWaveformProps> = ({
  contractions,
  priceSeries,
  priceDates,
  archivePeriod,
  currencySymbol = '$',
  status,
  pivotPrice,
  currentPrice,
  vcpCode,
  isStage2,
  className = '',
}) => {
  const uid = useId().replace(/:/g, '')
  const gradId = `vcp-wave-grad-${uid}`

  const cleanSeries = useMemo(
    () => (Array.isArray(priceSeries) ? priceSeries.filter((v): v is number => typeof v === 'number' && Number.isFinite(v) && v > 0) : []),
    [priceSeries]
  )
  const hasRealSeries = cleanSeries.length >= 5
  const hasRealContractions = Array.isArray(contractions) && contractions.length >= 2 && isStage2 !== undefined

  const width = 260
  const height = 92
  const padX = 10
  const padY = 12

  const chartGeom = useMemo(() => {
    if (!hasRealSeries) return null
    const allRef = [...cleanSeries]
    if (typeof pivotPrice === 'number' && Number.isFinite(pivotPrice) && pivotPrice > 0) {
      allRef.push(pivotPrice)
    }
    const min = Math.min(...allRef)
    const max = Math.max(...allRef)
    const span = max - min
    const innerW = width - padX * 2
    const innerH = height - padY * 2

    const toY = (v: number) => (span > 1e-9 ? padY + (1 - (v - min) / span) * innerH : padY + innerH / 2)
    const pts = cleanSeries.map((val, idx) => ({
      x: padX + (idx / (cleanSeries.length - 1)) * innerW,
      y: toY(val),
      val,
      date: priceDates?.[idx] || '',
    }))
    const pathD = pts.reduce((acc, pt, idx) => (idx === 0 ? `M ${pt.x} ${pt.y}` : `${acc} L ${pt.x} ${pt.y}`), '')
    const areaD = `${pathD} L ${pts[pts.length - 1].x} ${height - 4} L ${pts[0].x} ${height - 4} Z`
    const firstVal = cleanSeries[0]
    const lastVal = cleanSeries[cleanSeries.length - 1]
    const periodPct = firstVal > 0 ? ((lastVal - firstVal) / firstVal) * 100 : 0

    return {
      pts,
      pathD,
      areaD,
      min,
      max,
      firstVal,
      lastVal,
      periodPct,
      pivotY: typeof pivotPrice === 'number' && Number.isFinite(pivotPrice) && pivotPrice > 0 ? toY(pivotPrice) : null,
      lastPt: pts[pts.length - 1],
    }
  }, [cleanSeries, hasRealSeries, pivotPrice, priceDates])

  if (!chartGeom) {
    return (
      <div className={`p-3 bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl space-y-2 ${className}`}>
        <div className="flex items-center justify-between text-xs">
          <div className="flex items-center gap-1.5 font-bold text-[var(--text-primary)]">
            <span className="w-2 h-2 rounded-full bg-slate-400" />
            <span>K线走势与形态诊断</span>
          </div>
          <span className="px-1.5 py-0.2 rounded text-xs font-mono bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
            待同步日线
          </span>
        </div>
        <div className="h-[88px] rounded-lg border border-dashed border-[var(--border-color)] flex flex-col items-center justify-center text-center px-3 text-xs text-[var(--text-muted)]">
          <span>暂无本地 60 日 / 250 日 OHLCV 收盘序列</span>
          <span className="text-xs mt-0.5">请通过「采集中心 → 日线同步」入库后绘制真实走势曲线</span>
        </div>
      </div>
    )
  }

  const dir = changeDirection(chartGeom.periodPct) ?? 'flat'
  const strokeColor = dir === 'up' ? '#dc2626' : dir === 'down' ? '#2563eb' : '#64748b'
  const badgeLabel =
    status === 'HISTORICAL_ARCHIVE_SERIES'
      ? '历史归档K线'
      : isStage2 === true
      ? '第二阶段主升浪'
      : isStage2 === false
      ? '均线整固 / 非主升'
      : `${cleanSeries.length}日实盘走势`

  const badgeCls =
    isStage2 === true
      ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
      : status === 'HISTORICAL_ARCHIVE_SERIES'
      ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
      : 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-500/35'

  const displayCur = typeof currentPrice === 'number' && Number.isFinite(currentPrice) ? currentPrice : chartGeom.lastVal

  return (
    <div className={`p-3 bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl space-y-2 ${className}`}>
      {/* 顶部标题与状态标签 */}
      <div className="flex flex-wrap items-center justify-between gap-1 text-xs">
        <div className="flex items-center gap-1.5 font-bold text-[var(--text-primary)]">
          <span className={`w-2 h-2 rounded-full ${dir === 'up' ? 'bg-rose-500' : dir === 'down' ? 'bg-blue-500' : 'bg-slate-400'}`} />
          <span className="font-mono">{vcpCode || `${cleanSeries.length}D`}</span>
          <span className={`text-xs font-mono font-bold ${changeToneClass(dir)}`}>
            {formatPct(chartGeom.periodPct, { digits: 1, signed: true })}
          </span>
        </div>
        <div className="flex items-center gap-1.5 font-mono text-xs">
          <span className={`px-1.5 py-0.2 rounded border font-bold ${badgeCls}`}>{badgeLabel}</span>
          {displayCur > 0 && (
            <span className="text-[var(--text-secondary)]">
              末值: <span className="font-bold text-[var(--text-primary)]">{formatPrice(displayCur, currencySymbol)}</span>
            </span>
          )}
          {typeof pivotPrice === 'number' && Number.isFinite(pivotPrice) && pivotPrice > 0 && (
            <span className="text-[var(--text-secondary)]">
              阻力: <span className="font-bold text-rose-600 dark:text-rose-400">{formatPrice(pivotPrice, currencySymbol)}</span>
            </span>
          )}
        </div>
      </div>

      {/* 真实多日 OHLCV 收盘曲线 SVG */}
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="w-full h-auto overflow-visible">
        <title>
          {`${archivePeriod || ''} 收盘区间: ${formatPrice(chartGeom.min, currencySymbol)} ~ ${formatPrice(chartGeom.max, currencySymbol)} (共 ${cleanSeries.length} 个交易日)`}
        </title>
        <defs>
          <linearGradient id={gradId} x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor={strokeColor} stopOpacity="0.22" />
            <stop offset="100%" stopColor={strokeColor} stopOpacity="0.0" />
          </linearGradient>
        </defs>

        {chartGeom.pivotY !== null && (
          <line
            x1={padX}
            y1={chartGeom.pivotY}
            x2={width - padX}
            y2={chartGeom.pivotY}
            stroke="#f43f5e"
            strokeWidth="1"
            strokeDasharray="3 3"
            opacity="0.7"
          />
        )}

        <path d={chartGeom.areaD} fill={`url(#${gradId})`} />

        <path
          d={chartGeom.pathD}
          fill="none"
          stroke={strokeColor}
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
        />

        <g transform={`translate(${chartGeom.lastPt.x}, ${chartGeom.lastPt.y})`}>
          <circle r="4.5" fill={strokeColor} opacity="0.28" className="animate-ping" />
          <circle r="2.8" fill={strokeColor} />
          <circle r="1.2" fill="#ffffff" />
        </g>
      </svg>

      {/* 底部真实区间与收敛描述 */}
      <div className="flex items-center justify-between gap-2 text-xs text-[var(--text-muted)] pt-1 border-t border-[var(--border-color)]/50 font-mono">
        <span className="truncate">
          {hasRealContractions
            ? `回撤波段: ${contractions!.map((c) => `${c.drop_pct}%`).join(' → ')}`
            : `区间低/高: ${formatPrice(chartGeom.min, currencySymbol)} ~ ${formatPrice(chartGeom.max, currencySymbol)}`}
        </span>
        <span className="text-[var(--text-secondary)] shrink-0">
          {archivePeriod || <>{cleanSeries.length} 交易日</>}
        </span>
      </div>
    </div>
  )
}
