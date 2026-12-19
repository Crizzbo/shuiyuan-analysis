// 个股分析新主干（/api/stock/analysis）的返回结构。页面只显示后端给出的文字与标签，不自带映射。

import type { ProspectusSummary } from './analytics'

export type FactTone = 'AVAILABLE' | 'STALE' | 'MISSING'
export type ReadingState = 'COMPUTED' | 'MISSING_INPUT' | 'NOT_APPLICABLE'
export type ReadingVerdict = 'GOOD' | 'NEUTRAL' | 'WATCH' | 'ALERT' | 'NONE'
export type ReadingUnit = 'pct' | 'days' | 'money' | 'price' | 'times' | 'score' | 'count' | 'docs'

export interface StockFactRow {
  id: string
  label: string
  tone: FactTone
  state_label: string
  text: string
  as_of: string | null
  source: string
}

export interface StockReadingInput {
  label: string
  value: number | null
  unit: ReadingUnit | 'shares'
  as_of: string | null
  source: string
}

export interface StockReadingDetail {
  total?: number
  checks?: { label: string; passed: boolean }[]
  parts?: { label: string; value: number }[]
  low?: number
  base?: number
  high?: number
  price?: number | null
  notes?: string[]
  below_high?: number
  above_low?: number
  filings?: StockFiling[]
  convergence?: StockConvergence
}

/** 回到合理价要多久：差距从哪来、哪天能验证、各期限内碰到情景价的机会（0 到 1） */
export interface StockConvergence {
  direction: 'up' | 'down'
  price: number
  volatility: number
  volatility_window: number
  targets: { label: string; price: number; move: number }[]
  cause: string
  doubts: string[]
  doubts_title: string
  schedule: StockReportDate[]
  schedule_note: string
  horizons: { days: number; until: string; chances: { label: string; chance: number; text: string }[]; checkpoints: string[] }[]
  /** 回到中性情景价的快慢：每种快慢下碰到的机会到各比例的日子；超过上限时 date 为空、text 写“N 年内不到” */
  pace_target: { label: string; price: number; move: number }
  pace_columns: string[]
  paces: StockPace[]
  pace_note: string
}

/** 一种回到中性情景价的快慢（名称与假设来自规则表） */
export interface StockPace {
  label: string
  assumption: string
  points: { chance: number; days: number | null; date: string | null; text: string }[]
}

/** 推算财报日的状态：应已发布 / 推算日刚过、可能已发布 / 今后（估计） */
export type ReportDateStatus = 'overdue' | 'recent' | 'upcoming'

/** 一次推算的财报日；when 是页面上的时间说法 */
export interface StockReportDate {
  date: string
  label: string
  basis: string
  status: ReportDateStatus
  when: string
}

/** 核算一张期权合约的结果；机会为 0 到 1，涨跌幅为小数 */
export interface StockOptionCheck {
  ticker: string
  market: string
  generated_at: string
  summary: string
  contract: { kind: 'call' | 'put'; kind_label: string; strike: number; expiry: string; premium: number; days: number }
  spot: { price: number; label: string; user_given: boolean }
  breakeven: { price: number; move: number; note: string }
  intrinsic: number
  time_value: number
  volatility: { implied: number | null; implied_note: string; historical: number | null; window: number }
  model: string
  chances: { label: string; implied: number | null; historical: number | null; implied_text: string | null; historical_text: string | null }[]
  report_dates: StockReportDate[]
  dates_note: string
  scenarios: { label: string; price: number; payoff: number; multiple: number }[]
  doubts: string[]
  doubts_title: string
  notes: string[]
}

/** 页面填写的合约条款（原样传给服务端，在那里校验） */
export interface StockOptionInput {
  kind: 'call' | 'put'
  strike: string
  expiry: string
  premium: string
  spot: string
}

export interface StockFiling {
  date: string
  form: string
  title: string
  url: string
  items: { name: string; stance: 'alert' | 'watch' | 'neutral'; stance_label: string }[]
}

export interface StockReading {
  id: string
  group: string
  label: string
  unit: ReadingUnit
  state: ReadingState
  state_label: string
  value: number | null
  verdict: ReadingVerdict
  verdict_label: string
  verdict_text: string
  explanation: string
  reference: string
  caveat: string
  as_of: string | null
  inputs: StockReadingInput[]
  missing: string[]
  detail: StockReadingDetail
}

export interface StockReadingGroup {
  id: string
  label: string
  hint?: string
  readings: StockReading[]
}

export interface StockEventItem {
  event_id: string
  title: string
  published_date: string
  source_name: string
  source_kind: string
  importance: string
  verification: string
  url: string
  kind_id: string
  counts_as_fact: boolean
  own_filing: boolean
}

export interface StockAnalysisData {
  ticker: string
  name: string
  official_name: string
  known: boolean
  market: string
  market_label: string
  currency: string
  asset_class_label: string
  is_company: boolean
  quote: { price: number | null; previous_close: number | null; change_percent: number | null; label: string; tone: FactTone }
  facts: StockFactRow[]
  /** 刚上市、还没有年报的公司才有；只展示，不参与读数 */
  prospectus: ProspectusSummary | null
  industry: {
    mapped: boolean
    name: string
    sector_name: string
    generic: { pricing_power: string; catalysts: string[]; bull_triggers: string[]; bear_triggers: string[]; red_flags: string[] }
  }
  groups: StockReadingGroup[]
  events: { total: number; by_kind: { label: string; count: number }[]; items: StockEventItem[] }
  conclusion: { strengths: string[]; concerns: string[]; unknowns: string[]; to_collect: string[] }
  rules_version: string
  generated_at: string
}
