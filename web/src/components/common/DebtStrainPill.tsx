import type { DebtStrain } from '../../utils/valuationIndex'

/** 偿债吃紧标签：合理价照常显示，但不按便宜看待；不吃紧时不渲染 */
export function DebtStrainPill({ strain, className = '' }: { strain?: DebtStrain | null; className?: string }) {
  if (!strain) return null
  return (
    <span
      title={strain.note_zh}
      className={`px-1.5 py-0.2 rounded border font-semibold bg-orange-50 dark:bg-orange-950/60 text-orange-800 dark:text-orange-300 border-orange-300 dark:border-orange-800 ${className}`}
    >
      {strain.label_zh}
    </span>
  )
}
