import { useState, type FormEvent } from 'react'
import { api } from '../../services/api'
import { getErrorMessage, showToast } from '../../utils/toast'
import { fmtStatementValue } from './statementUtils'
import { formatNumber } from '../../utils/format'

interface DcfManualCalculatorFormProps {
  market: string
  sym: string
}

export function DcfManualCalculatorForm({ market, sym }: DcfManualCalculatorFormProps) {
  const [manualFcf, setManualFcf] = useState<string>('')
  const [manualCash, setManualCash] = useState<string>('0')
  const [manualDebt, setManualDebt] = useState<string>('0')
  const [manualShares, setManualShares] = useState<string>('')
  const [manualGrowth, setManualGrowth] = useState<string>('8')
  const [manualWacc, setManualWacc] = useState<string>(market === 'JP' ? '7.5' : '9.5')
  const [manualTermG, setManualTermG] = useState<string>(market === 'JP' ? '1.5' : '2.5')
  const [manualRes, setManualRes] = useState<{
    enterprise_value: number
    equity_value: number
    value_per_share: number
  } | null>(null)
  const [manualBusy, setManualBusy] = useState(false)

  const handleRunManualFixedDcf = async (e: FormEvent) => {
    e.preventDefault()
    const cf = Number(manualFcf)
    const sh = Number(manualShares)
    if (!Number.isFinite(cf) || cf <= 0 || !Number.isFinite(sh) || sh <= 0) {
      showToast({ type: 'error', title: '手工 DCF 参数无效', message: '自由现金流 (FCF) 与稀释总股本均必须大于 0' })
      return
    }
    setManualBusy(true)
    try {
      const res = await api.calculateFinance('fixed_dcf', {
        cash_flow: cf,
        growth_rate: Number(manualGrowth) / 100,
        discount_rate: Number(manualWacc) / 100,
        terminal_growth: Number(manualTermG) / 100,
        cash: Math.max(0, Number(manualCash) || 0),
        debt: Math.max(0, Number(manualDebt) || 0),
        shares: sh,
        years: 5,
      })
      if (res.ok && res.data?.result) {
        const r = res.data.result
        setManualRes({
          enterprise_value: Number(r.enterprise_value || 0),
          equity_value: Number(r.equity_value || 0),
          value_per_share: Number(r.value_per_share || 0),
        })
      } else {
        showToast({ type: 'error', title: '手工试算失败', message: res.error?.message || '请检查参数边界' })
      }
    } catch (err) {
      showToast({ type: 'error', title: '计算请求异常', message: getErrorMessage(err) })
    } finally {
      setManualBusy(false)
    }
  }

  return (
    <form
      onSubmit={handleRunManualFixedDcf}
      className="p-3.5 rounded-xl bg-[var(--bg-card)] border border-[var(--border-color)] space-y-3"
    >
      <div className="font-bold text-[var(--text-primary)]">自定义自由现金流 5 年固定 DCF 试算 (/api/finance/calculate)</div>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <label className="flex flex-col gap-1">
          <span>基期自由现金流 FCF (同币种绝对额)</span>
          <input
            type="number"
            step="any"
            required
            value={manualFcf}
            onChange={(e) => setManualFcf(e.target.value)}
            placeholder="如 286300000000"
            className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2 py-1 text-xs"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span>总股本 (股数)</span>
          <input
            type="number"
            step="any"
            required
            value={manualShares}
            onChange={(e) => setManualShares(e.target.value)}
            placeholder="如 465000000"
            className="rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2 py-1 text-xs"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span>现金储备 / 有息负债 (逗号分隔可选)</span>
          <div className="flex gap-1">
            <input
              type="number"
              step="any"
              value={manualCash}
              onChange={(e) => setManualCash(e.target.value)}
              placeholder="现金"
              className="w-1/2 rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2 py-1 text-xs"
            />
            <input
              type="number"
              step="any"
              value={manualDebt}
              onChange={(e) => setManualDebt(e.target.value)}
              placeholder="负债"
              className="w-1/2 rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-2 py-1 text-xs"
            />
          </div>
        </label>
        <label className="flex flex-col gap-1">
          <span>年增速 / WACC / 永续 (%)</span>
          <div className="flex gap-1">
            <input
              type="number"
              step="0.5"
              value={manualGrowth}
              onChange={(e) => setManualGrowth(e.target.value)}
              className="w-1/3 rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-1.5 py-1 text-xs"
            />
            <input
              type="number"
              step="0.2"
              value={manualWacc}
              onChange={(e) => setManualWacc(e.target.value)}
              className="w-1/3 rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-1.5 py-1 text-xs"
            />
            <input
              type="number"
              step="0.2"
              value={manualTermG}
              onChange={(e) => setManualTermG(e.target.value)}
              className="w-1/3 rounded border border-[var(--border-color)] bg-[var(--surface-color)] px-1.5 py-1 text-xs"
            />
          </div>
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={manualBusy}
          className="px-3.5 py-1.5 rounded-lg bg-sky-600 text-white font-semibold cursor-pointer disabled:opacity-50"
        >
          {manualBusy ? '计算中…' : '执行开源 Fixed DCF 计算'}
        </button>
        {manualRes && (
          <div className="font-mono text-xs text-sky-700 dark:text-sky-300 font-bold">
            每股内在价值: {sym}
            {formatNumber(manualRes.value_per_share, { digits: 2 })} · 股权价值: {fmtStatementValue(manualRes.equity_value, sym)} · EV:{' '}
            {fmtStatementValue(manualRes.enterprise_value, sym)}
          </div>
        )}
      </div>
    </form>
  )
}
