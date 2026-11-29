export interface WatchlistPersistedItem {
  ticker: string
  sort_order: number
  alert_above?: number | null
  alert_below?: number | null
  note?: string
  added_at: string
}

export interface TradePositionItem {
  position_id: string
  ticker: string
  market: string
  shares: number
  entry_price: number
  stop_price: number
  target_price?: number | null
  profile: string
  risk_budget_pct: number
  status: 'OPEN' | 'CLOSED' | string
  opened_at: string
  closed_at?: string | null
  exit_price?: number | null
  note?: string
  current_price?: number | null
  chandelier_stop_price?: number | null
  position_value: number
  risk_amount_at_stop: number
  unrealized_pnl?: number | null
  unrealized_pnl_pct?: number | null
  r_multiple?: number | null
  alert_tag: string
  alert_zh: string
}

export interface TraderWorkspaceSummary {
  open_count: number
  closed_count: number
  win_count?: number
  win_rate_pct?: number | null
  avg_r_multiple?: number | null
  us: {
    currency_symbol: string
    deployed_capital: number
    risk_at_stop: number
    unrealized_pnl: number
    realized_pnl?: number
  }
  jp: {
    currency_symbol: string
    deployed_capital: number
    risk_at_stop: number
    unrealized_pnl: number
    realized_pnl?: number
  }
}

export interface TraderOpenPositionOverlay {
  position_id: string
  shares: number
  entry_price: number
  stop_price: number
  target_price?: number | null
  unrealized_pnl?: number | null
  unrealized_pnl_pct?: number | null
  r_multiple?: number | null
  opened_at?: string | null
}

export interface TraderPositionContext {
  has_open_position: boolean
  open_positions: TraderOpenPositionOverlay[]
  watchlist_alert?: {
    alert_above?: number | null
    alert_below?: number | null
  } | null
}

export interface TraderWorkspaceData {
  watchlist: string[]
  watchlist_items: WatchlistPersistedItem[]
  positions: TradePositionItem[]
  summary: TraderWorkspaceSummary
}

