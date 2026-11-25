import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import './App.css'

import { api } from './services/api'
import type { HealthData, LogItem, PipelineStatusData } from './types/api'
import { useSSE } from './hooks/useSSE'
import { Header } from './components/Header'
import { ToastContainer } from './components/Toast'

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

export default function App() {
  const [tab, setTab] = useState<Tab>('dashboard')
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
  const [selectedTicker, setSelectedTicker] = useState<string | null>(null)
  const [realtimeLogs, setRealtimeLogs] = useState<LogItem[]>([])
  const [refreshKey, setRefreshKey] = useState(0)
  const [isPaletteOpen, setIsPaletteOpen] = useState(false)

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

      if (!isPaletteOpen && ['1', '2', '3', '4', '5', '6'].includes(e.key)) {
        const targetTab = tabs[Number(e.key) - 1]?.id
        if (targetTab) {
          e.preventDefault()
          setTab(targetTab)
        }
      }
    }

    window.addEventListener('keydown', handleGlobalKeyDown)
    return () => window.removeEventListener('keydown', handleGlobalKeyDown)
  }, [isPaletteOpen])

  const { connected } = useSSE({
    onPipelineStatus: setPipelineStatus,
    onSnapshot: () => {
      setRefreshKey((key) => key + 1)
      void refreshHealth()
    },
    onLogEntry: (log) => setRealtimeLogs((previous) => [log, ...previous].slice(0, 100)),
    onCollectionUpdate: () => {
      setRefreshKey((key) => key + 1)
      void refreshHealth()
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
        <Suspense fallback={<TabLoadingFallback />}>
          {tab === 'dashboard' && (
            <DashboardTab
              refreshKey={refreshKey}
              onNavigateTab={(id) => {
                if (tabs.some((item) => item.id === id)) setTab(id as Tab)
              }}
              onSelectEvent={(id) => {
                setSelectedEventId(id)
                setTab('intelligence')
              }}
              onSelectTicker={(ticker) => {
                setSelectedTicker(ticker)
                setTab('analytics')
              }}
            />
          )}

          {tab === 'intelligence' && (
            <IntelligenceTab
              selectedEventId={selectedEventId}
              onClearSelectedEvent={() => setSelectedEventId(null)}
              refreshKey={refreshKey}
              onSelectTicker={(ticker) => {
                setSelectedTicker(ticker)
                setTab('analytics')
              }}
            />
          )}

          {tab === 'collection' && (
            <CollectionTab
              pipelineStatus={pipelineStatus}
              refreshKey={refreshKey}
              onAudit={() => setTab('settings')}
              onNavigateToAnalytics={(ticker) => {
                setSelectedTicker(ticker)
                setTab('analytics')
              }}
              onCollectionComplete={() => {
                setRefreshKey((key) => key + 1)
                void refreshHealth()
              }}
            />
          )}

          {tab === 'analytics' && (
            <AnalyticsTab refreshKey={refreshKey} initialTicker={selectedTicker} />
          )}

          {tab === 'logs' && (
            <LogsTab realtimeLogs={realtimeLogs} refreshKey={refreshKey} />
          )}

          {tab === 'settings' && <ComplianceAuditTab />}
        </Suspense>
      </main>

      {isPaletteOpen && (
        <Suspense fallback={null}>
          <CommandPalette
            isOpen={isPaletteOpen}
            onClose={() => setIsPaletteOpen(false)}
            onNavigateTab={(targetTab) => {
              if (tabs.some((t) => t.id === targetTab)) {
                setTab(targetTab as Tab)
              }
            }}
            onSelectTicker={(ticker) => {
              setSelectedTicker(ticker)
              setTab('analytics')
            }}
            onSelectEvent={(eventId) => {
              setSelectedEventId(eventId)
              setTab('intelligence')
            }}
            onTriggerPipeline={() => {
              setTab('collection')
              void api.startPipeline('local_audit_sync', 'ALL')
            }}
            onRefreshData={() => {
              setRefreshKey((k) => k + 1)
              void refreshHealth()
            }}
          />
        </Suspense>
      )}

      <ToastContainer />
    </>
  )
}
