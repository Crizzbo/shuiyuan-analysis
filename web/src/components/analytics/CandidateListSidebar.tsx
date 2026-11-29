import type { FormEvent } from 'react'
import type { CandidatesData } from '../../types/api'
import { Pagination } from '../Pagination'

interface CandidateListSidebarProps {
  candidatesData: CandidatesData | null
  marketFilter: 'ALL' | 'US' | 'JP'
  assetCategoryFilter: string
  sepaStageFilter: 'ALL' | 'PIVOT_READY' | 'WATCHLIST' | 'STAGE2'
  filingsOnly: boolean
  watchlistOnly: boolean
  sortBy: string
  watchlist: string[]
  selectedTicker: string
  searchQuery: string
  currentPage: number
  loadingCandidates: boolean
  recollectingTicker: boolean
  onMarketChange: (m: 'ALL' | 'US' | 'JP') => void
  onAssetCategoryChange: (cat: string) => void
  onSepaStageChange: (stage: 'ALL' | 'PIVOT_READY' | 'WATCHLIST' | 'STAGE2') => void
  onToggleFilingsOnly: () => void
  onToggleWatchlistOnly: () => void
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
  { id: 'Growth_Equity', label: '成长动量' },
  { id: 'Broad_Or_Sector_ETF', label: '核心ETF' },
  { id: 'Gold_And_Commodity', label: '黄金大宗' },
  { id: 'Dividend_And_Defensive', label: '红利防御' },
] as const

export function CandidateListSidebar({
  candidatesData,
  marketFilter,
  assetCategoryFilter,
  sepaStageFilter,
  filingsOnly,
  watchlistOnly,
  sortBy,
  watchlist,
  selectedTicker,
  searchQuery,
  currentPage,
  loadingCandidates,
  recollectingTicker,
  onMarketChange,
  onAssetCategoryChange,
  onSepaStageChange,
  onToggleFilingsOnly,
  onToggleWatchlistOnly,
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
            标的资产池索引
          </span>
          <span className="text-[11px] font-mono text-[var(--text-muted)]">
            {candidatesData?.total ? `共 ${candidatesData.total.toLocaleString()} 家` : '加载中…'}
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
        <div className="grid grid-cols-5 gap-0.5 sm:gap-1 bg-[var(--surface-color)] p-0.5 rounded-lg border border-sky-200/70 dark:border-sky-800/60">
          {ASSET_CATEGORIES.map(cat => (
            <button
              key={cat.id}
              type="button"
              onClick={() => onAssetCategoryChange(cat.id)}
              className={`py-1 px-0.5 text-[10px] font-semibold rounded transition-all cursor-pointer text-center truncate ${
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
            { id: 'ALL', label: '全态' },
            { id: 'PIVOT_READY', label: `SEPA枢轴${candidatesData?.sepa_pivot_count ? ` (${candidatesData.sepa_pivot_count})` : ''}` },
            { id: 'WATCHLIST', label: `观察池${candidatesData?.sepa_watchlist_count ? ` (${candidatesData.sepa_watchlist_count})` : ''}` },
          ] as const).map(s => (
            <button
              key={s.id}
              type="button"
              onClick={() => onSepaStageChange(s.id)}
              className={`px-2 py-0.5 text-[10px] font-semibold rounded border cursor-pointer transition-all ${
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
            className={`px-2 py-0.5 text-[10px] font-semibold rounded border cursor-pointer transition-all ${
              filingsOnly
                ? 'bg-emerald-600 text-white border-emerald-600'
                : 'bg-[var(--surface-color)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-emerald-700'
            }`}
            title="仅筛选已具备完整官方三表（可自动DCF）的标的"
          >
            可DCF财报
          </button>
          <button
            type="button"
            onClick={onToggleWatchlistOnly}
            className={`px-2 py-0.5 text-[10px] font-semibold rounded border cursor-pointer transition-all ${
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
            className="ml-auto text-[10px] rounded border border-[var(--border-color)] bg-[var(--surface-color)] text-[var(--text-secondary)] px-1.5 py-0.5 cursor-pointer"
          >
            <option value="default">排序: 综合优先</option>
            <option value="sepa_pivot_near">排序: 临近突破枢轴</option>
            <option value="rs_desc">排序: RS相对强度</option>
            <option value="filing_first">排序: 财报优先</option>
            <option value="quote_first">排序: 报价优先</option>
            <option value="change_desc">排序: 涨跌降序</option>
            <option value="ticker_asc">排序: 代码A-Z</option>
          </select>
        </div>

        {/* 搜索框 */}
        <form onSubmit={onSearchSubmit} className="relative flex items-center">
          <input
            type="text"
            value={searchQuery}
            onChange={e => onSearchChange(e.target.value)}
            placeholder="搜索代码或名称 (如 NVDA, 8035)..."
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
          <div className="pt-2 flex items-center justify-between text-[11px]">
            <span className="text-[var(--text-muted)] truncate">目标: {searchQuery.trim().toUpperCase()}</span>
            <button
              type="button"
              disabled={recollectingTicker}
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
            <div>正在检索资产池索引…</div>
          </div>
        ) : !candidatesData?.candidates || candidatesData.candidates.length === 0 ? (
          <div className="p-8 text-center text-xs text-[var(--text-muted)]">
            未检索到符合条件的标的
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
                    <span className="text-[10px] px-1.5 py-0.2 rounded font-medium bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-secondary)]">
                      {item.market}
                    </span>
                  </div>
                  <div className="text-right">
                    {item.latest_price ? (
                      <div className="flex items-center justify-end gap-1.5 font-mono">
                        <span className="font-bold text-xs text-[var(--text-primary)]">
                          {priceSym}{Number(item.latest_price).toLocaleString()}
                        </span>
                        {item.change_percent != null && Number.isFinite(item.change_percent) && (
                          <span
                            className={`text-[10px] font-bold ${
                              item.change_percent >= 0
                                ? 'text-rose-600 dark:text-rose-400'
                                : 'text-blue-600 dark:text-sky-400'
                            }`}
                          >
                            {item.change_percent >= 0 ? '+' : ''}{Number(item.change_percent).toFixed(2)}%
                          </span>
                        )}
                      </div>
                    ) : (
                      <span className="text-[10px] text-[var(--text-muted)]">待核验报价</span>
                    )}
                  </div>
                </div>

                <div className="text-xs text-[var(--text-secondary)] truncate">
                  {item.company_name}
                </div>

                {(item.vcp_code || item.rs_rank != null || item.dist_to_pivot_pct != null) && (
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono text-[var(--text-secondary)]">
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
                    {item.dist_to_pivot_pct != null && (
                      <span
                        className={`ml-auto font-bold ${
                          item.dist_to_pivot_pct >= -3 && item.dist_to_pivot_pct <= 5
                            ? 'text-rose-600 dark:text-rose-400'
                            : 'text-[var(--text-muted)]'
                        }`}
                      >
                        距枢轴 {item.dist_to_pivot_pct >= 0 ? '+' : ''}{Number(item.dist_to_pivot_pct).toFixed(1)}%
                      </span>
                    )}
                  </div>
                )}

                <div className="flex items-center justify-between text-[10px] pt-0.5">
                  <div className="flex items-center gap-1.5">
                    <span className="px-1.5 py-0.2 rounded font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                      {item.readiness_status || (item.has_quote ? '行情已就绪' : '待同步')}
                    </span>
                    {item.asset_category === 'Gold_And_Commodity' ? (
                      <span className="px-1.5 py-0.2 rounded bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800 font-mono text-[9px] font-bold">
                        黄金大宗
                      </span>
                    ) : item.asset_category === 'Broad_Or_Sector_ETF' ? (
                      <span className="px-1.5 py-0.2 rounded bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800 font-mono text-[9px] font-bold">
                        核心ETF
                      </span>
                    ) : item.asset_category === 'Dividend_And_Defensive' ? (
                      <span className="px-1.5 py-0.2 rounded bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 font-mono text-[9px] font-bold">
                        红利防御
                      </span>
                    ) : item.sepa_stage === 'PIVOT_READY' ? (
                      <span className="px-1.5 py-0.2 rounded bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800 font-mono text-[9px] font-bold">
                        SEPA枢轴就绪
                      </span>
                    ) : item.sepa_stage === 'WATCHLIST' ? (
                      <span className="px-1.5 py-0.2 rounded bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800 font-mono text-[9px] font-bold">
                        二阶形态观察
                      </span>
                    ) : (
                      <span className="px-1.5 py-0.2 rounded bg-cyan-50 dark:bg-cyan-950/60 text-cyan-700 dark:text-cyan-300 border border-cyan-200 dark:border-cyan-800 font-mono text-[9px]">
                        个股追踪
                      </span>
                    )}
                  </div>
                  <span className="text-[var(--text-muted)] font-mono text-[9px]">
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
        itemName="标的"
        compact={true}
      />
    </div>
  )
}
