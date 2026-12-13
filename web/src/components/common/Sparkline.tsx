import React, { useId, useMemo, useState } from 'react'
import { formatPrice } from '../../utils/format'

export interface SparklineProps {
  data: number[]
  dates?: string[]
  currencySymbol?: string
  width?: number
  height?: number
  className?: string
  trend?: 'up' | 'down' | 'neutral'
  showAnchor?: boolean
  strokeWidth?: number
}

/**
 * 0-Dependency 纯轻量 SVG 趋势微折线图 (Lightweight Sparkline)
 * 遵循 pstack 极简原则，纯数学几何拟合，支持多点收盘曲线、平线居中、交互提示与上涨赤火/下跌冰蓝配色
 */
export const Sparkline: React.FC<SparklineProps> = ({
  data,
  dates,
  currencySymbol = '',
  width = 120,
  height = 32,
  className = '',
  trend,
  showAnchor = true,
  strokeWidth = 1.8,
}) => {
  const uid = useId().replace(/:/g, '')
  const [hoverIdx, setHoverIdx] = useState<number | null>(null)

  const cleanData = useMemo(
    () => (Array.isArray(data) ? data.filter((v): v is number => typeof v === 'number' && Number.isFinite(v)) : []),
    [data]
  )

  const points = useMemo(() => {
    if (cleanData.length < 2) return null

    const min = Math.min(...cleanData)
    const max = Math.max(...cleanData)
    const span = max - min
    const padding = 3

    const innerWidth = Math.max(1, width - padding * 2)
    const innerHeight = Math.max(1, height - padding * 2)

    const coords = cleanData.map((val, idx) => {
      const x = padding + (idx / (cleanData.length - 1)) * innerWidth
      // 当所有采样点相等（横盘无波动）时，垂直居中而非贴底显示
      const y = span > 1e-9 ? padding + (1 - (val - min) / span) * innerHeight : padding + innerHeight / 2
      return { x, y, val, date: dates?.[idx] || '' }
    })

    const pathD = coords.reduce((acc, pt, i) => (i === 0 ? `M ${pt.x} ${pt.y}` : `${acc} L ${pt.x} ${pt.y}`), '')
    const lastX = coords[coords.length - 1].x
    const firstX = coords[0].x
    const bottomY = height
    const areaD = `${pathD} L ${lastX} ${bottomY} L ${firstX} ${bottomY} Z`

    return {
      coords,
      pathD,
      areaD,
      min,
      max,
      lastPt: coords[coords.length - 1],
    }
  }, [cleanData, dates, width, height])

  if (!points) {
    return <div style={{ width, height }} className="bg-slate-200/40 dark:bg-slate-800/40 rounded shrink-0" />
  }

  const isMultiPoint = cleanData.length >= 3
  const first = cleanData[0]
  const last = cleanData[cleanData.length - 1]
  // 首尾相同（涨跌恰好为 0）按“平”画中性灰，与全站涨跌配色一致
  const dir = trend ?? (last > first ? 'up' : last < first ? 'down' : 'neutral')
  const strokeColor = dir === 'neutral' ? '#64748b' : dir === 'up' ? '#dc2626' : '#2563eb'
  const gradientId = `spark-grad-${uid}`
  const activePt = hoverIdx !== null ? points.coords[hoverIdx] : points.lastPt

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className={`overflow-visible shrink-0 select-none ${className}`}
      onMouseLeave={() => setHoverIdx(null)}
    >
      <title>
        {activePt
          ? `${activePt.date ? `${activePt.date}: ` : ''}${formatPrice(activePt.val, currencySymbol)} (区间 ${formatPrice(points.min, currencySymbol)} ~ ${formatPrice(points.max, currencySymbol)}, 共 ${cleanData.length} 点)`
          : ''}
      </title>
      <defs>
        <linearGradient id={gradientId} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor={strokeColor} stopOpacity="0.28" />
          <stop offset="100%" stopColor={strokeColor} stopOpacity="0.0" />
        </linearGradient>
      </defs>

      {isMultiPoint && <path d={points.areaD} fill={`url(#${gradientId})`} />}

      <path
        d={points.pathD}
        fill="none"
        stroke={strokeColor}
        strokeWidth={isMultiPoint ? strokeWidth : 1.5}
        strokeDasharray={isMultiPoint ? undefined : '3 2'}
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {isMultiPoint &&
        points.coords.map((pt, idx) => (
          <rect
            key={idx}
            x={Math.max(0, pt.x - width / (cleanData.length * 2))}
            y={0}
            width={Math.max(2, width / cleanData.length)}
            height={height}
            fill="transparent"
            onMouseEnter={() => setHoverIdx(idx)}
          />
        ))}

      {hoverIdx !== null && activePt && (
        <circle cx={activePt.x} cy={activePt.y} r="2.5" fill={strokeColor} stroke="#ffffff" strokeWidth="1" />
      )}

      {showAnchor && hoverIdx === null && (
        <g transform={`translate(${points.lastPt.x}, ${points.lastPt.y})`}>
          {isMultiPoint && <circle r="4" fill={strokeColor} opacity="0.25" className="animate-ping" />}
          <circle r="2.4" fill={strokeColor} />
          <circle r="1.1" fill="#ffffff" />
        </g>
      )}
    </svg>
  )
}
