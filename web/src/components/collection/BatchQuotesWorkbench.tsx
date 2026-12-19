import type { BatchQuoteCollectedItem, BatchQuotesResponseData, StreamChunkStatusData, StreamFullUniverseData } from '../../types/api'
import { FLAT_TONE_BADGE, MISSING_VALUE, changeBadgeClass, changeDirection, formatDeviceTime, formatNumber, formatPct } from '../../utils/format'
import {
  BarChartIcon,
  CheckIcon,
  CoinsIcon,
  CpuIcon,
  GlobeIcon,
  LayersIcon,
  RocketIcon,
  ShieldCheckIcon,
  TrendUpIcon,
  ZapIcon,
} from '../common'

type PresetIconKey = 'layers' | 'zap' | 'chart' | 'shield' | 'coins'

function renderPresetIcon(key: PresetIconKey) {
  switch (key) {
    case 'layers':
      return <LayersIcon className="w-3.5 h-3.5 text-sky-500" />
    case 'zap':
      return <ZapIcon className="w-3.5 h-3.5 text-amber-500" />
    case 'chart':
      return <BarChartIcon className="w-3.5 h-3.5 text-indigo-500" />
    case 'shield':
      return <ShieldCheckIcon className="w-3.5 h-3.5 text-emerald-500" />
    case 'coins':
      return <CoinsIcon className="w-3.5 h-3.5 text-cyan-500" />
  }
}

const PRESET_POOLS: readonly { id: string; label: string; iconKey: PresetIconKey; tickers: string }[] = [
  { id: 'mag7', label: '科技七巨头', iconKey: 'layers', tickers: 'AAPL, MSFT, GOOGL, AMZN, NVDA, META, TSLA' },
  { id: 'semis', label: '全球半导体', iconKey: 'zap', tickers: 'NVDA, TSM, ASML, AVGO, AMD, QCOM, AMAT, LRCX, MU, ARM' },
  { id: 'jpx_prime', label: '东证核心龙头', iconKey: 'chart', tickers: '8035, 6857, 9984, 7203, 6501, 7974' },
  { id: 'macro', label: '大盘与避险资产', iconKey: 'shield', tickers: 'SPY, QQQ, DIA, IWM, TLT, GLD, 1306, ^N225VI' },
  { id: 'defensive', label: '高分红防御资产', iconKey: 'coins', tickers: 'SCHD, VIG, KO, PG, JNJ, XOM, CVX' },
]

interface BatchQuotesWorkbenchProps {
  usUniverseCount: number
  jpUniverseCount: number
  batchTickersInput: string
  parsedTickerCount: number
  selectedMarket: 'ALL' | 'US' | 'JP'
  runningBatchCollect: boolean
  runningFullUniverse: boolean
  batchResult: BatchQuotesResponseData | null
  filteredQuotes: BatchQuoteCollectedItem[]
  quoteFilter: 'ALL' | 'US' | 'JP' | 'UP_ONLY'
  streamStatus: StreamChunkStatusData | null
  streamResult: StreamFullUniverseData | null
  onChangeInput: (val: string) => void
  onSelectMarket: (market: 'ALL' | 'US' | 'JP') => void
  onSelectQuoteFilter: (mode: 'ALL' | 'US' | 'JP' | 'UP_ONLY') => void
  onBatchCollect: () => void
  onVerifyQuote: (item: BatchQuoteCollectedItem) => void
  onRefreshSingleQuote: (item: BatchQuoteCollectedItem) => void
  onNavigateToAnalytics?: (ticker: string) => void
}

export function BatchQuotesWorkbench({
  usUniverseCount,
  jpUniverseCount,
  batchTickersInput,
  parsedTickerCount,
  selectedMarket,
  runningBatchCollect,
  runningFullUniverse,
  batchResult,
  filteredQuotes,
  quoteFilter,
  streamStatus,
  streamResult,
  onChangeInput,
  onSelectMarket,
  onSelectQuoteFilter,
  onBatchCollect,
  onVerifyQuote,
  onRefreshSingleQuote,
  onNavigateToAnalytics,
}: BatchQuotesWorkbenchProps) {
  const totalUniverse = usUniverseCount + jpUniverseCount
  const marketLabel =
    selectedMarket === 'ALL'
      ? `美日全部 ${formatNumber(totalUniverse)} 只`
      : selectedMarket === 'US'
      ? `美股全部 ${formatNumber(usUniverseCount)} 只`
      : `日股全部 ${formatNumber(jpUniverseCount)} 只`

  return (
    <div className="space-y-4">
      {/* 预设资产池快速填充胶囊 */}
      <div className="space-y-1.5">
        <div className="text-xs text-[var(--text-muted)] font-medium">常用股票组合（点一下填入代码）：</div>
        <div className="flex flex-wrap items-center gap-2">
          {PRESET_POOLS.map((pool) => (
            <button
              key={pool.id}
              type="button"
              onClick={() => onChangeInput(pool.tickers)}
              className="px-3 py-1.5 rounded-xl text-xs font-medium bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-primary)] border border-[var(--border-color)] shadow-2xs hover:border-sky-400 transition-all cursor-pointer flex items-center gap-1.5"
            >
              {renderPresetIcon(pool.iconKey)}
              <span>{pool.label}</span>
            </button>
          ))}
          <button
            type="button"
            onClick={() => onChangeInput('')}
            className="px-2.5 py-1.5 rounded-xl text-xs font-medium text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-slate-800 transition-all cursor-pointer"
          >
            清空代码
          </button>
        </div>
      </div>

      {/* 多标的代码输入框与触发栏 */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
        <div className="md:col-span-3 space-y-1.5">
          <div className="flex flex-wrap justify-between items-center gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <label htmlFor="batch-tickers-input" className="text-[var(--text-primary)] font-bold">
                要更新的股票（留空就更新整个市场）：
              </label>
              <div className="flex items-center gap-1">
                {(['ALL', 'US', 'JP'] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => {
                      onSelectMarket(m)
                      onChangeInput('')
                    }}
                    className={`px-2 py-0.5 rounded-md text-xs font-bold cursor-pointer transition-all flex items-center gap-1 ${
                      selectedMarket === m && parsedTickerCount === 0
                        ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-2xs'
                        : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)] hover:border-sky-400'
                    }`}
                  >
                    {m === 'ALL' && (
                      <>
                        <GlobeIcon className="w-3 h-3" />
                        <span>美日全部 {formatNumber(totalUniverse)} 只</span>
                      </>
                    )}
                    {m === 'US' && <span>美股 {formatNumber(usUniverseCount)} 只</span>}
                    {m === 'JP' && <span>日股 {formatNumber(jpUniverseCount)} 只</span>}
                  </button>
                ))}
              </div>
            </div>

            {parsedTickerCount === 0 ? (
              <span className="text-xs font-mono text-sky-700 dark:text-sky-300 font-bold bg-sky-50 dark:bg-sky-950/50 px-2.5 py-0.5 rounded-full border border-sky-200 dark:border-sky-500/35">
                默认：{marketLabel}
              </span>
            ) : (
              <span className="text-xs font-mono text-sky-700 dark:text-sky-300 font-bold bg-sky-50 dark:bg-sky-950/50 px-2.5 py-0.5 rounded-full border border-sky-200 dark:border-sky-500/35">
                已输入 {parsedTickerCount} 只股票
              </span>
            )}
          </div>

          <textarea
            id="batch-tickers-input"
            rows={2}
            value={batchTickersInput}
            onChange={(e) => onChangeInput(e.target.value)}
            placeholder={`留空再点右侧按钮，会更新整个市场（${formatNumber(totalUniverse)} 只上市股票）的报价；也可以只输入几只代码，如 NVDA, AAPL, 7203, TSLA`}
            className="w-full rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)] px-3 py-2 text-xs font-mono text-[var(--text-primary)] placeholder-[var(--text-muted)] shadow-2xs focus:border-sky-500 focus:outline-hidden"
          />
        </div>

        <div>
          <button
            type="button"
            disabled={runningBatchCollect || runningFullUniverse}
            onClick={onBatchCollect}
            className={`w-full h-15 rounded-xl text-white font-bold text-xs shadow-md hover:shadow-lg transition-all cursor-pointer disabled:opacity-50 flex flex-col items-center justify-center gap-1 ${
              parsedTickerCount === 0
                ? 'bg-gradient-to-r from-sky-600 via-blue-600 to-indigo-600 hover:from-sky-500 hover:via-blue-500 hover:to-indigo-500'
                : 'bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500'
            }`}
          >
            <div className="flex items-center gap-1.5">
              {parsedTickerCount === 0 ? (
                <RocketIcon className={`w-4 h-4 ${runningBatchCollect || runningFullUniverse ? 'animate-bounce' : ''}`} />
              ) : (
                <ZapIcon className={`w-4 h-4 ${runningBatchCollect || runningFullUniverse ? 'animate-bounce' : ''}`} />
              )}
              <span className="text-sm font-black">
                {runningBatchCollect || runningFullUniverse
                  ? parsedTickerCount === 0 ? '正在分批更新全市场报价…' : `正在更新 ${parsedTickerCount} 只股票的报价…`
                  : parsedTickerCount === 0
                  ? `更新整个市场的报价（${marketLabel}）`
                  : `更新这 ${parsedTickerCount} 只股票的报价`}
              </span>
            </div>
            <span className="text-xs text-white/90 font-normal">
              {parsedTickerCount === 0
                ? '每批 50 只分批更新，每批完成就保存'
                : '只更新你输入的这些代码'}
            </span>
          </button>
        </div>
      </div>

      {/* 采集进度条 */}
      {/* 后台做完才返回结果，没有逐批进度可读：只显示“进行中”，不显示百分比 */}
      {(runningBatchCollect || runningFullUniverse) && (
        <div className="space-y-1" role="status">
          <div className="w-full bg-sky-100 dark:bg-sky-950/60 rounded-full h-2 overflow-hidden">
            <div className="bg-sky-600/70 h-2 w-full rounded-full animate-pulse" />
          </div>
          <div className="text-xs text-sky-700 dark:text-sky-300 text-right">进行中，完成后在下方显示结果</div>
        </div>
      )}

      {/* 流式分批并发采集进度卡片 */}
      <div className="ice-block rounded-2xl border border-sky-200/80 dark:border-sky-500/30 bg-gradient-to-br from-sky-50/60 via-transparent to-blue-50/40 dark:from-sky-950/35 dark:via-slate-900/40 dark:to-blue-950/30 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-color)]/70 pb-2.5">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-sky-600 to-indigo-600 flex items-center justify-center text-white shadow-xs shrink-0">
              <CpuIcon className="w-4 h-4" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-bold text-[var(--text-primary)] text-xs sm:text-sm">
                  全市场报价分批更新
                </span>
                <span className="text-xs bg-sky-100 dark:bg-sky-900/50 text-sky-800 dark:text-sky-300 font-bold px-2 py-0.5 rounded-full border border-sky-200 dark:border-sky-500/35 font-mono">
                  全量 {formatNumber(totalUniverse)} 家上市公司
                </span>
              </div>
              <p className="text-xs text-[var(--text-secondary)]">
                把全部上市公司分成每批 50 到 100 家依次更新，每批完成就保存，中途断开也能从断点接着做
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 text-xs">
            <span className="text-xs font-mono text-[var(--text-secondary)] bg-[var(--surface-color)] border border-[var(--border-color)] px-2.5 py-1 rounded-lg">
              已保存报价: <strong className="text-emerald-600 dark:text-emerald-400">{streamStatus ? formatNumber(streamStatus.total_tickers_archived) : MISSING_VALUE}</strong> 条
            </span>
            <span className="text-xs font-mono text-[var(--text-secondary)] bg-[var(--surface-color)] border border-[var(--border-color)] px-2.5 py-1 rounded-lg">
              已完成批次: <strong className="text-sky-600 dark:text-sky-400">{streamStatus ? streamStatus.completed_chunks_count : MISSING_VALUE}</strong> / {streamStatus?.total_chunks_available || MISSING_VALUE}
            </span>
          </div>
        </div>

        {streamStatus && streamStatus.total_chunks_available > 0 && (
          <div className="space-y-1">
            <div className="flex justify-between items-center text-xs font-mono text-[var(--text-muted)]">
              <span>批次进度: {streamStatus.completed_chunks_count} / {streamStatus.total_chunks_available} 批</span>
              <span>{Math.round(((streamStatus.completed_chunks_count || 0) / streamStatus.total_chunks_available) * 100)}%</span>
            </div>
            <div className="w-full bg-slate-200/70 dark:bg-slate-800 rounded-full h-2 overflow-hidden">
              <div
                className="bg-gradient-to-r from-sky-500 to-indigo-600 h-2 rounded-full transition-all duration-500"
                style={{ width: `${Math.min(100, Math.round(((streamStatus.completed_chunks_count || 0) / streamStatus.total_chunks_available) * 100))}%` }}
              />
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[var(--text-muted)]">下次从这里开始:</span>
            <span className="font-mono font-bold text-sky-700 dark:text-sky-300 bg-sky-100/80 dark:bg-sky-900/50 border border-sky-200/70 dark:border-sky-500/30 px-2 py-0.5 rounded-md">
              第 {streamStatus?.next_chunk_to_process ?? MISSING_VALUE} 批（全市场 {formatNumber(totalUniverse)} 家上市公司）
            </span>
            <span className="text-xs text-[var(--text-muted)]">
              · 最近一次运行: {streamStatus?.last_run_at ? formatDeviceTime(streamStatus.last_run_at) : '尚未运行'}
            </span>
          </div>

          <div className="text-xs text-[var(--text-secondary)] font-medium flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            <span>点上方主按钮会把名单分批重新更新一遍，每批完成就保存。</span>
          </div>
        </div>

        {streamResult && (
          <div className={`rounded-xl bg-[var(--surface-color)] border p-2.5 text-xs flex flex-wrap items-center justify-between gap-2 ${
            streamResult.failed_shards > 0 ? 'border-amber-200 dark:border-amber-500/35' : 'border-emerald-200 dark:border-emerald-500/35'
          }`}>
            <div className={`flex items-center gap-1.5 font-medium ${
              streamResult.failed_shards > 0 ? 'text-amber-700 dark:text-amber-300' : 'text-emerald-700 dark:text-emerald-300'
            }`}>
              {streamResult.failed_shards === 0 && <CheckIcon className="w-4 h-4 shrink-0" />}
              <span>
                这次完成 <strong>{streamResult.successful_shards}/{streamResult.total_shards}</strong> 批，新保存 <strong>{streamResult.total_tickers_collected}</strong> 条报价，用时 {streamResult.elapsed_seconds} 秒
                {streamResult.failed_shards > 0 && (
                  <>，<strong>{streamResult.failed_shards}</strong> 批失败：{streamResult.errors[0] ?? '原因未记录'}</>
                )}
              </span>
            </div>
            <div className="text-xs text-[var(--text-muted)] font-mono">
              完成时间 {formatDeviceTime(streamResult.completed_at) || MISSING_VALUE}
            </div>
          </div>
        )}
      </div>

      {/* 批量采集统计指标与对账结果表格 */}
      {batchResult && (
        <div className="space-y-3 pt-2 border-t border-[var(--border-color)]">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
              <div className="text-xs text-[var(--text-muted)]">本轮请求标的</div>
              <div className="text-lg font-black font-mono text-[var(--text-primary)]">{batchResult.total_requested} 只</div>
            </div>
            <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
              <div className="text-xs text-[var(--text-muted)]">权威精度校验通过</div>
              <div className="text-lg font-black font-mono text-emerald-600 dark:text-emerald-400">
                {batchResult.success_count} 只 ({Math.round((batchResult.success_count / (batchResult.total_requested || 1)) * 100)}%)
              </div>
            </div>
            <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
              <div className="text-xs text-[var(--text-muted)]">交易时段</div>
              <div className="text-xs font-bold text-[var(--text-primary)] truncate" title={batchResult.market_session_note}>
                {batchResult.market_session_note || MISSING_VALUE}
              </div>
            </div>
            <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
              <div className="text-xs text-[var(--text-muted)]">保存时间</div>
              <div className="text-xs font-mono text-[var(--text-secondary)] truncate">{formatDeviceTime(batchResult.collected_at)}</div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className="text-[var(--text-muted)] font-medium">行情过滤:</span>
              {(['ALL', 'US', 'JP', 'UP_ONLY'] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => onSelectQuoteFilter(mode)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-bold cursor-pointer transition-all flex items-center gap-1 ${
                    quoteFilter === mode
                      ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white'
                      : 'bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] border border-[var(--border-color)]'
                  }`}
                >
                  {mode === 'ALL' && `全部 (${batchResult.items?.length ?? 0})`}
                  {mode === 'US' && `美股 (${batchResult.items?.filter((i) => i.market === 'US').length ?? 0})`}
                  {mode === 'JP' && `日股 (${batchResult.items?.filter((i) => i.market === 'JP').length ?? 0})`}
                  {mode === 'UP_ONLY' && (
                    <>
                      <TrendUpIcon className="w-3 h-3" />
                      <span>仅大涨标的 ({batchResult.items?.filter((i) => (i.change_percent ?? 0) > 0).length ?? 0})</span>
                    </>
                  )}
                </button>
              ))}
            </div>

            <span className="text-xs text-[var(--text-muted)] font-mono">报价已存入本地行情归档</span>
          </div>

          <div className="overflow-x-auto rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)] shadow-2xs">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-[var(--border-color)] bg-sky-50/70 dark:bg-sky-950/40 text-xs text-[var(--text-secondary)] font-bold">
                  <th className="py-2.5 px-3">代码 / 市场</th>
                  <th className="py-2.5 px-3">企业全称 / 行业地位</th>
                  <th className="py-2.5 px-3 text-right">最新现价</th>
                  <th className="py-2.5 px-3 text-right">涨跌幅</th>
                  <th className="py-2.5 px-3 text-center">交易时段</th>
                  <th className="py-2.5 px-3">合规存证防伪签名</th>
                  <th className="py-2.5 px-3 text-center">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)]/50 font-mono">
                {filteredQuotes.map((item) => {
                  const dir = changeDirection(item.change_percent)
                  return (
                    <tr key={`${item.market}-${item.ticker}`} className="hover:bg-sky-50/40 dark:hover:bg-sky-900/20 transition-colors">
                      <td className="py-2.5 px-3 font-bold text-[var(--text-primary)]">
                        <span className="flex items-center gap-1.5">
                          <span>{item.ticker}</span>
                          <span className="text-xs px-1 py-0.2 rounded bg-sky-100/70 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300 font-sans">
                            {item.market}
                          </span>
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-[var(--text-secondary)] font-sans max-w-[200px] truncate">{item.company_name}</td>
                      <td className="py-2.5 px-3 text-right font-black text-[var(--text-primary)]">{item.formatted_price}</td>
                      <td className="py-2.5 px-3 text-right">
                        <span className={`px-2 py-0.5 rounded text-xs font-bold border ${dir ? changeBadgeClass(dir) : FLAT_TONE_BADGE}`}>
                          {dir === 'up' ? '▲ ' : dir === 'down' ? '▼ ' : ''}
                          {formatPct(item.change_percent, { digits: 2, signed: true })}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-center font-sans">
                        <span className="text-xs px-2 py-0.5 rounded bg-[var(--surface-color)] border border-[var(--border-color)] text-[var(--text-secondary)]">
                          {item.freshness?.text_zh ?? '时效未知'}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-xs text-[var(--text-muted)] truncate max-w-[140px]" title={item.sha256_hash}>
                        {item.sha256_hash ? `${item.sha256_hash.slice(0, 12)}…` : '—'}
                      </td>
                      <td className="py-2.5 px-3 text-center">
                        <div className="flex items-center justify-center gap-2">
                          <button
                            type="button"
                            onClick={() => onVerifyQuote(item)}
                            className="text-xs px-1.5 py-0.5 rounded bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 border border-emerald-200 dark:border-emerald-500/35 font-bold cursor-pointer transition-all"
                            title="核验并记录为基准"
                          >
                            核验
                          </button>
                          <button
                            type="button"
                            onClick={() => onRefreshSingleQuote(item)}
                            className="text-xs px-1.5 py-0.5 rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 hover:bg-sky-100 dark:hover:bg-sky-900/50 border border-sky-200 dark:border-sky-500/35 font-bold cursor-pointer transition-all"
                            title="重新拉取此标的行情"
                          >
                            重拉
                          </button>
                          {onNavigateToAnalytics && (
                            <button
                              type="button"
                              onClick={() => onNavigateToAnalytics(item.ticker)}
                              className="text-xs text-sky-600 dark:text-sky-400 hover:text-sky-800 dark:hover:text-sky-200 font-bold hover:underline cursor-pointer"
                            >
                              投研 &gt;
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
