import React from 'react'

interface ErrorBoundaryProps {
  name?: string
  children: React.ReactNode
}

interface ErrorBoundaryState {
  hasError: boolean
  message: string
}

export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: ErrorBoundaryProps) {
    super(props)
    this.state = { hasError: false, message: '' }
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error?.message || '组件渲染发生未捕获异常',
    }
  }

  override render() {
    if (this.state.hasError) {
      return (
        <div className="ice-panel rounded-2xl p-6 border border-rose-300 dark:border-rose-800 bg-rose-50/70 dark:bg-rose-950/30 space-y-3 my-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-rose-800 dark:text-rose-200">
                {this.props.name ? `[${this.props.name}] 视图渲染保护触发` : '模块视图异常隔离'}
              </h3>
              <p className="text-xs text-rose-700/90 dark:text-rose-300/90 font-mono mt-1">
                {this.state.message}
              </p>
            </div>
            <button
              type="button"
              onClick={() => this.setState({ hasError: false, message: '' })}
              className="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-rose-600 hover:bg-rose-500 text-white cursor-pointer shrink-0 transition-colors"
            >
              重新渲染模块
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}

export default ErrorBoundary
