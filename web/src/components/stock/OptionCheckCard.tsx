import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, FormEvent, ReactNode } from 'react'
import { api } from '../../services/api'
import type { StockAnalysisData, StockOptionCheck, StockOptionInput, StockReportDate } from '../../types/stockAnalysis'
import { MISSING_VALUE, formatMoney, formatNumber, formatPct } from '../../utils/format'
import { FACT_TONE, VERDICT_TONE, chip } from './tones'

// 核算一张期权合约：用户填条款与每股权利金，服务端算盈亏平衡、权利金里含的波动、到期前的验证点与情景赚亏。
// 文字、时效标签与提示全部来自后端（/api/stock/option-check）；这里只排版与格式化数字。只做核算，不构成买卖建议。

const EMPTY: StockOptionInput = { kind: 'call', strike: '', expiry: '', premium: '', spot: '' }
const KINDS = [
  { kind: 'call', label: '认购（看涨）' },
  { kind: 'put', label: '认沽（看跌）' },
] as const
const input = 'w-32 px-2.5 py-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] text-[var(--text-primary)] tabular-nums'
const cell = 'px-3 py-1.5 text-left'

// 机会：四舍五入后是 0 的写“不到 1%”（很小，但不是没有）
function chanceText(v: number | null): string {
  if (v === null) return MISSING_VALUE
  return v < 0.005 ? '不到 1%' : formatPct(v * 100, { digits: 0 })
}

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

function DateLine({ d, tag, tone }: { d: StockReportDate; tag: string; tone: string }) {
  return (
    <li className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
      <span className="tabular-nums">{d.date}</span>
      <span className="font-medium text-[var(--text-primary)]">{d.label}</span>
      <span className={`${chip} ${tone}`}>{tag}</span>
      <span className="text-xs text-[var(--text-muted)]">{d.basis}</span>
    </li>
  )
}

function OptionCheckResult({ r, market }: { r: StockOptionCheck; market: string }) {
  const v = r.volatility
  const sideNote = r.contract.kind === 'call' ? '股价要高于它才赚' : '股价要低于它才赚'
  return (
    <div className="space-y-3 text-[13px] leading-relaxed text-[var(--text-secondary)]" data-testid="option-check-result">
      <p className="font-semibold text-[var(--text-primary)]">{r.summary}</p>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <Stat label="盈亏平衡价（到期时）" value={formatMoney(r.breakeven.price, market)}
          sub={`${sideNote}；距股价 ${formatPct(r.breakeven.move * 100, { signed: true })}`} />
        <Stat label="股价" value={formatMoney(r.spot.price, market)} sub={r.spot.label} />
        <Stat label="权利金里含的波动（一年）" value={v.implied === null ? MISSING_VALUE : formatPct(v.implied * 100, { digits: 0 })}
          sub={`过去 ${formatNumber(v.window)} 个交易日实际 ${v.historical === null ? MISSING_VALUE : formatPct(v.historical * 100, { digits: 0 })}`} />
        <Stat label="距到期" value={`${formatNumber(r.contract.days)} 天`}
          sub={`内在价值 ${formatMoney(r.intrinsic, market)} · 时间价值 ${formatMoney(r.time_value, market)}`} />
      </div>
      {v.implied_note && <p className={`rounded-lg border px-3 py-2 ${VERDICT_TONE.WATCH}`}>{v.implied_note}</p>}
      {r.doubts.length > 0 && (
        <div className={`rounded-lg border px-3 py-2 ${VERDICT_TONE.WATCH}`}>
          <div className="font-semibold">估值可信度低，情景赚亏先当参考</div>
          <ul className="list-disc pl-5 space-y-0.5">{r.doubts.map((d) => <li key={d}>{d}</li>)}</ul>
        </div>
      )}
      <div>
        <div className="font-semibold text-[var(--text-primary)] mb-1">到期前的验证点</div>
        <ul className="space-y-1">
          {r.overdue.map((d) => <DateLine key={d.date} d={d} tag="应已发布，本地未收录" tone={VERDICT_TONE.WATCH} />)}
          {r.checkpoints.map((d) => (
            <DateLine key={d.date} d={d} tag={`估计 · ${formatNumber(d.days_from_now)} 天后`} tone={FACT_TONE.MISSING} />
          ))}
        </ul>
        {r.checkpoints.length === 0 && (
          <p>
            到期前没有财报
            {r.next_after_expiry ? `；到期后第一次是${r.next_after_expiry.label}，约 ${r.next_after_expiry.date}` : ''}
          </p>
        )}
      </div>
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
                <td className={`${cell} font-semibold tabular-nums text-[var(--text-primary)]`}>{chanceText(c.implied)}</td>
                <td className={`${cell} font-semibold tabular-nums text-[var(--text-primary)]`}>{chanceText(c.historical)}</td>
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

export function OptionCheckCard({ data }: { data: StockAnalysisData }) {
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
      {result && <OptionCheckResult r={result} market={data.market} />}
    </section>
  )
}
