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
      <div className="rounded-xl border border-emerald-200/80 dark:border-emerald-500/30 bg-emerald-50/60 dark:bg-emerald-950/25 px-3.5 py-2.5 text-[11px] text-[var(--text-secondary)] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <CheckIcon className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
          <span>
            <strong>全自动日线同步已接管（无需手工操作）</strong>：系统启动与每日闭市后自动优先拉取美日核心投研池及基准指数 250 日 OHLCV，并在“计算分析”与悬停浮窗读取时直接启用本地最新曲线。
          </span>
        </div>
        <button
          type="button"
          onClick={() => onCalibrationAction('BATCH_QUEUED')}
          className="px-2.5 py-1 text-[11px] font-semibold rounded-lg bg-sky-600 hover:bg-sky-500 text-white shadow-2xs cursor-pointer transition-all inline-flex items-center gap-1 shrink-0"
        >
          <ZapIcon className="w-3 h-3" />
          <span>立即后台增量补偿 (US+JP)</span>
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {(['us', 'jp'] as const).map((market) => {
          const data = reconciliation?.[market]
          const fallbackUniverse = market === 'us' ? 10445 : 4447
          const corePct = data?.core_coverage_rate_pct ?? data?.coverage_rate_pct ?? 0
          const coreTotal = data?.core_universe_count ?? 0
          const coreMatched = data?.core_matched_count ?? 0
          const totalArchived = (data?.matched_count ?? 0) + (data?.no_trade_count ?? 0)
          const metrics = [
            ['核心池总数', coreTotal],
            ['核心已最新', coreMatched],
            ['全盘目标日归档', totalArchived],
            ['全市场索引', data?.universe_count ?? fallbackUniverse],
            ['平账差额', data?.balance_diff ?? 0],
          ] as const

          return (
            <div key={market} className="ice-block rounded-xl p-4 shadow-2xs space-y-3">
              <div className="flex justify-between items-center pb-2 border-b border-[var(--border-color)]">
                <div className="flex items-center gap-2">
                  <span className="font-bold text-sm text-[var(--text-primary)]">
                    {market === 'us' ? '美股日线时序自动保鲜' : '日股日线时序自动保鲜'}
                  </span>
                  <span className={`text-[10px] px-2 py-0.5 rounded border font-bold ${
                    corePct >= 80
                      ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200/70 dark:border-emerald-500/30'
                      : 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border-sky-200/70 dark:border-sky-500/30'
                  }`}>
                    核心覆盖 {corePct}%
                  </span>
                </div>
                <span className="text-xs text-[var(--text-muted)] font-mono">
                  目标日: {data?.target_trading_day || '最新交易日'}
                </span>
              </div>

              <div className="grid grid-cols-5 gap-2 text-center">
                {metrics.map(([label, val]) => (
                  <div key={label} className="bg-[var(--surface-color)]/80 p-2 rounded-lg border border-[var(--border-color)]/70">
                    <div className="text-[10px] text-[var(--text-muted)] truncate">{label}</div>
                    <div className="text-sm font-bold font-mono text-[var(--text-primary)] mt-0.5">
                      {typeof val === 'number' ? val.toLocaleString() : val}
                    </div>
                  </div>
                ))}
              </div>

              <div className="space-y-1.5 pt-1 border-t border-[var(--border-color)]/50">
                <div className="text-[11px] text-[var(--text-secondary)] leading-relaxed flex flex-wrap items-center justify-between gap-2">
                  <span>
                    状态: {data?.is_balanced !== false ? '自动队列运行正常 · 优先覆盖重仓与指数' : '存在未映射标的'} · 全盘覆盖 {(data?.coverage_rate_pct ?? 0)}%
                  </span>
                  <span className={`text-[10px] font-mono inline-flex items-center gap-1 ${
                    data?.is_balanced !== false ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'
                  }`}>
                    {data?.is_balanced !== false ? (
                      <>
                        <CheckIcon className="w-3 h-3" />
                        <span>平账检验: 差额为0</span>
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
                    <strong>全自动策略说明</strong>：调度器已解除“早间90分钟窗口”限制并关闭无效空代码重抓，服务运行期间自动优先补齐目标日（{data?.target_trading_day || '最新交易日'}）核心观察标的，其余全市场万家标的在后台按批次渐进扩充。
                  </span>
                </p>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border-color)]/60">
                  <div className="text-[11px] text-[var(--text-muted)] font-medium">可选校准操作:</div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onCalibrationAction('ALIGNED')}
                      className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 border border-emerald-200 dark:border-emerald-500/35 cursor-pointer transition-all"
                    >
                      确认平账状态
                    </button>
                    <button
                      type="button"
                      onClick={() => onCalibrationAction('RESET')}
                      className="px-2 py-1 text-[11px] text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg cursor-pointer transition-all"
                    >
                      重新扫描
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
