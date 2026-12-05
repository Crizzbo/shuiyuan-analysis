import { useCallback, useEffect, useState } from 'react'
import type { EventsData, EventItem, TerminalNewsItem } from '../types/api'
import { api } from '../services/api'
import { getErrorMessage, showToast } from '../utils/toast'
import { ZapIcon, BrainIcon, TargetIcon, NewspaperIcon, ShieldCheckIcon } from './common'
import { EventRadarView } from './intelligence/EventRadarView'
import { OfficialNewsStream } from './intelligence/OfficialNewsStream'

const EVENTS_FETCH_LIMIT = 2000 // 与后端 /api/events 的上限一致

export interface IntelligenceTabProps {
  selectedEventId?: string | null
  onClearSelectedEvent?: () => void
  refreshKey?: number
  watchlist?: string[]
  onSelectTicker?: (ticker: string) => void
}

/**
 * 事件情报总控工作台 (Intelligence Tab)
 * 双模式驱动：权威事件雷达 (Event Radar) + 官方资讯流水 (Official News Stream)
 * 严格践行 pstack 极简架构与原子解耦准则
 */
export function IntelligenceTab({
  selectedEventId,
  onClearSelectedEvent,
  refreshKey,
  watchlist = [],
  onSelectTicker,
}: IntelligenceTabProps) {
  const [isDistilling, setIsDistilling] = useState(false)
  const [isExtracting, setIsExtracting] = useState(false)
  const [activeView, setActiveView] = useState<'radar' | 'news'>('radar')

  // 1. 事件雷达相关状态
  const [data, setData] = useState<EventsData | null>(null)
  const [loading, setLoading] = useState(true)
  const [severityFilter, setSeverityFilter] = useState('ALL')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [dateFilter, setDateFilter] = useState('ALL')
  const [segmentFilter, setSegmentFilter] = useState('ALL')
  const [searchQuery, setSearchQuery] = useState('')
  const [currentPage, setCurrentPage] = useState(1)
  const pageSize = 10
  const [activeEvent, setActiveEvent] = useState<EventItem | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  // 2. 官方资讯流水状态
  const [newsItems, setNewsItems] = useState<TerminalNewsItem[]>([])
  const [newsLoading, setNewsLoading] = useState(false)

  // 3. 本地事件已读 / 已忽略状态
  const [readEventIds, setReadEventIds] = useState<Set<string>>(() => {
    try {
      const raw = localStorage.getItem('shuiyuan_read_events_v1')
      const parsed = raw ? JSON.parse(raw) : {}
      return new Set(Array.isArray(parsed.read) ? parsed.read : [])
    } catch {
      return new Set()
    }
  })
  const [ignoredEventIds, setIgnoredEventIds] = useState<Set<string>>(() => {
    try {
      const raw = localStorage.getItem('shuiyuan_read_events_v1')
      const parsed = raw ? JSON.parse(raw) : {}
      return new Set(Array.isArray(parsed.ignored) ? parsed.ignored : [])
    } catch {
      return new Set()
    }
  })
  const [hideIgnored, setHideIgnored] = useState(false)
  const [watchlistOnly, setWatchlistOnly] = useState(false)

  const persistEventFlags = useCallback((readSet: Set<string>, ignoredSet: Set<string>) => {
    try {
      localStorage.setItem(
        'shuiyuan_read_events_v1',
        JSON.stringify({
          read: Array.from(readSet).slice(-500),
          ignored: Array.from(ignoredSet).slice(-500),
        })
      )
    } catch {
      // ignore storage errors
    }
  }, [])

  // 官方资讯即时抽取
  const handleExtractNews = async () => {
    if (isExtracting) return
    setIsExtracting(true)
    showToast({
      type: 'info',
      title: '官方公告与资讯同步',
      message: '正在同步权威监管披露与官方新闻最新资讯...',
    })

    try {
      const res = await api.runTerminalTask('OFFICIAL_NEWS')
      if (res.ok) {
        showToast({
          type: 'success',
          title: '官方资讯同步已完成',
          message: '最新官方监管披露与权威资讯已完成核验与存证。',
        })
        await Promise.all([loadEvents(), loadNews()])
      } else {
        showToast({
          type: 'error',
          title: '提交同步失败',
          message: res.error?.message || '未能完成事件雷达脉冲采集',
        })
      }
    } catch (err: unknown) {
      showToast({
        type: 'error',
        title: '请求异常',
        message: err instanceof Error ? err.message : '网络连接或服务调用异常',
      })
    } finally {
      setIsExtracting(false)
    }
  }

  // 触发资讯深度解析与影响评估
  const handleDistillNews = async () => {
    if (isDistilling) return
    setIsDistilling(true)
    showToast({
      type: 'info',
      title: '资讯深度解析与影响评估',
      message: '正在对权威资讯进行标的识别、影响级别评估与业务传导深度分析...',
    })

    try {
      const res = await api.distillEvents()
      if (res.ok) {
        const stats = res.data
        const newCount =
          typeof stats.cycle_result === 'object' && stats.cycle_result !== null && 'summarized' in stats.cycle_result
            ? Number((stats.cycle_result as Record<string, unknown>).summarized)
            : 0
        showToast({
          type: 'success',
          title: '资讯影响分析完成',
          message: `新增解析 ${newCount} 篇重要资讯，共收录 ${stats.total_events || 0} 篇官方核实事件。`,
        })
        await Promise.all([loadEvents(), loadNews()])
      } else {
        showToast({
          type: 'error',
          title: '提炼失败',
          message: res.error?.message || '未能完成新闻提炼',
        })
      }
    } catch (err: unknown) {
      showToast({
        type: 'error',
        title: '请求异常',
        message: err instanceof Error ? err.message : '网络连接或服务调用异常',
      })
    } finally {
      setIsDistilling(false)
    }
  }

  const loadEvents = useCallback(
    async (signal?: AbortSignal) => {
      try {
        // 取回全部符合条件的事件（上限见后端 EVENTS_MAX_LIMIT），由页面分页；不再只取最新 50 条
        const params: { severity?: string; verification_status?: string; date?: string; q?: string; limit?: number } = { limit: EVENTS_FETCH_LIMIT }
        if (severityFilter !== 'ALL') params.severity = severityFilter
        if (statusFilter !== 'ALL') params.verification_status = statusFilter
        if (dateFilter !== 'ALL') params.date = dateFilter
        if (searchQuery.trim()) params.q = searchQuery.trim()

        const res = await api.getEvents(params, signal)
        if (signal?.aborted) return
        if (res.ok) {
          setData(res.data)
        }
      } catch (err) {
        if (!signal?.aborted) {
          showToast({ type: 'error', title: '加载事件雷达失败', message: getErrorMessage(err) })
        }
      } finally {
        if (!signal?.aborted) setLoading(false)
      }
    },
    [severityFilter, statusFilter, dateFilter, searchQuery]
  )

  const loadNews = useCallback(async (signal?: AbortSignal) => {
    try {
      const res = await api.getTerminalNews(signal)
      if (signal?.aborted) return
      if (res.ok && res.data?.items) {
        setNewsItems(res.data.items)
      }
    } catch {
      // 忽略取消或降级
    } finally {
      if (!signal?.aborted) setNewsLoading(false)
    }
  }, [])

  const loadEventDetail = useCallback(async (eventId: string, signal?: AbortSignal) => {
    setReadEventIds((prev) => {
      if (prev.has(eventId)) return prev
      const next = new Set(prev)
      next.add(eventId)
      persistEventFlags(next, ignoredEventIds)
      return next
    })
    try {
      setDetailLoading(true)
      const res = await api.getEventDetail(eventId, signal)
      if (signal?.aborted) return
      if (res.ok) {
        setActiveEvent(res.data)
      }
    } catch {
      // 忽略取消
    } finally {
      if (!signal?.aborted) setDetailLoading(false)
    }
  }, [ignoredEventIds, persistEventFlags])

  const handleToggleReadEvent = useCallback(
    (eventId: string) => {
      setReadEventIds((prev) => {
        const next = new Set(prev)
        if (next.has(eventId)) next.delete(eventId)
        else next.add(eventId)
        persistEventFlags(next, ignoredEventIds)
        return next
      })
    },
    [ignoredEventIds, persistEventFlags]
  )

  const handleToggleIgnoreEvent = useCallback(
    (eventId: string) => {
      setIgnoredEventIds((prev) => {
        const next = new Set(prev)
        if (next.has(eventId)) next.delete(eventId)
        else next.add(eventId)
        persistEventFlags(readEventIds, next)
        return next
      })
    },
    [readEventIds, persistEventFlags]
  )

  const handleResetFilters = useCallback(() => {
    setSeverityFilter('ALL')
    setStatusFilter('ALL')
    setDateFilter('ALL')
    setSegmentFilter('ALL')
    setSearchQuery('')
    setHideIgnored(false)
    setWatchlistOnly(false)
    setCurrentPage(1)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void loadEvents(controller.signal)
    return () => controller.abort()
  }, [loadEvents, refreshKey])

  useEffect(() => {
    const controller = new AbortController()
    void loadNews(controller.signal)
    return () => controller.abort()
  }, [loadNews, refreshKey])

  useEffect(() => {
    if (!selectedEventId) return
    const controller = new AbortController()
    void (async () => {
      try {
        const res = await api.getEventDetail(selectedEventId, controller.signal)
        if (controller.signal.aborted) return
        if (res.ok) {
          setActiveEvent(res.data)
          setActiveView('radar')
        }
      } catch {
        // 忽略取消
      } finally {
        if (!controller.signal.aborted) setDetailLoading(false)
      }
    })()
    return () => controller.abort()
  }, [selectedEventId])

  const handleSeverityFilterChange = (val: string) => {
    setSeverityFilter(val)
    setCurrentPage(1)
  }

  const handleStatusFilterChange = (val: string) => {
    setStatusFilter(val)
    setCurrentPage(1)
  }

  const handleDateFilterChange = (val: string) => {
    setDateFilter(val)
    setCurrentPage(1)
  }

  const handleSegmentFilterChange = (val: string) => {
    setSegmentFilter(val)
    setCurrentPage(1)
  }

  const sevCounts = data?.severity_counts || {}
  const verCounts = data?.verification_counts || {}
  const totalEventsCount = data?.total_events ?? 0
  const rumorCount = verCounts.Unverified_Rumor ?? 0
  const ratioDenom = Math.max(1, totalEventsCount)

  const kpiCards = [
    {
      id: 'ALL',
      kind: 'severity' as const,
      title: '全市场收录事件',
      sub: '美日官方与核心信源',
      tag: '全部',
      count: data?.total_events ?? '—',
      ratio: 100,
      isSelected: severityFilter === 'ALL' && statusFilter === 'ALL' && activeView === 'radar',
      topBorder: 'border-t-sky-500',
      barColor: 'bg-sky-500',
      textColor: 'text-[var(--text-primary)]',
      activeRing: 'ring-2 ring-sky-500 border-sky-400',
      effectCls: '',
      onClick: () => {
        handleSeverityFilterChange('ALL')
        handleStatusFilterChange('ALL')
        setActiveView('radar')
      },
    },
    {
      id: 'P0',
      kind: 'severity' as const,
      title: '极高影响事件',
      sub: '重大催化与风险冲击',
      tag: 'P0',
      count: sevCounts.P0 ?? 0,
      ratio: Math.min(100, Math.round(((sevCounts.P0 ?? 0) / ratioDenom) * 100)),
      isSelected: severityFilter === 'P0' && activeView === 'radar',
      topBorder: 'border-t-rose-500',
      barColor: 'bg-rose-500',
      textColor: 'text-rose-600 dark:text-rose-400',
      activeRing: 'ring-2 ring-rose-500 border-rose-400',
      effectCls: (sevCounts.P0 ?? 0) > 0 && severityFilter === 'P0' ? 'flame-surge' : '',
      onClick: () => {
        handleSeverityFilterChange('P0')
        handleStatusFilterChange('ALL')
        setActiveView('radar')
      },
    },
    {
      id: 'P1',
      kind: 'severity' as const,
      title: '重要关注事件',
      sub: '业绩指引与产业异动',
      tag: 'P1',
      count: sevCounts.P1 ?? 0,
      ratio: Math.min(100, Math.round(((sevCounts.P1 ?? 0) / ratioDenom) * 100)),
      isSelected: severityFilter === 'P1' && activeView === 'radar',
      topBorder: 'border-t-amber-500',
      barColor: 'bg-amber-500',
      textColor: 'text-amber-600 dark:text-amber-400',
      activeRing: 'ring-2 ring-amber-500 border-amber-400',
      effectCls: '',
      onClick: () => {
        handleSeverityFilterChange('P1')
        handleStatusFilterChange('ALL')
        setActiveView('radar')
      },
    },
    {
      id: 'P2',
      kind: 'severity' as const,
      title: '行业动态情报',
      sub: '供应链与板块轮动',
      tag: 'P2',
      count: sevCounts.P2 ?? 0,
      ratio: Math.min(100, Math.round(((sevCounts.P2 ?? 0) / ratioDenom) * 100)),
      isSelected: severityFilter === 'P2' && activeView === 'radar',
      topBorder: 'border-t-cyan-500',
      barColor: 'bg-cyan-500',
      textColor: 'text-cyan-700 dark:text-cyan-300',
      activeRing: 'ring-2 ring-cyan-500 border-cyan-400',
      effectCls: '',
      onClick: () => {
        handleSeverityFilterChange('P2')
        handleStatusFilterChange('ALL')
        setActiveView('radar')
      },
    },
    {
      id: 'P3',
      kind: 'severity' as const,
      title: '常规资讯归档',
      sub: '常规公告与日度例行披露',
      tag: 'P3',
      count: sevCounts.P3 ?? 0,
      ratio: Math.min(100, Math.round(((sevCounts.P3 ?? 0) / ratioDenom) * 100)),
      isSelected: severityFilter === 'P3' && activeView === 'radar',
      topBorder: 'border-t-slate-400',
      barColor: 'bg-slate-400',
      textColor: 'text-slate-600 dark:text-slate-300',
      activeRing: 'ring-2 ring-sky-400 border-sky-400',
      effectCls: severityFilter === 'P3' ? 'frost-crystal' : '',
      onClick: () => {
        handleSeverityFilterChange('P3')
        handleStatusFilterChange('ALL')
        setActiveView('radar')
      },
    },
    {
      id: 'Unverified_Rumor',
      kind: 'status' as const,
      title: '传闻风险隔离',
      sub: rumorCount > 0 ? '未获官方证实已熔断' : '全盘零未核实传闻',
      tag: '隔离池',
      count: rumorCount,
      ratio: Math.min(100, Math.round((rumorCount / ratioDenom) * 100)),
      isSelected: statusFilter === 'Unverified_Rumor' && activeView === 'radar',
      topBorder: 'border-t-rose-600',
      barColor: 'bg-rose-600',
      textColor: rumorCount > 0 ? 'text-rose-600 dark:text-rose-400' : 'text-emerald-700 dark:text-emerald-400',
      activeRing: 'ring-2 ring-rose-500 border-rose-500',
      effectCls: rumorCount > 0 && statusFilter === 'Unverified_Rumor' ? 'flame-surge' : '',
      onClick: () => {
        handleStatusFilterChange('Unverified_Rumor')
        handleSeverityFilterChange('ALL')
        setActiveView('radar')
      },
    },
  ]

  return (
    <div className="p-4 md:p-6 max-w-[1600px] mx-auto space-y-6">
      {/* 顶部「冰与火」主题事件情报指挥横幅 */}
      <div className="ice-panel rounded-2xl p-5 shadow-xs flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start sm:items-center gap-3.5 min-w-0">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-[#0284c7] via-[#0369a1] to-[#082f49] border border-[#38bdf8]/40 flex items-center justify-center text-white shadow-xs shrink-0">
            <TargetIcon className="w-5 h-5 text-sky-200" />
          </div>
          <div className="space-y-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-black text-[var(--text-primary)] tracking-tight">
                事件情报与权威监管雷达
              </h1>
              <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-bold font-mono">
                SEC · JPX · 传闻隔离风控
              </span>
              {rumorCount > 0 && (
                <span className="text-[10px] px-2 py-0.5 rounded-full font-bold flame-badge flex items-center gap-1">
                  <ShieldCheckIcon className="w-3 h-3" />
                  <span>隔离 {rumorCount} 条未核实传闻</span>
                </span>
              )}
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              实时追踪 SEC 8-K/10-K、东证适时披露与央行监管动态，自动隔离未核实传闻并穿透微观业务传导影响。
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            type="button"
            onClick={handleExtractNews}
            disabled={isExtracting}
            className={`px-3.5 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 cursor-pointer transition-all shadow-2xs ${
              isExtracting
                ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800'
                : 'bg-white/90 dark:bg-slate-800/90 hover:bg-sky-50 dark:hover:bg-slate-700 text-sky-900 dark:text-sky-200 border border-sky-200 dark:border-sky-800 hover:border-sky-300'
            }`}
            title="同步官方披露公告，实时核验与拉取最新公开资讯"
          >
            <ZapIcon className={`w-3.5 h-3.5 text-amber-500 ${isExtracting ? 'animate-spin' : ''}`} />
            <span>{isExtracting ? '同步资讯中...' : '即时同步官方资讯'}</span>
          </button>

          <button
            type="button"
            onClick={handleDistillNews}
            disabled={isDistilling}
            className={`px-4 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition-all shadow-md hover:shadow-lg ${
              isDistilling
                ? 'bg-sky-100 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-300'
                : 'bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white'
            }`}
            title="对已收录资讯进行标的归属识别、影响级别评估与微观业务传导分析"
          >
            <BrainIcon className={`w-3.5 h-3.5 ${isDistilling ? 'animate-spin text-sky-600' : 'text-white'}`} />
            <span>{isDistilling ? '深度分析中...' : '深度解析与影响评估'}</span>
          </button>
        </div>
      </div>

      {/* 全市场情报态势 KPI 矩阵 (支持一键联动筛选) */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3.5">
        {kpiCards.map((card) => (
          <button
            key={card.id}
            type="button"
            onClick={card.onClick}
            className={`ice-block ${card.effectCls} rounded-xl p-3.5 text-left shadow-2xs cursor-pointer transition-all space-y-2 border-t-2 ${card.topBorder} ${
              card.isSelected ? card.activeRing : 'hover:border-sky-300 dark:hover:border-sky-700'
            }`}
          >
            <div className="flex items-center justify-between gap-1">
              <span className="text-[11px] font-semibold text-[var(--text-secondary)] truncate">
                {card.title}
              </span>
              <span className="text-[9px] px-1.5 py-0.2 rounded font-mono bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-sky-800/60 shrink-0">
                {card.tag}
              </span>
            </div>
            <div className={`text-2xl font-black font-mono ${card.textColor}`}>
              {card.count}
            </div>
            <div className="space-y-1">
              <div className="w-full bg-slate-200/75 dark:bg-slate-800 rounded-full h-1 overflow-hidden">
                <div
                  className={`${card.barColor} h-full rounded-full transition-all duration-500`}
                  style={{ width: `${card.ratio}%` }}
                />
              </div>
              <div className="text-[10px] text-[var(--text-muted)] truncate">{card.sub}</div>
            </div>
          </button>
        ))}
      </div>

      {/* 冰晶双模块视图切换条 */}
      <div className="ice-panel rounded-xl px-3 py-2 shadow-2xs flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveView('radar')}
            className={`px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-2 cursor-pointer ${
              activeView === 'radar'
                ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-sm'
                : 'text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 hover:bg-sky-50/80 dark:hover:bg-slate-800/70'
            }`}
          >
            <TargetIcon className="w-3.5 h-3.5" />
            <span>权威事件雷达</span>
            <span
              className={`text-[10px] px-2 py-0.5 rounded-full font-mono ${
                activeView === 'radar'
                  ? 'bg-white/20 text-white'
                  : 'bg-sky-100/80 dark:bg-slate-800 text-sky-700 dark:text-sky-300'
              }`}
            >
              {totalEventsCount}
            </span>
          </button>

          <button
            type="button"
            onClick={() => setActiveView('news')}
            className={`px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-2 cursor-pointer ${
              activeView === 'news'
                ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-sm'
                : 'text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 hover:bg-sky-50/80 dark:hover:bg-slate-800/70'
            }`}
          >
            <NewspaperIcon className="w-3.5 h-3.5" />
            <span>官方资讯流水</span>
            <span
              className={`text-[10px] px-2 py-0.5 rounded-full font-mono ${
                activeView === 'news'
                  ? 'bg-white/20 text-white'
                  : 'bg-sky-100/80 dark:bg-slate-800 text-sky-700 dark:text-sky-300'
              }`}
            >
              {newsItems.length}
            </span>
          </button>
        </div>

        <div className="flex items-center gap-2 text-[11px] font-mono text-[var(--text-muted)] px-1">
          <span className="w-2 h-2 rounded-full bg-sky-500 animate-pulse" />
          <span>
            覆盖 {data?.available_dates?.length ?? 0} 个日期归档 · 点击下方事件卡穿透研报与估值影响
          </span>
        </div>
      </div>

      {/* 视图一：事件雷达深度研判 */}
      {activeView === 'radar' && (
        <EventRadarView
          data={data}
          loading={loading}
          severityFilter={severityFilter}
          setSeverityFilter={handleSeverityFilterChange}
          statusFilter={statusFilter}
          setStatusFilter={handleStatusFilterChange}
          dateFilter={dateFilter}
          setDateFilter={handleDateFilterChange}
          segmentFilter={segmentFilter}
          setSegmentFilter={handleSegmentFilterChange}
          searchQuery={searchQuery}
          setSearchQuery={setSearchQuery}
          onSearch={loadEvents}
          onResetFilters={handleResetFilters}
          readEventIds={readEventIds}
          ignoredEventIds={ignoredEventIds}
          hideIgnored={hideIgnored}
          onToggleHideIgnored={() => setHideIgnored((v) => !v)}
          watchlist={watchlist}
          watchlistOnly={watchlistOnly}
          onToggleWatchlistOnly={() => {
            setWatchlistOnly((v) => !v)
            setCurrentPage(1)
          }}
          onToggleRead={handleToggleReadEvent}
          onToggleIgnore={handleToggleIgnoreEvent}
          currentPage={currentPage}
          setCurrentPage={setCurrentPage}
          pageSize={pageSize}
          activeEvent={activeEvent}
          detailLoading={detailLoading}
          onSelectEvent={loadEventDetail}
          onCloseDetail={() => {
            setActiveEvent(null)
            onClearSelectedEvent?.()
          }}
          onSelectTicker={onSelectTicker}
        />
      )}

      {/* 视图二：官方资讯流水 */}
      {activeView === 'news' && (
        <OfficialNewsStream
          newsItems={newsItems}
          newsLoading={newsLoading}
          onSelectTicker={onSelectTicker}
          onViewRadarDetail={(title) => {
            const matched = (data?.events || []).find((e) => e.title === title)
            if (matched) {
              void loadEventDetail(matched.event_id)
              setActiveView('radar')
            }
          }}
        />
      )}
    </div>
  )
}

export default IntelligenceTab
