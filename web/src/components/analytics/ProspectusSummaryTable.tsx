import type { ProspectusSummary } from '../../types/analytics'
import { formatNumber } from '../../utils/format'

/** 刚上市、还没有年报的公司：招股书财务摘要，只展示，不进入估值 */
export function ProspectusSummaryTable({ data }: { data: ProspectusSummary }) {
  return (
    <div className="ice-block rounded-xl p-3.5 space-y-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-bold text-[var(--text-primary)]">招股书财务摘要（亿美元）</span>
        <a href={data.source_url} target="_blank" rel="noreferrer" className="text-sky-700 dark:text-sky-300 underline">
          查看 SEC 原文
        </a>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr className="text-[var(--text-muted)] border-b border-[var(--border-color)]">
              <th className="text-left font-medium py-1.5 pr-3">项目</th>
              {data.columns.map((c) => (
                <th key={c} className="text-right font-medium py-1.5 pl-3 whitespace-nowrap">{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.key} className="border-b border-[var(--border-color)]/50">
                <td className="py-1.5 pr-3 text-[var(--text-secondary)]">{r.label_zh}</td>
                {r.values.map((v, i) => (
                  <td key={data.columns[i]} className="py-1.5 pl-3 text-right font-mono">
                    {formatNumber(v == null ? null : v / 100, { digits: 1 })}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="list-disc pl-4 space-y-1 text-[var(--text-secondary)]">
        {data.notes_zh.map((n) => (
          <li key={n}>{n}</li>
        ))}
      </ul>
      <p className="text-amber-800 dark:text-amber-300">{data.valuation_note_zh}</p>
      {data.disclosure_zh && <p className="text-[var(--text-muted)]">{data.disclosure_zh}</p>}
    </div>
  )
}
