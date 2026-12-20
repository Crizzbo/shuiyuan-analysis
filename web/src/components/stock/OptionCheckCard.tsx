import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, FormEvent, ReactNode } from 'react'
import { api } from '../../services/api'
import type { KnowledgeOpenTarget } from '../../types/api'
import type { StockAnalysisData, StockOptionCheck, StockOptionInput } from '../../types/stockAnalysis'
import { MISSING_VALUE, formatMoney, formatNumber, formatPct } from '../../utils/format'
import { EventLists } from './EventCalendar'
import { DoubtsBox, ReportDateList } from './ReportDates'
import { VERDICT_TONE } from './tones'

// 核算一张期权合约：用户填条款与每股权利金，服务端算盈亏平衡、权利金里含的波动、到期前的验证点与情景赚亏。
// 文字、时效标签与提示全部来自后端（/api/stock/option-check）；这里只排版与格式化数字。只做核算，不构成买卖建议。

const EMPTY: StockOptionInput = { kind: 'call', strike: '', expiry: '', premium: '', spot: '' }
const KINDS = [
  { kind: 'call', label: '认购（看涨）' },
  { kind: 'put', label: '认沽（看跌）' },
] as const
const input = 'w-32 px-2.5 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] text-[var(--text-primary)] tabular-nums'
const cell = 'px-3 py-1.5 text-left'

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs text-[var(--text-muted)]">{label}</span>
      {children}
    </label>
  )
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-color)] px-3 py-2">
      <div className="text-xs text-[var(--text-muted)]">{label}</div>
      <div className="text-base font-semibold tabular-nums text-[var(--text-primary)]">{value}</div>
      {sub && <div className="text-xs text-[var(--text-muted)]">{sub}</div>}
    </div>
  )
}

function OptionCheckResult({ r, market, onOpenKnowledge }: {
  r: StockOptionCheck
  market: string
  onOpenKnowledge?: (target?: KnowledgeOpenTarget) => void
}) {
  const v = r.volatility
  return (
    <div className="space-y-3 text-[13px] leading-relaxed text-[var(--text-secondary)]" data-testid="option-check-result">
      <p className="font-semibold text-[var(--text-primary)]">{r.summary}</p>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <Stat label="盈亏平衡价（到期时）" value={formatMoney(r.breakeven.price, market)}
          sub={`${r.breakeven.note}；距股价 ${formatPct(r.breakeven.move * 100, { signed: true })}`} />
        <Stat label="股价" value={formatMoney(r.spot.price, market)} sub={r.spot.label} />
        <Stat label="权利金里含的波动（一年）" value={v.implied === null ? MISSING_VALUE : formatPct(v.implied * 100, { digits: 0 })}
          sub={`过去 ${formatNumber(v.window)} 个交易日实际 ${v.historical === null ? MISSING_VALUE : formatPct(v.historical * 100, { digits: 0 })}`} />
        <Stat label="距到期" value={`${formatNumber(r.contract.days)} 天`}
          sub={`内在价值 ${formatMoney(r.intrinsic, market)} · 时间价值 ${formatMoney(r.time_value, market)}`} />
      </div>
      {v.implied_note && <p className={`rounded-lg border px-3 py-2 ${VERDICT_TONE.WATCH}`}>{v.implied_note}</p>}
      <DoubtsBox title={r.doubts_title} doubts={r.doubts} />
      <div>
        <div className="font-semibold text-[var(--text-primary)] mb-1">到期前的验证点</div>
        <ReportDateList dates={r.report_dates} note={r.dates_note} />
      </div>
      {r.earnings_moves && (
        <div data-testid="option-earnings-moves">
          <div className="font-semibold text-[var(--text-primary)] mb-1">财报那两天，权利金留了多大的涨跌</div>
          <p className="text-[var(--text-primary)]">{r.earnings_moves.text}</p>
          <p className="text-xs text-[var(--text-muted)] mt-1">{r.earnings_moves.note}</p>
        </div>
      )}
      {(r.events.company.length > 0 || r.events.market.length > 0 || r.events.undated.length > 0) && (
        <div>
          <div className="font-semibold text-[var(--text-primary)] mb-1">到期前的其他事件</div>
          <EventLists lists={r.events} onOpenKnowledge={onOpenKnowledge} undatedAsLine />
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="min-w-full text-[13px] border-collapse">
          <thead>
            <tr className="text-xs text-[var(--text-muted)] border-b border-[var(--border-color)]">
              <th className={cell}>情形</th>
              <th className={cell}>按权利金里的波动</th>
              <th className={cell}>按过去一年的波动</th>
            </tr>
          </thead>
          <tbody>
            {r.chances.map((c) => (
              <tr key={c.label} className="border-b border-dashed border-[var(--border-color)]">
                <td className={cell}>{c.label}</td>
                <td className={`${cell} font-semibold tabular-nums text-[var(--text-primary)]`}>{c.implied_text ?? MISSING_VALUE}</td>
                <td className={`${cell} font-semibold tabular-nums text-[var(--text-primary)]`}>{c.historical_text ?? MISSING_VALUE}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="overflow-x-auto">
        <table className="min-w-full text-[13px] border-collapse">
          <thead>
            <tr className="text-xs text-[var(--text-muted)] border-b border-[var(--border-color)]">
              <th className={cell}>到期时股价落在</th>
              <th className={cell}>股价</th>
              <th className={cell}>每股赚亏</th>
              <th className={cell}>相对权利金</th>
            </tr>
          </thead>
          <tbody>
            {r.scenarios.map((s) => (
              <tr key={s.label} className="border-b border-dashed border-[var(--border-color)]">
                <td className={cell}>{s.label}</td>
                <td className={`${cell} tabular-nums`}>{formatMoney(s.price, market)}</td>
                <td className={`${cell} font-semibold tabular-nums text-[var(--text-primary)]`}>
                  {formatMoney(s.payoff, market, { signed: true })}
                </td>
                <td className={`${cell} tabular-nums`}>{formatPct(s.multiple * 100, { digits: 0, signed: true })}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="list-disc pl-5 space-y-0.5 text-xs text-[var(--text-muted)]">
        <li>定价方式：{r.model}</li>
        {r.notes.map((n) => <li key={n}>{n}</li>)}
      </ul>
    </div>
  )
}

export function OptionCheckCard({ data, onOpenKnowledge }: {
  data: StockAnalysisData
  onOpenKnowledge?: (target?: KnowledgeOpenTarget) => void
}) {
  const [form, setForm] = useState<StockOptionInput>(EMPTY)
  const [result, setResult] = useState<StockOptionCheck | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const current = useRef(data.ticker)

  // 换股票时清空条款与结果；晚到的上一只股票的结果不显示
  useEffect(() => {
    current.current = data.ticker
    setForm(EMPTY)
    setResult(null)
    setError('')
  }, [data.ticker])

  const set = (key: keyof StockOptionInput) => (e: ChangeEvent<HTMLInputElement>) => {
    const value = e.target.value
    setForm((prev) => ({ ...prev, [key]: value }))
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const ticker = data.ticker
    setBusy(true)
    setError('')
    api.checkStockOption(ticker, form)
      .then((res) => {
        if (current.current !== ticker) return
        if (res.ok) setResult(res.data)
        else {
          setResult(null)
          setError(res.error?.message || '核算没有成功')
        }
      })
      .finally(() => setBusy(false))
  }

  return (
    <section className="ice-panel rounded-2xl p-5 space-y-4" data-testid="option-check">
      <div>
        <h3 className="text-base font-semibold text-[var(--text-primary)]">核算一张期权合约</h3>
        <p className="text-xs text-[var(--text-muted)]">
          填入你看到的合约条款和每股权利金，看盈亏平衡、权利金里含的波动、到期前的验证点和三种情景下的赚亏；只做核算，不构成买卖建议。
        </p>
      </div>
      <form onSubmit={submit} className="flex flex-wrap items-end gap-3 text-[13px]">
        <div className="flex flex-col gap-1">
          <span className="text-xs text-[var(--text-muted)]">方向</span>
          <div className="flex gap-1.5" role="radiogroup" aria-label="合约方向">
            {KINDS.map((k) => (
              <button
                key={k.kind}
                type="button"
                role="radio"
                aria-checked={form.kind === k.kind}
                onClick={() => setForm((prev) => ({ ...prev, kind: k.kind }))}
                className={`px-3 py-1.5 rounded-lg border font-semibold cursor-pointer ${
                  form.kind === k.kind
                    ? 'bg-sky-600 text-white border-sky-600'
                    : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)] hover:border-sky-400'
                }`}
              >
                {k.label}
              </button>
            ))}
          </div>
        </div>
        <Field label="行权价">
          <input className={input} type="number" step="any" min="0" inputMode="decimal" required value={form.strike} onChange={set('strike')} />
        </Field>
        <Field label="到期日">
          <input className={input} type="date" required value={form.expiry} onChange={set('expiry')} />
        </Field>
        <Field label="每股权利金">
          <input className={input} type="number" step="any" min="0" inputMode="decimal" required value={form.premium} onChange={set('premium')} />
        </Field>
        <Field label="看到权利金时的股价（可不填）">
          <input
            className={`${input} w-44`}
            type="number"
            step="any"
            min="0"
            inputMode="decimal"
            placeholder={data.quote.price === null ? '没有行情，请填写' : `不填用 ${formatMoney(data.quote.price, data.market)}`}
            value={form.spot}
            onChange={set('spot')}
          />
        </Field>
        <button
          type="submit"
          disabled={busy}
          className="px-4 py-1.5 rounded-lg bg-sky-600 text-white font-semibold border border-sky-600 cursor-pointer disabled:opacity-60"
        >
          {busy ? '核算中…' : '核算'}
        </button>
      </form>
      {error && <p className={`rounded-lg border px-3 py-2 text-[13px] ${VERDICT_TONE.ALERT}`}>{error}</p>}
      {result && <OptionCheckResult r={result} market={data.market} onOpenKnowledge={onOpenKnowledge} />}
    </section>
  )
}
