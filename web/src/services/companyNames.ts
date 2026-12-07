import { useEffect, useSyncExternalStore } from 'react'
import { api } from './api'
import type { CompanyNameIndex } from '../types/api'
import { setEntityTickerAliases } from '../utils/format'

// 公司名统一来自后端名称表（config/company_names.json，接口 /api/companies/names），前端不另写名字。
// 全页共用一份：首次使用时拉取一次，拉到后通知所有订阅的组件重新渲染。
let index: CompanyNameIndex = { names: {}, aliases: {} }
let loading: Promise<void> | null = null
const listeners = new Set<() => void>()

export function loadCompanyNames(): Promise<void> {
  if (!loading) {
    loading = api
      .getCompanyNames()
      .then((res) => {
        if (!res.ok || !res.data?.names) {
          loading = null // 失败不缓存，下次使用时重试
          return
        }
        index = res.data
        setEntityTickerAliases(res.data.aliases)
        listeners.forEach((notify) => notify())
      })
      .catch(() => {
        loading = null
      })
  }
  return loading
}

function subscribe(notify: () => void): () => void {
  listeners.add(notify)
  return () => listeners.delete(notify)
}

/** 名称索引；未拉到前 names / aliases 为空，调用方应退回显示代码。 */
export function useCompanyNames(): CompanyNameIndex {
  const snapshot = useSyncExternalStore(subscribe, () => index)
  useEffect(() => {
    void loadCompanyNames()
  }, [])
  return snapshot
}
