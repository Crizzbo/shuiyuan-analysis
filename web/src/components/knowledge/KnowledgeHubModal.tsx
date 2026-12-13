import React, { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../services/api'
import type {
  KnowledgeCatalogData,
  KnowledgeDocumentData,
  KnowledgeLabelledRow,
  KnowledgeMacroLink,
  KnowledgeOpenTarget,
  KnowledgeRef,
} from '../../types/api'
import { BookOpenIcon, ChevronDownIcon, ChevronUpIcon, LayersIcon, SearchIcon, XIcon } from '../common/Icons'

/**
 * 研究知识库。
 *
 * 页面只显示后端给的业务说法（标题、所属、摘要、要点、正文、关联条目）。编号、状态码、存放位置、
 * 取数与查证指引属于技术信息，统一收在详情最下方的“技术信息”里，默认折叠。
 * 条目的 id 只用来接线（选中、取内容、跳转），不显示。
 */

interface KnowledgeHubModalProps {
  isOpen: boolean
  onClose: () => void
  initialTarget?: KnowledgeOpenTarget | null
}

type OpenItem = (itemId: string) => void

const INLINE_MARKUP = /(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)\s]+\))/g
const INLINE_LINK = /^\[([^\]]+)\]\(([^)\s]+)\)$/
const LIST_ITEM = /^([-*+]|\d+\.)\s+/
const ORDERED_ITEM = /^\d+\.\s+/

/** 行内标记：加粗、行内代码、链接（“#条目”是知识库内跳转，网址在新窗口打开） */
function renderInlineMarkdown(line: string, onOpenItem?: OpenItem): React.ReactNode {
  return line.split(INLINE_MARKUP).map((seg, idx) => {
    const link = INLINE_LINK.exec(seg)
    if (link) {
      const [, text, target] = link
      if (target.startsWith('#') && onOpenItem) {
        return (
          <button
            key={idx}
            type="button"
            onClick={() => onOpenItem(target.slice(1))}
            className="text-sky-700 dark:text-sky-300 underline underline-offset-2 decoration-sky-400/60 hover:text-sky-900 dark:hover:text-sky-100 cursor-pointer"
          >
            {text}
          </button>
        )
      }
      if (/^https?:\/\//.test(target)) {
        return (
          <a
            key={idx}
            href={target}
            target="_blank"
            rel="noreferrer"
            className="text-sky-700 dark:text-sky-300 underline underline-offset-2"
          >
            {text}
          </a>
        )
      }
      return <React.Fragment key={idx}>{text}</React.Fragment>
    }
    if (seg.startsWith('`') && seg.endsWith('`') && seg.length >= 2) {
      return (
        <code
          key={idx}
          className="px-1 mx-0.5 rounded bg-sky-100/80 dark:bg-slate-800 text-sky-900 dark:text-sky-200 font-mono text-xs"
        >
          {seg.slice(1, -1)}
        </code>
      )
    }
    if (seg.startsWith('**') && seg.endsWith('**') && seg.length >= 4) {
      return (
        <strong key={idx} className="font-bold text-[var(--text-primary)]">
          {renderInlineMarkdown(seg.slice(2, -2), onOpenItem)}
        </strong>
      )
    }
    return <React.Fragment key={idx}>{seg}</React.Fragment>
  })
}

function KnowledgeMarkdown({ content, onOpenItem }: { content: string; onOpenItem?: OpenItem }) {
  const blocks = useMemo(() => {
    const lines = content.split(/\r?\n/)
    const out: React.ReactNode[] = []
    let i = 0
    while (i < lines.length) {
      const trimmed = lines[i].trim()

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
            className="my-2 p-3 rounded-xl bg-slate-900 text-slate-100 text-xs font-mono overflow-x-auto border border-slate-700/80"
          >
            <code>{codeLines.join('\n')}</code>
          </pre>
        )
        continue
      }

      if (trimmed.startsWith('|') && i + 1 < lines.length && lines[i + 1].trim().startsWith('|')) {
        const tableRows: string[][] = []
        while (i < lines.length && lines[i].trim().startsWith('|')) {
          tableRows.push(
            lines[i]
              .trim()
              .replace(/^\|/, '')
              .replace(/\|$/, '')
              .split('|')
              .map((c) => c.trim())
          )
          i++
        }
        const header = tableRows[0] || []
        const body = tableRows.slice(2)
        out.push(
          <div key={`tbl-${i}`} className="my-3 overflow-x-auto rounded-xl border border-[var(--border-color)]">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-sky-50/80 dark:bg-slate-800/80">
                <tr>
                  {header.map((cell, ci) => (
                    <th key={ci} className="px-2.5 py-1.5 font-bold text-[var(--text-primary)] border-b border-[var(--border-color)]">
                      {renderInlineMarkdown(cell, onOpenItem)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)]">
                {body.map((r, ri) => (
                  <tr key={ri} className="hover:bg-sky-50/40 dark:hover:bg-slate-800/40">
                    {r.map((cell, ci) => (
                      <td key={ci} className="px-2.5 py-1.5 text-[var(--text-secondary)]">
                        {renderInlineMarkdown(cell, onOpenItem)}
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

      const heading = /^(#{1,6})\s+(.*)$/.exec(trimmed)
      if (heading) {
        const level = heading[1].length
        const text = heading[2].trim()
        if (level <= 2) {
          out.push(
            <h2
              key={`h2-${i}`}
              data-k-heading={text.replace(/\*\*|`/g, '')}
              className="text-sm font-bold text-sky-900 dark:text-sky-200 mt-5 mb-1.5 flex items-center gap-1.5"
            >
              <span className="w-1.5 h-3.5 rounded-full bg-sky-500 inline-block shrink-0" />
              <span>{renderInlineMarkdown(text, onOpenItem)}</span>
            </h2>
          )
        } else {
          out.push(
            <h3
              key={`h3-${i}`}
              className={`text-xs font-bold mt-3 mb-1 ${level === 3 ? 'text-[var(--text-primary)]' : 'text-[var(--text-secondary)]'}`}
            >
              {renderInlineMarkdown(text, onOpenItem)}
            </h3>
          )
        }
        i++
        continue
      }

      if (trimmed.startsWith('>')) {
        out.push(
          <blockquote
            key={`bq-${i}`}
            className="my-2 pl-3 py-1.5 pr-2 border-l-3 border-sky-500 bg-sky-50/60 dark:bg-sky-950/30 rounded-r-lg text-xs text-[var(--text-secondary)] leading-relaxed"
          >
            {renderInlineMarkdown(trimmed.replace(/^>\s?/, ''), onOpenItem)}
          </blockquote>
        )
        i++
        continue
      }

      if (LIST_ITEM.test(trimmed)) {
        const ordered = ORDERED_ITEM.test(trimmed)
        const listItems: string[] = []
        while (i < lines.length && LIST_ITEM.test(lines[i].trim())) {
          listItems.push(lines[i].trim().replace(LIST_ITEM, ''))
          i++
        }
        const ListTag = ordered ? 'ol' : 'ul'
        out.push(
          <ListTag
            key={`list-${i}`}
            className={`my-1.5 space-y-1 pl-5 text-xs text-[var(--text-secondary)] leading-relaxed ${ordered ? 'list-decimal' : 'list-disc'}`}
          >
            {listItems.map((li, liIdx) => (
              <li key={liIdx}>{renderInlineMarkdown(li, onOpenItem)}</li>
            ))}
          </ListTag>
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
          {renderInlineMarkdown(trimmed, onOpenItem)}
        </p>
      )
      i++
    }
    return out
  }, [content, onOpenItem])

  return <div className="space-y-1">{blocks}</div>
}

/** 一组可点开的关联条目 */
function RefChips({ items, onOpenItem }: { items: KnowledgeRef[]; onOpenItem: OpenItem }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((ref) => (
        <button
          key={ref.id}
          type="button"
          onClick={() => onOpenItem(ref.id)}
          className="text-xs px-2 py-0.5 rounded-full bg-[var(--surface-color)] border border-sky-200 dark:border-sky-800 text-sky-800 dark:text-sky-200 hover:bg-sky-100 dark:hover:bg-sky-900/50 cursor-pointer transition-colors"
        >
          {ref.label}
        </button>
      ))}
    </div>
  )
}

/** 要点：放大显示的一行排在最前并占满一行，其余两列排布 */
function FactGrid({ facts }: { facts: KnowledgeLabelledRow[] }) {
  if (facts.length === 0) return null
  return (
    <dl className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
      {facts.map((fact) => (
        <div
          key={fact.label}
          className={
            fact.emphasis
              ? 'sm:col-span-2 p-4 rounded-xl bg-sky-50/70 dark:bg-sky-950/30 border border-sky-200/80 dark:border-sky-800/60'
              : 'p-3 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)]'
          }
        >
          <dt className={`text-xs ${fact.emphasis ? 'font-bold text-sky-800 dark:text-sky-300' : 'text-[var(--text-muted)]'}`}>
            {fact.label}
          </dt>
          <dd
            className={`mt-1 leading-relaxed text-[var(--text-primary)] ${fact.emphasis ? 'text-sm font-semibold' : 'text-xs'}`}
          >
            {fact.value}
          </dd>
        </div>
      ))}
    </dl>
  )
}

/** 宏观传导关系：哪个宏观指标影响什么、往哪个方向、研究时在哪一步用 */
function MacroLinks({ title, links, onOpenItem }: { title: string; links: KnowledgeMacroLink[]; onOpenItem: OpenItem }) {
  if (links.length === 0) return null
  return (
    <section className="space-y-2.5">
      <h4 className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
        <span className="w-1.5 h-3.5 rounded-full bg-amber-500 inline-block" />
        <span>{title}</span>
      </h4>
      <div className="grid grid-cols-1 gap-2">
        {links.map((link, idx) => (
          <div
            key={`${link.indicator}-${link.affects}-${idx}`}
            className="p-3 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)] text-xs space-y-1.5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-bold text-sky-800 dark:text-sky-300">
                {link.indicator} → {link.affects}
              </span>
              <span className="px-1.5 py-0.5 rounded bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800 shrink-0">
                {link.direction}
              </span>
            </div>
            <p className="text-[var(--text-secondary)] leading-relaxed">{link.explanation}</p>
            <div className="text-[var(--text-muted)]">
              影响的是{link.affects_kind} · 用在{link.used_in}
            </div>
            {link.industries.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                <span className="text-[var(--text-muted)]">涉及行业</span>
                <RefChips items={link.industries} onOpenItem={onOpenItem} />
              </div>
            )}
          </div>
        ))}
      </div>
    </section>
  )
}

/** 技术信息：编号、存放位置、状态码，以及取数与查证指引。默认折叠，与业务内容分开。 */
function TechnicalInfo({ doc }: { doc: KnowledgeDocumentData }) {
  const [open, setOpen] = useState(false)
  if (doc.technical_info.length === 0 && doc.technical_sections.length === 0) return null
  return (
    <section className="rounded-xl border border-dashed border-[var(--border-color)] bg-[var(--bg-card)]/40">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="w-full flex items-center justify-between gap-3 px-3 py-2 text-left cursor-pointer"
      >
        <span className="text-xs text-[var(--text-muted)]">
          <span className="font-semibold text-[var(--text-secondary)]">技术信息</span>
          <span className="ml-2">
            {doc.technical_sections.length > 0 ? '编号、存放位置、取数与查证指引' : '编号、存放位置'}
            ——读内容用不到，排查问题时再看
          </span>
        </span>
        <span className="text-[var(--text-muted)] shrink-0">
          {open ? <ChevronUpIcon className="w-3.5 h-3.5" /> : <ChevronDownIcon className="w-3.5 h-3.5" />}
        </span>
      </button>
      {open && (
        <div className="px-3 pb-3 space-y-3 border-t border-dashed border-[var(--border-color)]">
          <dl className="pt-2.5 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-xs">
            {doc.technical_info.map((row, idx) => (
              <React.Fragment key={`${row.label}-${idx}`}>
                <dt className="text-[var(--text-muted)] whitespace-nowrap">{row.label}</dt>
                <dd className="font-mono text-[var(--text-secondary)] break-all">{row.value}</dd>
              </React.Fragment>
            ))}
          </dl>
          {doc.technical_sections.map((section) => (
            <details key={section.title} className="rounded-lg border border-[var(--border-color)] bg-[var(--surface-color)]">
              <summary className="px-3 py-2 text-xs font-semibold text-[var(--text-secondary)] cursor-pointer">
                {section.title}
              </summary>
              <div className="px-3 pb-3">
                <KnowledgeMarkdown content={section.content} />
              </div>
            </details>
          ))}
        </div>
      )}
    </section>
  )
}

/** 一个条目的阅读内容：业务内容在上，技术信息在最下方 */
function KnowledgeDetail({
  doc,
  onOpenItem,
  onJumpToHeading,
}: {
  doc: KnowledgeDocumentData
  onOpenItem: OpenItem
  onJumpToHeading: (heading: string) => void
}) {
  return (
    <div className="space-y-4">
      <header className="pb-3 border-b border-[var(--border-color)] space-y-1.5">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="px-2 py-0.5 rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 font-semibold">
            {doc.category_zh}
          </span>
          {doc.subtitle && <span className="text-[var(--text-muted)]">{doc.subtitle}</span>}
        </div>
        <h3 className="text-lg font-black text-[var(--text-primary)] leading-snug">{doc.title}</h3>
        {doc.status && (
          <p className="text-xs text-amber-800 dark:text-amber-300 leading-relaxed">资料状态：{doc.status}</p>
        )}
      </header>

      <FactGrid facts={doc.facts} />

      {doc.related.length > 0 && (
        <section className="p-3 rounded-xl bg-sky-50/50 dark:bg-sky-950/20 border border-sky-200/70 dark:border-sky-800/50 space-y-2.5">
          <div className="text-xs font-bold text-sky-800 dark:text-sky-300 flex items-center gap-1.5">
            <LayersIcon className="w-3.5 h-3.5" />
            <span>相关条目（点击查看）</span>
          </div>
          {doc.related.map((group) => (
            <div key={group.group} className="flex flex-wrap items-start gap-x-2 gap-y-1.5 text-xs">
              <span className="text-[var(--text-muted)] pt-0.5 shrink-0">{group.group}</span>
              <RefChips items={group.items} onOpenItem={onOpenItem} />
            </div>
          ))}
        </section>
      )}

      {doc.category === 'industry' && (
        <MacroLinks title="影响这个行业的宏观因素" links={doc.macro_links} onOpenItem={onOpenItem} />
      )}

      {doc.headings.length > 0 && (
        <nav className="flex flex-wrap items-center gap-1.5" aria-label="本文章节">
          <span className="text-xs text-[var(--text-muted)]">章节</span>
          {doc.headings.map((heading) => (
            <button
              key={heading}
              type="button"
              onClick={() => onJumpToHeading(heading)}
              className="text-xs px-2 py-0.5 rounded-full bg-[var(--bg-card)] border border-[var(--border-color)] hover:border-sky-400 text-[var(--text-secondary)] cursor-pointer transition-colors"
            >
              {heading}
            </button>
          ))}
        </nav>
      )}

      {doc.content && <KnowledgeMarkdown content={doc.content} onOpenItem={onOpenItem} />}

      {doc.category !== 'industry' && (
        <MacroLinks
          title={`宏观指标怎样传导到行业与估值（${doc.macro_links.length} 条）`}
          links={doc.macro_links}
          onOpenItem={onOpenItem}
        />
      )}

      <TechnicalInfo key={doc.id} doc={doc} />
    </div>
  )
}

export const KnowledgeHubModal: React.FC<KnowledgeHubModalProps> = ({ isOpen, onClose, initialTarget }) => {
  const [query, setQuery] = useState(initialTarget?.query || '')
  const [debouncedQuery, setDebouncedQuery] = useState(initialTarget?.query || '')
  const [category, setCategory] = useState(initialTarget?.category || 'ALL')
  const [selectedId, setSelectedId] = useState<string | null>(initialTarget?.itemId || null)
  const [catalog, setCatalog] = useState<KnowledgeCatalogData | null>(null)
  const [loadingCatalog, setLoadingCatalog] = useState(true)
  const [doc, setDoc] = useState<KnowledgeDocumentData | null>(null)
  const [failedId, setFailedId] = useState<string | null>(null)
  const docBodyRef = useRef<HTMLDivElement>(null)

  // 打开期间外部又指定了新的目标（例如从全局搜索点进来）：按新目标重置筛选与选中
  const [seenTarget, setSeenTarget] = useState(initialTarget)
  if (initialTarget !== seenTarget) {
    setSeenTarget(initialTarget)
    setQuery(initialTarget?.query || '')
    setDebouncedQuery(initialTarget?.query || '')
    setCategory(initialTarget?.category || 'ALL')
    if (initialTarget?.itemId) setSelectedId(initialTarget.itemId)
  }

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQuery(query), 180)
    return () => window.clearTimeout(t)
  }, [query])

  // 目录：按分类与关键词筛选；还没选中任何条目时默认打开第一条
  useEffect(() => {
    if (!isOpen) return
    const controller = new AbortController()
    void api
      .getKnowledgeCatalog({ q: debouncedQuery, category, limit: 300 }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted || !res.ok) return
        setCatalog(res.data)
        setSelectedId((current) => current ?? res.data.items[0]?.id ?? null)
      })
      .catch(() => undefined)
      .finally(() => {
        if (!controller.signal.aborted) setLoadingCatalog(false)
      })
    return () => controller.abort()
  }, [isOpen, debouncedQuery, category])

  // 选中条目的阅读内容
  useEffect(() => {
    if (!isOpen || !selectedId) return
    const controller = new AbortController()
    void api
      .getKnowledgeDocument(selectedId, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        if (res.ok) {
          setDoc(res.data)
          setFailedId(null)
          docBodyRef.current?.scrollTo({ top: 0 })
        } else {
          setFailedId(selectedId)
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailedId(selectedId)
      })
    return () => controller.abort()
  }, [isOpen, selectedId])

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
  const categories = catalog?.categories || []
  const businessCategories = categories.filter((c) => !c.technical)
  const technicalCategories = categories.filter((c) => c.technical)
  const failed = selectedId !== null && failedId === selectedId
  const shownDoc = doc && doc.id === selectedId ? doc : null

  const jumpToHeading = (heading: string) => {
    docBodyRef.current
      ?.querySelector(`[data-k-heading="${CSS.escape(heading)}"]`)
      ?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  const categoryChip = (cat: (typeof categories)[number]) => {
    const active = category.toLowerCase() === cat.key.toLowerCase()
    return (
      <button
        key={cat.key}
        type="button"
        onClick={() => setCategory(cat.key)}
        title={cat.technical ? '写给数据维护用的技术资料，不在“全部”里' : undefined}
        className={`px-2.5 py-1 rounded-lg text-xs font-semibold cursor-pointer transition-all border flex items-center gap-1.5 ${
          active
            ? 'bg-sky-600 text-white border-sky-600 shadow-2xs'
            : cat.technical
              ? 'bg-transparent text-[var(--text-muted)] border-dashed border-[var(--border-color)] hover:border-sky-400'
              : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)] hover:border-sky-400'
        }`}
      >
        <span>{cat.label}</span>
        <span
          className={`tabular-nums text-xs px-1 rounded ${
            active ? 'bg-white/20 text-white' : 'bg-slate-100 dark:bg-slate-800 text-[var(--text-muted)]'
          }`}
        >
          {cat.count}
        </span>
      </button>
    )
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-6 bg-sky-950/50 dark:bg-slate-950/75 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-6xl h-[86vh] flex flex-col bg-[var(--surface-color)] dark:bg-[#091c2d] border border-sky-300/80 dark:border-sky-700/50 rounded-2xl shadow-2xl overflow-hidden text-[var(--text-primary)]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* 标题与收录概况 */}
        <div className="px-5 py-3.5 border-b border-[var(--border-color)] bg-gradient-to-r from-sky-50/90 via-white/80 to-indigo-50/70 dark:from-slate-900/90 dark:via-[#0b1f33] dark:to-sky-950/50 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-sky-600/15 dark:bg-sky-500/20 border border-sky-300/80 dark:border-sky-600/50 flex items-center justify-center text-sky-700 dark:text-sky-300">
              <BookOpenIcon className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-black text-[var(--text-primary)]">研究知识库</h2>
              <p className="text-xs text-[var(--text-muted)]">
                {summary
                  ? `研究方法 ${summary.methodology_count} 篇 · 行业 ${summary.industries_count} 个 · 商业模式 ${summary.business_models_count} 种 · 指标 ${summary.metrics_count} 项 · 宏观传导关系 ${summary.macro_transmissions_count} 条`
                  : '正在读取…'}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <kbd className="hidden sm:inline-flex text-xs px-2 py-0.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)] text-[var(--text-muted)]">
              按 Esc 关闭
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

        {/* 搜索与分类 */}
        <div className="px-5 py-2.5 border-b border-[var(--border-color)] bg-[var(--bg-card)]/60 flex flex-col gap-2.5">
          <div className="flex items-center gap-2 bg-[var(--surface-color)] border border-[var(--border-color)] rounded-xl px-3 py-2 focus-within:border-sky-500">
            <SearchIcon className="w-4 h-4 text-sky-600 dark:text-sky-400 shrink-0" />
            <input
              autoFocus
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜行业、商业模式、指标或研究方法，例如：半导体、净息差、自由现金流、订阅"
              className="flex-1 bg-transparent border-0 outline-none text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery('')}
                className="text-xs px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                清除
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {businessCategories.map(categoryChip)}
            {technicalCategories.length > 0 && (
              <span className="mx-1 h-4 border-l border-[var(--border-color)]" aria-hidden="true" />
            )}
            {technicalCategories.map(categoryChip)}
          </div>
        </div>

        {/* 左：条目列表；右：阅读内容 */}
        <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12">
          <div className="lg:col-span-5 border-b lg:border-b-0 lg:border-r border-[var(--border-color)] overflow-y-auto p-3 space-y-1.5 max-h-[34vh] lg:max-h-none">
            {loadingCatalog && !catalog ? (
              <div className="p-6 text-center text-xs text-[var(--text-muted)]">正在读取知识库…</div>
            ) : items.length === 0 ? (
              <div className="p-6 text-center text-xs text-[var(--text-muted)]">
                {query ? `没有找到与“${query}”相关的条目` : '这个分类下暂时没有条目'}
              </div>
            ) : (
              items.map((item) => {
                const isSelected = selectedId === item.id
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    aria-current={isSelected ? 'true' : undefined}
                    className={`w-full text-left p-3 rounded-xl border transition-all cursor-pointer ${
                      isSelected
                        ? 'bg-sky-500/12 border-sky-500 shadow-2xs'
                        : 'bg-[var(--bg-card)]/70 border-[var(--border-color)] hover:border-sky-300 dark:hover:border-sky-700'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-[var(--text-primary)] truncate">{item.title}</span>
                      <span className="text-xs px-1.5 rounded bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 shrink-0">
                        {item.category_zh}
                      </span>
                    </div>
                    {item.subtitle && (
                      <div className="text-xs text-sky-800/80 dark:text-sky-300/80 truncate mt-0.5">{item.subtitle}</div>
                    )}
                    {item.summary && (
                      <p className="text-xs text-[var(--text-muted)] line-clamp-2 mt-1 leading-relaxed">{item.summary}</p>
                    )}
                  </button>
                )
              })
            )}
          </div>

          <div ref={docBodyRef} className="lg:col-span-7 overflow-y-auto p-5">
            {failed ? (
              <div className="p-4 rounded-xl bg-rose-50 dark:bg-rose-950/30 border border-rose-200 dark:border-rose-800 text-xs text-rose-700 dark:text-rose-300">
                这个条目的内容没有读出来，请稍后再试
              </div>
            ) : shownDoc ? (
              <KnowledgeDetail doc={shownDoc} onOpenItem={setSelectedId} onJumpToHeading={jumpToHeading} />
            ) : (
              <div className="py-12 text-center text-xs text-[var(--text-muted)]">
                {selectedId ? '正在读取内容…' : '从左侧选一个条目查看'}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

export default KnowledgeHubModal
