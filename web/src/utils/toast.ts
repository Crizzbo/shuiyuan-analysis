export interface ToastMessage {
  id: string
  type: 'success' | 'warning' | 'error' | 'info'
  title: string
  message: string
  duration?: number
}

type ToastListener = (toast: ToastMessage) => void
const listeners = new Set<ToastListener>()

export function showToast(toast: Omit<ToastMessage, 'id'>): void {
  const item: ToastMessage = {
    ...toast,
    id: `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
  }
  listeners.forEach((fn) => fn(item))
}

export function subscribeToast(listener: ToastListener): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function getErrorMessage(err: unknown, fallback = '网络连接或服务异常'): string {
  if (err instanceof Error && err.message) return err.message
  if (typeof err === 'string' && err) return err
  return fallback
}
