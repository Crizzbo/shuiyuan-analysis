import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../services/api'
import type {
  KnowledgeCatalogData,
  KnowledgeCatalogItem,
  KnowledgeDocumentData,
  KnowledgeMetricEntry,
} from '../../types/api'
import { BookOpenIcon, LayersIcon, SearchIcon, XIcon } from '../common/Icons'

export interface KnowledgeOpenTarget {
  query?: string
  category?: string
  docPath?: string
}

interface KnowledgeHubModalProps {
  isOpen: boolean
  onClose: () => void
  initialTarget?: KnowledgeOpenTarget | null
}

function renderInlineMarkdown(line: string): React.ReactNode {
  const parts = line.split(/(`[^`]+`|\*\*[^*]+\*\*)/g)
  return parts.map((seg, idx) => {
    if (seg.startsWith('`') && seg.endsWith('`') && seg.length >= 2) {
      return (
        <code
          key={idx}
          className="px-1 py-0.2 mx-0.5 rounded bg-sky-100/80 dark:bg-slate-800 text-sky-900 dark:text-sky-200 font-mono text-[11px]"
        >
          {seg.slice(1, -1)}
        </code>
      )
    }
    if (seg.startsWith('**') && seg.endsWith('**') && seg.length >= 4) {
      return (
        <strong key={idx} className="font-bold text-[var(--text-primary)]">
          {seg.slice(2, -2)}
        </strong>
      )
    }
    return <React.Fragment key={idx}>{seg}</React.Fragment>
  })
}

function SimpleKnowledgeMarkdown({ content }: { content: string }) {
  const blocks = useMemo(() => {
    const lines = content.split(/\r?\n/)
    const out: React.ReactNode[] = []
    let i = 0
    while (i < lines.length) {
      const raw = lines[i]
      const trimmed = raw.trim()

      if (!trimmed) {
        i++
        continue
      }

      if (trimmed.startsWith('```')) {
        const codeLines: string[] = []
        i++
        while (i < lines.length && !lines[i].trim().startsWith('```')) {
          codeLines.push(lines[i])
          i++
        }
        i++
        out.push(
          <pre
            key={`code-${i}`}
            className="my-2 p-3 rounded-xl bg-slate-900 text-slate-100 text-[11px] font-mono overflow-x-auto border border-slate-700/80"
          >
            <code>{codeLines.join('\n')}</code>
          </pre>
        )
        continue
      }

      if (trimmed.startsWith('|') && i + 1 < lines.length && lines[i + 1].trim().startsWith('|')) {
        const tableRows: string[][] = []
        while (i < lines.length && lines[i].trim().startsWith('|')) {
          const rowCells = lines[i]
            .trim()
            .replace(/^\|/, '')
            .replace(/\|$/, '')
            .split('|')
            .map((c) => c.trim())
          tableRows.push(rowCells)
          i++
        }
        const header = tableRows[0] || []
        const body = tableRows.slice(2)
        out.push(
          <div key={`tbl-${i}`} className="my-3 overflow-x-auto rounded-xl border border-[var(--border-color)]">
            <table className="w-full text-[11px] text-left border-collapse">
              <thead className="bg-sky-50/80 dark:bg-slate-800/80">
                <tr>
                  {header.map((cell, ci) => (
                    <th key={ci} className="px-2.5 py-1.5 font-bold text-[var(--text-primary)] border-b border-[var(--border-color)]">
                      {cell}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)]">
                {body.map((r, ri) => (
                  <tr key={ri} className="hover:bg-sky-50/40 dark:hover:bg-slate-800/40">
                    {r.map((cell, ci) => (
                      <td key={ci} className="px-2.5 py-1.5 text-[var(--text-secondary)]">
                        {renderInlineMarkdown(cell)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
        continue
      }

      if (trimmed.startsWith('# ')) {
        out.push(
          <h1 key={`h1-${i}`} className="text-base font-black text-[var(--text-primary)] pt-1 pb-2 border-b border-[var(--border-color)]">
            {trimmed.slice(2)}
          </h1>
        )
        i++
        continue
      }
      if (trimmed.startsWith('## ')) {
        const headingText = trimmed.slice(3).trim()
        out.push(
          <h2
            key={`h2-${i}`}
            data-k-heading={headingText}
            className="text-sm font-bold text-sky-900 dark:text-sky-200 mt-4 mb-1.5 flex items-center gap-1.5"
          >
            <span className="w-1.5 h-3.5 rounded-full bg-sky-500 inline-block" />
            <span>{headingText}</span>
          </h2>
        )
        i++
        continue
      }
      if (trimmed.startsWith('### ')) {
        const headingText = trimmed.slice(4).trim()
        out.push(
          <h3
            key={`h3-${i}`}
            data-k-heading={headingText}
            className="text-xs font-bold text-[var(--text-primary)] mt-3 mb-1"
          >
            {headingText}
          </h3>
        )
        i++
        continue
      }
      if (trimmed.startsWith('>')) {
        out.push(
          <blockquote
            key={`bq-${i}`}
            className="my-2 pl-3 py-1.5 pr-2 border-l-3 border-sky-500 bg-sky-50/60 dark:bg-sky-950/30 rounded-r-lg text-xs text-[var(--text-secondary)]"
          >
            {renderInlineMarkdown(trimmed.replace(/^>\s?/, ''))}
          </blockquote>
        )
        i++
        continue
      }
      if (/^[-*+]\s+/.test(trimmed) || /^\d+\.\s+/.test(trimmed)) {
        const listItems: string[] = []
        while (
          i < lines.length &&
          (/^[-*+]\s+/.test(lines[i].trim()) || /^\d+\.\s+/.test(lines[i].trim()))
        ) {
          listItems.push(lines[i].trim().replace(/^([-*+]|\d+\.)\s+/, ''))
          i++
        }
        out.push(
          <ul key={`ul-${i}`} className="my-1.5 space-y-1 pl-4 list-disc text-xs text-[var(--text-secondary)] leading-relaxed">
            {listItems.map((li, liIdx) => (
              <li key={liIdx}>{renderInlineMarkdown(li)}</li>
            ))}
          </ul>
        )
        continue
      }

      if (trimmed === '---' || trimmed === '***') {
        out.push(<hr key={`hr-${i}`} className="my-3 border-[var(--border-color)]" />)
        i++
        continue
      }

      out.push(
        <p key={`p-${i}`} className="text-xs text-[var(--text-secondary)] leading-relaxed my-1.5">
          {renderInlineMarkdown(trimmed)}
        </p>
      )
      i++
    }
    return out
  }, [content])

  return <div className="space-y-1">{blocks}</div>
}

export const KnowledgeHubModal: React.FC<KnowledgeHubModalProps> = ({
  isOpen,
  onClose,
  initialTarget,
}) => {
  const [query, setQuery] = useState(initialTarget?.query || '')
  const [debouncedQuery, setDebouncedQuery] = useState(initialTarget?.query || '')
  const [category, setCategory] = useState<string>(initialTarget?.category || 'ALL')
  const [catalog, setCatalog] = useState<KnowledgeCatalogData | null>(null)
  const [loadingCatalog, setLoadingCatalog] = useState(true)
  const [selectedItem, setSelectedItem] = useState<KnowledgeCatalogItem | null>(null)
  const [docData, setDocData] = useState<KnowledgeDocumentData | null>(null)
  const [loadingDoc, setLoadingDoc] = useState(false)
  const [docError, setDocError] = useState<string | null>(null)
  const searchRef = useRef<HTMLInputElement>(null)
  const docBodyRef = useRef<HTMLDivElement>(null)

  const openItemDetail = useCallback(async (item: KnowledgeCatalogItem, signal?: AbortSignal) => {
    setSelectedItem(item)
    setDocError(null)
    if (item.category === 'metric') {
      setDocData(null)
      setLoadingDoc(false)
      return
    }
    const targetPath = item.doc_path || item.id
    if (!targetPath) {
      setDocData(null)
      return
    }
    setLoadingDoc(true)
    try {
      const res = await api.getKnowledgeDocument(targetPath, signal)
      if (signal?.aborted) return
      if (res.ok) {
        setDocData(res.data)
      } else {
        setDocError('未能加载该知识文档原文')
        setDocData(null)
      }
    } catch {
      if (!signal?.aborted) {
        setDocError('知识文档读取超时或路径无效')
        setDocData(null)
      }
    } finally {
      if (!signal?.aborted) setLoadingDoc(false)
    }
  }, [])

  const openDirectDoc = useCallback(async (docPath: string, signal?: AbortSignal) => {
    setDocError(null)
    setLoadingDoc(true)
    try {
      const res = await api.getKnowledgeDocument(docPath, signal)
      if (signal?.aborted) return
      if (res.ok) {
        setDocData(res.data)
      } else {
        setDocError(`未找到知识文档: ${docPath}`)
      }
    } catch {
      if (!signal?.aborted) {
        setDocError(`无法读取知识文档: ${docPath}`)
      }
    } finally {
      if (!signal?.aborted) setLoadingDoc(false)
    }
  }, [])

  // Sync external initialTarget when opened
  useEffect(() => {
    if (!isOpen) return
    const q = initialTarget?.query || ''
    const cat = initialTarget?.category || 'ALL'
    const t = window.setTimeout(() => {
      setQuery(q)
      setDebouncedQuery(q)
      setCategory(cat)
      searchRef.current?.focus()
    }, 50)
    return () => window.clearTimeout(t)
  }, [isOpen, initialTarget])

  // Debounce search query
  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQuery(query), 180)
    return () => window.clearTimeout(t)
  }, [query])

  // Load knowledge catalog
  useEffect(() => {
    if (!isOpen) return
    const controller = new AbortController()
    void api
      .getKnowledgeCatalog({ q: debouncedQuery, category, limit: 300 }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted || !res.ok) return
        setCatalog(res.data)
        const targetDoc = initialTarget?.docPath
        if (targetDoc) {
          const hit = res.data.items.find(
            (x) => x.doc_path === targetDoc || x.id === targetDoc || x.metric_id === targetDoc
          )
          if (hit) {
            void openItemDetail(hit, controller.signal)
            return
          }
          if (targetDoc.includes('/') || targetDoc.endsWith('.md')) {
            void openDirectDoc(targetDoc, controller.signal)
            return
          }
        }
        if (res.data.items.length > 0 && !selectedItem) {
          void openItemDetail(res.data.items[0], controller.signal)
        }
      })
      .catch(() => undefined)
      .finally(() => {
        if (!controller.signal.aborted) setLoadingCatalog(false)
      })
    return () => controller.abort()
  }, [isOpen, debouncedQuery, category, initialTarget, openDirectDoc, openItemDetail, selectedItem])

  // Escape to close
  useEffect(() => {
    if (!isOpen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, onClose])

  if (!isOpen) return null

  const summary = catalog?.summary
  const items = catalog?.items || []
  const selectedMetricMeta =
    selectedItem?.category === 'metric'
      ? (selectedItem.metadata as unknown as KnowledgeMetricEntry | undefined)
      : undefined

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-6 bg-sky-950/50 dark:bg-slate-950/75 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-6xl h-[86vh] flex flex-col bg-[var(--surface-color)] dark:bg-[#091c2d] border border-sky-300/80 dark:border-sky-700/50 rounded-2xl shadow-2xl overflow-hidden text-[var(--text-primary)]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* 头部标题与结构化知识统计 */}
        <div className="px-5 py-3.5 border-b border-[var(--border-color)] bg-gradient-to-r from-sky-50/90 via-white/80 to-indigo-50/70 dark:from-slate-900/90 dark:via-[#0b1f33] dark:to-sky-950/50 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-sky-600/15 dark:bg-sky-500/20 border border-sky-300/80 dark:border-sky-600/50 flex items-center justify-center text-sky-700 dark:text-sky-300">
              <BookOpenIcon className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-black text-[var(--text-primary)] flex items-center gap-2">
                <span>水源投研知识库与方法论图谱</span>
                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-sky-100 dark:bg-sky-950/70 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800">
                  {summary ? `${summary.total_items} 条结构化典籍` : '加载中...'}
                </span>
              </h2>
              <p className="text-[11px] text-[var(--text-muted)]">
                方法论总纲 · {summary?.industries_count ?? 52} 细分行业档案 · {summary?.business_models_count ?? 16} 商业模式 ·{' '}
                {summary?.metrics_count ?? 146} 指标辞典 · 知识图谱 {summary?.graph_nodes ?? 0} 节点 / {summary?.graph_edges ?? 0} 边
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <kbd className="hidden sm:inline-flex text-[10px] font-mono px-2 py-0.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-muted)]">
              ESC 关闭
            </kbd>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] hover:bg-rose-50 dark:hover:bg-rose-950/40 text-[var(--text-muted)] hover:text-rose-600 cursor-pointer transition-colors"
              aria-label="关闭知识库"
            >
              <XIcon className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* 搜索与分类过滤条 */}
        <div className="px-5 py-2.5 border-b border-[var(--border-color)] bg-[var(--bg-card)]/60 flex flex-col gap-2.5">
          <div className="flex items-center gap-2 bg-[var(--surface-color)] border border-[var(--border-color)] rounded-xl px-3 py-2 focus-within:border-sky-500">
            <SearchIcon className="w-4 h-4 text-sky-600 dark:text-sky-400 shrink-0" />
            <input
              ref={searchRef}
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="检索行业研究框架、商业模式、指标口径 (如 半导体 / ROE / 自由现金流 / 净收入留存率 / 实际利率)..."
              className="flex-1 bg-transparent border-0 outline-none text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery('')}
                className="text-[11px] px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                清除
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(catalog?.categories || []).map((cat) => {
              const active = category.toLowerCase() === cat.key.toLowerCase()
              return (
                <button
                  key={cat.key}
                  type="button"
                  onClick={() => setCategory(cat.key)}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold cursor-pointer transition-all border flex items-center gap-1.5 ${
                    active
                      ? 'bg-sky-600 text-white border-sky-600 shadow-2xs'
                      : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)] hover:border-sky-400'
                  }`}
                >
                  <span>{cat.label}</span>
                  <span
                    className={`font-mono text-[10px] px-1 rounded ${
                      active ? 'bg-white/20 text-white' : 'bg-slate-100 dark:bg-slate-800 text-[var(--text-muted)]'
                    }`}
                  >
                    {cat.count}
                  </span>
                </button>
              )
            })}
          </div>
        </div>

        {/* 主体双栏浏览区 */}
        <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12">
          {/* 左栏：匹配条目列表 */}
          <div className="lg:col-span-5 border-b lg:border-b-0 lg:border-r border-[var(--border-color)] overflow-y-auto p-3 space-y-1.5 max-h-[34vh] lg:max-h-none">
            {loadingCatalog && !catalog ? (
              <div className="p-6 text-center text-xs text-[var(--text-muted)]">正在检索知识典籍...</div>
            ) : items.length === 0 ? (
              <div className="p-6 text-center text-xs text-[var(--text-muted)]">
                未匹配到与 &quot;{query}&quot; 相关的知识条目
              </div>
            ) : (
              items.map((item) => {
                const isSelected = selectedItem?.id === item.id
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => void openItemDetail(item)}
                    className={`w-full text-left p-3 rounded-xl border transition-all cursor-pointer ${
                      isSelected
                        ? 'bg-sky-500/12 border-sky-500 shadow-2xs'
                        : 'bg-[var(--bg-card)]/70 border-[var(--border-color)] hover:border-sky-300 dark:hover:border-sky-700'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-[var(--text-primary)] truncate">
                        {item.title}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.2 rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 shrink-0">
                        {item.category_zh}
                      </span>
                    </div>
                    <div className="text-[11px] text-sky-800/80 dark:text-sky-300/80 truncate mt-0.5 font-mono">
                      {item.subtitle}
                    </div>
                    <p className="text-[11px] text-[var(--text-muted)] line-clamp-2 mt-1 leading-relaxed">
                      {item.summary}
                    </p>
                  </button>
                )
              })
            )}
          </div>

          {/* 右栏：结构化原文阅读器 / 指标公式精解 / 宏观传导矩阵 */}
          <div ref={docBodyRef} className="lg:col-span-7 overflow-y-auto p-5 space-y-4">
            {selectedItem?.category === 'metric' && selectedMetricMeta ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[var(--border-color)]">
                  <div>
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
                      核心指标辞典 · {selectedMetricMeta.metric_id}
                    </span>
                    <h3 className="text-lg font-black text-[var(--text-primary)] mt-1.5">
                      {selectedMetricMeta.name}
                    </h3>
                  </div>
                  <div className="text-right font-mono text-[11px] text-[var(--text-muted)]">
                    <div>单位: {selectedMetricMeta.unit}</div>
                    <div>披露频率: {selectedMetricMeta.cadence}</div>
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-sky-50/70 dark:bg-sky-950/30 border border-sky-200/80 dark:border-sky-800/60 space-y-1.5">
                  <div className="text-[11px] font-bold text-sky-800 dark:text-sky-300">标准计算定义</div>
                  <p className="text-sm font-semibold text-[var(--text-primary)] leading-relaxed">
                    {selectedMetricMeta.definition}
                  </p>
                </div>

                {selectedMetricMeta.comparability_notes && (
                  <div className="p-4 rounded-xl bg-amber-50/70 dark:bg-amber-950/30 border border-amber-200/80 dark:border-amber-800/60 space-y-1.5">
                    <div className="text-[11px] font-bold text-amber-800 dark:text-amber-300">
                      跨公司 / 跨周期可比性硬约束
                    </div>
                    <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                      {selectedMetricMeta.comparability_notes}
                    </p>
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div className="p-3 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)]">
                    <div className="text-[10px] text-[var(--text-muted)]">适用区间 / 约束类型</div>
                    <div className="font-mono font-semibold text-[var(--text-primary)] mt-1">
                      {selectedMetricMeta.applicability || '通用买方财务核验'}
                    </div>
                  </div>
                  <div className="p-3 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)]">
                    <div className="text-[10px] text-[var(--text-muted)]">原始数据取数源</div>
                    <div className="font-mono text-[var(--text-primary)] mt-1 break-all">
                      {Array.isArray(selectedMetricMeta.source_candidates)
                        ? selectedMetricMeta.source_candidates.join(', ')
                        : selectedMetricMeta.source_candidates || '官方三表 / 券商披露'}
                    </div>
                  </div>
                </div>
              </div>
            ) : loadingDoc ? (
              <div className="py-12 text-center text-xs text-[var(--text-muted)]">正在解析知识典籍原文...</div>
            ) : docError ? (
              <div className="p-4 rounded-xl bg-rose-50 dark:bg-rose-950/30 border border-rose-200 dark:border-rose-800 text-xs text-rose-700 dark:text-rose-300">
                {docError}
              </div>
            ) : docData ? (
              <div className="space-y-4">
                <div className="pb-3 border-b border-[var(--border-color)] flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[10px] px-2 py-0.5 rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-semibold">
                        {docData.category_zh}
                      </span>
                      <span className="text-[10px] font-mono text-[var(--text-muted)]">{docData.doc_path}</span>
                    </div>
                    <h3 className="text-base font-black text-[var(--text-primary)] mt-1.5">
                      {docData.title}
                    </h3>
                  </div>
                </div>

                {docData.headings.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {docData.headings.map((hd) => (
                      <button
                        key={hd}
                        type="button"
                        onClick={() => {
                          const targetEl = docBodyRef.current?.querySelector(
                            `[data-k-heading="${CSS.escape(hd)}"]`
                          )
                          targetEl?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                        }}
                        className="text-[10px] px-2 py-0.5 rounded-full bg-[var(--bg-card)] border border-[var(--border-color)] hover:border-sky-400 text-[var(--text-secondary)] cursor-pointer transition-colors"
                      >
                        # {hd}
                      </button>
                    ))}
                  </div>
                )}

                {docData.related_metrics && docData.related_metrics.length > 0 && (
                  <div className="p-3 rounded-xl bg-sky-50/50 dark:bg-sky-950/20 border border-sky-200/70 dark:border-sky-800/50 space-y-2">
                    <div className="text-[11px] font-bold text-sky-800 dark:text-sky-300 flex items-center gap-1.5">
                      <LayersIcon className="w-3.5 h-3.5" />
                      <span>关联关键监控指标（点击查看公式与可比性约束）</span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {docData.related_metrics.map((rm) => {
                        const mid = String((rm as unknown as Record<string, unknown>).metric_id || '')
                        const label = String(
                          (rm as unknown as Record<string, unknown>).title ||
                            (rm as unknown as Record<string, unknown>).name ||
                            mid
                        )
                        return (
                          <button
                            key={mid}
                            type="button"
                            onClick={() => {
                              setCategory('metric')
                              setQuery(mid)
                            }}
                            className="text-[10px] px-2 py-0.5 rounded bg-[var(--surface-color)] border border-sky-200 dark:border-sky-800 text-sky-800 dark:text-sky-200 hover:bg-sky-100 dark:hover:bg-sky-900/50 font-mono cursor-pointer transition-colors"
                          >
                            {label}
                          </button>
                        )
                      })}
                    </div>
                  </div>
                )}

                {docData.format === 'md' ? (
                  <SimpleKnowledgeMarkdown content={docData.content} />
                ) : (
                  <pre className="p-3 rounded-xl bg-slate-900 text-slate-100 text-[11px] font-mono overflow-x-auto leading-relaxed">
                    {docData.content}
                  </pre>
                )}
              </div>
            ) : (
              <div className="py-12 text-center text-xs text-[var(--text-muted)]">
                请从左侧选择行业档案、商业模式、指标公式或方法论总纲查看详情
              </div>
            )}

            {/* 宏观-行业物理传导矩阵卡片（筛选 macro 或全部末尾展示） */}
            {(category === 'macro' || category === 'ALL') &&
              (catalog?.macro_transmissions?.length || 0) > 0 && (
                <div className="pt-4 border-t border-[var(--border-color)] space-y-2.5">
                  <h4 className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
                    <span className="w-1.5 h-3.5 rounded-full bg-amber-500 inline-block" />
                    <span>宏观指标 → 行业物理传导门控矩阵 ({catalog?.macro_transmissions.length} 条)</span>
                  </h4>
                  <div className="grid grid-cols-1 gap-2">
                    {catalog?.macro_transmissions.map((tr, idx) => (
                      <div
                        key={`${tr.macro_indicator_id}-${tr.target_id}-${idx}`}
                        className="p-3 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)] text-xs space-y-1.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-bold text-sky-800 dark:text-sky-300">
                            {tr.macro_indicator_id} · {tr.step_gate}
                          </span>
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800 font-mono">
                            方向: {tr.sensitivity_direction}
                          </span>
                        </div>
                        <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                          {tr.transmission_channel_zh}
                        </p>
                        {tr.affected_industries?.length > 0 && (
                          <div className="flex flex-wrap gap-1 pt-0.5">
                            {tr.affected_industries.map((indId) => (
                              <button
                                key={indId}
                                type="button"
                                onClick={() => {
                                  setCategory('industry')
                                  setQuery(indId)
                                }}
                                className="text-[10px] px-1.5 py-0.2 rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-sky-800 font-mono hover:bg-sky-100 cursor-pointer"
                              >
                                {indId}
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
          </div>
        </div>
      </div>
    </div>
  )
}

export default KnowledgeHubModal
