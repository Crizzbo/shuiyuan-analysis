import { useState, useEffect } from 'react'
import { subscribeToast, type ToastMessage } from '../utils/toast'
import { CheckIcon, XIcon, InfoCircleIcon } from './common/Icons'

export function ToastContainer() {
  const [toasts, setToasts] = useState<ToastMessage[]>([])

  useEffect(() => {
    return subscribeToast((toast) => {
      setToasts((prev) => [...prev, toast])
      const duration = toast.duration ?? 4000
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== toast.id))
      }, duration)
    })
  }, [])

  if (toasts.length === 0) return null

  return (
    <div className="fixed bottom-6 right-6 z-50 flex flex-col gap-2 max-w-md w-full pointer-events-none">
      {toasts.map((t) => (
        <div
          key={t.id}
          className={`pointer-events-auto rounded-xl p-3.5 border backdrop-blur-md shadow-xl flex items-start gap-3 transition-all ${
            t.type === 'success'
              ? 'bg-[#07261f]/95 border-emerald-500/70 text-emerald-50'
              : t.type === 'error'
              ? 'bg-[#2c0d13]/95 border-rose-500/75 text-rose-50'
              : t.type === 'warning'
              ? 'bg-[#2a1d06]/95 border-amber-500/75 text-amber-50'
              : 'bg-[#072038]/95 border-sky-400/70 text-sky-50'
          }`}
        >
          <div className="mt-0.5 shrink-0">
            {t.type === 'success' && <CheckIcon className="w-4 h-4 text-emerald-400" />}
            {t.type === 'error' && <XIcon className="w-4 h-4 text-rose-400" />}
            {t.type === 'warning' && <InfoCircleIcon className="w-4 h-4 text-amber-400" />}
            {t.type === 'info' && <InfoCircleIcon className="w-4 h-4 text-sky-400" />}
          </div>
          <div className="flex-1 min-w-0">
            <div className="font-semibold text-sm">{t.title}</div>
            <div className="text-xs opacity-90 mt-0.5 leading-relaxed break-words">{t.message}</div>
          </div>
          <button
            type="button"
            onClick={() => setToasts((prev) => prev.filter((item) => item.id !== t.id))}
            className="text-xs opacity-60 hover:opacity-100 p-1 cursor-pointer"
            aria-label="关闭通知"
          >
            <XIcon className="w-3.5 h-3.5" />
          </button>
        </div>
      ))}
    </div>
  )
}
