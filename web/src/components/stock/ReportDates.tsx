import type { StockReportDate } from '../../types/stockAnalysis'
import { REPORT_DATE_TONE, VERDICT_TONE, chip } from './tones'

// “回到合理价要多久”与“核算一张期权合约”共用：推算的财报日列表、估值存疑提示。
// 时间说法、标题与说明全部来自后端；这里只排版。

export function ReportDateList({ dates, note }: { dates: StockReportDate[]; note: string }) {
  return (
    <>
      {dates.length > 0 && (
        <ul className="space-y-1">
          {dates.map((d) => (
            <li key={d.date} className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span className="tabular-nums">{d.date}</span>
              <span className="font-medium text-[var(--text-primary)]">{d.label}</span>
              <span className={`${chip} ${REPORT_DATE_TONE[d.status]}`}>{d.when}</span>
              <span className="text-xs text-[var(--text-muted)]">{d.basis}</span>
            </li>
          ))}
        </ul>
      )}
      {note && <p>{note}</p>}
    </>
  )
}

export function DoubtsBox({ title, doubts }: { title: string; doubts: string[] }) {
  if (doubts.length === 0) return null
  return (
    <div className={`rounded-lg border px-3 py-2 ${VERDICT_TONE.WATCH}`}>
      <div className="font-semibold">{title}</div>
      <ul className="list-disc pl-5 space-y-0.5">{doubts.map((d) => <li key={d}>{d}</li>)}</ul>
    </div>
  )
}
