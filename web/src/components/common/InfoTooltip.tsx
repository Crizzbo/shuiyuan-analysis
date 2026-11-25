import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { InfoCircleIcon } from './Icons'

const TOOLTIP_OPEN_EVENT = 'shuiyuan:info-tooltip-open'

export interface InfoTooltipProps {
  title: string
  children: ReactNode
  size?: 'sm' | 'md'
  tone?: 'slate' | 'ice' | 'rose'
  panelClassName?: string
  preferredAlign?: 'auto' | 'left' | 'right' | 'center'
}

const TONE_CLASSES: Record<'slate' | 'ice' | 'rose', { active: string; idle: string }> = {
  slate: {
    active: 'bg-slate-700 dark:bg-sky-600 text-white shadow-sm border-slate-700 dark:border-sky-500',
    idle: 'bg-[var(--surface-color)] hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-muted)] hover:text-slate-800 dark:hover:text-sky-200 border border-[var(--border-color)]',
  },
  ice: {
    active: 'bg-sky-600 text-white shadow-sm border-sky-600',
    idle: 'bg-[var(--surface-color)] hover:bg-sky-50 dark:hover:bg-slate-800 text-[var(--text-muted)] hover:text-sky-700 dark:hover:text-sky-300 border border-[var(--border-color)] hover:border-sky-300 dark:hover:border-sky-700',
  },
  rose: {
    active: 'bg-rose-500 text-white shadow-sm border-rose-500',
    idle: 'bg-[var(--surface-color)] hover:bg-rose-50 dark:hover:bg-rose-950/60 text-[var(--text-muted)] hover:text-rose-500 border border-[var(--border-color)]',
  },
}

/**
 * 统一自适应感叹号帮助浮层 (Portal InfoTooltip)
 * 通过 document.body Portal + fixed 视口碰撞计算渲染，
 * 彻底规避卡片 overflow-hidden、backdrop-filter 层叠上下文及边缘裁切问题。
 */
export function InfoTooltip({
  title,
  children,
  size = 'sm',
  tone = 'ice',
  panelClassName = 'w-64 p-3',
  preferredAlign = 'auto',
}: InfoTooltipProps) {
  const tooltipId = useId()
  const [hoverOpen, setHoverOpen] = useState(false)
  const [pinned, setPinned] = useState(false)
  const isOpen = hoverOpen || pinned

  const triggerWrapRef = useRef<HTMLDivElement | null>(null)
  const buttonRef = useRef<HTMLButtonElement | null>(null)
  const panelRef = useRef<HTMLDivElement | null>(null)
  const closeTimerRef = useRef<number | null>(null)

  const clearCloseTimer = useCallback(() => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current)
      closeTimerRef.current = null
    }
  }, [])

  const notifyOtherTooltips = useCallback(() => {
    window.dispatchEvent(new CustomEvent<string>(TOOLTIP_OPEN_EVENT, { detail: tooltipId }))
  }, [tooltipId])

  const openOnHover = useCallback(() => {
    clearCloseTimer()
    notifyOtherTooltips()
    setHoverOpen(true)
  }, [clearCloseTimer, notifyOtherTooltips])

  const scheduleHoverClose = useCallback(() => {
    clearCloseTimer()
    closeTimerRef.current = window.setTimeout(() => {
      setHoverOpen(false)
    }, 120)
  }, [clearCloseTimer])

  useEffect(() => {
    return () => clearCloseTimer()
  }, [clearCloseTimer])

  useEffect(() => {
    if (!isOpen) return

    const handleSiblingOpen = (event: Event) => {
      const custom = event as CustomEvent<string>
      if (custom.detail !== tooltipId) {
        clearCloseTimer()
        setHoverOpen(false)
        setPinned(false)
      }
    }

    const handlePointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null
      if (!target) return
      if (triggerWrapRef.current?.contains(target) || panelRef.current?.contains(target)) {
        return
      }
      clearCloseTimer()
      setHoverOpen(false)
      setPinned(false)
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        clearCloseTimer()
        setHoverOpen(false)
        setPinned(false)
      }
    }

    window.addEventListener(TOOLTIP_OPEN_EVENT, handleSiblingOpen)
    document.addEventListener('pointerdown', handlePointerDown, true)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      window.removeEventListener(TOOLTIP_OPEN_EVENT, handleSiblingOpen)
      document.removeEventListener('pointerdown', handlePointerDown, true)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [isOpen, tooltipId, clearCloseTimer])

  useLayoutEffect(() => {
    if (!isOpen) return

    const updatePosition = () => {
      const button = buttonRef.current
      const panel = panelRef.current
      if (!button || !panel) return

      const rect = button.getBoundingClientRect()
      const panelRect = panel.getBoundingClientRect()
      const gap = 8
      const margin = 12
      const vw = window.innerWidth
      const vh = window.innerHeight
      const pw = panelRect.width || 256
      const ph = panelRect.height || 180

      let left: number
      if (preferredAlign === 'left') {
        left = rect.left
      } else if (preferredAlign === 'right') {
        left = rect.right - pw
      } else {
        left = rect.left + rect.width / 2 - pw / 2
      }
      const maxLeft = Math.max(margin, vw - pw - margin)
      left = Math.min(Math.max(margin, left), maxLeft)

      const spaceBelow = vh - rect.bottom - gap - margin
      const spaceAbove = rect.top - gap - margin
      let top = rect.bottom + gap
      if (ph > spaceBelow && spaceAbove > spaceBelow) {
        top = rect.top - ph - gap
      }
      const maxTop = Math.max(margin, vh - ph - margin)
      top = Math.min(Math.max(margin, top), maxTop)

      panel.style.left = `${Math.round(left)}px`
      panel.style.top = `${Math.round(top)}px`
      panel.style.visibility = 'visible'
    }

    updatePosition()
    window.addEventListener('scroll', updatePosition, true)
    window.addEventListener('resize', updatePosition)
    return () => {
      window.removeEventListener('scroll', updatePosition, true)
      window.removeEventListener('resize', updatePosition)
    }
  }, [isOpen, preferredAlign])

  const toneCls = TONE_CLASSES[tone]
  const btnSizeCls = size === 'md' ? 'w-4 h-4' : 'w-3.5 h-3.5'
  const iconSizeCls = size === 'md' ? 'w-3 h-3' : 'w-2.5 h-2.5'

  return (
    <div
      ref={triggerWrapRef}
      className="relative inline-flex items-center shrink-0"
      onMouseEnter={openOnHover}
      onMouseLeave={scheduleHoverClose}
    >
      <button
        ref={buttonRef}
        type="button"
        tabIndex={0}
        title={title}
        aria-label={title}
        aria-expanded={isOpen}
        onClick={(e) => {
          e.stopPropagation()
          clearCloseTimer()
          if (pinned) {
            setPinned(false)
            setHoverOpen(false)
          } else {
            notifyOtherTooltips()
            setPinned(true)
          }
        }}
        className={`${btnSizeCls} rounded-full flex items-center justify-center transition-all cursor-pointer focus:outline-none focus:ring-1 focus:ring-slate-400 ${
          isOpen ? toneCls.active : toneCls.idle
        }`}
      >
        <InfoCircleIcon className={iconSizeCls} />
      </button>

      {isOpen &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            ref={panelRef}
            role="tooltip"
            style={{ position: 'fixed', top: '-9999px', left: '-9999px', visibility: 'hidden', zIndex: 9999 }}
            className={`max-w-[calc(100vw-24px)] max-h-[calc(100vh-24px)] overflow-y-auto rounded-xl bg-[var(--surface-color)] border border-[var(--border-color)] shadow-2xl pointer-events-auto text-left ${panelClassName}`}
            onMouseEnter={openOnHover}
            onMouseLeave={scheduleHoverClose}
            onClick={(e) => e.stopPropagation()}
          >
            {children}
          </div>,
          document.body
        )}
    </div>
  )
}
