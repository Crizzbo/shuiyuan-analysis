import { useCallback, useEffect, useState } from 'react'
import type { EventsData, EventItem, TerminalNewsItem } from '../types/api'
import { api } from '../services/api'
import { getErrorMessage, showToast } from '../utils/toast'
import { ZapIcon, BrainIcon } from './common'
import { EventRadarView } from './intelligence/EventRadarView'
import { OfficialNewsStream } from './intelligence/OfficialNewsStream'

export interface IntelligenceTabProps {
  selectedEventId?: string | null
  onClearSelectedEvent?: () => void
  refreshKey?: number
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
        const params: { severity?: string; verification_status?: string; date?: string; q?: string } = {}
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

  return (
    <div className="p-4 md:p-6 max-w-[1600px] mx-auto space-y-6">
      {/* 头部统计卡片 (支持一键联动筛选) */}
      <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
        <button
          type="button"
          onClick={() => {
            handleSeverityFilterChange('ALL')
            handleStatusFilterChange('ALL')
            setActiveView('radar')
          }}
          className={`border rounded-xl p-3 text-center shadow-sm cursor-pointer transition-all ${
            severityFilter === 'ALL' && statusFilter === 'ALL' && activeView === 'radar'
              ? 'bg-[var(--surface-color)] border-[#176249] ring-2 ring-[#176249]'
              : 'bg-[var(--surface-color)] border-[var(--border-color)] hover:border-slate-400'
          }`}
        >
          <div className="text-xs text-[var(--text-muted)]">全市场收录事件</div>
          <div className="text-xl font-bold font-mono text-[var(--text-primary)] mt-1">
            {data?.total_events ?? '—'}
          </div>
        </button>

        <button
          type="button"
          onClick={() => {
            handleSeverityFilterChange('P0')
            handleStatusFilterChange('ALL')
            setActiveView('radar')
          }}
          className={`border rounded-xl p-3 text-center shadow-sm cursor-pointer transition-all ${
            severityFilter === 'P0' && activeView === 'radar'
              ? 'bg-rose-50/40 dark:bg-rose-950/30 border-rose-500 ring-2 ring-rose-500'
              : 'bg-[var(--surface-color)] border-[var(--border-color)] hover:border-rose-400'
          }`}
        >
          <div className="text-xs text-rose-600 dark:text-rose-400 font-medium">极高影响事件</div>
          <div className="text-xl font-bold font-mono text-rose-600 dark:text-rose-400 mt-1">
            {sevCounts.P0 ?? 0}
          </div>
        </button>

        <button
          type="button"
          onClick={() => {
            handleSeverityFilterChange('P1')
            handleStatusFilterChange('ALL')
            setActiveView('radar')
          }}
          className={`border rounded-xl p-3 text-center shadow-sm cursor-pointer transition-all ${
            severityFilter === 'P1' && activeView === 'radar'
              ? 'bg-amber-50/40 dark:bg-amber-950/30 border-amber-500 ring-2 ring-amber-500'
              : 'bg-[var(--surface-color)] border-[var(--border-color)] hover:border-amber-400'
          }`}
        >
          <div className="text-xs text-amber-600 dark:text-amber-400 font-medium">重要关注事件</div>
          <div className="text-xl font-bold font-mono text-amber-600 dark:text-amber-400 mt-1">
            {sevCounts.P1 ?? 0}
          </div>
        </button>

        <button
          type="button"
          onClick={() => {
            handleSeverityFilterChange('P2')
            handleStatusFilterChange('ALL')
            setActiveView('radar')
          }}
          className={`border rounded-xl p-3 text-center shadow-sm cursor-pointer transition-all ${
            severityFilter === 'P2' && activeView === 'radar'
              ? 'bg-slate-100/70 dark:bg-slate-800 border-slate-500 ring-2 ring-slate-500'
              : 'bg-[var(--surface-color)] border-[var(--border-color)] hover:border-slate-400'
          }`}
        >
          <div className="text-xs text-slate-700 dark:text-slate-300 font-medium">行业动态情报</div>
          <div className="text-xl font-bold font-mono text-slate-700 dark:text-slate-200 mt-1">
            {sevCounts.P2 ?? 0}
          </div>
        </button>

        <button
          type="button"
          onClick={() => {
            handleSeverityFilterChange('P3')
            handleStatusFilterChange('ALL')
            setActiveView('radar')
          }}
          className={`border rounded-xl p-3 text-center shadow-sm cursor-pointer transition-all ${
            severityFilter === 'P3' && activeView === 'radar'
              ? 'bg-slate-100/70 dark:bg-slate-800 border-slate-400 ring-2 ring-slate-400'
              : 'bg-[var(--surface-color)] border-[var(--border-color)] hover:border-slate-400'
          }`}
        >
          <div className="text-xs text-slate-500 dark:text-slate-400 font-medium">常规资讯</div>
          <div className="text-xl font-bold font-mono text-slate-500 dark:text-slate-400 mt-1">
            {sevCounts.P3 ?? 0}
          </div>
        </button>

        <button
          type="button"
          onClick={() => {
            handleStatusFilterChange('Unverified_Rumor')
            handleSeverityFilterChange('ALL')
            setActiveView('radar')
          }}
          className={`border rounded-xl p-3 text-center shadow-sm cursor-pointer transition-all ${
            statusFilter === 'Unverified_Rumor' && activeView === 'radar'
              ? 'bg-rose-100/70 dark:bg-rose-950/50 border-rose-600 ring-2 ring-rose-600'
              : 'bg-rose-50/50 dark:bg-rose-950/20 border-rose-200 dark:border-rose-900/40 hover:border-rose-400'
          }`}
        >
          <div className="text-xs text-rose-700 dark:text-rose-400 font-medium">传闻风险隔离</div>
          <div className="text-xl font-bold font-mono text-rose-700 dark:text-rose-400 mt-1">
            {verCounts.Unverified_Rumor ?? 0}
          </div>
        </button>
      </div>

      {/* 原生内嵌双模块切换器 */}
      <div className="flex items-center justify-between gap-3 bg-[var(--surface-color)] border border-[var(--border-color)] p-2 rounded-xl shadow-sm">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveView('radar')}
            className={`px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-2 cursor-pointer ${
              activeView === 'radar'
                ? 'bg-[#176249] text-white shadow-sm'
                : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-card)]'
            }`}
          >
            <span>权威事件雷达</span>
            <span className="text-[10px] px-2 py-0.5 rounded-full font-mono bg-white/20">
              {data?.total_events ?? 0}
            </span>
          </button>

          <button
            type="button"
            onClick={() => setActiveView('news')}
            className={`px-4 py-2 rounded-lg text-xs font-bold transition-all flex items-center gap-2 cursor-pointer ${
              activeView === 'news'
                ? 'bg-[#176249] text-white shadow-sm'
                : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-card)]'
            }`}
          >
            <span>官方资讯流水</span>
            <span className="text-[10px] px-2 py-0.5 rounded-full font-mono bg-white/20">
              {newsItems.length}
            </span>
          </button>
        </div>

        {/* 右侧：手动即时抽取与提炼按钮 */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleExtractNews}
            disabled={isExtracting}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 cursor-pointer transition-all shadow-sm ${
              isExtracting
                ? 'bg-amber-50 text-amber-700 border border-amber-200'
                : 'bg-[var(--bg-card)] hover:bg-slate-100 text-[var(--text-primary)] border border-[var(--border-color)]'
            }`}
            title="同步官方披露公告，实时核验与拉取最新公开资讯"
          >
            <ZapIcon className={`w-4 h-4 text-amber-600 ${isExtracting ? 'animate-spin' : ''}`} />
            <span>{isExtracting ? '同步资讯中...' : '即时同步官方资讯'}</span>
          </button>

          <button
            type="button"
            onClick={handleDistillNews}
            disabled={isDistilling}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 cursor-pointer transition-all shadow-sm ${
              isDistilling
                ? 'bg-[#176249]/10 text-[#176249] border border-[#176249]/30'
                : 'bg-[#176249] hover:bg-[#124e3a] text-white'
            }`}
            title="对已收录资讯进行标的归属识别、影响级别评估与微观业务传导分析"
          >
            <BrainIcon className={`w-4 h-4 text-white ${isDistilling ? 'animate-spin' : ''}`} />
            <span>{isDistilling ? '深度分析中...' : '深度解析与影响评估'}</span>
          </button>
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
