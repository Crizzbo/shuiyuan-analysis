import React, { useMemo } from 'react'
import type { EventItem, EventsData } from '../../types/api'
import { Pagination } from '../Pagination'
import { toList, getSeverityBadge, getVerificationBadge, formatSourceName, formatDeviceTime } from '../../utils/format'
import {
  CalendarIcon,
  ShieldCheckIcon,
  FilterIcon,
  SearchIcon,
  XIcon,
  LoadErrorNotice,
} from '../common'
import { EventDetailDrawer } from './EventDetailDrawer'
import { CardListSkeleton } from '../common/Skeleton'

export interface EventRadarViewProps {
  data: EventsData | null
  loading: boolean
  /** 事件列表读取失败的原因；读取成功时为空 */
  loadError?: string | null
  onRetry?: () => void
  severityFilter: string
  setSeverityFilter: (s: string) => void
  statusFilter: string
  setStatusFilter: (s: string) => void
  dateFilter: string
  setDateFilter: (d: string) => void
  segmentFilter: string
  setSegmentFilter: (s: string) => void
  searchQuery: string
  setSearchQuery: (q: string) => void
  onSearch: () => void
  onResetFilters?: () => void
  readEventIds?: Set<string>
  ignoredEventIds?: Set<string>
  hideIgnored?: boolean
  onToggleHideIgnored?: () => void
  watchlist?: string[]
  watchlistOnly?: boolean
  onToggleWatchlistOnly?: () => void
  onToggleRead?: (eventId: string) => void
  onToggleIgnore?: (eventId: string) => void
  currentPage: number
  setCurrentPage: (p: number) => void
  pageSize: number
  activeEvent: EventItem | null
  detailLoading: boolean
  onSelectEvent: (eventId: string) => void
  onCloseDetail: () => void
  onSelectTicker?: (ticker: string) => void
}

/**
 * 事件雷达全息深度研判子视图 (Event Radar View)
 * 提供双层子菜单分类检索、精准日历筛选、板块切片与事件列表/详情抽屉联动
 */
export const EventRadarView: React.FC<EventRadarViewProps> = ({
  data,
  loading,
  loadError = null,
  onRetry,
  severityFilter,
  statusFilter,
  setStatusFilter,
  dateFilter,
  setDateFilter,
  segmentFilter,
  setSegmentFilter,
  searchQuery,
  setSearchQuery,
  onSearch,
  onResetFilters,
  readEventIds,
  ignoredEventIds,
  hideIgnored = false,
  onToggleHideIgnored,
  watchlist = [],
  watchlistOnly = false,
  onToggleWatchlistOnly,
  onToggleRead,
  onToggleIgnore,
  currentPage,
  setCurrentPage,
  pageSize,
  activeEvent,
  detailLoading,
  onSelectEvent,
  onCloseDetail,
  onSelectTicker,
}) => {
  const eventsList = data?.events
  const allEvents = useMemo(() => eventsList || [], [eventsList])
  const availableDates = data?.available_dates || []
  const dateCounts = data?.date_counts || {}

  // 提取业务分部
  const availableSegments = useMemo(() => {
    const set = new Set<string>()
    allEvents.forEach((ev) => {
      toList(ev.affected_business_segments).forEach((s) => {
        const clean = String(s).trim()
        if (clean && clean !== 'General' && clean !== '通用' && clean !== '通用产业') {
          set.add(clean)
        }
      })
    })
    return Array.from(set).sort()
  }, [allEvents])

  // 分部 + 自选股 + 忽略状态过滤
  const filteredEvents = useMemo(() => {
    const wlSet = new Set(watchlist.map((t) => t.trim().toUpperCase()).filter(Boolean))
    return allEvents.filter((ev) => {
      if (hideIgnored && ignoredEventIds?.has(ev.event_id)) return false
      if (segmentFilter !== 'ALL' && !toList(ev.affected_business_segments).includes(segmentFilter)) return false
      if (watchlistOnly && wlSet.size > 0) {
        const entities = toList(ev.involved_entities).map((x) => String(x).trim().toUpperCase())
        const hit = entities.some((ent) => {
          for (const tk of wlSet) {
            if (ent === tk || ent.startsWith(`${tk} `) || ent.includes(`(${tk})`)) return true
          }
          return false
        })
        if (!hit) return false
      }
      return true
    })
  }, [allEvents, segmentFilter, hideIgnored, ignoredEventIds, watchlistOnly, watchlist])

  const hasActiveFilter =
    severityFilter !== 'ALL' ||
    statusFilter !== 'ALL' ||
    dateFilter !== 'ALL' ||
    segmentFilter !== 'ALL' ||
    searchQuery.trim() !== '' ||
    hideIgnored ||
    watchlistOnly

  const totalItems = filteredEvents.length
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize))
  const pagedEvents = useMemo(() => {
    const start = (currentPage - 1) * pageSize
    return filteredEvents.slice(start, start + pageSize)
  }, [filteredEvents, currentPage, pageSize])

  return (
    <div className="space-y-6">
      {/* 筛选条：按级别筛选用上方统计卡，这里只放日期、核验状态、业务板块与搜索 */}
      <div className="ice-panel rounded-2xl p-4 space-y-3.5 shadow-xs">
        {/* 子菜单二级：日历精准筛选 + 核验状态 + 可扩展维度 (业务板块) + 搜索框 */}
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            {/* 1. 日历筛选 (Calendar Picker) */}
            <div className="flex items-center gap-1.5">
              <span className="text-[var(--text-muted)] font-medium flex items-center gap-1">
                <CalendarIcon className="w-3.5 h-3.5 text-sky-600 dark:text-sky-400" />
                <span>日历筛选:</span>
              </span>
              <div className="relative inline-flex items-center">
                <input
                  type="date"
                  value={dateFilter === 'ALL' ? '' : dateFilter}
                  min={availableDates[availableDates.length - 1]}
                  max={availableDates[0]}
                  onChange={(e) => setDateFilter(e.target.value || 'ALL')}
                  className="bg-[var(--bg-card)] text-[var(--text-primary)] border border-sky-200/80 dark:border-sky-800/60 hover:border-sky-300 rounded-lg px-2.5 py-1 text-xs font-mono focus:outline-none focus:border-sky-500 cursor-pointer"
                  title="点击日历选择历史日期进行归档精准筛选"
                />
                {dateFilter !== 'ALL' && (
                  <button
                    type="button"
                    onClick={() => setDateFilter('ALL')}
                    className="ml-1.5 px-2 py-0.5 rounded bg-sky-50 dark:bg-slate-800 hover:bg-sky-100 dark:hover:bg-slate-700 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-700 text-xs cursor-pointer transition-all flex items-center gap-1"
                    title="清除日历筛选，恢复查看全部日期"
                  >
                    <span>{dateFilter} ({dateCounts[dateFilter] ?? 0}篇)</span>
                    <XIcon className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>

            {/* 2. 核验状态子菜单下拉 */}
            <div className="flex items-center gap-1.5">
              <span className="text-[var(--text-muted)] font-medium flex items-center gap-1">
                <ShieldCheckIcon className="w-3.5 h-3.5 text-sky-600 dark:text-sky-400" />
                <span>核验状态:</span>
              </span>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="bg-[var(--bg-card)] text-[var(--text-primary)] border border-sky-200/80 dark:border-sky-800/60 hover:border-sky-300 rounded-lg px-2.5 py-1 text-xs focus:outline-none focus:border-sky-500 cursor-pointer"
              >
                <option value="ALL">全部核验状态</option>
                <option value="Confirmed_Fact">官方原文</option>
                <option value="Issuer_Statement">公司自家发布</option>
                <option value="Corroborated_Report">媒体报道</option>
                <option value="Unregistered_Source">来源未登记</option>
                <option value="Unverified_Rumor">待核实传闻</option>
              </select>
            </div>

            {/* 3. 子菜单扩展性槽位 (支持按业务板块快速扩展) */}
            <div className="flex items-center gap-1.5">
              <span className="text-[var(--text-muted)] font-medium flex items-center gap-1">
                <FilterIcon className="w-3.5 h-3.5 text-sky-600 dark:text-sky-400" />
                <span>业务板块:</span>
              </span>
              <select
                value={segmentFilter}
                onChange={(e) => setSegmentFilter(e.target.value)}
                className="bg-[var(--bg-card)] text-[var(--text-primary)] border border-sky-200/80 dark:border-sky-800/60 hover:border-sky-300 rounded-lg px-2.5 py-1 text-xs focus:outline-none focus:border-sky-500 cursor-pointer"
              >
                <option value="ALL">全部业务分部</option>
                {availableSegments.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* 搜索框 */}
          <div className="flex items-center gap-2">
            <div className="relative">
              <input
                type="text"
                placeholder="搜索关联公司、行业板块、事件标题..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && onSearch()}
                className="bg-[var(--bg-card)] text-[var(--text-primary)] border border-sky-200/80 dark:border-sky-800/60 rounded-lg pl-8 pr-3 py-1.5 text-xs w-56 sm:w-64 focus:outline-none focus:border-sky-500 hover:border-sky-300"
              />
              <SearchIcon className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            </div>
            <button
              type="button"
              onClick={onSearch}
              className="px-3.5 py-1.5 bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white rounded-lg text-xs font-semibold cursor-pointer transition-all shadow-xs flex items-center gap-1"
            >
              <SearchIcon className="w-3.5 h-3.5" />
              <span>搜索</span>
            </button>
            {onToggleWatchlistOnly && watchlist.length > 0 && (
              <button
                type="button"
                onClick={onToggleWatchlistOnly}
                className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold border cursor-pointer transition-all ${
                  watchlistOnly
                    ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border-amber-300 dark:border-amber-600'
                    : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)] hover:border-amber-300'
                }`}
                title="仅查看与我的自选跟踪股票相关的官方监管与市场事件"
              >
                ★ 自选关联 ({watchlist.length})
              </button>
            )}
            {onToggleHideIgnored && (
              <button
                type="button"
                onClick={onToggleHideIgnored}
                className={`px-2.5 py-1.5 rounded-lg text-xs font-medium border cursor-pointer transition-all ${
                  hideIgnored
                    ? 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border-sky-300 dark:border-sky-600'
                    : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)]'
                }`}
              >
                {hideIgnored ? '已隐藏忽略' : '隐藏已忽略'}
              </button>
            )}
            {hasActiveFilter && onResetFilters && (
              <button
                type="button"
                onClick={onResetFilters}
                className="px-2.5 py-1.5 rounded-lg text-xs font-bold bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-700/50 hover:bg-amber-100 cursor-pointer flex items-center gap-1"
              >
                <XIcon className="w-3 h-3" />
                <span>清空筛选</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {/* 主界面：左侧事件列表 + 右侧事件详情抽屉 */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className={`space-y-3 ${activeEvent ? 'lg:col-span-7' : 'lg:col-span-12'}`}>
          <LoadErrorNotice message={loadError} subject="事件列表" hasStaleData={Boolean(data?.events?.length)} onRetry={onRetry} />
          {loading ? (
            <CardListSkeleton count={4} />
          ) : pagedEvents.length > 0 ? (
            <>
              {/* 一行一条：级别、标题、时间、来源、核验状态；摘要、原文摘录与涉及公司点开在右侧详情里看 */}
              <div className="ice-panel rounded-xl overflow-hidden divide-y divide-sky-200/50 dark:divide-sky-800/40" data-testid="event-list-compact">
              {pagedEvents.map((ev) => {
                const sBadge = getSeverityBadge(ev.severity)
                const vBadge = getVerificationBadge(ev.verification_status, ev.verification_status_zh)
                const isSelected = activeEvent?.event_id === ev.event_id
                const isRead = Boolean(readEventIds?.has(ev.event_id))
                const isIgnored = Boolean(ignoredEventIds?.has(ev.event_id))
                const safeUrl = ev.url && /^https?:\/\//i.test(ev.url.trim()) ? ev.url.trim() : null
                const upperSev = String(ev.severity || '').toUpperCase()
                const rowAccent =
                  ev.is_quarantined_rumor || upperSev === 'P0'
                    ? 'border-l-rose-500'
                    : upperSev === 'P1'
                    ? 'border-l-amber-500'
                    : 'border-l-transparent'
                const entities = toList(ev.involved_entities)
                const open = () => {
                  onSelectEvent(ev.event_id)
                  if (typeof window !== 'undefined' && window.innerWidth < 1024) {
                    setTimeout(() => {
                      document.getElementById('event-detail-drawer')?.scrollIntoView({ behavior: 'smooth' })
                    }, 150)
                  }
                }

                return (
                  <div
                    key={ev.event_id}
                    role="button"
                    tabIndex={0}
                    aria-pressed={isSelected}
                    onClick={open}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        open()
                      }
                    }}
                    className={`flex items-center gap-3 px-3.5 py-2.5 border-l-4 ${rowAccent} cursor-pointer transition-colors ${
                      isSelected
                        ? 'bg-sky-50/90 dark:bg-sky-950/50'
                        : isIgnored
                        ? 'opacity-55 hover:opacity-90 hover:bg-sky-50/50 dark:hover:bg-slate-800/50'
                        : isRead
                        ? 'opacity-80 hover:opacity-100 hover:bg-sky-50/50 dark:hover:bg-slate-800/50'
                        : 'hover:bg-sky-50/50 dark:hover:bg-slate-800/50'
                    }`}
                  >
                    <span className={`px-2 py-0.5 rounded text-xs font-bold shrink-0 border ${sBadge.cls}`}>
                      {sBadge.text}
                    </span>
                    <div className="min-w-0 flex-1">
                      <h3 className="text-sm font-semibold text-[var(--text-primary)] truncate" title={ev.display_title || ev.title}>
                        {ev.display_title || ev.title}
                      </h3>
                      <div className="flex items-center gap-2 mt-0.5 text-xs text-[var(--text-muted)] min-w-0">
                        {/* 发布时间按本机时区显示并标注时区（后端给的是世界标准时间） */}
                        <span className="font-mono shrink-0">
                          {ev.published_at_iso && ev.published_time
                            ? formatDeviceTime(ev.published_at_iso)
                            : ev.published_date || ev.published_at?.slice(0, 10)}
                        </span>
                        {(ev.source_publisher || ev.source_name) && (
                          <span className="truncate shrink-0 max-w-[14rem]" data-testid="event-source">
                            来源：{ev.source_publisher || formatSourceName(ev.source_name)}
                          </span>
                        )}
                        {(ev.category_zh || ev.category) && (
                          <span className="shrink-0 hidden md:inline">· {ev.category_zh || ev.category}</span>
                        )}
                        {entities.length > 0 && (
                          <span className={`truncate ${activeEvent ? 'hidden' : 'hidden xl:inline'}`}>· 涉及 {entities.slice(0, 2).join('、')}{entities.length > 2 ? ` 等 ${entities.length} 个` : ''}</span>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {isRead && (
                        <span className="px-1.5 py-0.5 rounded bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 text-xs">
                          已读
                        </span>
                      )}
                      {isIgnored && (
                        <span className="px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-400 text-xs">
                          已忽略
                        </span>
                      )}
                      {ev.is_quarantined_rumor ? (
                        <span className="px-2 py-0.5 rounded text-xs flame-badge font-semibold">待核实传闻</span>
                      ) : (
                        <span className={`px-2 py-0.5 rounded text-xs border font-medium ${vBadge.cls}`}>{vBadge.text}</span>
                      )}
                      {safeUrl && (
                        <a
                          href={safeUrl}
                          target="_blank"
                          rel="noreferrer"
                          onClick={(e) => e.stopPropagation()}
                          className="px-2 py-0.5 rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-700/50 text-xs font-semibold hover:underline"
                        >
                          原文 ↗
                        </a>
                      )}
                    </div>
                  </div>
                )
              })}
              </div>

              <div className="pt-2">
                <Pagination
                  currentPage={currentPage}
                  totalPages={totalPages}
                  totalItems={totalItems}
                  pageSize={pageSize}
                  onPageChange={setCurrentPage}
                />
              </div>
            </>
          ) : (
            <div className="ice-panel text-center py-12 text-xs text-[var(--text-muted)] rounded-2xl">
              {loadError && !data?.events?.length ? '事件列表没有读到，暂时无法显示' : '未找到匹配条件的事件记录'}
            </div>
          )}
        </div>

        {/* 右侧抽屉：详情面板 */}
        {activeEvent && (
          <EventDetailDrawer
            activeEvent={activeEvent}
            detailLoading={detailLoading}
            isRead={Boolean(readEventIds?.has(activeEvent.event_id))}
            isIgnored={Boolean(ignoredEventIds?.has(activeEvent.event_id))}
            onToggleRead={onToggleRead}
            onToggleIgnore={onToggleIgnore}
            onClose={onCloseDetail}
            onSelectTicker={onSelectTicker}
          />
        )}
      </div>
    </div>
  )
}
