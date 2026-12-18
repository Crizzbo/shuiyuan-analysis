import { useEffect, useState } from 'react'
import { api } from '../../services/api'
import type {
  FactTone, ReadingVerdict, StockAnalysisData, StockConvergence, StockReading, StockReadingGroup, StockReadingInput,
} from '../../types/stockAnalysis'
import { trendText } from '../../utils/marketTone'
import { ProspectusSummaryTable } from '../analytics/ProspectusSummaryTable'
import { MISSING_VALUE, formatChineseAmount, formatChineseMoney, formatMoney, formatNumber, formatPct } from '../../utils/format'

// 个股分析新版页面：只显示 /api/stock/analysis 给出的事实、读数与结论。
// 判断文字、状态标签、对照口径全部来自后端；这里只负责排版与数字格式，新增读数无需改动本文件。

const FACT_TONE: Record<FactTone, string> = {
  AVAILABLE: 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800',
  STALE: 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800',
  MISSING: 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800/70 dark:text-slate-300 dark:border-slate-700',
}

const VERDICT_TONE: Record<ReadingVerdict, string> = {
  GOOD: 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800',
  NEUTRAL: 'bg-sky-50 text-sky-800 border-sky-200 dark:bg-sky-950/50 dark:text-sky-300 dark:border-sky-800',
  WATCH: 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800',
  ALERT: 'bg-rose-50 text-rose-800 border-rose-200 dark:bg-rose-950/50 dark:text-rose-300 dark:border-rose-800',
  NONE: '',
}

// 申报披露事项的看法 → 配色（与读数判断同一套颜色）
const STANCE_TONE = { alert: VERDICT_TONE.ALERT, watch: VERDICT_TONE.WATCH, neutral: FACT_TONE.MISSING }

const chip = 'inline-flex items-center px-2 py-0.5 rounded-md border text-xs font-semibold whitespace-nowrap'

function formatReadingValue(r: Pick<StockReading, 'value' | 'unit' | 'detail'> | StockReadingInput, data: StockAnalysisData): string {
  const v = r.value
  if (v === null || v === undefined) return MISSING_VALUE
  switch (r.unit) {
    case 'pct':
      return formatPct(v * 100)
    case 'days':
      return `${formatNumber(v)} 天`
    case 'money':
      return formatChineseMoney(v, data.currency)
    case 'shares':
      return formatChineseAmount(v, '股')
    case 'price':
      return formatMoney(v, data.market)
    case 'times':
      return `${formatNumber(v, { digits: 1 })} 倍`
    case 'score':
      return formatNumber(v, { digits: 2 })
    case 'count':
      return 'detail' in r && r.detail?.total ? `${formatNumber(v)}/${r.detail.total} 项` : formatNumber(v)
    case 'docs':
      return `${formatNumber(v)} 份`
  }
}

function FactStrip({ data, collecting, onCollect }: { data: StockAnalysisData; collecting?: boolean; onCollect?: () => void }) {
  return (
    <section className="space-y-2.5">
    <div className="flex flex-wrap items-center justify-between gap-2 px-1">
      <span className="text-[13px] text-[var(--text-secondary)]">数据就绪情况：下面的读数只用这里列出的数据</span>
      {onCollect && (
        <button
          type="button"
          onClick={onCollect}
          disabled={collecting}
          title="补齐报价、日线与官方财报并做三表核对；年报附注里的数据不在这次采集范围内"
          className="px-3 py-1.5 rounded-lg text-[13px] font-semibold border border-sky-600 text-sky-700 dark:text-sky-300 bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-slate-800 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {collecting ? '正在更新数据…' : '更新这只股票的数据'}
        </button>
      )}
    </div>
    <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
      {data.facts.map((f) => (
        <div key={f.id} className="ice-panel rounded-xl p-3.5 space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-sm font-bold text-[var(--text-primary)]">{f.label}</span>
            <span className={`${chip} ${FACT_TONE[f.tone]}`}>{f.state_label}</span>
          </div>
          <div className="text-[13px] leading-snug text-[var(--text-secondary)]">{f.text}</div>
          {f.source && <div className="text-xs text-[var(--text-muted)] truncate" title={f.source}>来源：{f.source}</div>}
        </div>
      ))}
    </div>
    </section>
  )
}

function ConclusionList({ title, tone, lines, empty }: { title: string; tone: string; lines: string[]; empty: string }) {
  return (
    <div className="space-y-2 min-w-0">
      <div className={`text-sm font-bold ${tone}`}>{title}（{lines.length}）</div>
      {lines.length === 0 ? (
        <div className="text-[13px] text-[var(--text-muted)]">{empty}</div>
      ) : (
        <ul className="space-y-1.5">
          {lines.map((line) => (
            <li key={line} className="text-[13px] leading-relaxed text-[var(--text-secondary)] pl-3 border-l-2 border-[var(--border-color)]">
              {line}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function ConclusionCard({ data }: { data: StockAnalysisData }) {
  const c = data.conclusion
  return (
    <section className="ice-panel rounded-2xl p-5 space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-base font-black text-[var(--text-primary)]">结论</h2>
        <span className="text-xs text-[var(--text-muted)]">各项读数的判断汇总</span>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <ConclusionList title="正面" tone="text-emerald-700 dark:text-emerald-300" lines={c.strengths} empty="暂无" />
        <ConclusionList title="需关注" tone="text-amber-700 dark:text-amber-300" lines={c.concerns} empty="暂无" />
        <ConclusionList title="无法判断" tone="text-slate-600 dark:text-slate-300" lines={c.unknowns} empty="各项读数的输入都齐全" />
      </div>
      {c.to_collect.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 pt-3 border-t border-[var(--border-color)]">
          <span className="text-[13px] font-semibold text-[var(--text-primary)]">需要补的数据：</span>
          {c.to_collect.map((item) => (
            <span key={item} className={`${chip} ${FACT_TONE.MISSING} font-medium whitespace-normal`}>{item}</span>
          ))}
        </div>
      )}
    </section>
  )
}

function ValueRange({ r, data }: { r: StockReading; data: StockAnalysisData }) {
  const { low, base, high, price } = r.detail
  if (low === undefined || base === undefined || high === undefined) return null
  const marks = [low, base, high, ...(price ? [price] : [])]
  const min = Math.min(...marks) * 0.92
  const max = Math.max(...marks) * 1.05
  const at = (v: number) => `${((v - min) / (max - min)) * 100}%`
  const tick = (v: number, label: string) => (
    <div className="absolute top-5 -translate-x-1/2 text-center" style={{ left: at(v) }}>
      <div className="text-xs text-[var(--text-muted)] whitespace-nowrap">{label}</div>
      <div className="text-[13px] font-semibold text-[var(--text-primary)] whitespace-nowrap">{formatMoney(v, data.market)}</div>
    </div>
  )
  return (
    <div className="relative h-16 mx-8 mt-2">
      <div className="absolute top-2 left-0 right-0 h-1.5 rounded-full bg-slate-200 dark:bg-slate-700" />
      <div className="absolute top-2 h-1.5 rounded-full bg-sky-400/70" style={{ left: at(low), width: `calc(${at(high)} - ${at(low)})` }} />
      {tick(low, '保守')}
      {tick(base, '中性')}
      {tick(high, '乐观')}
      {price ? (
        <div className="absolute top-0 -translate-x-1/2 flex flex-col items-center" style={{ left: at(price) }}>
          <div className="w-0.5 h-5 bg-rose-500" />
          <div className="absolute -top-5 text-xs font-bold text-rose-600 dark:text-rose-300 whitespace-nowrap">现价 {formatMoney(price, data.market)}</div>
        </div>
      ) : null}
    </div>
  )
}

// 回到合理价要多久：差距从哪来 → 估值可信度 → 哪天能验证 → 各期限内碰到情景价的机会（可对照期权到期日）
function ConvergenceTimeline({ c, data }: { c: StockConvergence; data: StockAnalysisData }) {
  const cell = 'px-3 py-1.5 text-left'
  return (
    <div className="space-y-3">
      {c.cause && <p><span className="font-semibold text-[var(--text-primary)]">差距从哪来：</span>{c.cause}</p>}
      {c.doubts.length > 0 && (
        <div className={`rounded-lg border px-3 py-2 ${VERDICT_TONE.WATCH}`}>
          <div className="font-semibold">估值可信度低，先核对再看时间</div>
          <ul className="list-disc pl-5 space-y-0.5">{c.doubts.map((d) => <li key={d}>{d}</li>)}</ul>
        </div>
      )}
      <div>
        <div className="font-semibold text-[var(--text-primary)] mb-1">哪天能验证</div>
        {c.overdue.length + c.upcoming.length === 0 && <p>本地的财报申报记录不足一年，推算不出下次财报日</p>}
        <ul className="space-y-1">
          {c.overdue.map((o) => (
            <li key={o.date} className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span className="tabular-nums">{o.date}</span>
              <span className="font-medium text-[var(--text-primary)]">{o.label}</span>
              <span className={`${chip} ${VERDICT_TONE.WATCH}`}>应已发布，本地未收录</span>
              <span className="text-xs text-[var(--text-muted)]">{o.basis}</span>
            </li>
          ))}
          {c.upcoming.map((u) => (
            <li key={u.date} className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span className="tabular-nums">{u.date}</span>
              <span className="font-medium text-[var(--text-primary)]">{u.label}</span>
              <span className={`${chip} ${FACT_TONE.MISSING}`}>估计 · {formatNumber(u.days_from_now)} 天后</span>
              <span className="text-xs text-[var(--text-muted)]">{u.basis}</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="overflow-x-auto">
        <table className="min-w-full text-[13px] border-collapse">
          <thead>
            <tr className="text-xs text-[var(--text-muted)] border-b border-[var(--border-color)]">
              <th className={cell}>期限</th>
              <th className={cell}>截止日</th>
              {c.targets.map((t) => (
                <th key={t.label} className={cell}>
                  碰到{t.label} {formatMoney(t.price, data.market)}（{t.move >= 0 ? '涨' : '跌'} {formatPct(Math.abs(t.move) * 100)}）的机会
                </th>
              ))}
              <th className={cell}>期间的验证点</th>
            </tr>
          </thead>
          <tbody>
            {c.horizons.map((h) => (
              <tr key={h.days} className="border-b border-dashed border-[var(--border-color)]">
                <td className={`${cell} whitespace-nowrap`}>{formatNumber(h.days)} 天</td>
                <td className={`${cell} tabular-nums whitespace-nowrap`}>{h.until}</td>
                {h.chances.map((x) => (
                  <td key={x.label} className={`${cell} font-semibold tabular-nums text-[var(--text-primary)]`}>
                    {x.chance < 0.005 ? '不到 1%' : formatPct(x.chance * 100, { digits: 0 })}
                  </td>
                ))}
                <td className={cell}>{h.checkpoints.length ? h.checkpoints.join('、') : MISSING_VALUE}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-[var(--text-muted)]">
        波动幅度：最近 {formatNumber(c.volatility_window)} 个交易日折算成一年约 {formatPct(c.volatility * 100, { digits: 0 })}。
        机会只说明波动够不够大，涨还是跌要看验证点前后的事实。
      </p>
    </div>
  )
}

function ReadingDetail({ r, data }: { r: StockReading; data: StockAnalysisData }) {
  const d = r.detail
  return (
    <div className="px-4 pb-4 pt-1 space-y-3 text-[13px] leading-relaxed text-[var(--text-secondary)]">
      {r.explanation && <p><span className="font-semibold text-[var(--text-primary)]">怎么算：</span>{r.explanation}</p>}
      {r.caveat && <p className="text-amber-700 dark:text-amber-300"><span className="font-semibold">使用限制：</span>{r.caveat}</p>}
      {r.missing.length > 0 && <p><span className="font-semibold text-[var(--text-primary)]">缺少：</span>{r.missing.join('、')}</p>}
      {r.id === 'fair_value_range' && r.state === 'COMPUTED' && <div className="pt-4"><ValueRange r={r} data={data} /></div>}
      {d.convergence && <ConvergenceTimeline c={d.convergence} data={data} />}
      {d.checks && (
        <ul className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-1">
          {d.checks.map((c) => (
            <li key={c.label} className="flex items-start gap-2">
              <span className={c.passed ? 'text-emerald-600 font-bold' : 'text-rose-500 font-bold'}>{c.passed ? '✓' : '✗'}</span>
              <span>{c.label}</span>
            </li>
          ))}
        </ul>
      )}
      {d.parts && (
        <div className="flex flex-wrap gap-x-5 gap-y-1">
          {d.parts.map((p) => (
            <span key={p.label}>{p.label} <b className="text-[var(--text-primary)]">{formatNumber(p.value, { digits: 2 })}</b></span>
          ))}
        </div>
      )}
      {d.notes && d.notes.length > 0 && (
        <ul className="list-disc pl-5 space-y-1">{d.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      )}
      {d.filings && (
        <ul className="space-y-1.5">
          {d.filings.map((f) => (
            <li key={`${f.date}-${f.title}`} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-dashed border-[var(--border-color)] pb-1.5">
              <span className="tabular-nums text-[var(--text-muted)]">{f.date}</span>
              <span className="font-medium text-[var(--text-primary)]">
                {f.url ? <a href={f.url} target="_blank" rel="noreferrer" className="hover:underline">{f.form || '申报'}</a> : f.form || '申报'}
              </span>
              {f.items.length === 0 && <span>摘要里没有列出披露事项</span>}
              {f.items.map((item) => (
                <span key={item.name} className={`${chip} ${STANCE_TONE[item.stance]} font-medium`}>{item.name} · {item.stance_label}</span>
              ))}
            </li>
          ))}
        </ul>
      )}
      {r.inputs.length > 0 && (
        <div>
          <div className="font-semibold text-[var(--text-primary)] mb-1">用到的数据</div>
          <ul className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-1">
            {r.inputs.map((i) => (
              <li key={i.label} className="flex justify-between gap-3 border-b border-dashed border-[var(--border-color)] py-0.5">
                <span>{i.label}{i.as_of ? `（${i.as_of}）` : ''}</span>
                <span className="font-medium text-[var(--text-primary)] whitespace-nowrap">{i.value === null ? '' : formatReadingValue(i, data)}</span>
              </li>
            ))}
          </ul>
          <div className="text-xs text-[var(--text-muted)] mt-1.5">来源：{[...new Set(r.inputs.map((i) => i.source).filter(Boolean))].join('；')}</div>
        </div>
      )}
    </div>
  )
}

function ReadingRow({ r, data }: { r: StockReading; data: StockAnalysisData }) {
  const [open, setOpen] = useState(false)
  const done = r.state === 'COMPUTED'
  return (
    <div className="border-t border-[var(--border-color)] first:border-t-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="w-full grid grid-cols-12 items-center gap-3 px-4 py-3 text-left cursor-pointer hover:bg-sky-50/60 dark:hover:bg-slate-800/50 transition-colors"
      >
        <span className="col-span-12 md:col-span-3 text-sm font-semibold text-[var(--text-primary)]">{r.label}</span>
        <span className={`col-span-4 md:col-span-2 text-base font-bold tabular-nums ${done ? 'text-[var(--text-primary)]' : 'text-[var(--text-muted)]'}`}>
          {done ? formatReadingValue(r, data) : MISSING_VALUE}
        </span>
        <span className="col-span-8 md:col-span-4 flex flex-wrap items-center gap-2 text-[13px] text-[var(--text-secondary)]">
          {done && r.verdict !== 'NONE' && <span className={`${chip} ${VERDICT_TONE[r.verdict]}`}>{r.verdict_label}</span>}
          {!done && <span className={`${chip} ${FACT_TONE.MISSING}`}>{r.state_label}</span>}
          <span>{done ? r.verdict_text : r.state === 'MISSING_INPUT' ? `缺${r.missing.join('、')}` : r.explanation}</span>
        </span>
        <span className="col-span-10 md:col-span-2 text-xs text-[var(--text-muted)]">
          {r.reference}{r.reference && r.as_of ? ' · ' : ''}{done && r.as_of ? `数据日期 ${r.as_of}` : ''}
        </span>
        <span className="col-span-2 md:col-span-1 text-right text-xs text-sky-700 dark:text-sky-300">{open ? '收起' : '展开'}</span>
      </button>
      {open && <ReadingDetail r={r} data={data} />}
    </div>
  )
}

function GroupCard({ group, data }: { group: StockReadingGroup; data: StockAnalysisData }) {
  if (group.readings.length === 0) return null
  const industryNote = group.id === 'industry' && data.industry.mapped ? `所属行业：${data.industry.name}` : ''
  return (
    <section className="ice-panel rounded-2xl overflow-hidden">
      <header className="px-4 py-3.5 flex flex-wrap items-baseline justify-between gap-2 border-b border-[var(--border-color)]">
        <h2 className="text-base font-black text-[var(--text-primary)]">{group.label}</h2>
        <span className="text-xs text-[var(--text-muted)]">{[industryNote, group.hint].filter(Boolean).join(' · ')}</span>
      </header>
      {group.readings.map((r) => <ReadingRow key={r.id} r={r} data={data} />)}
    </section>
  )
}

function IndustryNotes({ data }: { data: StockAnalysisData }) {
  const g = data.industry.generic
  const blocks: [string, string[]][] = [
    ['值得跟踪的行业数据', g.catalysts], ['行业转好的信号', g.bull_triggers],
    ['行业转差的信号', g.bear_triggers], ['行业常见的报表疑点', g.red_flags],
  ]
  if (!data.industry.mapped) return null
  return (
    <details className="ice-panel rounded-2xl p-5">
      <summary className="cursor-pointer text-base font-black text-[var(--text-primary)]">
        {data.industry.name}的行业通用描述
        <span className="ml-2 text-xs font-normal text-[var(--text-muted)]">适用于整个行业，不是这家公司的专属结论</span>
      </summary>
      <div className="mt-4 space-y-4 text-[13px] leading-relaxed text-[var(--text-secondary)]">
        {g.pricing_power && <p><span className="font-semibold text-[var(--text-primary)]">定价权：</span>{g.pricing_power}</p>}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {blocks.filter(([, lines]) => lines.length > 0).map(([title, lines]) => (
            <div key={title}>
              <div className="font-semibold text-[var(--text-primary)] mb-1">{title}</div>
              <ul className="list-disc pl-5 space-y-1">{lines.map((line) => <li key={line}>{line}</li>)}</ul>
            </div>
          ))}
        </div>
      </div>
    </details>
  )
}

function EventsCard({ data }: { data: StockAnalysisData }) {
  const { total, by_kind, items } = data.events
  return (
    <section className="ice-panel rounded-2xl overflow-hidden">
      <header className="px-4 py-3.5 border-b border-[var(--border-color)] space-y-1">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-base font-black text-[var(--text-primary)]">相关消息</h2>
          <span className="text-xs text-[var(--text-muted)]">
            {total > 0
              ? `共 ${total} 条：${by_kind.map((k) => `${k.label} ${k.count} 条`).join('，')}；显示最近 ${items.length} 条`
              : '事件库里没有匹配到这家公司的消息'}
          </span>
        </div>
        {total > 0 && (
          <p className="text-xs text-[var(--text-muted)]">监管披露与官方机构发布按原文当事实用；公司自家发布与媒体报道只供参考，不进入上面的判断。</p>
        )}
      </header>
      {items.map((e) => (
        <div key={e.event_id} className="px-4 py-3 border-t border-[var(--border-color)] first:border-t-0 grid grid-cols-12 gap-3 items-baseline">
          <span className="col-span-12 md:col-span-2 text-[13px] tabular-nums text-[var(--text-muted)]">{e.published_date || '日期未注明'}</span>
          <span className="col-span-12 md:col-span-6 text-sm text-[var(--text-primary)]">
            {e.url ? <a href={e.url} target="_blank" rel="noreferrer" className="hover:underline">{e.title}</a> : e.title}
          </span>
          <span className="col-span-12 md:col-span-4 flex flex-wrap gap-1.5 md:justify-end">
            <span className={`${chip} ${e.counts_as_fact ? FACT_TONE.AVAILABLE : FACT_TONE.MISSING} font-medium`}>{e.source_kind}</span>
            <span className={`${chip} ${FACT_TONE.MISSING} font-medium`}>{e.source_name}</span>
          </span>
        </div>
      ))}
    </section>
  )
}

function Header({ data }: { data: StockAnalysisData }) {
  const q = data.quote
  const change = q.change_percent
  const tags = [data.market_label, data.asset_class_label, data.industry.mapped ? data.industry.name : data.is_company ? '未归入具体行业' : '']
  return (
    <section className="ice-panel rounded-2xl p-5 flex flex-wrap items-end justify-between gap-4">
      <div className="space-y-2 min-w-0">
        <div className="flex flex-wrap items-baseline gap-3">
          <h1 className="text-2xl font-black text-[var(--text-primary)]">{data.name}</h1>
          <span className="text-base font-mono font-bold text-sky-700 dark:text-sky-300">{data.ticker}</span>
          {data.official_name && <span className="text-[13px] text-[var(--text-muted)]">{data.official_name}</span>}
        </div>
        <div className="flex flex-wrap gap-2">
          {tags.filter(Boolean).map((t) => <span key={t} className={`${chip} ${VERDICT_TONE.NEUTRAL} font-medium`}>{t}</span>)}
        </div>
      </div>
      <div className="text-right space-y-1">
        <div className="flex items-baseline justify-end gap-3">
          <span className="text-3xl font-black tabular-nums text-[var(--text-primary)]">{formatMoney(q.price, data.market)}</span>
          {change !== null && change !== undefined && q.price !== null && (
            <span className={`text-base font-bold tabular-nums ${trendText(change)}`}>
              {formatPct(change, { digits: 2, signed: true })}
            </span>
          )}
        </div>
        <span className={`${chip} ${FACT_TONE[q.tone]}`}>{q.label || '暂无行情'}</span>
      </div>
    </section>
  )
}

interface StockAnalysisViewProps {
  ticker: string
  /** 变化时重新读取（后台推送或补数完成） */
  refreshKey?: string | number
  /** 正在补这只股票的数据 */
  collecting?: boolean
  onCollect?: (ticker: string) => void
}

export default function StockAnalysisView({ ticker, refreshKey, collecting, onCollect }: StockAnalysisViewProps) {
  const [data, setData] = useState<StockAnalysisData | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!ticker) return
    const controller = new AbortController()
    setLoading(true)
    setError('')
    api.getStockAnalysis(ticker, controller.signal)
      .then((res) => {
        if (res.ok) setData(res.data)
        else setError(res.error?.message || '读取个股分析失败')
        setLoading(false)
      })
      .catch(() => undefined) // 切换标的时取消上一次请求
    return () => controller.abort()
  }, [ticker, refreshKey])

  if (error) {
    return <div className="ice-panel rounded-2xl p-8 text-center text-sm text-rose-700 dark:text-rose-300">读取个股分析失败：{error}</div>
  }
  if (!data || (loading && data.ticker !== ticker.toUpperCase())) {
    return <div className="ice-panel rounded-2xl p-12 text-center text-sm text-[var(--text-secondary)]">正在读取 {ticker} 的行情、日线、财报与消息…</div>
  }
  return (
    <div className="space-y-5" data-testid="stock-analysis-view">
      <Header data={data} />
      {!data.known ? (
        <div className="ice-panel rounded-2xl p-8 text-center text-sm text-[var(--text-secondary)]">
          名称表、登记名单、行情与财报里都查不到“{data.ticker}”，请核对代码是否输错。
        </div>
      ) : (
        <>
          <FactStrip data={data} collecting={collecting} onCollect={onCollect && (() => onCollect(data.ticker))} />
          {data.prospectus && (
            <section className="ice-panel rounded-2xl p-5">
              <ProspectusSummaryTable data={data.prospectus} />
            </section>
          )}
          <ConclusionCard data={data} />
          {data.groups.map((g) => <GroupCard key={g.id} group={g} data={data} />)}
          <EventsCard data={data} />
          <IndustryNotes data={data} />
        </>
      )}
      <div className="text-xs text-[var(--text-muted)] text-right">规则版本 {data.rules_version}</div>
    </div>
  )
}
