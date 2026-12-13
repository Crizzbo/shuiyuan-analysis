import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import './App.css'

import { api } from './services/api'
import type { HealthData, LogItem, PipelineStatusData } from './types/api'
import { useSSE } from './hooks/useSSE'
import { useWatchlist } from './utils/watchlist'
import { showToast } from './utils/toast'
import { REFRESH_DOMAINS, bumpCounters, emptyCounters, pageRefreshKey, parseDomains, type RefreshDomain } from './utils/refreshDomains'
import { Header } from './components/Header'
import { ErrorBoundary } from './components/common/ErrorBoundary'
import { ToastContainer } from './components/Toast'
import type { KnowledgeOpenTarget } from './components/knowledge/KnowledgeHubModal'

const DashboardTab = lazy(() =>
  import('./components/DashboardTab').then((m) => ({ default: m.DashboardTab }))
)
const IntelligenceTab = lazy(() =>
  import('./components/IntelligenceTab').then((m) => ({ default: m.IntelligenceTab }))
)
const CollectionTab = lazy(() =>
  import('./components/CollectionTab').then((m) => ({ default: m.CollectionTab }))
)
const AnalyticsTab = lazy(() =>
  import('./components/AnalyticsTab').then((m) => ({ default: m.AnalyticsTab }))
)
const LogsTab = lazy(() =>
  import('./components/LogsTab').then((m) => ({ default: m.LogsTab }))
)
const ComplianceAuditTab = lazy(() =>
  import('./components/ComplianceAuditTab').then((m) => ({ default: m.ComplianceAuditTab }))
)
const CommandPalette = lazy(() =>
  import('./components/common/CommandPalette').then((m) => ({ default: m.CommandPalette }))
)
const KnowledgeHubModal = lazy(() =>
  import('./components/knowledge/KnowledgeHubModal').then((m) => ({ default: m.KnowledgeHubModal }))
)

const tabs = [
  { id: 'dashboard', label: '总览' },
  { id: 'intelligence', label: '事件情报' },
  { id: 'collection', label: '采集中心' },
  { id: 'analytics', label: '计算分析' },
  { id: 'logs', label: '系统日志' },
  { id: 'settings', label: '合规审计' },
] as const
type Tab = (typeof tabs)[number]['id']

function TabLoadingFallback() {
  return (
    <div className="p-10 flex items-center justify-center min-h-[320px]">
      <div className="flex items-center gap-2.5 text-xs text-slate-500">
        <span className="w-4 h-4 border-2 border-sky-500 border-t-transparent rounded-full animate-spin" />
        <span>正在加载模块视图...</span>
      </div>
    </div>
  )
}

export interface AnalyticsFilterPreset {
  market?: 'ALL' | 'US' | 'JP'
  assetCategory?: string
  sepaStage?: 'ALL' | 'PIVOT_READY' | 'WATCHLIST' | 'STAGE2'
  filingsOnly?: boolean
  valueOnly?: boolean
  qYoyOnly?: boolean
  watchlistOnly?: boolean
  sortBy?: string
  version: number
}

export default function App() {
  const [tab, setTab] = useState<Tab>(() => {
    if (typeof window !== 'undefined') {
      const saved = sessionStorage.getItem('shuiyuan_active_tab')
      if (saved && tabs.some((t) => t.id === saved)) return saved as Tab
    }
    return 'dashboard'
  })
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    if (typeof window !== 'undefined') {
      const saved = localStorage.getItem('shuiyuan_theme')
      if (saved === 'dark' || saved === 'light') return saved
      if (window.matchMedia('(prefers-color-scheme: dark)').matches) return 'dark'
    }
    return 'light'
  })
  const [health, setHealth] = useState<HealthData | null>(null)
  const [pipelineStatus, setPipelineStatus] = useState<PipelineStatusData | null>(null)
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null)
  const [selectedTicker, setSelectedTicker] = useState<string | null>(() => {
    if (typeof window !== 'undefined') {
      return sessionStorage.getItem('shuiyuan_selected_ticker') || 'NVDA'
    }
    return 'NVDA'
  })
  const [analyticsPreset, setAnalyticsPreset] = useState<AnalyticsFilterPreset | null>(null)
  const [logsRunIdPreset, setLogsRunIdPreset] = useState<string | null>(null)
  const [realtimeLogs, setRealtimeLogs] = useState<LogItem[]>([])
  // 按数据类别计数：后台推送写明哪类数据变了，各页只在用到的类别变了时刷新（见 utils/refreshDomains.ts）
  const [refreshCounters, setRefreshCounters] = useState(emptyCounters)
  const refreshAll = useCallback(() => setRefreshCounters((prev) => bumpCounters(prev, REFRESH_DOMAINS)), [])
  const [isPaletteOpen, setIsPaletteOpen] = useState(false)
  const [isKnowledgeOpen, setIsKnowledgeOpen] = useState(false)
  const [knowledgeTarget, setKnowledgeTarget] = useState<KnowledgeOpenTarget | null>(null)
  const { watchlist, recentTickers, toggleWatchlist, recordRecentTicker } = useWatchlist()

  const openKnowledgeHub = useCallback((target?: KnowledgeOpenTarget) => {
    setKnowledgeTarget(target || null)
    setIsKnowledgeOpen(true)
  }, [])

  useEffect(() => {
    try {
      sessionStorage.setItem('shuiyuan_active_tab', tab)
    } catch {
      // ignore storage errors
    }
  }, [tab])

  const handleSelectTicker = useCallback(
    (ticker: string) => {
      const clean = ticker.trim().toUpperCase()
      if (!clean) return
      setSelectedTicker(clean)
      recordRecentTicker(clean)
      try {
        sessionStorage.setItem('shuiyuan_selected_ticker', clean)
      } catch {
        // ignore storage errors
      }
      setTab('analytics')
    },
    [recordRecentTicker]
  )

  useEffect(() => {
    const isDark = theme === 'dark'
    document.documentElement.classList.toggle('dark', isDark)
    document.body.classList.toggle('dark', isDark)
    localStorage.setItem('shuiyuan_theme', theme)
  }, [theme])

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))
  }, [])

  const applyHealthSnapshot = useCallback(
    (status: Awaited<ReturnType<typeof api.getPipelineStatus>>, healthResponse: Awaited<ReturnType<typeof api.getHealth>>) => {
      if (status.ok) setPipelineStatus(status.data)
      if (healthResponse.ok) setHealth(healthResponse.data)
    },
    []
  )

  const refreshHealth = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const [status, healthResponse] = await Promise.all([
          api.getPipelineStatus(signal),
          api.getHealth(signal),
        ])
        if (signal?.aborted) return
        applyHealthSnapshot(status, healthResponse)
      } catch {
        // 网络暂不可用或请求取消时静默跳过
      }
    },
    [applyHealthSnapshot]
  )

  useEffect(() => {
    const controller = new AbortController()
    void Promise.all([
      api.getPipelineStatus(controller.signal),
      api.getHealth(controller.signal),
    ])
      .then(([status, healthResponse]) => {
        if (!controller.signal.aborted) {
          applyHealthSnapshot(status, healthResponse)
        }
      })
      .catch(() => {
        // 网络暂不可用或请求取消时静默跳过
      })

    // 终端首屏加载只核验当日闭市全市场分析是否就绪，不派发任何采集任务；未覆盖最新交易日时只提示，由用户手动重扫或开启自动调度
    void api
      .ensureDailyAnalysis(false)
      .then((res) => {
        if (!controller.signal.aborted && res.ok && res.data.status === 'NEEDS_REFRESH') {
          showToast({
            type: 'info',
            title: '当日全市场分析尚未更新',
            message: res.data.message,
          })
        }
      })
      .catch(() => {
        // 后台非阻塞校验失败不影响前端渲染
      })

    return () => controller.abort()
  }, [applyHealthSnapshot])

  useEffect(() => {
    const handleGlobalKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setIsPaletteOpen((prev) => !prev)
        return
      }

      const activeTagName = (document.activeElement?.tagName || '').toLowerCase()
      if (activeTagName === 'input' || activeTagName === 'textarea' || activeTagName === 'select') {
        return
      }

      if (!isPaletteOpen && !isKnowledgeOpen && ['1', '2', '3', '4', '5', '6'].includes(e.key)) {
        const targetTab = tabs[Number(e.key) - 1]?.id
        if (targetTab) {
          e.preventDefault()
          setTab(targetTab)
        }
      } else if (!isPaletteOpen && !isKnowledgeOpen && !e.metaKey && !e.ctrlKey && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        openKnowledgeHub()
      }
    }

    window.addEventListener('keydown', handleGlobalKeyDown)
    return () => window.removeEventListener('keydown', handleGlobalKeyDown)
  }, [isPaletteOpen, isKnowledgeOpen, openKnowledgeHub])

  const lastSseRefreshRef = useRef(0)
  const pendingSseTimerRef = useRef<number | null>(null)
  const pendingDomainsRef = useRef<Set<RefreshDomain>>(new Set())

  // 1.5 秒内的多条推送合并为一次刷新，期间涉及的数据类别累积后一并生效
  const scheduleSseRefresh = useCallback((domains: RefreshDomain[]) => {
    domains.forEach((d) => pendingDomainsRef.current.add(d))
    const now = Date.now()
    const elapsed = now - lastSseRefreshRef.current
    const flush = () => {
      lastSseRefreshRef.current = Date.now()
      const changed = [...pendingDomainsRef.current]
      pendingDomainsRef.current.clear()
      setRefreshCounters((prev) => bumpCounters(prev, changed))
      void refreshHealth()
    }
    if (pendingSseTimerRef.current !== null) {
      window.clearTimeout(pendingSseTimerRef.current)
      pendingSseTimerRef.current = null
    }
    if (elapsed >= 1500) {
      flush()
      return
    }
    pendingSseTimerRef.current = window.setTimeout(() => {
      pendingSseTimerRef.current = null
      flush()
    }, 1500 - elapsed)
  }, [refreshHealth])

  useEffect(() => {
    return () => {
      if (pendingSseTimerRef.current !== null) {
        window.clearTimeout(pendingSseTimerRef.current)
      }
    }
  }, [])

  // 总览快照推送总是紧跟在任务完成推送之后，刷新由后者（带数据类别）触发，快照本身不再触发全页刷新
  const { connected } = useSSE({
    onPipelineStatus: setPipelineStatus,
    onLogEntry: (log) => setRealtimeLogs((previous) => [log, ...previous].slice(0, 100)),
    onCollectionUpdate: (update) => {
      const { status, domains } = (update && typeof update === 'object' ? update : {}) as { status?: unknown; domains?: unknown }
      if (status === 'QUEUED' || status === 'RUNNING') return
      scheduleSseRefresh(parseDomains(domains))
    },
  })

  // SSE 断连时的兜底心跳轮询（连接正常时由 SSE 实时推流）
  useEffect(() => {
    if (connected) return
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void refreshHealth()
      }
    }, 15000)
    return () => window.clearInterval(timer)
  }, [connected, refreshHealth])

  return (
    <>
      <Header
        health={health}
        sseConnected={connected}
        theme={theme}
        onToggleTheme={toggleTheme}
        onPipelineStarted={() => {
          setTab('collection')
        }}
        onOpenCommandPalette={() => setIsPaletteOpen(true)}
        onOpenKnowledgeHub={() => openKnowledgeHub()}
      />
      <div className="site-header">
        <nav className="container main-nav" aria-label="主导航">
          {tabs.map((item, index) => (
            <button
              key={item.id}
              type="button"
              aria-current={tab === item.id ? 'page' : undefined}
              onClick={() => setTab(item.id)}
              title={`按 ${index + 1} 快速切换`}
            >
              <span>{item.label}</span>
              <span className="ml-1.5 text-[10px] font-mono opacity-50 font-normal">
                {index + 1}
              </span>
            </button>
          ))}
        </nav>
      </div>
      <main>
        <ErrorBoundary name="终端工作台主视图">
          <Suspense fallback={<TabLoadingFallback />}>
            {tab === 'dashboard' && (
            <DashboardTab
              refreshKey={pageRefreshKey('dashboard', refreshCounters)}
              watchlist={watchlist}
              recentTickers={recentTickers}
              onToggleWatchlist={toggleWatchlist}
              onNavigateTab={(id) => {
                if (tabs.some((item) => item.id === id)) setTab(id as Tab)
              }}
              onSelectEvent={(id) => {
                setSelectedEventId(id)
                setTab('intelligence')
              }}
              onSelectTicker={handleSelectTicker}
              onNavigateAnalyticsPreset={(preset) => {
                setAnalyticsPreset({ ...preset, version: Date.now() })
                setTab('analytics')
              }}
            />
          )}

          {tab === 'intelligence' && (
            <IntelligenceTab
              selectedEventId={selectedEventId}
              onClearSelectedEvent={() => setSelectedEventId(null)}
              refreshKey={pageRefreshKey('intelligence', refreshCounters)}
              watchlist={watchlist}
              onSelectTicker={handleSelectTicker}
            />
          )}

          {tab === 'collection' && (
            <CollectionTab
              pipelineStatus={pipelineStatus}
              refreshKey={pageRefreshKey('collection', refreshCounters)}
              onAudit={() => setTab('settings')}
              onNavigateToAnalytics={handleSelectTicker}
              onNavigateToLogsRun={(runId) => {
                setLogsRunIdPreset(runId)
                setTab('logs')
              }}
              onCollectionComplete={() => {
                refreshAll()
                void refreshHealth()
              }}
            />
          )}

          {tab === 'analytics' && (
            <AnalyticsTab
              refreshKey={pageRefreshKey('analytics', refreshCounters)}
              initialTicker={selectedTicker}
              filterPreset={analyticsPreset}
              watchlist={watchlist}
              onToggleWatchlist={toggleWatchlist}
              onTickerChanged={(tk) => {
                setSelectedTicker(tk)
                recordRecentTicker(tk)
                try {
                  sessionStorage.setItem('shuiyuan_selected_ticker', tk)
                } catch {
                  // ignore
                }
              }}
              onSelectTicker={handleSelectTicker}
              onSelectEvent={(evId) => {
                setSelectedEventId(evId)
                setTab('intelligence')
              }}
              onOpenKnowledge={openKnowledgeHub}
            />
          )}

          {tab === 'logs' && (
            <LogsTab
              realtimeLogs={realtimeLogs}
              refreshKey={pageRefreshKey('logs', refreshCounters)}
              presetRunId={logsRunIdPreset}
              onClearPresetRunId={() => setLogsRunIdPreset(null)}
            />
          )}

          {tab === 'settings' && (
            <ComplianceAuditTab
              refreshKey={pageRefreshKey('settings', refreshCounters)}
              onNavigateToAnalytics={handleSelectTicker}
            />
          )}
          </Suspense>
        </ErrorBoundary>
      </main>

      {isPaletteOpen && (
        <Suspense fallback={null}>
          <CommandPalette
            isOpen={isPaletteOpen}
            onClose={() => setIsPaletteOpen(false)}
            watchlist={watchlist}
            recentTickers={recentTickers}
            onNavigateTab={(targetTab) => {
              if (tabs.some((t) => t.id === targetTab)) {
                setTab(targetTab as Tab)
              }
            }}
            onSelectTicker={handleSelectTicker}
            onSelectEvent={(eventId) => {
              setSelectedEventId(eventId)
              setTab('intelligence')
            }}
            onTriggerPipeline={() => {
              setTab('collection')
              void api.startPipeline('local_audit_sync', 'ALL')
            }}
            onRefreshData={() => {
              refreshAll()
              void refreshHealth()
            }}
            onOpenKnowledge={openKnowledgeHub}
          />
        </Suspense>
      )}

      {isKnowledgeOpen && (
        <Suspense fallback={null}>
          <KnowledgeHubModal
            isOpen={isKnowledgeOpen}
            onClose={() => setIsKnowledgeOpen(false)}
            initialTarget={knowledgeTarget}
          />
        </Suspense>
      )}

      <ToastContainer />
    </>
  )
}
