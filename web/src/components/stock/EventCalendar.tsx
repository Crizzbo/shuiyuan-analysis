import type { KnowledgeOpenTarget } from '../../types/api'
import type {
  StockAnalysisData, StockCalendarEvent, StockEventLists, StockEventSource, StockMarketEventRow,
} from '../../types/stockAnalysis'
import { FACT_TONE, VERDICT_TONE, chip } from './tones'

// 事件日历：今后可能让股价跳一下的日子。个股页的“事件日历”卡片与期权核算里的“到期前的事件”共用这里的排法。
// 日期、文字与知识卡片编号全部来自后端（登记表 config/event_calendar.json，经 financial_core/stock_analysis/calendar.py 整理）；
// 这里只排版。每类事件都链接到“交易机制与事件”知识卡片。

type OpenKnowledge = (target?: KnowledgeOpenTarget) => void

const KNOWLEDGE_CATEGORY = 'market_mechanics'
const SOON_DAYS = 7 // 一周内的日子用提醒色

function dayTone(days: number | null): string {
  return days !== null && days <= SOON_DAYS ? VERDICT_TONE.WATCH : FACT_TONE.MISSING
}

function Links({ knowledgeId, source, onOpenKnowledge }: { knowledgeId: string; source: StockEventSource | null; onOpenKnowledge?: OpenKnowledge }) {
  return (
    <span className="flex flex-wrap gap-x-3 gap-y-1 md:justify-end text-xs">
      {onOpenKnowledge && knowledgeId && (
        <button
          type="button"
          onClick={() => onOpenKnowledge({ category: KNOWLEDGE_CATEGORY, itemId: knowledgeId })}
          className="font-semibold text-sky-700 dark:text-sky-300 hover:underline cursor-pointer"
        >
          看机制
        </button>
      )}
      {source ? (
        <a href={source.url} target="_blank" rel="noreferrer" title={`${source.title}（${source.date}）`}
          className="text-[var(--text-muted)] hover:underline">原文：{source.name}</a>
      ) : (
        <span className="text-[var(--text-muted)]">按规则推算</span>
      )}
    </span>
  )
}

function CompanyRow({ e, onOpenKnowledge }: { e: StockCalendarEvent; onOpenKnowledge?: OpenKnowledge }) {
  return (
    <li className="grid grid-cols-12 gap-x-3 gap-y-1 items-baseline py-2 border-b border-dashed border-[var(--border-color)] last:border-b-0">
      <span className="col-span-12 md:col-span-3 flex flex-wrap items-baseline gap-x-2 gap-y-1">
        {e.date && <span className="tabular-nums text-[var(--text-primary)]">{e.date} {e.weekday}</span>}
        <span className={`${chip} ${dayTone(e.days)}`}>{e.days_text}</span>
      </span>
      <span className="col-span-12 md:col-span-7 space-y-0.5">
        <span className="flex flex-wrap items-baseline gap-2">
          <span className={`${chip} ${FACT_TONE.MISSING}`}>{e.label}</span>
          <span className="font-medium text-[var(--text-primary)]">{e.title}</span>
        </span>
        {e.when && <span className="block text-xs text-[var(--text-muted)]">{e.when}</span>}
        <span className="block">{e.hint}</span>
      </span>
      <span className="col-span-12 md:col-span-2">
        <Links knowledgeId={e.knowledge_id} source={e.source} onOpenKnowledge={onOpenKnowledge} />
      </span>
    </li>
  )
}

function MarketRow({ m, onOpenKnowledge }: { m: StockMarketEventRow; onOpenKnowledge?: OpenKnowledge }) {
  return (
    <li className="grid grid-cols-12 gap-x-3 gap-y-1 items-baseline py-2 border-b border-dashed border-[var(--border-color)] last:border-b-0">
      <span className="col-span-12 md:col-span-3 space-y-0.5">
        <span className="block font-medium text-[var(--text-primary)]">{m.label}</span>
        <span className="block text-xs text-[var(--text-muted)]">{m.when}</span>
      </span>
      <span className="col-span-12 md:col-span-7 space-y-1">
        <span className="flex flex-wrap gap-1.5">
          {m.dates.map((d) => (
            <span key={d.date} title={d.title} className={`${chip} ${dayTone(d.days)} font-medium tabular-nums`}>
              {d.date.slice(5)} {d.weekday} · {d.days_text}
            </span>
          ))}
        </span>
        <span className="block">{m.hint}</span>
      </span>
      <span className="col-span-12 md:col-span-2">
        <Links knowledgeId={m.knowledge_id} source={m.source} onOpenKnowledge={onOpenKnowledge} />
      </span>
    </li>
  )
}

/** 一段时间内的事件。undatedAsLine：日期未定的只用一行带过（期权核算里用，那里只关心到期前已定的日子） */
export function EventLists({ lists, onOpenKnowledge, undatedAsLine = false, emptyNote = '' }: {
  lists: StockEventLists
  onOpenKnowledge?: OpenKnowledge
  undatedAsLine?: boolean
  emptyNote?: string
}) {
  const heading = 'text-xs font-semibold text-[var(--text-muted)] mt-1'
  return (
    <div className="space-y-2 text-[13px] leading-relaxed text-[var(--text-secondary)]">
      {lists.company.length > 0 && (
        <div>
          <div className={heading}>这家公司的事件</div>
          <ul>{lists.company.map((e) => <CompanyRow key={`${e.date}-${e.title}`} e={e} onOpenKnowledge={onOpenKnowledge} />)}</ul>
        </div>
      )}
      {lists.undated.length > 0 && (undatedAsLine ? (
        <p className="text-xs text-[var(--text-muted)]">
          另有 {lists.undated.length} 项日期未定：{lists.undated.map((e) => `${e.label}（${e.when}）`).join('；')}
        </p>
      ) : (
        <div>
          <div className={heading}>日期未定（随业绩发布等而定）</div>
          <ul>{lists.undated.map((e) => <CompanyRow key={e.title} e={e} onOpenKnowledge={onOpenKnowledge} />)}</ul>
        </div>
      ))}
      {emptyNote && <p>{emptyNote}</p>}
      {lists.market.length > 0 && (
        <div>
          <div className={heading}>全市场的日程</div>
          <ul>{lists.market.map((m) => <MarketRow key={m.kind} m={m} onOpenKnowledge={onOpenKnowledge} />)}</ul>
        </div>
      )}
      {lists.note && <p className="text-xs text-[var(--text-muted)]">{lists.note}</p>}
    </div>
  )
}

export function EventCalendarCard({ data, onOpenKnowledge }: { data: StockAnalysisData; onOpenKnowledge?: OpenKnowledge }) {
  const c = data.calendar
  return (
    <section className="ice-panel rounded-2xl overflow-hidden" data-testid="event-calendar">
      <header className="px-4 py-3.5 border-b border-[var(--border-color)] space-y-1">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-base font-black text-[var(--text-primary)]">事件日历</h2>
          {c.checked_on && (
            <span className="text-xs text-[var(--text-muted)]">只收核对过原文的日期 · 核对于 {c.checked_on} · 全市场日程录到 {c.covered_until}</span>
          )}
        </div>
        <p className="text-xs text-[var(--text-muted)]">
          今后可能让股价跳一下的日子：这家公司自己的全部列出，全市场的列今后 {c.market_days} 天。点“看机制”打开对应的知识卡片。
        </p>
        {c.disclosure && <p className={`rounded-lg border px-3 py-2 text-xs ${VERDICT_TONE.WATCH}`}>{c.disclosure}</p>}
      </header>
      <div className="px-4 py-3">
        <EventLists lists={c} onOpenKnowledge={onOpenKnowledge} emptyNote={c.empty_note} />
      </div>
    </section>
  )
}
