import React, { useMemo, useState } from 'react'
import { Pagination } from '../Pagination'
import { EventCard, NewspaperIcon, SearchIcon } from '../common'
import { formatEventCategory, formatSourceName } from '../../utils/format'
import type { TerminalNewsItem } from '../../types/api'

export interface OfficialNewsStreamProps {
  newsItems: TerminalNewsItem[]
  newsLoading: boolean
  onSelectTicker?: (ticker: string) => void
  onViewRadarDetail: (title: string) => void
}

/**
 * 官方监管机构与交易所资讯流 (Official News Stream)
 * 覆盖 SEC、JPX、FED 及权威通讯社，支持分时检索、多维度主题分类与因果联动
 */
/** 一条消息的来源显示名：发布方名称以后端按来源登记表给出的为准 */
const sourceLabel = (n: { source?: string; source_publisher?: string }): string =>
  n.source_publisher || formatSourceName(n.source)

export const OfficialNewsStream: React.FC<OfficialNewsStreamProps> = ({
  newsItems,
  newsLoading,
  onSelectTicker,
  onViewRadarDetail,
}) => {
  const [newsSourceFilter, setNewsSourceFilter] = useState('ALL')
  const [newsCategoryFilter, setNewsCategoryFilter] = useState('ALL')
  const [newsSearch, setNewsSearch] = useState('')
  const [newsPage, setNewsPage] = useState(1)
  const newsPageSize = 12

  // 可选的来源（按发布方名称聚合）
  const availableSources = useMemo(() => {
    const labelCounts: Record<string, number> = {}
    newsItems.forEach((n) => {
      if (!n.source) return
      const label = sourceLabel(n)
      labelCounts[label] = (labelCounts[label] || 0) + 1
    })
    return Object.entries(labelCounts).map(([label, count]) => ({ label, count }))
  }, [newsItems])

  // 提取可用主题分类与统计
  const availableCategories = useMemo(() => {
    const counts: Record<string, number> = {}
    newsItems.forEach((n) => {
      if (n.category) counts[n.category] = (counts[n.category] || 0) + 1
    })
    return counts
  }, [newsItems])

  // 过滤后的资讯流
  const filteredNews = useMemo(() => {
    return newsItems.filter((n) => {
      if (newsSourceFilter !== 'ALL' && sourceLabel(n) !== newsSourceFilter) return false
      if (newsCategoryFilter !== 'ALL' && n.category !== newsCategoryFilter) return false
      if (newsSearch.trim()) {
        const q = newsSearch.trim().toLowerCase()
        const text = `${n.title} ${n.category || ''} ${n.micro_physical_impact || ''}`.toLowerCase()
        if (!text.includes(q)) return false
      }
      return true
    })
  }, [newsItems, newsSourceFilter, newsCategoryFilter, newsSearch])

  const totalNewsPages = Math.max(1, Math.ceil(filteredNews.length / newsPageSize))
  const pagedNews = useMemo(() => {
    const start = (newsPage - 1) * newsPageSize
    return filteredNews.slice(start, start + newsPageSize)
  }, [filteredNews, newsPage, newsPageSize])

  return (
    <div className="ice-panel rounded-2xl p-5 shadow-xs space-y-4">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 pb-3 border-b border-sky-200/60 dark:border-sky-800/50">
        <div className="flex items-start gap-2.5">
          <span className="p-1.5 rounded-lg bg-sky-100/80 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 shrink-0 mt-0.5">
            <NewspaperIcon className="w-4 h-4" />
          </span>
          <div>
            <h3 className="text-sm font-bold text-[var(--text-primary)]">
              官方监管机构与交易所资讯流
            </h3>
            <p className="text-xs text-[var(--text-muted)] mt-0.5">
              已登记来源的消息原文，按发布时间排列。
            </p>
          </div>
        </div>
        <span className="text-xs font-mono px-2.5 py-1 rounded-full bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-semibold shrink-0">
          共收录 {newsItems.length} 条资讯
        </span>
      </div>

      {/* 筛选与搜索工具栏 */}
      <div className="ice-block flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-[var(--text-muted)] font-medium mr-1">来源：</span>
          <button
            type="button"
            onClick={() => {
              setNewsSourceFilter('ALL')
              setNewsPage(1)
            }}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold cursor-pointer transition-all ${
              newsSourceFilter === 'ALL'
                ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-sky-50/80 dark:hover:bg-slate-800 border border-transparent'
            }`}
          >
            全部来源（{newsItems.length}）
          </button>
          {availableSources.map(({ label, count }) => (
            <button
              type="button"
              key={label}
              onClick={() => {
                setNewsSourceFilter(label)
                setNewsPage(1)
              }}
              className={`px-2.5 py-1 rounded-lg text-xs font-semibold cursor-pointer transition-all ${
                newsSourceFilter === label
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                  : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-sky-50/80 dark:hover:bg-slate-800'
              }`}
            >
              {label} ({count})
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <div className="relative flex items-center">
            <SearchIcon className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 pointer-events-none" />
            <input
              type="text"
              placeholder="搜索资讯标题关键字..."
              value={newsSearch}
              onChange={(e) => {
                setNewsSearch(e.target.value)
                setNewsPage(1)
              }}
              className="text-xs bg-[var(--surface-color)] text-[var(--text-primary)] border border-sky-200/80 dark:border-sky-800/60 rounded-lg pl-8 pr-3 py-1.5 w-60 focus:outline-none focus:border-sky-500 hover:border-sky-300"
            />
          </div>
          {(newsSourceFilter !== 'ALL' || newsCategoryFilter !== 'ALL' || newsSearch.trim() !== '') && (
            <button
              type="button"
              onClick={() => {
                setNewsSourceFilter('ALL')
                setNewsCategoryFilter('ALL')
                setNewsSearch('')
                setNewsPage(1)
              }}
              className="px-2.5 py-1.5 rounded-lg text-xs font-bold bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-700/50 cursor-pointer"
            >
              清空筛选
            </button>
          )}
        </div>
      </div>

      {/* 主题分类筛选药丸 */}
      {Object.keys(availableCategories).length > 0 && (
        <div className="ice-block flex flex-wrap items-center gap-1.5 p-3 rounded-xl text-xs">
          <span className="text-[11px] text-[var(--text-muted)] font-medium mr-1">主题分类:</span>
          <button
            type="button"
            onClick={() => {
              setNewsCategoryFilter('ALL')
              setNewsPage(1)
            }}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold cursor-pointer transition-all ${
              newsCategoryFilter === 'ALL'
                ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-sky-50/80 dark:hover:bg-slate-800'
            }`}
          >
            全部类别 ({newsItems.length})
          </button>
          {Object.entries(availableCategories).map(([cat, count]) => (
            <button
              type="button"
              key={cat}
              onClick={() => {
                setNewsCategoryFilter(cat)
                setNewsPage(1)
              }}
              className={`px-2.5 py-1 rounded-lg text-xs font-semibold cursor-pointer transition-all flex items-center gap-1 ${
                newsCategoryFilter === cat
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-xs'
                  : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] bg-[var(--surface-color)] border border-sky-200/70 dark:border-sky-800/60 hover:border-sky-300 dark:hover:border-slate-700'
              }`}
            >
              <span>{newsItems.find((n) => n.category === cat)?.category_zh || formatEventCategory(cat) || '其他'}</span>
              <span
                className={`text-[10px] px-1.5 py-0.2 rounded-full font-mono ${
                  newsCategoryFilter === cat ? 'bg-white/20 text-white' : 'bg-sky-50 dark:bg-slate-800 text-sky-700 dark:text-slate-300'
                }`}
              >
                {count}
              </span>
            </button>
          ))}
        </div>
      )}

      {/* 资讯流水表格列表 */}
      {newsLoading ? (
        <div className="p-8 text-center text-xs text-[var(--text-muted)] flex items-center justify-center gap-2">
          <span className="w-3.5 h-3.5 border-2 border-sky-500 border-t-transparent rounded-full animate-spin" />
          正在检索官方资讯流...
        </div>
      ) : pagedNews.length > 0 ? (
        <div className="space-y-2.5">
          {pagedNews.map((item, idx) => (
            <EventCard
              key={`${item.source}-${idx}`}
              title={item.title}
              severity={item.severity}
              published_at={item.published_at || undefined}
              source_name={item.source}
              source_publisher={item.source_publisher}
              category={item.category_zh || item.category}
              micro_physical_impact={item.micro_physical_impact}
              involved_entities={item.involved_entities}
              is_distilled={item.is_distilled}
              onSelectTicker={onSelectTicker}
              onViewRadarDetail={() => onViewRadarDetail(item.title)}
            />
          ))}
        </div>
      ) : (
        <div className="ice-block p-8 text-center text-xs text-[var(--text-muted)] rounded-xl">
          暂无匹配的官方来源资讯。点击右上角“即时同步官方资讯”触发分时采集。
        </div>
      )}

      {/* 资讯分页器 */}
      {filteredNews.length > newsPageSize && (
        <div className="pt-2">
          <Pagination
            currentPage={newsPage}
            totalPages={totalNewsPages}
            totalItems={filteredNews.length}
            pageSize={newsPageSize}
            onPageChange={setNewsPage}
          />
        </div>
      )}
    </div>
  )
}
