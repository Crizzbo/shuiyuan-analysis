import { useCallback, useEffect, useState } from 'react'
import { EVENT_LEVELS, toChinese } from '../utils/format'
import type { EventsData, EventItem, TerminalNewsItem } from '../types/api'
import { api, loadErrorOf } from '../services/api'
import { getErrorMessage, showToast } from '../utils/toast'
import { ZapIcon, BrainIcon, TargetIcon, NewspaperIcon, ShieldCheckIcon } from './common'
import { EventRadarView } from './intelligence/EventRadarView'
import { OfficialNewsStream } from './intelligence/OfficialNewsStream'

const EVENTS_FETCH_LIMIT = 2000 // 与后端 /api/events 的上限一致
/** 搜索框停止输入这么久之后才去查，避免每敲一个字就请求一次 */
const SEARCH_DEBOUNCE_MS = 300

export interface IntelligenceTabProps {
  selectedEventId?: string | null
  onClearSelectedEvent?: () => void
  refreshKey?: number
  watchlist?: string[]
  onSelectTicker?: (ticker: string) => void
}

/**
 * 事件情报总控工作台 (Intelligence Tab)
 * 两个视图：全部消息（按重要级别与核实状态筛选）与消息原文流水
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
  const [eventsError, setEventsError] = useState<string | null>(null)
  const [severityFilter, setSeverityFilter] = useState('ALL')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [dateFilter, setDateFilter] = useState('ALL')
  const [segmentFilter, setSegmentFilter] = useState('ALL')
  const [searchQuery, setSearchQuery] = useState('')
  // 实际用来查询的关键词：输入停顿后才跟上输入框
  const [appliedQuery, setAppliedQuery] = useState('')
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
      title: '消息采集',
      message: '正在提交消息采集任务…',
    })

    try {
      const res = await api.runTerminalTask('OFFICIAL_NEWS')
      if (res.ok) {
        showToast({
          type: 'success',
          title: '消息采集任务已提交',
          message: '执行情况与结果见采集中心的任务清单。',
        })
        await Promise.all([loadEvents(), loadNews()])
      } else {
        showToast({
          type: 'error',
          title: '提交同步失败',
          message: res.error?.message || '事件采集失败',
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
      title: '整理新消息',
      message: '正在识别新消息涉及的公司并评定重要级别…',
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
          title: '整理完成',
          message: `新整理 ${newCount} 条，消息库共 ${stats.total_events || 0} 条。`,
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
        if (appliedQuery) params.q = appliedQuery

        const res = await api.getEvents(params, signal)
        if (signal?.aborted) return
        if (res.ok) {
          setData(res.data)
        }
        setEventsError(loadErrorOf(res))
      } catch (err) {
        if (!signal?.aborted) {
          setEventsError(getErrorMessage(err))
          showToast({ type: 'error', title: '加载事件雷达失败', message: getErrorMessage(err) })
        }
      } finally {
        if (!signal?.aborted) setLoading(false)
      }
    },
    [severityFilter, statusFilter, dateFilter, appliedQuery]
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
      } else {
        showToast({ type: 'error', title: '事件详情读取失败', message: loadErrorOf(res) || '读取失败' })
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
    setAppliedQuery('')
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
    const next = searchQuery.trim()
    const timer = window.setTimeout(() => setAppliedQuery(next), SEARCH_DEBOUNCE_MS)
    return () => window.clearTimeout(timer)
  }, [searchQuery])

  // 关键词一变就回到第一页，否则停在后面的页码上会显示成空结果
  const handleSearchQueryChange = useCallback((q: string) => {
    setSearchQuery(q)
    setCurrentPage(1)
  }, [])

  // 回车或点“搜索”：不等停顿，立即按当前关键词查询
  const handleSearchNow = useCallback(() => {
    const next = searchQuery.trim()
    setCurrentPage(1)
    if (next === appliedQuery) void loadEvents()
    else setAppliedQuery(next)
  }, [searchQuery, appliedQuery, loadEvents])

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

  // 各重要级别卡片的配色（级别名称与说明取自 EVENT_LEVELS）
  const LEVEL_CARD_STYLE: Record<string, { topBorder: string; barColor: string; textColor: string; activeRing: string }> = {
    rose: { topBorder: 'border-t-rose-500', barColor: 'bg-rose-500', textColor: 'text-rose-600 dark:text-rose-400', activeRing: 'ring-2 ring-rose-500 border-rose-400' },
    amber: { topBorder: 'border-t-amber-500', barColor: 'bg-amber-500', textColor: 'text-amber-600 dark:text-amber-400', activeRing: 'ring-2 ring-amber-500 border-amber-400' },
    cyan: { topBorder: 'border-t-cyan-500', barColor: 'bg-cyan-500', textColor: 'text-cyan-700 dark:text-cyan-300', activeRing: 'ring-2 ring-cyan-500 border-cyan-400' },
    slate: { topBorder: 'border-t-slate-400', barColor: 'bg-slate-400', textColor: 'text-slate-600 dark:text-slate-300', activeRing: 'ring-2 ring-sky-400 border-sky-400' },
  }

  const kpiCards = [
    {
      id: 'ALL',
      kind: 'severity' as const,
      title: '全部消息',
      sub: '消息库里的全部消息',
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
    ...EVENT_LEVELS.map((level) => {
      const count = sevCounts[level.id] ?? 0
      return {
        id: level.id as string,
        kind: 'severity' as const,
        title: level.label as string,
        sub: level.hint as string,
        count,
        ratio: Math.min(100, Math.round((count / ratioDenom) * 100)),
        isSelected: severityFilter === level.id && activeView === 'radar',
        ...LEVEL_CARD_STYLE[level.accent],
        effectCls: '',
        onClick: () => {
          handleSeverityFilterChange(level.id)
          handleStatusFilterChange('ALL')
          setActiveView('radar')
        },
      }
    }),
    {
      id: 'Unverified_Rumor',
      kind: 'status' as const,
      title: '待核实传闻',
      sub: rumorCount > 0 ? '未经证实，不进入分析' : '当前没有待核实的传闻',
      count: rumorCount,
      ratio: Math.min(100, Math.round((rumorCount / ratioDenom) * 100)),
      isSelected: statusFilter === 'Unverified_Rumor' && activeView === 'radar',
      topBorder: 'border-t-rose-600',
      barColor: 'bg-rose-600',
      textColor: rumorCount > 0 ? 'text-rose-600 dark:text-rose-400' : 'text-emerald-700 dark:text-emerald-400',
      activeRing: 'ring-2 ring-rose-500 border-rose-500',
      effectCls: '',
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
                事件情报
              </h1>
              {rumorCount > 0 && (
                <span className="text-xs px-2 py-0.5 rounded-full font-bold flame-badge flex items-center gap-1">
                  <ShieldCheckIcon className="w-3 h-3" />
                  <span>{rumorCount} 条待核实传闻</span>
                </span>
              )}
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              消息库共 {totalEventsCount} 条
              {Object.keys(verCounts).length > 0
                ? `：${Object.entries(verCounts).map(([status, count]) => `${toChinese(status)} ${count} 条`).join('、')}`
                : ''}
              。只有官方原文可以当作事实使用。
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
            title="联网读取已登记来源的最新消息（提交为后台任务）"
          >
            <ZapIcon className={`w-3.5 h-3.5 text-amber-500 ${isExtracting ? 'animate-spin' : ''}`} />
            <span>{isExtracting ? '提交中…' : '采集最新消息'}</span>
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
            title="对消息库里尚未整理的消息识别涉及的公司、评定重要级别（只用本地数据）"
          >
            <BrainIcon className={`w-3.5 h-3.5 ${isDistilling ? 'animate-spin text-sky-600' : 'text-white'}`} />
            <span>{isDistilling ? '整理中…' : '整理并评级新消息'}</span>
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
              <span className="text-xs font-semibold text-[var(--text-secondary)] truncate">
                {card.title}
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
              <div className="text-xs text-[var(--text-muted)] truncate">{card.sub}</div>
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
            <span>全部消息</span>
            <span
              className={`text-xs px-2 py-0.5 rounded-full font-mono ${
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
            <span>消息原文流水</span>
            <span
              className={`text-xs px-2 py-0.5 rounded-full font-mono ${
                activeView === 'news'
                  ? 'bg-white/20 text-white'
                  : 'bg-sky-100/80 dark:bg-slate-800 text-sky-700 dark:text-sky-300'
              }`}
            >
              {newsItems.length}
            </span>
          </button>
        </div>

        <div className="flex items-center gap-2 text-xs font-mono text-[var(--text-muted)] px-1">
          <span className="w-2 h-2 rounded-full bg-sky-500 animate-pulse" />
          <span>
            消息分布在 {data?.available_dates?.length ?? 0} 个日期 · 点击消息卡片查看详情
          </span>
        </div>
      </div>

      {/* 视图一：事件雷达深度研判 */}
      {activeView === 'radar' && (
        <EventRadarView
          data={data}
          loading={loading}
          loadError={eventsError}
          onRetry={() => void loadEvents()}
          severityFilter={severityFilter}
          setSeverityFilter={handleSeverityFilterChange}
          statusFilter={statusFilter}
          setStatusFilter={handleStatusFilterChange}
          dateFilter={dateFilter}
          setDateFilter={handleDateFilterChange}
          segmentFilter={segmentFilter}
          setSegmentFilter={handleSegmentFilterChange}
          searchQuery={searchQuery}
          setSearchQuery={handleSearchQueryChange}
          onSearch={handleSearchNow}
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
