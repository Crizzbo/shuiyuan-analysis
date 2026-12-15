import type { ReactNode } from 'react'

export interface PageHeaderProps {
  /** 页面图标（只传图标本身，尺寸与颜色由页头统一给定） */
  icon: ReactNode
  title: ReactNode
  /** 紧跟标题的小标签，例如数量、整体状态 */
  badges?: ReactNode
  /** 一句话说明，宽屏时与标题同一行，窄屏自动换行 */
  description?: ReactNode
  /** 右侧操作按钮 */
  actions?: ReactNode
  /** 页头下方的补充信息行（可选），例如合规审计的服务状态 */
  children?: ReactNode
  testId?: string
}

/**
 * 六个页面共用的一行细页头：小图标 + 标题 + 标签 + 一句说明，右侧放操作。
 * 不再用大卡片包住，页头只占一行，下方内容上移。
 */
export function PageHeader({ icon, title, badges, description, actions, children, testId = 'page-header' }: PageHeaderProps) {
  return (
    <header className="pb-3 border-b border-[var(--border-color)] space-y-2" data-testid={testId}>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 min-w-0">
          <div className="flex items-center gap-2 shrink-0">
            <span className="w-7 h-7 rounded-lg bg-sky-100/80 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-sky-500/30 flex items-center justify-center [&>svg]:w-4 [&>svg]:h-4">
              {icon}
            </span>
            <h1 className="text-lg font-bold text-[var(--text-primary)] tracking-tight whitespace-nowrap">{title}</h1>
          </div>
          {badges && <div className="flex flex-wrap items-center gap-1.5">{badges}</div>}
          {description && <p className="text-xs text-[var(--text-muted)] min-w-0">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2 min-w-0">{actions}</div>}
      </div>
      {children}
    </header>
  )
}
