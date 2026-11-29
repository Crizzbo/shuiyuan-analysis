import { useCallback, useEffect, useState } from 'react'
import { api } from '../services/api'

const WATCHLIST_KEY = 'shuiyuan_watchlist_v1'
const RECENT_KEY = 'shuiyuan_recent_tickers_v1'

function readList(key: string, fallback: string[]): string[] {
  if (typeof window === 'undefined') return fallback
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return fallback
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed)) {
      return parsed.map((x) => String(x).trim().toUpperCase()).filter(Boolean)
    }
  } catch {
    // ignore storage parse failure
  }
  return fallback
}

export function useWatchlist() {
  const [watchlist, setWatchlist] = useState<string[]>(() =>
    readList(WATCHLIST_KEY, ['NVDA', 'AAPL', 'MSFT', 'TSLA', '8035'])
  )
  const [recentTickers, setRecentTickers] = useState<string[]>(() =>
    readList(RECENT_KEY, ['NVDA'])
  )

  useEffect(() => {
    const controller = new AbortController()
    void api
      .getTraderWorkspace(controller.signal)
      .then((res) => {
        if (!controller.signal.aborted && res.ok && Array.isArray(res.data?.watchlist) && res.data.watchlist.length > 0) {
          setWatchlist(res.data.watchlist)
        }
      })
      .catch(() => {
        // 服务端暂未就绪时回落本地缓存
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    try {
      localStorage.setItem(WATCHLIST_KEY, JSON.stringify(watchlist))
    } catch {
      // ignore storage quota errors
    }
  }, [watchlist])

  useEffect(() => {
    try {
      localStorage.setItem(RECENT_KEY, JSON.stringify(recentTickers))
    } catch {
      // ignore storage quota errors
    }
  }, [recentTickers])

  const toggleWatchlist = useCallback((ticker: string) => {
    const tk = ticker.trim().toUpperCase().replace(/^TYO:/, '')
    if (!tk) return
    setWatchlist((prev) => (prev.includes(tk) ? prev.filter((t) => t !== tk) : [tk, ...prev]))
    void api.mutateTraderWatchlist({ action: 'toggle', ticker: tk }).then((res) => {
      if (res.ok && Array.isArray(res.data?.watchlist)) {
        setWatchlist(res.data.watchlist)
      }
    }).catch(() => {
      // 本地状态已乐观更新
    })
  }, [])

  const recordRecentTicker = useCallback((ticker: string) => {
    const tk = ticker.trim().toUpperCase()
    if (!tk) return
    setRecentTickers((prev) => [tk, ...prev.filter((t) => t !== tk)].slice(0, 12))
  }, [])

  const isWatched = useCallback((ticker: string) => watchlist.includes(ticker.trim().toUpperCase()), [watchlist])

  return { watchlist, recentTickers, toggleWatchlist, recordRecentTicker, isWatched }
}
