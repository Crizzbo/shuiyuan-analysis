import type { DimensionAuditSummary } from '../../types/api'
import { formatNumber } from '../../utils/format'
import {
  DatabaseIcon,
  GlobeIcon,
  LayersIcon,
  ShieldCheckIcon,
  TrendUpIcon,
  ZapIcon,
} from '../common'
import {
  AUDIT_DIM_KEYS,
  AUDIT_DIM_META,
  formatAuditScore,
  issueTypeMeta,
  overallStatusMeta,
  type AuditDimIconKey,
} from './auditMeta'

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

/** 各数据分类的审计结果：分类名、检查了什么、得分与计数都取自审计结果本身 */
export function AuditDimensionsGrid({
  dimensions,
  selectedDimension,
  onSelectDimension,
}: AuditDimensionsGridProps) {
  const keys = AUDIT_DIM_KEYS.filter((k) => dimensions[k])
  return (
    <div className="space-y-3" data-testid="audit-dimensions">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-bold text-[var(--text-primary)] flex flex-wrap items-center gap-1.5">
          <span>各类数据的审计结果</span>
          <span className="text-xs text-[var(--text-muted)] font-normal">（点击卡片只看这一类的规则与问题）</span>
        </h2>
        {selectedDimension !== 'ALL' && (
          <button
            type="button"
            onClick={() => onSelectDimension('ALL')}
            className="text-xs text-sky-600 dark:text-sky-400 hover:text-sky-800 dark:hover:text-sky-200 font-semibold hover:underline cursor-pointer"
          >
            显示全部分类
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
        {keys.map((k) => {
          const d = dimensions[k]
          const meta = AUDIT_DIM_META[k]
          const isSelected = selectedDimension === k
          const status = overallStatusMeta(d.status)
          const counts = [
            { label: '查验记录', value: formatNumber(d.total_records), cls: 'text-[var(--text-primary)]' },
            {
              label: issueTypeMeta('CORRUPT').label,
              value: `${formatNumber(d.corrupt_count)} 项`,
              cls: d.corrupt_count > 0 ? 'text-rose-600 dark:text-rose-400' : 'text-[var(--text-secondary)]',
            },
            {
              label: issueTypeMeta('INCOMPLETE').label,
              value: `${formatNumber(d.incomplete_count)} 项`,
              cls: d.incomplete_count > 0 ? 'text-amber-600 dark:text-amber-400' : 'text-[var(--text-secondary)]',
            },
          ]

          return (
            <button
              key={k}
              type="button"
              data-testid="audit-dimension"
              onClick={() => onSelectDimension(isSelected ? 'ALL' : k)}
              className={`ice-block text-left rounded-2xl p-4 transition-all cursor-pointer ${
                isSelected
                  ? 'border-sky-500 ring-2 ring-sky-500/25 bg-sky-50/50 dark:bg-sky-950/40'
                  : 'hover:border-sky-400/60 dark:hover:border-sky-500/50'
              }`}
            >
              <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-[var(--border-color)]/70">
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className={`p-2 rounded-xl border ${meta.badgeCls}`}>{renderDimIcon(meta.iconKey)}</span>
                  <div className="min-w-0">
                    <div className="text-sm font-bold text-[var(--text-primary)] truncate">{d.name_zh}</div>
                    <div className="text-xs text-[var(--text-muted)]">{status.label}</div>
                  </div>
                </div>
                <span className={`shrink-0 text-xs px-2 py-0.5 rounded-full font-bold tabular-nums border ${status.cls}`}>
                  {formatAuditScore(d.health_score)}
                </span>
              </div>

              <p className="text-xs text-[var(--text-secondary)] mt-2 line-clamp-2">
                检查：{d.rules.map((rule) => rule.name_zh).join('、')}
              </p>
              <p className="text-xs text-[var(--text-muted)] mt-1">
                {d.rule_count} 条规则，通过 {d.passed_rules} 条
                {d.unchecked_rules > 0 && `，${d.unchecked_rules} 条没有数据可查`}
              </p>

              <div className="grid grid-cols-3 gap-2 mt-3 pt-2 border-t border-[var(--border-color)]/60 text-center">
                {counts.map((item) => (
                  <div
                    key={item.label}
                    className="bg-[var(--surface-color)]/80 border border-[var(--border-color)]/60 rounded-lg p-1.5"
                  >
                    <div className="text-xs text-[var(--text-muted)]">{item.label}</div>
                    <div className={`text-xs font-bold tabular-nums mt-0.5 ${item.cls}`}>{item.value}</div>
                  </div>
                ))}
              </div>
            </button>
          )
        })}
      </div>
    </div>
  )
}
