import { useState } from 'react'
import { formatNumber, formatPct } from '../../utils/format'
import { trendText } from '../../utils/marketTone'
import type { StockEventMove, StockEventMoves } from '../../types/stockAnalysis'

const cell = 'px-3 py-1.5 text-left'

function MoveRow({ m, faded }: { m: StockEventMove; faded: boolean }) {
  return (
    <tr className={`border-b border-dashed border-[var(--border-color)] ${faded ? 'opacity-60' : ''}`}>
      <td className={`${cell} tabular-nums whitespace-nowrap`}>{m.date}</td>
      <td className={`${cell} whitespace-nowrap`}>{m.label}</td>
      <td className={`${cell} tabular-nums font-semibold whitespace-nowrap ${trendText(m.move)}`}>
        {formatPct(m.move * 100, { signed: true })}
      </td>
      <td className={`${cell} tabular-nums whitespace-nowrap`}>{formatPct(m.typical * 100)}</td>
      <td className={`${cell} tabular-nums whitespace-nowrap text-[var(--text-primary)]`}>{formatNumber(m.multiple, { digits: 1 })} 倍</td>
    </tr>
  )
}

/** 财报前后两天的涨跌：默认列最近几次（参与平均的），可展开看全部 */
export function EventMovesTable({ m }: { m: StockEventMoves }) {
  const [all, setAll] = useState(false)
  const rows = all ? m.events : m.events.slice(0, m.recent)
  const dayName = m.by_release ? '业绩发布日' : '定期报告申报日'
  return (
    <div className="space-y-2" data-testid="event-moves">
      <div className="overflow-x-auto">
        <table className="min-w-full text-[13px] border-collapse">
          <thead>
            <tr className="text-xs text-[var(--text-muted)] border-b border-[var(--border-color)]">
              <th className={cell}>{dayName}</th>
              <th className={cell}>哪一期</th>
              <th className={cell}>前后两天涨跌</th>
              <th className={cell}>当时平时两天</th>
              <th className={cell}>是平时的</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((e, i) => <MoveRow key={e.date} m={e} faded={i >= m.recent} />)}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-[var(--text-muted)]">
        上面 {formatNumber(m.recent)} 次参与平均，最大一次是 {m.biggest.date}（{m.biggest.label}）
        {formatPct(m.biggest.move * 100, { signed: true })}。日线从 {m.bars_from} 起，共 {formatNumber(m.total)} 次前后日线完整。
        {m.skipped.length > 0 && ` 日线不全没算进去的：${m.skipped.join('、')}。`}
        {m.source_url && <> 发布日来源：<a href={m.source_url} target="_blank" rel="noreferrer" className="text-sky-700 dark:text-sky-300 hover:underline">美国证监会临时报告列表</a>。</>}
        {m.total > m.recent && (
          <button type="button" onClick={() => setAll((v) => !v)} className="ml-2 text-sky-700 dark:text-sky-300 hover:underline">
            {all ? '只看最近几次' : `看全部 ${formatNumber(m.total)} 次`}
          </button>
        )}
      </p>
    </div>
  )
}
