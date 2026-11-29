import type { DimensionAuditSummary } from '../../types/api'
import {
  DatabaseIcon,
  GlobeIcon,
  LayersIcon,
  ShieldCheckIcon,
  TrendUpIcon,
  ZapIcon,
} from '../common'
import { AUDIT_DIM_KEYS, AUDIT_DIM_META, type AuditDimIconKey } from './auditMeta'

function renderDimIcon(key: AuditDimIconKey) {
  switch (key) {
    case 'zap':
      return <ZapIcon className="w-4 h-4" />
    case 'trend':
      return <TrendUpIcon className="w-4 h-4" />
    case 'database':
      return <DatabaseIcon className="w-4 h-4" />
    case 'globe':
      return <GlobeIcon className="w-4 h-4" />
    case 'shield':
      return <ShieldCheckIcon className="w-4 h-4" />
    case 'layers':
      return <LayersIcon className="w-4 h-4" />
  }
}

interface AuditDimensionsGridProps {
  dimensions: Record<string, DimensionAuditSummary>
  selectedDimension: string
  onSelectDimension: (dim: string) => void
}

export function AuditDimensionsGrid({
  dimensions,
  selectedDimension,
  onSelectDimension,
}: AuditDimensionsGridProps) {
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-bold text-[var(--text-primary)] flex flex-wrap items-center gap-1.5">
            <span>六大数据维度质检矩阵</span>
            <span className="text-xs text-[var(--text-muted)] font-normal">（点击任意卡片下钻过滤对应规则与错漏清单）</span>
          </h2>
        </div>
        {selectedDimension !== 'ALL' && (
          <button
            type="button"
            onClick={() => onSelectDimension('ALL')}
            className="text-xs text-sky-600 dark:text-sky-400 hover:text-sky-800 dark:hover:text-sky-200 font-semibold hover:underline cursor-pointer"
          >
            重置显示全部维度
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
        {AUDIT_DIM_KEYS.map((k) => {
          const d = dimensions[k]
          const meta = AUDIT_DIM_META[k]
          const isSelected = selectedDimension === k

          return (
            <button
              key={k}
              type="button"
              onClick={() => onSelectDimension(isSelected ? 'ALL' : k)}
              className={`ice-block text-left rounded-2xl p-4 transition-all cursor-pointer ${
                isSelected
                  ? 'border-sky-500 ring-2 ring-sky-500/25 bg-sky-50/50 dark:bg-sky-950/40'
                  : 'hover:border-sky-400/60 dark:hover:border-sky-500/50'
              }`}
            >
              <div className="flex items-center justify-between pb-2.5 border-b border-[var(--border-color)]/70">
                <div className="flex items-center gap-2.5">
                  <span className={`p-2 rounded-xl border ${meta.badgeCls}`}>
                    {renderDimIcon(meta.iconKey)}
                  </span>
                  <div>
                    <div className="text-xs font-bold text-[var(--text-primary)]">{meta.label}</div>
                    <div className="text-[10px] text-[var(--text-muted)] font-mono">ID: {k}</div>
                  </div>
                </div>
                <div className="text-right">
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded-full font-bold font-mono border ${
                      d?.health_score == null
                        ? 'bg-slate-100 dark:bg-slate-900/50 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                        : d.health_score >= 90
                        ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                        : 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                    }`}
                  >
                    {d?.health_score != null ? `${d.health_score} 分` : '—'}
                  </span>
                </div>
              </div>

              <p className="text-[11px] text-[var(--text-secondary)] mt-2 line-clamp-1">{meta.desc}</p>

              <div className="grid grid-cols-3 gap-2 mt-3 pt-2 border-t border-[var(--border-color)]/60 text-center font-mono">
                <div className="bg-[var(--surface-color)]/80 border border-[var(--border-color)]/60 rounded-lg p-1.5">
                  <div className="text-[9px] text-[var(--text-muted)]">核验记录</div>
                  <div className="text-xs font-bold text-[var(--text-primary)] mt-0.5">
                    {d?.total_records ?? 0}
                  </div>
                </div>
                <div className="bg-[var(--surface-color)]/80 border border-[var(--border-color)]/60 rounded-lg p-1.5">
                  <div className="text-[9px] text-[var(--text-muted)]">错乱/异常</div>
                  <div
                    className={`text-xs font-bold mt-0.5 ${
                      (d?.corrupt_count ?? 0) > 0 ? 'text-rose-600 dark:text-rose-400' : 'text-emerald-600 dark:text-emerald-400'
                    }`}
                  >
                    {d?.corrupt_count ?? 0} 项
                  </div>
                </div>
                <div className="bg-[var(--surface-color)]/80 border border-[var(--border-color)]/60 rounded-lg p-1.5">
                  <div className="text-[9px] text-[var(--text-muted)]">不全/待补</div>
                  <div
                    className={`text-xs font-bold mt-0.5 ${
                      (d?.incomplete_count ?? 0) > 0 ? 'text-amber-600 dark:text-amber-400' : 'text-[var(--text-secondary)]'
                    }`}
                  >
                    {d?.incomplete_count ?? 0} 项
                  </div>
                </div>
              </div>
            </button>
          )
        })}
      </div>
    </div>
  )
}
