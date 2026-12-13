import { type ValuationIndexFields, valuationIndexNote, valuationIndexState } from '../../utils/valuationIndex'

/** 估值待重算 / 财报未核实 标签；状态正常时不渲染 */
export function ValuationIndexPill({ item, className = '' }: { item: ValuationIndexFields; className?: string }) {
  const state = valuationIndexState(item)
  if (state === 'OK') return null
  const [text, title] =
    state === 'STALE'
      ? ['估值待重算', '该估值按旧规则算出，暂不显示；收盘后流水线会按当前规则重算']
      : ['财报未核实', `三表为人工整理资料，未经官方来源核实，估值仅供参考 · ${valuationIndexNote(item)}`]
  return (
    <span
      title={title}
      className={`px-1.5 py-0.2 rounded border font-semibold bg-slate-50 dark:bg-slate-800/70 text-[var(--text-muted)] border-[var(--border-color)] ${className}`}
    >
      {text}
    </span>
  )
}
