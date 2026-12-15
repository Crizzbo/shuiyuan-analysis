/** 读取失败提示：读取出错时显示原因和重试按钮，不把空数据当成“没有记录”或“0” */
export interface LoadErrorNoticeProps {
  /** 读取失败的原因；为空时不显示 */
  message: string | null
  /** 页面上是否还留着上次读到的内容 */
  hasStaleData?: boolean
  /** 读的是什么，例如“事件列表” */
  subject?: string
  onRetry?: () => void
  className?: string
}

export function LoadErrorNotice({ message, hasStaleData = false, subject, onRetry, className = '' }: LoadErrorNoticeProps) {
  if (!message) return null
  const what = subject ? `${subject}读取失败` : '读取失败'
  const tail = hasStaleData ? '下面显示的是上次读到的内容。' : '下面暂时没有可显示的内容，这不代表没有数据。'
  return (
    <div
      role="alert"
      className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300/70 dark:border-amber-500/40 bg-amber-50 dark:bg-amber-950/40 px-3 py-2 text-xs text-amber-900 dark:text-amber-200 ${className}`}
    >
      <span>
        {what}：{message}。{tail}
      </span>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="shrink-0 rounded-lg border border-amber-400/70 dark:border-amber-500/50 px-2.5 py-1 font-semibold hover:bg-amber-100 dark:hover:bg-amber-900/50 cursor-pointer"
        >
          重试
        </button>
      )}
    </div>
  )
}
