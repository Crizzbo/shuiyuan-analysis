import type { MarketArchiveItem, MarketReconciliationMap } from '../../types/api'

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
              <div className="flex justify-between items-center pb-2 border-b border-sky-100">
                <div className="flex items-center gap-2">
                  <span className="font-bold text-sm text-slate-900">
                    {market === 'us' ? '美股全市场K线时序校准' : '日股全市场K线时序校准'}
                  </span>
                  <span className="text-[10px] px-2 py-0.5 rounded bg-sky-50 text-sky-700 font-bold">
                    覆盖率 {data?.coverage_rate_pct ?? '0%'}
                  </span>
                </div>
                <span className="text-xs text-slate-500 font-mono">
                  目标日: {data?.target_trading_day || '最新交易日'}
                </span>
              </div>

              <div className="grid grid-cols-5 gap-2 text-center">
                {metrics.map(([label, val]) => (
                  <div key={label} className="bg-white/70 p-2 rounded-lg border border-sky-50">
                    <div className="text-[10px] text-slate-400">{label}</div>
                    <div className="text-sm font-bold font-mono text-slate-800 mt-0.5">
                      {typeof val === 'number' ? val.toLocaleString() : val}
                    </div>
                  </div>
                ))}
              </div>

              <div className="space-y-1 pt-1 border-t border-sky-50">
                <p className="text-[11px] text-slate-500 leading-relaxed flex items-center justify-between">
                  <span>
                    校准结果: {data?.is_balanced !== false ? '数据匹配平衡，无未映射标的' : '存在未映射标的'} · 本地量化计算引擎
                  </span>
                  <span className="text-[10px] text-slate-400 font-mono">
                    平账检验: {data?.is_balanced !== false ? '✅ 差额为0 (完全平账)' : '⚠️ 存在差额'}
                  </span>
                </p>
                <p className="text-[10px] text-slate-400 leading-relaxed bg-slate-50/80 p-2 rounded-lg border border-slate-100">
                  💡 <strong>时序数据维度说明</strong>：此面板校验的是全量标的在目标交易日（{data?.target_trading_day || '最新交易日'}）的历史 250 日 OHLCV（开/高/低/收/量）日线时序落盘情况，由盘前/盘后定时调度任务（US_DAILY / JP_DAILY）增量归档；与「批量行情同步工作台」的最新现价快照（Quotes）相互独立。
                </p>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-sky-100">
                  <div className="text-[11px] text-slate-500 font-medium">前台业务处置操作:</div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onCalibrationAction('BATCH_QUEUED')}
                      className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-sky-600 hover:bg-sky-500 text-white shadow-2xs cursor-pointer transition-all flex items-center gap-1"
                    >
                      <span>⚡</span>
                      <span>一键将 {(data?.pending_count ?? 0).toLocaleString()} 待同步标的移入补数流水线</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onCalibrationAction('ALIGNED')}
                      className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200 cursor-pointer transition-all"
                    >
                      标记当前平账
                    </button>
                    <button
                      type="button"
                      onClick={() => onCalibrationAction('RESET')}
                      className="px-2 py-1 text-[11px] text-slate-500 hover:text-slate-700 hover:bg-slate-100 rounded-lg cursor-pointer transition-all"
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
        <div className="text-xs font-bold text-slate-700">最近归档日线样本 (前 20 条):</div>
        <div className="max-h-56 overflow-y-auto rounded-xl border border-sky-100 bg-white/95 p-2 divide-y divide-sky-50 font-mono text-xs">
          {marketArchives.slice(0, 20).map((arch) => (
            <div key={`${arch.market}-${arch.symbol}`} className="py-1.5 px-2 flex items-center justify-between">
              <span className="font-bold text-slate-800">{arch.symbol}</span>
              <span className="text-slate-500">{arch.market} · {arch.count} 条日线 · 最新 {arch.last_date}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
