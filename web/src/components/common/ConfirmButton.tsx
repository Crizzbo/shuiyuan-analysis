import React, { useEffect, useState } from 'react'

// 不可撤销操作（移出自选、平仓、删除记录）的二次确认按钮：第一次点击只变为“确认”状态，再点一次才执行；
// 4 秒内不确认、鼠标移开或失去焦点即复原。不用浏览器原生 confirm 弹窗（会阻塞整个页面）。
const ARM_TIMEOUT_MS = 4000

const ARMED_CLASS =
  'px-1.5 py-0.5 rounded text-[10px] font-sans font-semibold bg-rose-600 text-white border border-rose-600 cursor-pointer'

interface ConfirmButtonProps {
  label: React.ReactNode
  confirmLabel: string
  title: string
  onConfirm: () => void
  className?: string
}

export function ConfirmButton({ label, confirmLabel, title, onConfirm, className = '' }: ConfirmButtonProps) {
  const [armed, setArmed] = useState(false)

  useEffect(() => {
    if (!armed) return
    const timer = window.setTimeout(() => setArmed(false), ARM_TIMEOUT_MS)
    return () => window.clearTimeout(timer)
  }, [armed])

  return (
    <button
      type="button"
      data-confirm-state={armed ? 'armed' : 'idle'}
      title={armed ? `再点一次${confirmLabel}` : `${title}（需再点一次确认）`}
      onClick={(e) => {
        e.stopPropagation()
        if (armed) {
          setArmed(false)
          onConfirm()
        } else {
          setArmed(true)
        }
      }}
      onMouseLeave={() => setArmed(false)}
      onBlur={() => setArmed(false)}
      className={armed ? ARMED_CLASS : className}
    >
      {armed ? confirmLabel : label}
    </button>
  )
}
