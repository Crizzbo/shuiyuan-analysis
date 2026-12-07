import type { ValuationCorridor } from '../../types/api'
import { formatMoney, formatPct } from '../../utils/format'

interface ValuationRangeRulerProps {
  corridor: ValuationCorridor
  curPrice: number
  market: string
  mos: number
}

export function ValuationRangeRuler({ corridor, curPrice, market, mos }: ValuationRangeRulerProps) {
  const pFloor = corridor.conservative_floor.value_per_share
  const pBase = corridor.base_fair_value.value_per_share
  const pOpt = corridor.optimistic_target.value_per_share
  const domainVals = [pFloor, pBase, pOpt, curPrice].filter((v) => Number.isFinite(v) && v > 0)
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
  for (const marker of sortedMarkers) {
    let assigned = 2
    for (let r = 0; r < 3; r++) {
      if (marker.pos - rowEnds[r] >= 20) {
        assigned = r
        rowEnds[r] = marker.pos
        break
      }
    }
    if (assigned === 2) rowEnds[2] = marker.pos
    rowMap[marker.key] = assigned
  }
  const maxRow = Math.max(rowMap.floor ?? 0, rowMap.base ?? 0, rowMap.opt ?? 0)
  const rowTopClass = (r: number) => (r === 0 ? 'top-5' : r === 1 ? 'top-10' : 'top-[60px]')
  const alignClass = (pos: number) =>
    pos < 12 ? 'left-0 translate-x-0' : pos > 88 ? 'right-0 translate-x-0' : '-translate-x-1/2'

  return (
    <div className="bg-[var(--bg-card)] border border-[var(--border-color)] rounded-xl p-4 space-y-3">
      <div className="flex items-center justify-between text-xs">
        <div className="flex items-center gap-2">
          <span className="font-bold text-[var(--text-primary)]">内在价值估值区间标尺 (Valuation Range)</span>
          <span className="text-[10px] text-[var(--text-muted)]">现价 vs 保守底价 / 中性公允 / 乐观靶心</span>
        </div>
        <span
          className={`px-2 py-0.5 rounded font-mono font-bold text-[11px] ${
            mos >= 0
              ? 'text-blue-700 dark:text-sky-300 bg-blue-50 dark:bg-sky-950/50 border border-blue-200 dark:border-sky-500/35'
              : 'text-rose-700 dark:text-rose-300 bg-rose-50 dark:bg-rose-950/50 border border-rose-200 dark:border-rose-500/35'
          }`}
        >
          {mos >= 0 ? `安全边际 ${formatPct(mos, { digits: 1, signed: true })}` : `估值溢价 ${formatPct(Math.abs(mos), { digits: 1 })}`}
        </span>
      </div>

      <div className="pt-8 pb-6 px-3">
        <div className="relative w-full h-3 rounded-full bg-slate-200 dark:bg-slate-700/80 overflow-visible">
          <div
            className="absolute top-0 h-3 rounded-l-full bg-blue-100 dark:bg-sky-500/25"
            style={{
              left: `${Math.min(floorPos, basePos)}%`,
              width: `${Math.max(0, Math.abs(basePos - floorPos))}%`,
            }}
          />
          <div
            className="absolute top-0 h-3 rounded-r-full bg-rose-100 dark:bg-rose-500/25"
            style={{
              left: `${Math.min(basePos, optPos)}%`,
              width: `${Math.max(0, Math.abs(optPos - basePos))}%`,
            }}
          />

          <div className="absolute top-0 -mt-1 w-0.5 h-5 bg-blue-500 -translate-x-1/2" style={{ left: `${floorPos}%` }}>
            <div className={`absolute ${rowTopClass(rowMap.floor ?? 0)} ${alignClass(floorPos)} text-[10px] font-mono text-blue-600 dark:text-sky-400 whitespace-nowrap`}>
              <div>底线 {formatMoney(pFloor, market)}</div>
            </div>
          </div>

          <div className="absolute top-0 -mt-1.5 w-1 h-6 bg-slate-800 dark:bg-slate-200 -translate-x-1/2" style={{ left: `${basePos}%` }}>
            <div className={`absolute ${rowTopClass(rowMap.base ?? 0)} ${alignClass(basePos)} text-[10px] font-mono font-bold text-slate-800 dark:text-slate-100 whitespace-nowrap`}>
              <div>公允 {formatMoney(pBase, market)}</div>
            </div>
          </div>

          <div className="absolute top-0 -mt-1 w-0.5 h-5 bg-rose-500 -translate-x-1/2" style={{ left: `${optPos}%` }}>
            <div className={`absolute ${rowTopClass(rowMap.opt ?? 0)} ${alignClass(optPos)} text-[10px] font-mono text-rose-600 dark:text-rose-400 whitespace-nowrap`}>
              <div>靶心 {formatMoney(pOpt, market)}</div>
            </div>
          </div>

          {curPrice > 0 && (
            <div className="absolute top-0 -mt-7 -translate-x-1/2 flex flex-col items-center z-10" style={{ left: `${curPos}%` }}>
              <div
                className={`px-2 py-0.5 rounded font-bold font-mono text-[10px] shadow-sm flex items-center gap-1 whitespace-nowrap ${
                  mos < 0 ? 'bg-rose-600 text-white' : 'bg-blue-600 text-white'
                }`}
              >
                <span>现价</span>
                <span>{formatMoney(curPrice, market)}</span>
              </div>
              <div
                className={`w-0 h-0 border-l-[4px] border-l-transparent border-r-[4px] border-r-transparent border-t-[5px] ${
                  mos < 0 ? 'border-t-rose-600' : 'border-t-blue-600'
                }`}
              />
              <div className={`w-0.5 h-3.5 ${mos < 0 ? 'bg-rose-600/70' : 'bg-blue-600/70'}`} />
            </div>
          )}
        </div>

        <div
          className={`flex items-center justify-between text-[9px] font-mono text-[var(--text-muted)] ${
            maxRow >= 2 ? 'pt-14' : maxRow === 1 ? 'pt-10' : 'pt-7'
          } border-t border-[var(--border-color)]/30 mt-4`}
        >
          <span className="text-blue-600 dark:text-sky-400 font-semibold flex items-center gap-1">
            <span>◀ 深度价值区间 (具备安全边际)</span>
          </span>
          <span className="text-slate-700 dark:text-slate-300 font-semibold">● 基本面公允中枢</span>
          <span className="text-rose-600 dark:text-rose-400 font-semibold flex items-center gap-1">
            <span>景气溢价区间 (估值偏高) ▶</span>
          </span>
        </div>
      </div>
    </div>
  )
}
