import type { DimensionAuditSummary } from '../../types/api'
import { AUDIT_DIM_KEYS, AUDIT_DIM_META } from './auditMeta'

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
          <h2 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
            <span>六大数据维度质检矩阵</span>
            <span className="text-xs text-slate-400 font-normal">（点击任意卡片下钻过滤对应规则与错漏清单）</span>
          </h2>
        </div>
        {selectedDimension !== 'ALL' && (
          <button
            type="button"
            onClick={() => onSelectDimension('ALL')}
            className="text-xs text-sky-600 hover:text-sky-800 font-semibold hover:underline cursor-pointer"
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
              className={`text-left rounded-2xl p-4 border transition-all cursor-pointer shadow-xs hover:shadow-md ${
                isSelected
                  ? 'border-sky-500 ring-2 ring-sky-500/20 bg-sky-50/40'
                  : 'border-slate-200/80 bg-white hover:border-slate-300'
              }`}
            >
              <div className="flex items-center justify-between pb-2.5 border-b border-slate-100">
                <div className="flex items-center gap-2">
                  <span className="text-lg">{meta.icon}</span>
                  <div>
                    <div className="text-xs font-bold text-slate-900">{meta.label}</div>
                    <div className="text-[10px] text-slate-400 font-mono">ID: {k}</div>
                  </div>
                </div>
                <div className="text-right">
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded-full font-bold font-mono ${
                      (d?.health_score ?? 100) >= 90
                        ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                        : 'bg-amber-50 text-amber-700 border border-amber-200'
                    }`}
                  >
                    {d?.health_score ?? 100} 分
                  </span>
                </div>
              </div>

              <p className="text-[11px] text-slate-500 mt-2 line-clamp-1">{meta.desc}</p>

              <div className="grid grid-cols-3 gap-2 mt-3 pt-2 border-t border-slate-50 text-center font-mono">
                <div className="bg-slate-50/80 rounded-lg p-1.5">
                  <div className="text-[9px] text-slate-400">核验记录</div>
                  <div className="text-xs font-bold text-slate-800 mt-0.5">
                    {d?.total_records ?? 0}
                  </div>
                </div>
                <div className="bg-slate-50/80 rounded-lg p-1.5">
                  <div className="text-[9px] text-slate-400">错乱/异常</div>
                  <div
                    className={`text-xs font-bold mt-0.5 ${
                      (d?.corrupt_count ?? 0) > 0 ? 'text-rose-600' : 'text-emerald-600'
                    }`}
                  >
                    {d?.corrupt_count ?? 0} 项
                  </div>
                </div>
                <div className="bg-slate-50/80 rounded-lg p-1.5">
                  <div className="text-[9px] text-slate-400">不全/待补</div>
                  <div
                    className={`text-xs font-bold mt-0.5 ${
                      (d?.incomplete_count ?? 0) > 0 ? 'text-amber-600' : 'text-slate-700'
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
