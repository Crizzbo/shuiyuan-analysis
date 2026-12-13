import React, { useEffect, useRef, useState, useMemo } from 'react'
import { api } from '../../services/api'
import type { CandidateItem, EventItem, KnowledgeCatalogItem } from '../../types/api'
import {
  SearchIcon,
  XIcon,
  CornerDownLeftIcon,
  CompassIcon,
  TargetIcon,
  DatabaseIcon,
  BarChartIcon,
  SettingsIcon,
  LayersIcon,
  RefreshIcon,
  BookOpenIcon,
} from './Icons'
import { formatMoney } from '../../utils/format'

export interface CommandPaletteProps {
  isOpen: boolean
  onClose: () => void
  watchlist?: string[]
  recentTickers?: string[]
  onNavigateTab: (tabId: string) => void
  onSelectTicker: (ticker: string) => void
  onSelectEvent: (eventId: string) => void
  onTriggerPipeline: () => void
  onRefreshData: () => void
  onOpenKnowledge?: (target?: { query?: string; category?: string; docPath?: string }) => void
}

interface PaletteActionItem {
  id: string
  type: 'action'
  label: string
  subtext: string
  shortcut?: string
  icon: React.ReactNode
  perform: () => void
}

interface PaletteCandidateItem {
  id: string
  type: 'candidate'
  ticker: string
  name: string
  market: string
  price: number | null
  currency: string
  readiness?: string
  vcp_code?: string | null
  perform: () => void
}

interface PaletteEventItem {
  id: string
  type: 'event'
  eventId: string
  title: string
  severity: string
  publishedAt: string
  perform: () => void
}

interface PaletteKnowledgeItem {
  id: string
  type: 'knowledge'
  title: string
  categoryZh: string
  subtitle: string
  perform: () => void
}

type PaletteItem = PaletteActionItem | PaletteCandidateItem | PaletteEventItem | PaletteKnowledgeItem

const PINNED_TICKERS = [
  { ticker: 'NVDA', name: 'NVIDIA Corporation', market: 'US', currency: 'USD' },
  { ticker: 'AAPL', name: 'Apple Inc.', market: 'US', currency: 'USD' },
  { ticker: 'MSFT', name: 'Microsoft Corporation', market: 'US', currency: 'USD' },
  { ticker: 'VRT', name: 'Vertiv Holdings Co', market: 'US', currency: 'USD' },
  { ticker: '6758', name: 'Sony Group Corp (ソニーグループ)', market: 'JP', currency: 'JPY' },
  { ticker: '7203', name: 'Toyota Motor Corp (トヨタ自動車)', market: 'JP', currency: 'JPY' },
]

export const CommandPalette: React.FC<CommandPaletteProps> = ({
  isOpen,
  onClose,
  watchlist = [],
  recentTickers = [],
  onNavigateTab,
  onSelectTicker,
  onSelectEvent,
  onTriggerPipeline,
  onRefreshData,
  onOpenKnowledge,
}) => {
  const [query, setQuery] = useState('')
  const [selectedIndex, setSelectedIndex] = useState(0)
  const [loading, setLoading] = useState(false)
  const [candidateResults, setCandidateResults] = useState<CandidateItem[]>([])
  const [eventResults, setEventResults] = useState<EventItem[]>([])
  const [knowledgeResults, setKnowledgeResults] = useState<KnowledgeCatalogItem[]>([])

  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)

  // 基础系统操作指令
  const systemActions: PaletteActionItem[] = useMemo(
    () => [
      ...(onOpenKnowledge
        ? [
            {
              id: 'action-knowledge',
              type: 'action' as const,
              label: '投研知识库与指标辞典 (Knowledge Hub)',
              subtext: '浏览方法论总纲、52 个细分行业图谱、16 种商业模式与 146 项公式字典',
              shortcut: 'K',
              icon: <BookOpenIcon className="w-4 h-4 text-emerald-600" />,
              perform: () => {
                onClose()
                onOpenKnowledge({ category: 'ALL' })
              },
            },
          ]
        : []),
      {
        id: 'action-dashboard',
        type: 'action',
        label: '总览仪表盘 (Dashboard)',
        subtext: '大盘双市场罗盘、行业天梯、涨跌分布直方图与宏观指标',
        shortcut: '1',
        icon: <CompassIcon className="w-4 h-4 text-sky-600" />,
        perform: () => {
          onNavigateTab('dashboard')
          onClose()
        },
      },
      {
        id: 'action-intelligence',
        type: 'action',
        label: '事件情报库 (Intelligence)',
        subtext: '官方资讯流水雷达、突发事件穿透与买方舆情质检',
        shortcut: '2',
        icon: <TargetIcon className="w-4 h-4 text-amber-600" />,
        perform: () => {
          onNavigateTab('intelligence')
          onClose()
        },
      },
      {
        id: 'action-collection',
        type: 'action',
        label: '数据中心 (Data Operations)',
        subtext: '美日全市场数据同步、行情校准与官方披露核查',
        shortcut: '3',
        icon: <DatabaseIcon className="w-4 h-4 text-cyan-600" />,
        perform: () => {
          onNavigateTab('collection')
          onClose()
        },
      },
      {
        id: 'action-analytics',
        type: 'action',
        label: '计算分析 (Valuation Cockpit)',
        subtext: '买方估值走廊、25 项核心量化模型与官方三表深度底稿',
        shortcut: '4',
        icon: <BarChartIcon className="w-4 h-4 text-emerald-600" />,
        perform: () => {
          onNavigateTab('analytics')
          onClose()
        },
      },
      {
        id: 'action-logs',
        type: 'action',
        label: '系统日志 (System Logs)',
        subtext: 'SSE 实时推流、各模块任务流水与异常排查追踪',
        shortcut: '5',
        icon: <LayersIcon className="w-4 h-4 text-indigo-600" />,
        perform: () => {
          onNavigateTab('logs')
          onClose()
        },
      },
      {
        id: 'action-settings',
        type: 'action',
        label: '合规审计 (Compliance & Rules)',
        subtext: '全市场数据质量审计、财报勾稽核验与系统健康状态',
        shortcut: '6',
        icon: <SettingsIcon className="w-4 h-4 text-slate-600" />,
        perform: () => {
          onNavigateTab('settings')
          onClose()
        },
      },
      {
        id: 'action-trigger-pipeline',
        type: 'action',
        label: '开始全流程更新',
        subtext: '按任务清单分阶段采集、计算、核对；每一步的状态见采集中心',
        shortcut: '↵ Run',
        icon: <DatabaseIcon className="w-4 h-4 text-rose-600" />,
        perform: () => {
          onTriggerPipeline()
          onClose()
        },
      },
      {
        id: 'action-refresh-data',
        type: 'action',
        label: '全盘数据即时刷新',
        subtext: '同步最新行情时间戳与系统健康检查状态',
        shortcut: 'R',
        icon: <RefreshIcon className="w-4 h-4 text-sky-600" />,
        perform: () => {
          onRefreshData()
          onClose()
        },
      },
    ],
    [onNavigateTab, onClose, onTriggerPipeline, onRefreshData, onOpenKnowledge]
  )

  // 窗口打开时自动聚焦
  useEffect(() => {
    if (!isOpen) return
    const timer = window.setTimeout(() => inputRef.current?.focus(), 50)
    return () => window.clearTimeout(timer)
  }, [isOpen])

  // 异步搜索逻辑（防抖 + AbortController 防竞态）
  useEffect(() => {
    if (!isOpen) return
    const trimmed = query.trim()
    if (!trimmed) return

    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      setLoading(true)
      try {
        const [candRes, eventRes, knowRes] = await Promise.all([
          api.getAnalyticsCandidates('ALL', 8, 1, trimmed, 'ALL', controller.signal),
          api.getEvents({ q: trimmed, limit: 5 }, controller.signal),
          api.getKnowledgeCatalog({ q: trimmed, limit: 5 }, controller.signal),
        ])
        if (controller.signal.aborted) return
        if (candRes.ok && candRes.data.candidates) {
          setCandidateResults(candRes.data.candidates)
        }
        if (eventRes.ok && eventRes.data.events) {
          setEventResults(eventRes.data.events)
        }
        if (knowRes.ok && knowRes.data.items) {
          setKnowledgeResults(knowRes.data.items)
        }
      } catch {
        // 容错降级
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }, 180)

    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [query, isOpen])

  // 构造最终扁平列表
  const flatItems: PaletteItem[] = useMemo(() => {
    const trimmed = query.trim().toLowerCase()

    // 1. 过滤系统操作
    const filteredActions = systemActions.filter(
      (act) =>
        act.label.toLowerCase().includes(trimmed) ||
        act.subtext.toLowerCase().includes(trimmed) ||
        (act.shortcut && act.shortcut.toLowerCase() === trimmed)
    )

    // 2. 标的资产项
    let candidateItems: PaletteCandidateItem[] = []
    if (trimmed) {
      candidateItems = candidateResults.map((cand) => ({
        id: `cand-${cand.ticker}`,
        type: 'candidate',
        ticker: cand.ticker,
        name: cand.company_name,
        market: cand.market,
        price: cand.latest_price,
        currency: cand.currency,
        readiness: cand.readiness_status,
        vcp_code: cand.vcp_code,
        perform: () => {
          onSelectTicker(cand.ticker)
          onClose()
        },
      }))
    } else {
      // 空搜索时优先展示 ★ 自选与最近查看，其次置顶核心标的
      const mergedTickers = Array.from(new Set([...watchlist, ...recentTickers, ...PINNED_TICKERS.map((p) => p.ticker)]))
      candidateItems = mergedTickers.slice(0, 10).map((tk) => {
        const pin = PINNED_TICKERS.find((p) => p.ticker === tk)
        const isWl = watchlist.includes(tk)
        const isRec = recentTickers.includes(tk)
        return {
          id: `pinned-${tk}`,
          type: 'candidate',
          ticker: tk,
          name: pin?.name || (isWl ? '★ 我的自选关注' : isRec ? '最近研究标的' : tk),
          market: pin?.market || (/^\d{4}$/.test(tk) ? 'JP' : 'US'),
          price: null,
          currency: pin?.currency || (/^\d{4}$/.test(tk) ? 'JPY' : 'USD'),
          readiness: isWl ? '★ 自选' : isRec ? '最近查看' : undefined,
          perform: () => {
            onSelectTicker(tk)
            onClose()
          },
        }
      })
    }

    // 3. 事件项
    const eventItems: PaletteEventItem[] = eventResults.map((ev) => ({
      id: `ev-${ev.event_id}`,
      type: 'event',
      eventId: ev.event_id,
      title: ev.title,
      severity: ev.severity,
      publishedAt: ev.published_at_iso || ev.published_at,
      perform: () => {
        onSelectEvent(ev.event_id)
        onClose()
      },
    }))

    // 4. 知识库与公式辞典匹配
    const knowledgeItems: PaletteKnowledgeItem[] = trimmed && onOpenKnowledge
      ? knowledgeResults.map((kn) => ({
          id: `kn-${kn.id}`,
          type: 'knowledge',
          title: kn.title,
          categoryZh: kn.category_zh,
          subtitle: kn.subtitle || kn.summary,
          perform: () => {
            onClose()
            onOpenKnowledge({
              category: kn.category,
              query: kn.category === 'metric' ? (kn.metric_id || kn.title) : undefined,
              docPath: kn.category !== 'metric' ? (kn.doc_path || kn.id) : undefined,
            })
          },
        }))
      : []

    return [...filteredActions, ...candidateItems, ...knowledgeItems, ...eventItems]
  }, [query, systemActions, candidateResults, eventResults, knowledgeResults, onSelectTicker, onSelectEvent, onOpenKnowledge, onClose, watchlist, recentTickers])

  const safeSelectedIndex = flatItems.length > 0 ? Math.min(selectedIndex, flatItems.length - 1) : 0

  // 键盘操作拦截
  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setSelectedIndex((prev) => (flatItems.length > 0 ? (prev + 1) % flatItems.length : 0))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setSelectedIndex((prev) => (flatItems.length > 0 ? (prev - 1 + flatItems.length) % flatItems.length : 0))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (flatItems[safeSelectedIndex]) {
        flatItems[safeSelectedIndex].perform()
      }
    } else if (e.key === 'Escape') {
      e.preventDefault()
      onClose()
    }
  }

  // 滚动可视区域居中
  useEffect(() => {
    if (!listRef.current) return
    const el = listRef.current.querySelector(`[data-index="${safeSelectedIndex}"]`) as HTMLElement | null
    if (el) {
      el.scrollIntoView({ block: 'nearest' })
    }
  }, [safeSelectedIndex])

  if (!isOpen) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-16 sm:pt-24 px-4 bg-sky-950/45 dark:bg-slate-950/70 backdrop-blur-sm transition-all"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl bg-[var(--surface-color)] dark:bg-[#091c2d]/95 border border-sky-300/80 dark:border-sky-500/35 rounded-2xl shadow-2xl overflow-hidden flex flex-col text-[var(--text-primary)] animate-in fade-in zoom-in-95 duration-150"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={handleKeyDown}
      >
        {/* 顶部搜索输入框 */}
        <div className="flex items-center px-4 py-3.5 border-b border-sky-200/80 dark:border-sky-800/60 bg-white/75 dark:bg-slate-900/70 gap-3">
          <SearchIcon className="w-5 h-5 text-sky-600 dark:text-sky-400 shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              const v = e.target.value
              setQuery(v)
              setSelectedIndex(0)
              if (!v.trim()) {
                setCandidateResults([])
                setEventResults([])
                setKnowledgeResults([])
                setLoading(false)
              }
            }}
            placeholder="全盘检索代码、公司名称、重大事件或输入指令 (如 NVDA, 苹果, 7203, 1~6)..."
            className="flex-1 bg-transparent border-0 outline-none text-sm text-[var(--text-primary)] placeholder-sky-900/40 dark:placeholder-sky-200/40 font-medium"
          />
          {loading && (
            <span className="text-xs text-sky-600 dark:text-sky-400 animate-pulse flex items-center gap-1 font-mono">
              <span className="w-1.5 h-1.5 rounded-full bg-sky-600 dark:bg-sky-400 animate-ping" />
              检索中
            </span>
          )}
          {query && (
            <button
              type="button"
              onClick={() => {
                setQuery('')
                setCandidateResults([])
                setEventResults([])
                setKnowledgeResults([])
                setSelectedIndex(0)
                setLoading(false)
              }}
              className="p-1 rounded-md text-sky-700/60 dark:text-sky-300/70 hover:text-sky-900 dark:hover:text-sky-100 hover:bg-sky-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
            >
              <XIcon className="w-3.5 h-3.5" />
            </button>
          )}
          <kbd className="hidden sm:inline-flex items-center gap-0.5 text-[10px] font-mono px-2 py-0.5 rounded bg-sky-100 dark:bg-slate-800 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-sky-700/60 shadow-2xs">
            ESC
          </kbd>
        </div>

        {/* 候选结果滚动列表 */}
        <div ref={listRef} className="max-h-[380px] overflow-y-auto p-2">
          {flatItems.length === 0 ? (
            <div className="py-12 text-center text-xs text-[var(--text-muted)]">
              未找到与 &quot;{query}&quot; 匹配的标的、事件或系统指令
            </div>
          ) : (
            flatItems.map((item, idx) => {
              const isSelected = idx === selectedIndex
              const prevItem = flatItems[idx - 1]
              const isFirstOfGroup = !prevItem || prevItem.type !== item.type

              const groupLabels: Record<string, string> = {
                action: '功能指令与页面导航',
                candidate: query ? '标的资产池匹配 (全盘万家企业)' : '核心龙头标的直达 (美股 / 日股)',
                knowledge: '投研知识库 / 行业图谱 / 指标公式字典',
                event: '突发事件情报雷达',
              }

              return (
                <React.Fragment key={item.id}>
                  {isFirstOfGroup && (
                    <div className="px-3 pt-2.5 pb-1 text-[10px] font-bold text-sky-800/80 dark:text-sky-300/80 uppercase tracking-wider flex items-center gap-1.5">
                      <span className="w-1 h-3 rounded-full bg-sky-500" />
                      <span>{groupLabels[item.type]}</span>
                    </div>
                  )}

                  {item.type === 'action' && (
                    <div
                      data-index={idx}
                      onClick={() => item.perform()}
                      onMouseEnter={() => setSelectedIndex(idx)}
                      className={`flex items-center justify-between px-3.5 py-2 rounded-xl cursor-pointer transition-all my-0.5 ${
                        isSelected
                          ? 'bg-sky-500/15 border-l-4 border-sky-600 pl-2.5 shadow-2xs'
                          : 'hover:bg-sky-50/70 dark:hover:bg-slate-800/60 border-l-4 border-transparent'
                      }`}
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="w-7 h-7 rounded-lg bg-sky-100/80 dark:bg-sky-950/60 border border-sky-200/80 dark:border-sky-800/60 flex items-center justify-center shrink-0">
                          {item.icon}
                        </div>
                        <div className="truncate">
                          <div className="text-xs font-semibold text-[var(--text-primary)] flex items-center gap-2">
                            <span>{item.label}</span>
                          </div>
                          <div className="text-[11px] text-[var(--text-muted)] truncate mt-0.5">
                            {item.subtext}
                          </div>
                        </div>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        {item.shortcut && (
                          <kbd className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[var(--bg-card)] border border-sky-200 dark:border-sky-800 text-sky-800 dark:text-sky-300 shadow-2xs">
                            {item.shortcut}
                          </kbd>
                        )}
                        {isSelected && <CornerDownLeftIcon className="w-3.5 h-3.5 text-sky-600 dark:text-sky-400" />}
                      </div>
                    </div>
                  )}

                  {item.type === 'candidate' && (
                    <div
                      data-index={idx}
                      onClick={() => item.perform()}
                      onMouseEnter={() => setSelectedIndex(idx)}
                      className={`flex items-center justify-between px-3.5 py-2 rounded-xl cursor-pointer transition-all my-0.5 ${
                        isSelected
                          ? 'bg-sky-500/15 border-l-4 border-sky-600 pl-2.5 shadow-2xs'
                          : 'hover:bg-sky-50/70 dark:hover:bg-slate-800/60 border-l-4 border-transparent'
                      }`}
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="w-8 h-8 rounded-lg bg-sky-50 dark:bg-sky-950/60 border border-sky-200 dark:border-sky-800/60 flex flex-col items-center justify-center shrink-0 font-mono font-bold text-xs text-sky-800 dark:text-sky-300">
                          <span>{item.ticker.slice(0, 4)}</span>
                        </div>
                        <div className="truncate">
                          <div className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-2">
                            <span className="font-mono text-sky-950 dark:text-sky-200 font-black">{item.ticker}</span>
                            <span
                              className={`text-[9px] px-1.5 py-0.2 rounded font-bold ${
                                item.market === 'US'
                                  ? 'bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800'
                                  : 'bg-red-50 dark:bg-red-950/60 text-red-700 dark:text-red-300 border border-red-200 dark:border-red-800'
                              }`}
                            >
                              {item.market}
                            </span>
                            {item.vcp_code && (
                              <span className="text-[9px] px-1.5 py-0.2 rounded bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800 font-mono font-semibold">
                                VCP临界
                              </span>
                            )}
                            <span className="text-[11px] font-normal text-[var(--text-secondary)] truncate">
                              {item.name}
                            </span>
                          </div>
                          <div className="text-[11px] text-[var(--text-muted)] truncate mt-0.5">
                            {item.readiness ? `数据就绪: ${item.readiness}` : '点击查看深度投研与 DCF 估值走廊'}
                          </div>
                        </div>
                      </div>
                      <div className="flex items-center gap-3 shrink-0">
                        {item.price !== null && (
                          <div className="text-right font-mono">
                            <span className="text-xs font-bold text-[var(--text-primary)]">
                              {formatMoney(item.price, item.market)}
                            </span>
                            <span className="text-[10px] text-[var(--text-muted)] ml-1">
                              {item.currency}
                            </span>
                          </div>
                        )}
                        {isSelected && <CornerDownLeftIcon className="w-3.5 h-3.5 text-sky-600 dark:text-sky-400" />}
                      </div>
                    </div>
                  )}

                  {item.type === 'knowledge' && (
                    <div
                      data-index={idx}
                      onClick={() => item.perform()}
                      onMouseEnter={() => setSelectedIndex(idx)}
                      className={`flex items-center justify-between px-3.5 py-2 rounded-xl cursor-pointer transition-all my-0.5 ${
                        isSelected
                          ? 'bg-emerald-500/15 border-l-4 border-emerald-600 pl-2.5 shadow-2xs'
                          : 'hover:bg-emerald-50/70 dark:hover:bg-emerald-950/30 border-l-4 border-transparent'
                      }`}
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="w-7 h-7 rounded-lg bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800/60 flex items-center justify-center shrink-0">
                          <BookOpenIcon className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                        </div>
                        <div className="truncate">
                          <div className="text-xs font-semibold text-[var(--text-primary)] flex items-center gap-2">
                            <span className="truncate">{item.title}</span>
                            <span className="text-[9px] px-1.5 py-0.2 rounded bg-emerald-100 dark:bg-emerald-950/60 text-emerald-800 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 font-semibold shrink-0">
                              {item.categoryZh}
                            </span>
                          </div>
                          <div className="text-[11px] text-[var(--text-muted)] truncate mt-0.5">
                            {item.subtitle}
                          </div>
                        </div>
                      </div>
                      {isSelected && <CornerDownLeftIcon className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />}
                    </div>
                  )}

                  {item.type === 'event' && (
                    <div
                      data-index={idx}
                      onClick={() => item.perform()}
                      onMouseEnter={() => setSelectedIndex(idx)}
                      className={`flex items-center justify-between px-3.5 py-2 rounded-xl cursor-pointer transition-all my-0.5 ${
                        isSelected
                          ? 'bg-amber-500/15 border-l-4 border-amber-600 pl-2.5 shadow-2xs'
                          : 'hover:bg-amber-50/70 dark:hover:bg-amber-950/30 border-l-4 border-transparent'
                      }`}
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="w-7 h-7 rounded-lg bg-amber-50 dark:bg-amber-950/60 border border-amber-200 dark:border-amber-800/60 flex items-center justify-center shrink-0">
                          <TargetIcon className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" />
                        </div>
                        <div className="truncate">
                          <div className="text-xs font-semibold text-[var(--text-primary)] flex items-center gap-2">
                            <span className="truncate">{item.title}</span>
                            <span
                              className={`text-[9px] px-1.5 py-0.2 rounded font-bold font-mono ${
                                item.severity === 'P0'
                                  ? 'bg-red-100 dark:bg-red-950/60 text-red-800 dark:text-red-300 border border-red-300 dark:border-red-800'
                                  : 'bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800'
                              }`}
                            >
                              {item.severity}
                            </span>
                          </div>
                          <div className="text-[11px] text-[var(--text-muted)] truncate mt-0.5">
                            {item.publishedAt ? `发布: ${item.publishedAt}` : '点击查看事件影响与深度研判'}
                          </div>
                        </div>
                      </div>
                      {isSelected && <CornerDownLeftIcon className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400 shrink-0" />}
                    </div>
                  )}
                </React.Fragment>
              )
            })
          )}
        </div>

        {/* 底部键盘快捷键提示 */}
        <div className="px-4 py-2.5 bg-sky-100/60 dark:bg-slate-900/90 border-t border-sky-200/70 dark:border-sky-800/60 flex items-center justify-between text-[11px] text-[var(--text-muted)] font-mono">
          <div className="flex items-center gap-4">
            <span className="flex items-center gap-1">
              <kbd className="px-1.5 py-0.5 rounded bg-[var(--bg-card)] text-sky-800 dark:text-sky-300 border border-sky-200 dark:border-sky-800">↑↓</kbd>
              <span>导航</span>
            </span>
            <span className="flex items-center gap-1">
              <kbd className="px-1.5 py-0.5 rounded bg-[var(--bg-card)] text-sky-800 dark:text-sky-300 border border-sky-200 dark:border-sky-800">↵</kbd>
              <span>执行/直达</span>
            </span>
            <span className="flex items-center gap-1">
              <kbd className="px-1.5 py-0.5 rounded bg-[var(--bg-card)] text-sky-800 dark:text-sky-300 border border-sky-200 dark:border-sky-800">1~6</kbd>
              <span>切屏</span>
            </span>
          </div>
          <div className="text-[10px] text-sky-800 dark:text-sky-300 font-sans">
            按 <kbd className="px-1 py-0.2 rounded bg-[var(--bg-card)] border border-sky-200 dark:border-sky-800">ESC</kbd> 退出
          </div>
        </div>
      </div>
    </div>
  )
}
