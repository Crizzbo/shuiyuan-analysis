import React from 'react'
import type { EventItem } from '../../types/api'
import { toList, formatSourceName, formatDeviceTime, extractCanonicalTicker, isLikelyTradableTicker } from '../../utils/format'
import {
  SeverityBadge,
  VerificationBadge,
  EntityPills,
  MicroImpactBox,
  TargetIcon,
  XIcon,
} from '../common'

export interface EventDetailDrawerProps {
  activeEvent: EventItem | null
  detailLoading: boolean
  isRead?: boolean
  isIgnored?: boolean
  onToggleRead?: (eventId: string) => void
  onToggleIgnore?: (eventId: string) => void
  onClose: () => void
  onSelectTicker?: (ticker: string) => void
}

function formatRawContent(raw?: string): React.ReactNode {
  if (!raw) return null
  const clean = raw
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&#39;/g, "'")
    .replace(/&quot;/g, '"')

  const segments = clean
    .split(/<br\s*\/?>|\n|\r\n/)
    .map((s) => s.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim())
    .filter(Boolean)

  if (segments.length === 0) return null

  return (
    <div className="space-y-1.5">
      {segments.map((seg, idx) => {
        const isItem = /Item\s+\d+\.\d+/i.test(seg)
        const isFiled = /Filed:|AccNo:|Size:/i.test(seg)
        return (
          <div
            key={idx}
            className={`text-xs leading-relaxed ${
              isItem
                ? 'p-2 rounded bg-amber-500/10 border border-amber-500/20 text-amber-900 dark:text-amber-200 font-medium'
                : isFiled
                ? 'p-1.5 rounded bg-[var(--surface-color)] font-mono text-[var(--text-secondary)] text-xs'
                : 'text-[var(--text-secondary)]'
            }`}
          >
            {seg}
          </div>
        )
      })}
    </div>
  )
}

/**
 * 权威事件深度详情抽屉 (Event Detail Drawer)
 * 展示一条消息的来源、时间、核实状态与摘要
 */
export const EventDetailDrawer: React.FC<EventDetailDrawerProps> = ({
  activeEvent,
  detailLoading,
  isRead = false,
  isIgnored = false,
  onToggleRead,
  onToggleIgnore,
  onClose,
  onSelectTicker,
}) => {
  if (!activeEvent) return null
  const tradableTickers = Array.from(new Set(
    toList(activeEvent.involved_entities)
      .filter((ent) => isLikelyTradableTicker(ent))
      .map((ent) => extractCanonicalTicker(ent))
      .filter(Boolean),
  ))
  const safeExternalUrl =
    activeEvent.url && /^https?:\/\//i.test(activeEvent.url.trim()) ? activeEvent.url.trim() : null

  return (
    <div
      id="event-detail-drawer"
      className="lg:col-span-5 ice-panel rounded-2xl border-t-2 border-t-sky-500 p-5 sticky top-24 max-h-[85vh] overflow-y-auto space-y-5 shadow-md"
    >
      {/* 头部状态与关闭按钮 */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-sky-200/60 dark:border-sky-800/50">
        <div className="flex flex-wrap items-center gap-1.5">
          <SeverityBadge level={activeEvent.severity} />
          <VerificationBadge status={activeEvent.verification_status} />
          {(activeEvent.category_zh || activeEvent.category) && (
            <span className="text-xs px-2 py-0.5 rounded bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border border-indigo-200/70 dark:border-indigo-700/50 font-medium">
              {activeEvent.category_zh || activeEvent.category}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {onToggleRead && (
            <button
              type="button"
              onClick={() => onToggleRead(activeEvent.event_id)}
              className={`text-xs px-2 py-1 rounded-lg border cursor-pointer transition-all ${
                isRead
                  ? 'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-700/50'
                  : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-[var(--text-primary)]'
              }`}
            >
              {isRead ? '已读' : '标为已读'}
            </button>
          )}
          {onToggleIgnore && (
            <button
              type="button"
              onClick={() => onToggleIgnore(activeEvent.event_id)}
              className={`text-xs px-2 py-1 rounded-lg border cursor-pointer transition-all ${
                isIgnored
                  ? 'bg-slate-200 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-300 dark:border-slate-700'
                  : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-color)] hover:text-[var(--text-primary)]'
              }`}
            >
              {isIgnored ? '已忽略' : '忽略'}
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            className="text-xs text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 px-2.5 py-1 rounded-lg border border-sky-200/70 dark:border-sky-800/60 bg-white/75 dark:bg-slate-800/75 hover:bg-sky-50 cursor-pointer transition-all flex items-center gap-1"
          >
            <XIcon className="w-3 h-3" />
            <span>关闭面板</span>
          </button>
        </div>
      </div>

      {detailLoading ? (
        <div className="py-8 text-center text-xs text-[var(--text-muted)]">加载详情中...</div>
      ) : (
        <>
          <div>
            <h2 className="text-base font-bold text-[var(--text-primary)] leading-snug">
              {activeEvent.display_title || activeEvent.title}
            </h2>
            <div className="text-xs text-[var(--text-muted)] mt-2.5 flex flex-wrap items-center gap-2">
              <span className="px-2 py-0.5 rounded bg-sky-50/80 dark:bg-sky-950/60 border border-sky-200/70 dark:border-sky-800/60 font-mono text-sky-700 dark:text-sky-300 font-bold">
                {/* 日期按世界标准时间归日，与消息列表的日期分组一致；本机时间见旁边的确切时间 */}
                发布日期（UTC）: {activeEvent.published_date || activeEvent.published_at?.slice(0, 10)}
              </span>
              {activeEvent.published_time && (
                <span className="px-2 py-0.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)] font-mono text-[var(--text-secondary)] font-medium">
                  确切时间: {activeEvent.published_at_iso ? formatDeviceTime(activeEvent.published_at_iso) : `${activeEvent.published_time} UTC`}
                </span>
              )}
              {(activeEvent.source_publisher || activeEvent.source_name) && (
                <span className="px-2 py-0.5 rounded bg-[var(--bg-card)] border border-[var(--border-color)]">
                  来源：{activeEvent.source_publisher || formatSourceName(activeEvent.source_name)}
                </span>
              )}
              {activeEvent.estimated_duration && (
                <span
                  className="px-2 py-0.5 rounded bg-[var(--bg-card)] border border-dashed border-[var(--border-color)]"
                  title="按消息类型套用固定规则得出，不是来源原文里的内容，也没有经过核实"
                >
                  影响周期（按消息类型估计）: {activeEvent.estimated_duration}
                </span>
              )}
              {safeExternalUrl && (
                <a
                  href={safeExternalUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="px-2.5 py-0.5 rounded bg-sky-50 dark:bg-sky-950/60 border border-sky-200 dark:border-sky-700/60 text-sky-700 dark:text-sky-300 font-bold hover:underline inline-flex items-center gap-1"
                >
                  <span>查看官方原文</span>
                  <span>↗</span>
                </a>
              )}
            </div>
          </div>

          {activeEvent.is_quarantined_rumor && (
            <div className="bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900/50 rounded-lg p-3 text-xs text-rose-800 dark:text-rose-300 space-y-1.5">
              <div className="font-bold text-rose-700 dark:text-rose-400 flex items-center gap-1.5">
                <span>这是一条尚未核实的传闻，不进入分析</span>
              </div>
              <p className="text-xs opacity-90 leading-relaxed">
                {activeEvent.verification_note || '尚未核验'}
              </p>
            </div>
          )}

          <div className="space-y-1.5">
            <MicroImpactBox
              impact={activeEvent.micro_physical_impact || '暂无分析'}
              category={activeEvent.category_zh || activeEvent.category}
            />
          </div>

          <div className="space-y-1.5">
            <div className="text-xs font-bold text-[var(--text-primary)]">关联标的与受影响业务</div>
            <div className="flex flex-wrap items-center gap-1.5">
              <EntityPills entities={activeEvent.involved_entities} onSelectTicker={onSelectTicker} />
              {toList(activeEvent.affected_business_segments).map((seg, idx) => (
                <span
                  key={idx}
                  className="text-xs px-2.5 py-1 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700"
                >
                  {seg}
                </span>
              ))}
            </div>
          </div>

          {/* 只给能交易的股票代码放跳转按钮；美联储、证监会这类机构名不跳 */}
          {tradableTickers.length > 0 && onSelectTicker && (
            <div className="ice-block rounded-xl border-t-2 border-t-sky-500 p-4 space-y-2">
              <div className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
                <TargetIcon className="w-4 h-4 text-sky-600 dark:text-sky-400" />
                <span>深度研报联动穿透</span>
              </div>
              <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                点击关联标的，一键切换至企业深度档案、财报三表底稿与多情景 DCF 估值测算：
              </p>
              <div className="flex flex-wrap gap-2 pt-1">
                {tradableTickers.map((ticker) => (
                  <button
                    key={ticker}
                    type="button"
                    onClick={() => onSelectTicker(ticker)}
                    className="px-3.5 py-1.5 rounded-lg text-xs font-bold bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white shadow-xs flex items-center gap-1.5 cursor-pointer transition-all"
                  >
                    <span>穿透分析 {ticker}</span>
                    <span className="font-mono">→</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {activeEvent.raw_content && (
            <div className="space-y-1.5">
              <div className="text-xs font-bold text-[var(--text-primary)]">官方原始事实与披露项明细</div>
              <div className="bg-[var(--bg-card)] border border-[var(--border-color)] rounded-lg p-3 max-h-56 overflow-y-auto leading-relaxed">
                {formatRawContent(activeEvent.raw_content)}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
