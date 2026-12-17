import type { FormEvent } from 'react'
import type { CandidatesData } from '../../types/api'
import { Pagination } from '../Pagination'
import { mosBadge, trendBadge } from '../../utils/marketTone'
import { DebtStrainPill, ValuationIndexPill } from '../common'
import { valuationIndexNote, valuationIndexState } from '../../utils/valuationIndex'
import { changeToneClass, formatMoney, formatMultiple, formatNumber, formatPct } from '../../utils/format'

interface CandidateListSidebarProps {
  candidatesData: CandidatesData | null
  marketFilter: 'ALL' | 'US' | 'JP'
  assetCategoryFilter: string
  sepaStageFilter: 'ALL' | 'PIVOT_READY' | 'WATCHLIST' | 'STAGE2'
  filingsOnly: boolean
  valueOnly: boolean
  qYoyOnly: boolean
  watchlistOnly: boolean
  maxBudgetJpy: number | null
  includeOddLot: boolean
  sortBy: string
  watchlist: string[]
  selectedTicker: string
  searchQuery: string
  currentPage: number
  loadingCandidates: boolean
  /** 这只股票是否正在更新数据（按代码判断，不影响其他股票的按钮） */
  isRecollecting: (ticker: string) => boolean
  onMarketChange: (m: 'ALL' | 'US' | 'JP') => void
  onAssetCategoryChange: (cat: string) => void
  onSepaStageChange: (stage: 'ALL' | 'PIVOT_READY' | 'WATCHLIST' | 'STAGE2') => void
  onToggleFilingsOnly: () => void
  onToggleValueOnly: () => void
  onToggleQYoyOnly: () => void
  onToggleWatchlistOnly: () => void
  onMaxBudgetChange: (budget: number | null) => void
  onToggleOddLot: () => void
  onSortByChange: (sort: string) => void
  onToggleWatchlist: (ticker: string) => void
  onSearchChange: (q: string) => void
  onSearchSubmit: (e: FormEvent) => void
  onClearSearch: () => void
  onSelectTicker: (ticker: string) => void
  onPageChange: (page: number) => void
  onRecollectStock: (ticker: string) => void
}

const ASSET_CATEGORIES = [
  { id: 'ALL', label: '全部分类' },
  { id: 'Growth_Equity', label: '普通股票' },
  { id: 'Broad_Or_Sector_ETF', label: '指数与行业基金' },
  { id: 'Gold_And_Commodity', label: '贵金属与商品' },
  { id: 'Dividend_And_Defensive', label: '高股息股' },
] as const

export function CandidateListSidebar({
  candidatesData,
  marketFilter,
  assetCategoryFilter,
  sepaStageFilter,
  filingsOnly,
  valueOnly,
  qYoyOnly,
  watchlistOnly,
  maxBudgetJpy,
  includeOddLot,
  sortBy,
  watchlist,
  selectedTicker,
  searchQuery,
  currentPage,
  loadingCandidates,
  isRecollecting,
  onMarketChange,
  onAssetCategoryChange,
  onSepaStageChange,
  onToggleFilingsOnly,
  onToggleValueOnly,
  onToggleQYoyOnly,
  onToggleWatchlistOnly,
  onMaxBudgetChange,
  onToggleOddLot,
  onSortByChange,
  onToggleWatchlist,
  onSearchChange,
  onSearchSubmit,
  onClearSearch,
  onSelectTicker,
  onPageChange,
  onRecollectStock,
}: CandidateListSidebarProps) {
  return (
    <div className="lg:col-span-4 xl:col-span-3 ice-panel rounded-2xl shadow-xs flex flex-col overflow-hidden lg:sticky lg:top-4 self-start">
      {/* 左栏头部：统计与市场切换 */}
      <div className="p-3.5 border-b border-sky-200/60 dark:border-sky-800/50 space-y-2.5 bg-[var(--bg-card)]/80">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-sky-500 animate-pulse" />
            股票列表
          </span>
          <span className="text-xs font-mono text-[var(--text-muted)]">
            {candidatesData?.total ? `共 ${formatNumber(candidatesData.total)} 只` : '加载中…'}
          </span>
        </div>

        {/* 市场过滤胶囊 */}
        <div className="grid grid-cols-3 gap-1 bg-[var(--surface-color)] p-0.5 rounded-lg border border-sky-200/70 dark:border-sky-800/60">
          {(['ALL', 'US', 'JP'] as const).map(m => (
            <button
              key={m}
              type="button"
              onClick={() => onMarketChange(m)}
              className={`py-1 text-xs font-semibold rounded transition-all cursor-pointer text-center ${
                marketFilter === m
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                  : 'text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300'
              }`}
            >
              {m === 'ALL' ? '全部' : m === 'US' ? '美股' : '日股'}
            </button>
          ))}
        </div>

        {/* 多资产自适应分类过滤胶囊 */}
        <div className="flex flex-wrap gap-1 bg-[var(--surface-color)] p-1 rounded-lg border border-sky-200/70 dark:border-sky-800/60">
          {ASSET_CATEGORIES.map(cat => (
            <button
              key={cat.id}
              type="button"
              onClick={() => onAssetCategoryChange(cat.id)}
              className={`py-1 px-2.5 text-xs font-semibold rounded transition-all cursor-pointer text-center whitespace-nowrap ${
                assetCategoryFilter === cat.id
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                  : 'text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300'
              }`}
              title={cat.label}
            >
              {cat.label}
            </button>
          ))}
        </div>

        {/* SEPA 趋势筛选 + 自选/财报就绪快捷切换 + 排序 */}
        <div className="flex flex-wrap items-center gap-1 pt-0.5">
          {([
            { id: 'ALL', label: '全部走势' },
            { id: 'PIVOT_READY', label: `临近突破${candidatesData?.sepa_pivot_count ? ` (${candidatesData.sepa_pivot_count})` : ''}` },
            { id: 'WATCHLIST', label: `处于上升趋势${candidatesData?.sepa_watchlist_count ? ` (${candidatesData.sepa_watchlist_count})` : ''}` },
          ] as const).map(s => (
            <button
              key={s.id}
              type="button"
              onClick={() => onSepaStageChange(s.id)}
              className={`px-2 py-0.5 text-xs font-semibold rounded border cursor-pointer transition-all ${
                sepaStageFilter === s.id
                  ? 'bg-sky-600 text-white border-sky-600'
                  : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-sky-700'
              }`}
            >
              {s.label}
            </button>
          ))}
          <button
            type="button"
            onClick={onToggleFilingsOnly}
            className={`px-2 py-0.5 text-xs font-semibold rounded border cursor-pointer transition-all ${
              filingsOnly
                ? 'bg-emerald-600 text-white border-emerald-600'
                : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-emerald-700'
            }`}
            title="只看官方财报三张表齐全、可以测算估值的股票"
          >
            财报齐全
          </button>
          <button
            type="button"
            onClick={onToggleValueOnly}
            className={`px-2 py-0.5 text-xs font-semibold rounded border cursor-pointer transition-all ${
              valueOnly
                ? 'bg-teal-600 text-white border-teal-600 shadow-sm'
                : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-teal-700'
            }`}
            title="只看测算价值高于现价、资本回报率高于资金成本，且基本面评级为买入或审慎增持的股票"
          >
            低估且质地好{candidatesData?.value_quality_count != null ? `(${candidatesData.value_quality_count})` : ''}
          </button>
          <button
            type="button"
            onClick={onToggleQYoyOnly}
            className={`px-2 py-0.5 text-xs font-semibold rounded border cursor-pointer transition-all ${
              qYoyOnly
                ? 'bg-amber-600 text-white border-amber-600 shadow-sm'
                : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-amber-700'
            }`}
            title="只看最新一季营收同比增长不低于 10% 的股票"
          >
            最新一季营收增≥10%{candidatesData?.q_yoy_accelerated_count != null ? `(${candidatesData.q_yoy_accelerated_count})` : ''}
          </button>
          <button
            type="button"
            onClick={onToggleWatchlistOnly}
            className={`px-2 py-0.5 text-xs font-semibold rounded border cursor-pointer transition-all ${
              watchlistOnly
                ? 'bg-amber-500 text-white border-amber-500'
                : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-amber-600'
            }`}
          >
            ★ 自选 ({watchlist.length})
          </button>
          <select
            aria-label="候选池排序方式"
            value={sortBy}
            onChange={e => onSortByChange(e.target.value)}
            className="ml-auto text-xs rounded border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-secondary)] px-1.5 py-0.5 cursor-pointer"
          >
            <option value="default">排序：综合</option>
            <option value="value_quality">排序：低估且质地好优先</option>
            <option value="q_yoy_desc">排序：最新一季营收增速从高到低</option>
            <option value="mos_desc">排序：低估幅度从大到小</option>
            <option value="roic_desc">排序：资本回报率从高到低</option>
            <option value="affordable_vcp">排序：预算内且波动收缩优先</option>
            <option value="sepa_pivot_near">排序：离突破点从近到远</option>
            <option value="rs_desc">排序：相对强度从高到低</option>
            <option value="filing_first">排序：有财报的优先</option>
            <option value="quote_first">排序：有行情的优先</option>
            <option value="change_desc">排序：涨幅从高到低</option>
            <option value="ticker_asc">排序：代码 A 到 Z</option>
          </select>
        </div>

        {/* 实盘资金门槛筛选条（自动按 USD/JPY 换算美股1股与日股100株起购门槛） */}
        <div className="flex flex-wrap items-center gap-1 pt-0.5 text-xs">
          <span className="text-[var(--text-muted)] font-semibold mr-0.5">起购预算:</span>
          {([
            { val: null, label: '不限' },
            { val: 10000, label: '≤1万¥' },
            { val: 50000, label: '≤5万¥' },
            { val: 100000, label: '≤10万¥' },
            { val: 300000, label: '≤30万¥' },
          ] as const).map(opt => (
            <button
              key={opt.label}
              type="button"
              onClick={() => onMaxBudgetChange(opt.val)}
              className={`px-1.5 py-0.5 rounded border cursor-pointer transition-all font-mono ${
                maxBudgetJpy === opt.val
                  ? 'bg-indigo-600 text-white border-indigo-600 font-bold'
                  : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-indigo-600'
              }`}
              title="按日股 100 股/手（或开启 S 株）与美股 1 股折算日元门槛筛选"
            >
              {opt.label}
            </button>
          ))}
          <button
            type="button"
            onClick={onToggleOddLot}
            className={`ml-auto px-1.5 py-0.5 rounded border cursor-pointer transition-all ${
              includeOddLot
                ? 'bg-cyan-600 text-white border-cyan-600 font-semibold'
                : 'bg-[var(--surface-color)] text-[var(--text-muted)] border-[var(--border-color)] hover:text-cyan-600'
            }`}
            title="开启后日股按単元未満株(S株 1股起)而非标准 100 株核算门槛"
          >
            日股S株(1股)
          </button>
        </div>

        {/* 搜索框 */}
        <form onSubmit={onSearchSubmit} className="relative flex items-center">
          <input
            type="text"
            value={searchQuery}
            onChange={e => onSearchChange(e.target.value)}
            placeholder="搜索代码或名称 (NVDA, 8035)"
            className="w-full text-xs rounded-lg border border-sky-200/80 dark:border-sky-800/60 bg-[var(--bg-card)] px-3 py-1.5 pr-16 text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-sky-500"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={onClearSearch}
              className="absolute right-12 text-[12px] text-[var(--text-muted)] hover:text-[var(--text-primary)] px-1 cursor-pointer"
              title="清除搜索"
            >
              ✕
            </button>
          )}
          <button
            type="submit"
            className="absolute right-1 text-xs text-sky-700 dark:text-sky-300 hover:bg-sky-50 dark:hover:bg-sky-950/60 px-2 py-0.5 rounded font-medium cursor-pointer"
          >
            搜索
          </button>
        </form>
        {searchQuery.trim() && (
          <div className="pt-2 flex items-center justify-between text-xs">
            <span className="text-[var(--text-muted)] truncate">目标: {searchQuery.trim().toUpperCase()}</span>
            <button
              type="button"
              disabled={isRecollecting(searchQuery)}
              onClick={() => void onRecollectStock(searchQuery.trim().toUpperCase())}
              className="px-2 py-0.5 rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 hover:bg-sky-100 font-medium cursor-pointer border border-sky-200 dark:border-sky-800 shrink-0"
            >
              在调度中拉取数据
            </button>
          </div>
        )}
      </div>

      {/* 标的卡片列表 */}
      <div className="divide-y divide-sky-200/50 dark:divide-sky-800/40 max-h-[680px] overflow-y-auto scrollbar-thin">
        {loadingCandidates ? (
          <div className="p-8 text-center text-xs text-[var(--text-muted)] space-y-2">
            <div className="w-5 h-5 border-2 border-sky-500 border-t-transparent rounded-full animate-spin mx-auto" />
            <div>正在读取股票列表…</div>
          </div>
        ) : !candidatesData?.candidates || candidatesData.candidates.length === 0 ? (
          <div className="p-8 text-center text-xs text-[var(--text-muted)]">
            没有符合条件的股票
          </div>
        ) : (
          candidatesData.candidates.map(item => {
            const isSelected = selectedTicker === item.ticker
            const isJp = item.market === 'JP'
            const priceSym = isJp ? '¥' : '$'
            const watched = watchlist.includes(item.ticker)

            return (
              <div
                key={item.ticker}
                role="button"
                tabIndex={0}
                onClick={() => onSelectTicker(item.ticker)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    onSelectTicker(item.ticker)
                  }
                }}
                className={`w-full text-left p-3 transition-all cursor-pointer flex flex-col gap-1.5 ${
                  isSelected
                    ? 'bg-sky-500/12 dark:bg-sky-500/20 border-l-4 border-l-sky-500 shadow-2xs'
                    : 'hover:bg-sky-50/70 dark:hover:bg-slate-800/60'
                }`}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        onToggleWatchlist(item.ticker)
                      }}
                      title={watched ? '移出自选' : '加入自选'}
                      className={`text-xs leading-none cursor-pointer transition-colors ${
                        watched ? 'text-amber-500' : 'text-[var(--text-muted)] hover:text-amber-500'
                      }`}
                    >
                      {watched ? '★' : '☆'}
                    </button>
                    <span className="font-mono font-bold text-sm text-[var(--text-primary)]">
                      {item.ticker}
                    </span>
                    <span className="text-xs px-1.5 py-0.2 rounded font-medium bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-secondary)]">
                      {item.market}
                    </span>
                  </div>
                  <div className="text-right">
                    {item.latest_price ? (
                      <div className="flex items-center justify-end gap-1.5 font-mono">
                        <span className="font-bold text-xs text-[var(--text-primary)]">
                          {priceSym}{formatNumber(Number(item.latest_price))}
                        </span>
                        {item.change_percent != null && Number.isFinite(item.change_percent) && (
                          <span
                            className={`text-xs font-bold ${changeToneClass(item.change_percent)}`}
                          >
                            {item.change_percent >= 0 ? '+' : ''}{formatPct(Number(item.change_percent), { digits: 2 })}
                          </span>
                        )}
                      </div>
                    ) : (
                      <span className="text-xs text-[var(--text-muted)]">待核验报价</span>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-[var(--text-secondary)] truncate">{item.company_name}</span>
                  {item.industry_name_zh && (
                    <span
                      className="shrink-0 px-1.5 py-0.2 rounded text-xs bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-muted)]"
                      title={item.sec_sic ? `SEC SIC ${item.sec_sic}` : item.industry_name_zh}
                    >
                      {item.industry_name_zh}
                    </span>
                  )}
                </div>

                {item.valuation_status === 'OK' && (
                  <div className="flex flex-wrap items-center gap-1.5 text-xs font-mono">
                    {item.valuation_mode === 'REIT_FFO' && (
                      <span className="px-1.5 py-0.2 rounded bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 font-semibold">
                        REIT FFO
                      </span>
                    )}
                    {item.valuation_mode === 'RELATIVE_MULTIPLES' && (
                      <span className="px-1.5 py-0.2 rounded bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800 font-semibold">
                        {item.ev_to_sales != null
                          ? `相对估值 EV/S ${formatMultiple(item.ev_to_sales, { digits: 1 })}`
                          : item.p_to_e != null
                            ? `相对估值 P/E ${formatMultiple(item.p_to_e, { digits: 1 })}`
                            : '相对估值'}
                      </span>
                    )}
                    <ValuationIndexPill item={item} />
                    <DebtStrainPill strain={item.debt_strain} />
                    {item.margin_of_safety_pct != null && (
                      <span
                        className={`px-1.5 py-0.2 rounded font-bold border ${
                          valuationIndexState(item) === 'UNVERIFIED' || item.debt_strain
                            ? 'bg-slate-50 dark:bg-slate-800/70 text-[var(--text-muted)] border-[var(--border-color)] opacity-70'
                            : item.margin_of_safety_pct > 0
                            ? mosBadge(item.margin_of_safety_pct)
                            : item.margin_of_safety_pct > -20
                            ? 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800'
                            : 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-800'
                        }`}
                        title={item.fair_value != null ? `公允锚 ${item.currency === 'JPY' ? '¥' : '$'}${item.fair_value} · ${valuationIndexNote(item)}` : undefined}
                      >
                        MoS {formatPct(item.margin_of_safety_pct, { digits: 1, signed: true })}
                      </span>
                    )}
                    {item.latest_quarter_yoy_pct != null && (
                      <span
                        title={item.latest_quarter_frame ? `10-Q ${item.latest_quarter_frame}` : undefined}
                        className={`px-1.5 py-0.2 rounded border ${
                          item.latest_quarter_yoy_pct >= 10
                            ? trendBadge(item.latest_quarter_yoy_pct)
                            : 'bg-[var(--bg-card)] text-[var(--text-muted)] border-[var(--border-color)]'
                        }`}
                      >
                        Q {formatPct(item.latest_quarter_yoy_pct, { digits: 0, signed: true })}
                      </span>
                    )}
                    {item.roic_pct != null && (
                      <span
                        title={item.roic_distorted_by_buyback && item.nopat_to_assets_pct != null ? `回购失真 · NOPAT/资产 ${formatPct(item.nopat_to_assets_pct, { digits: 1 })}` : undefined}
                        className={`px-1.5 py-0.2 rounded border ${
                          item.roic_distorted_by_buyback
                            ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border-amber-200'
                            : (item.roic_minus_wacc_pct ?? 0) > 0
                              ? 'bg-teal-50 dark:bg-teal-950/50 text-teal-700 dark:text-teal-300 border-teal-200/70'
                              : 'bg-[var(--bg-card)] text-[var(--text-muted)] border-[var(--border-color)]'
                        }`}
                      >
                        {item.roic_distorted_by_buyback && item.nopat_to_assets_pct != null
                          ? `ROA ${formatPct(item.nopat_to_assets_pct, { digits: 1 })}`
                          : `ROIC ${formatPct(item.roic_pct, { digits: 0 })}`}
                      </span>
                    )}
                    {item.ev_to_ebit != null && (
                      <span className="text-[var(--text-muted)]">EV/EBIT {formatMultiple(item.ev_to_ebit, { digits: 1 })}</span>
                    )}
                    {item.fundamental_rating && (
                      <span className="ml-auto text-xs font-semibold text-sky-700 dark:text-sky-300">
                        {item.fundamental_rating}
                      </span>
                    )}
                  </div>
                )}

                {(item.vcp_code || item.rs_rank != null || item.dist_to_pivot_pct != null || item.min_entry_cost_jpy != null) && (
                  <div className="flex flex-wrap items-center gap-1.5 text-xs font-mono text-[var(--text-secondary)]">
                    {item.rs_rank != null && (
                      <span className="px-1.5 py-0.2 rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-sky-800/70 font-semibold">
                        RS {Math.round(item.rs_rank)}
                      </span>
                    )}
                    {item.vcp_code && (
                      <span className="px-1.5 py-0.2 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-muted)]">
                        {item.vcp_code}
                      </span>
                    )}
                    {item.min_entry_cost_jpy != null && (
                      <span
                        className="px-1.5 py-0.2 rounded bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border border-indigo-200/70 dark:border-indigo-800/60"
                        title={`最小起购手数: ${item.effective_lot_shares ?? item.unit_lot_shares ?? 1} 股`}
                      >
                        {(item.effective_lot_shares ?? item.unit_lot_shares ?? 1) > 1 ? '1手' : '1股'} {formatMoney(item.min_entry_cost_jpy, 'JP')}
                        {maxBudgetJpy != null && item.affordable_shares != null && item.affordable_shares > 0 ? ` · 可买${item.affordable_shares}股` : ''}
                      </span>
                    )}
                    {item.dist_to_pivot_pct != null && (
                      <span
                        className={`ml-auto font-bold ${
                          item.dist_to_pivot_pct >= -3 && item.dist_to_pivot_pct <= 5
                            ? 'text-rose-600 dark:text-rose-400'
                            : 'text-[var(--text-muted)]'
                        }`}
                      >
                        距突破点 {item.dist_to_pivot_pct >= 0 ? '+' : ''}{formatPct(Number(item.dist_to_pivot_pct), { digits: 1 })}
                      </span>
                    )}
                  </div>
                )}

                <div className="flex items-center justify-between text-xs pt-0.5">
                  <div className="flex items-center gap-1.5">
                    <span className="px-1.5 py-0.2 rounded font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                      {item.readiness_status || (item.has_quote ? '行情已就绪' : '待同步')}
                    </span>
                    {item.asset_category === 'Gold_And_Commodity' ? (
                      <span className="px-1.5 py-0.2 rounded bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800 font-mono text-xs font-bold">
                        贵金属与商品
                      </span>
                    ) : item.asset_category === 'Broad_Or_Sector_ETF' ? (
                      <span className="px-1.5 py-0.2 rounded bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 font-mono text-xs font-bold">
                        指数与行业基金
                      </span>
                    ) : item.asset_category === 'Dividend_And_Defensive' ? (
                      <span className="px-1.5 py-0.2 rounded bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 font-mono text-xs font-bold">
                        高股息股
                      </span>
                    ) : item.sepa_stage === 'PIVOT_READY' ? (
                      <span className="px-1.5 py-0.2 rounded bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800 font-mono text-xs font-bold">
                        临近突破
                      </span>
                    ) : item.sepa_stage === 'WATCHLIST' ? (
                      <span className="px-1.5 py-0.2 rounded bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800 font-mono text-xs font-bold">
                        处于上升趋势
                      </span>
                    ) : (
                      <span className="px-1.5 py-0.2 rounded bg-cyan-50 dark:bg-cyan-950/60 text-cyan-700 dark:text-cyan-300 border border-cyan-200 dark:border-cyan-800 font-mono text-xs">
                        普通股票
                      </span>
                    )}
                  </div>
                  <span className="text-[var(--text-muted)] font-mono text-xs">
                    {item.source_tag.replace('官方备案', '').replace('东证交易所 (JPX) 挂牌', '东证')}
                  </span>
                </div>
              </div>
            )
          })
        )}
      </div>

      {/* 左栏底部分页器 */}
      <Pagination
        currentPage={currentPage}
        totalPages={candidatesData?.total_pages || 1}
        totalItems={candidatesData?.total || 0}
        onPageChange={onPageChange}
        itemName="只"
        compact={true}
      />
    </div>
  )
}
