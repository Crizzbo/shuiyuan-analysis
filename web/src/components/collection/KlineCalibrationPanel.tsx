import type { MarketArchiveItem, MarketReconciliationMap } from '../../types/api'
import { CheckIcon, InfoCircleIcon, LightBulbIcon, ZapIcon } from '../common'

interface KlineCalibrationPanelProps {
  reconciliation: MarketReconciliationMap | null
  marketArchives: MarketArchiveItem[]
  onCalibrationAction: (action: 'BATCH_QUEUED' | 'ALIGNED' | 'RESET') => void
}

export function KlineCalibrationPanel({
  reconciliation,
  marketArchives,
  onCalibrationAction,
}: KlineCalibrationPanelProps) {
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {(['us', 'jp'] as const).map((market) => {
          const data = reconciliation?.[market]
          const fallbackUniverse = market === 'us' ? 10445 : 4447
          const metrics = [
            ['标的总数', data?.universe_count ?? fallbackUniverse],
            ['有效日线', data?.matched_count ?? 0],
            ['无成交', data?.no_trade_count ?? 0],
            ['待同步日线', data?.pending_count ?? 0],
            ['差额', data?.balance_diff ?? 0],
          ] as const

          return (
            <div key={market} className="ice-block rounded-xl p-4 shadow-2xs space-y-3">
              <div className="flex justify-between items-center pb-2 border-b border-[var(--border-color)]">
                <div className="flex items-center gap-2">
                  <span className="font-bold text-sm text-[var(--text-primary)]">
                    {market === 'us' ? '美股全市场K线时序校准' : '日股全市场K线时序校准'}
                  </span>
                  <span className="text-[10px] px-2 py-0.5 rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-sky-500/30 font-bold">
                    覆盖率 {data?.coverage_rate_pct ?? '0%'}
                  </span>
                </div>
                <span className="text-xs text-[var(--text-muted)] font-mono">
                  目标日: {data?.target_trading_day || '最新交易日'}
                </span>
              </div>

              <div className="grid grid-cols-5 gap-2 text-center">
                {metrics.map(([label, val]) => (
                  <div key={label} className="bg-[var(--surface-color)]/80 p-2 rounded-lg border border-[var(--border-color)]/70">
                    <div className="text-[10px] text-[var(--text-muted)]">{label}</div>
                    <div className="text-sm font-bold font-mono text-[var(--text-primary)] mt-0.5">
                      {typeof val === 'number' ? val.toLocaleString() : val}
                    </div>
                  </div>
                ))}
              </div>

              <div className="space-y-1.5 pt-1 border-t border-[var(--border-color)]/50">
                <div className="text-[11px] text-[var(--text-secondary)] leading-relaxed flex flex-wrap items-center justify-between gap-2">
                  <span>
                    校准结果: {data?.is_balanced !== false ? '数据匹配平衡，无未映射标的' : '存在未映射标的'} · 本地量化计算引擎
                  </span>
                  <span className={`text-[10px] font-mono inline-flex items-center gap-1 ${
                    data?.is_balanced !== false ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'
                  }`}>
                    {data?.is_balanced !== false ? (
                      <>
                        <CheckIcon className="w-3 h-3" />
                        <span>平账检验: 差额为0 (完全平账)</span>
                      </>
                    ) : (
                      <>
                        <InfoCircleIcon className="w-3 h-3" />
                        <span>平账检验: 存在差额</span>
                      </>
                    )}
                  </span>
                </div>
                <p className="text-[10px] text-[var(--text-secondary)] leading-relaxed bg-[var(--surface-color)]/70 p-2 rounded-lg border border-[var(--border-color)]/60 flex items-start gap-1.5">
                  <LightBulbIcon className="w-3.5 h-3.5 text-amber-500 shrink-0 mt-0.5" />
                  <span>
                    <strong>时序数据维度说明</strong>：此面板校验的是全量标的在目标交易日（{data?.target_trading_day || '最新交易日'}）的历史 250 日 OHLCV（开/高/低/收/量）日线时序落盘情况，由盘前/盘后定时调度任务（US_DAILY / JP_DAILY）增量归档；与「批量行情同步工作台」的最新现价快照（Quotes）相互独立。
                  </span>
                </p>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border-color)]/60">
                  <div className="text-[11px] text-[var(--text-muted)] font-medium">前台业务处置操作:</div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onCalibrationAction('BATCH_QUEUED')}
                      className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white shadow-2xs cursor-pointer transition-all flex items-center gap-1"
                    >
                      <ZapIcon className="w-3 h-3" />
                      <span>一键将 {(data?.pending_count ?? 0).toLocaleString()} 待同步标的移入补数流水线</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onCalibrationAction('ALIGNED')}
                      className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 border border-emerald-200 dark:border-emerald-500/35 cursor-pointer transition-all"
                    >
                      标记当前平账
                    </button>
                    <button
                      type="button"
                      onClick={() => onCalibrationAction('RESET')}
                      className="px-2 py-1 text-[11px] text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg cursor-pointer transition-all"
                    >
                      重置状态
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )
        })}
      </div>

      <div className="space-y-2">
        <div className="text-xs font-bold text-[var(--text-primary)]">最近归档日线样本 (前 20 条):</div>
        <div className="max-h-56 overflow-y-auto rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)] p-2 divide-y divide-[var(--border-color)]/50 font-mono text-xs">
          {marketArchives.slice(0, 20).map((arch) => (
            <div key={`${arch.market}-${arch.symbol}`} className="py-1.5 px-2 flex items-center justify-between">
              <span className="font-bold text-[var(--text-primary)]">{arch.symbol}</span>
              <span className="text-[var(--text-secondary)]">{arch.market} · {arch.count} 条日线 · 最新 {arch.last_date}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
