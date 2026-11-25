import type { BatchQuoteCollectedItem, StreamChunkStatusData, StreamFullUniverseData } from '../../types/api'
import { formatDeviceTime } from '../../utils/format'
import { ZapIcon } from '../common'

const PRESET_POOLS = [
  { id: 'mag7', label: '科技七巨头 (Mag 7)', icon: '💎', tickers: 'AAPL, MSFT, GOOGL, AMZN, NVDA, META, TSLA' },
  { id: 'semis', label: '全球半导体算力 (Semis)', icon: '⚡', tickers: 'NVDA, TSM, ASML, AVGO, AMD, QCOM, AMAT, LRCX, MU, ARM' },
  { id: 'jpx_prime', label: '东证核心龙头 (JPX Prime)', icon: '🗼', tickers: '8035, 6857, 9984, 7203, 6501, 7974' },
  { id: 'macro', label: '大盘与避险 (Macro & ETF)', icon: '🛡️', tickers: 'SPY, QQQ, DIA, IWM, TLT, GLD, 1306, ^N225VI' },
  { id: 'defensive', label: '高分红防御资产 (Dividend)', icon: '🏰', tickers: 'SCHD, VIG, KO, PG, JNJ, XOM, CVX' },
] as const

export interface BatchQuotesResultState {
  total_requested: number
  total_collected: number
  success_count: number
  failed_count: number
  collected_at: string
  market_session_note?: string
  items: BatchQuoteCollectedItem[]
}

interface BatchQuotesWorkbenchProps {
  usUniverseCount: number
  jpUniverseCount: number
  batchTickersInput: string
  parsedTickerCount: number
  selectedMarket: 'ALL' | 'US' | 'JP'
  runningBatchCollect: boolean
  runningFullUniverse: boolean
  batchProgress: number | null
  batchResult: BatchQuotesResultState | null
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
  batchProgress,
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
      ? `美日全量 (${totalUniverse.toLocaleString()}家)`
      : selectedMarket === 'US'
      ? `美股全量 (${usUniverseCount.toLocaleString()}家)`
      : `日股全量 (${jpUniverseCount.toLocaleString()}家)`

  return (
    <div className="space-y-4">
      {/* 预设资产池快速填充胶囊 */}
      <div className="space-y-1.5">
        <div className="text-xs text-slate-500 font-medium">快速注入核心资产池:</div>
        <div className="flex flex-wrap items-center gap-2">
          {PRESET_POOLS.map((pool) => (
            <button
              key={pool.id}
              type="button"
              onClick={() => onChangeInput(pool.tickers)}
              className="px-3 py-1.5 rounded-xl text-xs font-medium bg-white/90 hover:bg-sky-50 text-slate-700 border border-sky-100 shadow-2xs hover:border-sky-300 transition-all cursor-pointer flex items-center gap-1.5"
            >
              <span>{pool.icon}</span>
              <span>{pool.label}</span>
            </button>
          ))}
          <button
            type="button"
            onClick={() => onChangeInput('')}
            className="px-2.5 py-1.5 rounded-xl text-xs font-medium text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-all cursor-pointer"
          >
            清空代码
          </button>
        </div>
      </div>

      {/* 多标的代码输入框与触发栏 */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
        <div className="md:col-span-3 space-y-1.5">
          <div className="flex flex-wrap justify-between items-center gap-2 text-xs">
            <div className="flex items-center gap-2">
              <label htmlFor="batch-tickers-input" className="text-slate-700 font-bold">
                标的筛选范围 (留空默认一键跑完全盘):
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
                    className={`px-2 py-0.5 rounded-md text-[10px] font-bold cursor-pointer transition-all ${
                      selectedMarket === m && parsedTickerCount === 0
                        ? 'bg-emerald-600 text-white shadow-2xs'
                        : 'bg-white/90 text-slate-500 border border-slate-200 hover:bg-slate-50'
                    }`}
                  >
                    {m === 'ALL' && `🌐 美日全量 ${totalUniverse.toLocaleString()}家`}
                    {m === 'US' && `🇺🇸 美股 ${usUniverseCount.toLocaleString()}家`}
                    {m === 'JP' && `🇯🇵 日股 ${jpUniverseCount.toLocaleString()}家`}
                  </button>
                ))}
              </div>
            </div>

            {parsedTickerCount === 0 ? (
              <span className="text-[11px] font-mono text-emerald-700 font-bold bg-emerald-50 px-2.5 py-0.5 rounded-full border border-emerald-200">
                默认：{marketLabel}
              </span>
            ) : (
              <span className="text-[11px] font-mono text-sky-700 font-bold bg-sky-50 px-2.5 py-0.5 rounded-full border border-sky-200">
                已输入 {parsedTickerCount} 只指定标的
              </span>
            )}
          </div>

          <textarea
            id="batch-tickers-input"
            rows={2}
            value={batchTickersInput}
            onChange={(e) => onChangeInput(e.target.value)}
            placeholder={`留空直接点击右侧按钮一键跑完全盘（${totalUniverse.toLocaleString()} 家上市公司）；亦可输入任意指定代码进行精准补数 (如: NVDA, AAPL, 7203, TSLA)...`}
            className="w-full rounded-xl border border-sky-200/80 bg-white/95 px-3 py-2 text-xs font-mono text-slate-800 placeholder-slate-400 shadow-2xs focus:border-sky-500 focus:outline-hidden"
          />
        </div>

        <div>
          <button
            type="button"
            disabled={runningBatchCollect || runningFullUniverse}
            onClick={onBatchCollect}
            className={`w-full h-15 rounded-xl text-white font-bold text-xs shadow-md hover:shadow-lg transition-all cursor-pointer disabled:opacity-50 flex flex-col items-center justify-center gap-1 ${
              parsedTickerCount === 0
                ? 'bg-gradient-to-r from-emerald-600 via-teal-600 to-sky-600 hover:from-emerald-500 hover:to-sky-500'
                : 'bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500'
            }`}
          >
            <div className="flex items-center gap-1.5">
              <ZapIcon className={`w-4 h-4 ${runningBatchCollect || runningFullUniverse ? 'animate-bounce' : ''}`} />
              <span className="text-sm font-black">
                {runningBatchCollect || runningFullUniverse
                  ? parsedTickerCount === 0 ? '正在流式并发跑完全盘…' : `正在同步 ${parsedTickerCount} 只标的…`
                  : parsedTickerCount === 0
                  ? `🚀 默认一键跑完全盘 (${marketLabel})`
                  : `⚡ 一键同步指定行情 (${parsedTickerCount} 只)`}
              </span>
            </div>
            <span className="text-[10px] text-white/90 font-normal">
              {parsedTickerCount === 0
                ? '全盘流式并发分片抽取 · 毫秒级防雪崩抖动 · 增量断点续传'
                : '指定标的精准同步 · 市场交易时段自适应 · 官方精度核验'}
            </span>
          </button>
        </div>
      </div>

      {/* 采集进度条 */}
      {runningBatchCollect && batchProgress !== null && (
        <div className="space-y-1">
          <div className="w-full bg-sky-100 rounded-full h-2 overflow-hidden">
            <div className="bg-sky-600 h-2 rounded-full transition-all duration-300" style={{ width: `${batchProgress}%` }} />
          </div>
          <div className="text-[11px] text-sky-700 text-right font-mono">处理进度: {batchProgress}%</div>
        </div>
      )}

      {/* 流式分批并发采集进度卡片 */}
      <div className="rounded-2xl border border-sky-200/80 bg-gradient-to-br from-sky-50/70 via-white/80 to-blue-50/50 p-4 shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-sky-100/80 pb-2.5">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-sky-600 to-indigo-600 flex items-center justify-center text-white text-base shadow-xs">
              🌊
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-slate-800 text-xs sm:text-sm">
                  全盘流式分批并发采集管线 (Chunk-and-Stream 方案1)
                </span>
                <span className="text-[10px] bg-sky-100 text-sky-800 font-bold px-2 py-0.5 rounded-full border border-sky-200 font-mono">
                  全量 {totalUniverse.toLocaleString()} 家上市公司
                </span>
              </div>
              <p className="text-[11px] text-slate-500">
                将万家企业按批次切分（每批 50~100 家），流式轮询生成公式矩阵并并发入账，边渲染边采集，防范云端超时崩溃
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 text-xs">
            <span className="text-[11px] font-mono text-slate-600 bg-white/90 border border-sky-100 px-2.5 py-1 rounded-lg">
              已入账标的: <strong className="text-emerald-600">{streamStatus?.total_tickers_archived ?? 0}</strong> 条
            </span>
            <span className="text-[11px] font-mono text-slate-600 bg-white/90 border border-sky-100 px-2.5 py-1 rounded-lg">
              已完成分块: <strong className="text-sky-600">{streamStatus?.completed_chunks_count ?? 0}</strong> / {streamStatus?.total_chunks_available ?? 100}
            </span>
          </div>
        </div>

        {streamStatus && (
          <div className="space-y-1">
            <div className="flex justify-between items-center text-[10px] font-mono text-slate-500">
              <span>全盘分块覆盖进度: {streamStatus.completed_chunks_count} / {streamStatus.total_chunks_available} Chunks</span>
              <span>{Math.round(((streamStatus.completed_chunks_count || 0) / (streamStatus.total_chunks_available || 100)) * 100)}%</span>
            </div>
            <div className="w-full bg-slate-200/70 rounded-full h-2 overflow-hidden">
              <div
                className="bg-gradient-to-r from-sky-500 to-indigo-600 h-2 rounded-full transition-all duration-500"
                style={{ width: `${Math.min(100, Math.round(((streamStatus.completed_chunks_count || 0) / (streamStatus.total_chunks_available || 100)) * 100))}%` }}
              />
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-slate-500">当前断点检查点:</span>
            <span className="font-mono font-bold text-sky-700 bg-sky-100/80 px-2 py-0.5 rounded-md">
              Chunk {streamStatus?.next_chunk_to_process ?? 1} (全盘 {totalUniverse.toLocaleString()} 家上市公司)
            </span>
            <span className="text-[11px] text-slate-400">
              · 最近调度: {streamStatus?.last_run_at ? new Date(streamStatus.last_run_at).toLocaleString('zh-CN') : '就绪待命'}
            </span>
          </div>

          <div className="text-[11px] text-slate-500 font-medium flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            <span>断点续传检查点生效中：点击上方主按钮即可从当前断点流式并发推进覆盖。</span>
          </div>
        </div>

        {streamResult && (
          <div className="rounded-xl bg-white/90 border border-emerald-200 p-2.5 text-xs flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-emerald-800 font-medium">
              <span>✅</span>
              <span>
                本轮流式成功处理 <strong>{streamResult.total_shards}</strong> 个分片，新落盘 <strong>{streamResult.total_tickers_collected}</strong> 条权威行情，总耗时 {streamResult.elapsed_seconds} 秒
              </span>
            </div>
            <div className="text-[10px] text-slate-400 font-mono">
              最新检查点已保存至 data/google-finance/manifests/stream_chunk_checkpoint.json
            </div>
          </div>
        )}
      </div>

      {/* 批量采集统计指标与对账结果表格 */}
      {batchResult && (
        <div className="space-y-3 pt-2 border-t border-sky-100">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
              <div className="text-[10px] text-slate-500">本轮请求标的</div>
              <div className="text-lg font-black font-mono text-slate-800">{batchResult.total_requested} 只</div>
            </div>
            <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
              <div className="text-[10px] text-slate-500">权威精度校验通过</div>
              <div className="text-lg font-black font-mono text-emerald-600">
                {batchResult.success_count} 只 ({Math.round((batchResult.success_count / (batchResult.total_requested || 1)) * 100)}%)
              </div>
            </div>
            <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
              <div className="text-[10px] text-slate-500">交易时段感知状态</div>
              <div className="text-xs font-bold text-slate-700 truncate" title={batchResult.market_session_note}>
                {batchResult.market_session_note || '动态时钟感知就绪'}
              </div>
            </div>
            <div className="ice-block rounded-xl p-3 shadow-2xs space-y-0.5">
              <div className="text-[10px] text-slate-500">落盘时间戳</div>
              <div className="text-xs font-mono text-slate-700 truncate">{formatDeviceTime(batchResult.collected_at)}</div>
            </div>
          </div>

          <div className="flex items-center justify-between gap-2 pt-1">
            <div className="flex items-center gap-1.5 text-xs">
              <span className="text-slate-500 font-medium">行情过滤:</span>
              {(['ALL', 'US', 'JP', 'UP_ONLY'] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => onSelectQuoteFilter(mode)}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-bold cursor-pointer transition-all ${
                    quoteFilter === mode
                      ? 'bg-sky-600 text-white'
                      : 'bg-white/80 hover:bg-sky-50 text-slate-600 border border-sky-100'
                  }`}
                >
                  {mode === 'ALL' && `全部 (${batchResult.items?.length ?? 0})`}
                  {mode === 'US' && `美股 US (${batchResult.items?.filter((i) => i.market === 'US').length ?? 0})`}
                  {mode === 'JP' && `日股 JP (${batchResult.items?.filter((i) => i.market === 'JP').length ?? 0})`}
                  {mode === 'UP_ONLY' && `仅大涨标的 🔥 (${batchResult.items?.filter((i) => (i.change_percent ?? 0) > 0).length ?? 0})`}
                </button>
              ))}
            </div>

            <span className="text-[11px] text-slate-400 font-mono">已归档至 data/google-finance/raw/</span>
          </div>

          <div className="overflow-x-auto rounded-xl border border-sky-100 bg-white/95 shadow-2xs">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-sky-100 bg-sky-50/50 text-[11px] text-slate-500 font-bold">
                  <th className="py-2.5 px-3">代码 / 市场</th>
                  <th className="py-2.5 px-3">企业全称 / 行业地位</th>
                  <th className="py-2.5 px-3 text-right">最新现价</th>
                  <th className="py-2.5 px-3 text-right">涨跌幅</th>
                  <th className="py-2.5 px-3 text-center">交易时段</th>
                  <th className="py-2.5 px-3">合规存证防伪签名</th>
                  <th className="py-2.5 px-3 text-center">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-sky-50 font-mono">
                {filteredQuotes.map((item) => {
                  const isUp = (item.change_percent ?? 0) >= 0
                  return (
                    <tr key={`${item.market}-${item.ticker}`} className="hover:bg-sky-50/40 transition-colors">
                      <td className="py-2.5 px-3 font-bold text-slate-900">
                        <span className="flex items-center gap-1.5">
                          <span>{item.ticker}</span>
                          <span className="text-[10px] px-1 py-0.2 rounded bg-sky-100/60 text-sky-700 font-sans">
                            {item.market}
                          </span>
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-slate-600 font-sans max-w-[200px] truncate">{item.company_name}</td>
                      <td className="py-2.5 px-3 text-right font-black text-slate-900">{item.formatted_price}</td>
                      <td className="py-2.5 px-3 text-right">
                        <span className={`px-2 py-0.5 rounded text-[11px] font-bold ${isUp ? 'flame-badge' : 'frost-badge'}`}>
                          {isUp ? '▲ +' : '▼ '}
                          {Math.abs(item.change_percent ?? 0).toFixed(2)}%
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-center font-sans">
                        <span className="text-[10px] px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                          {item.session_type === 'regular_trading' ? '盘中现价' : '前收盘基准'}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-[11px] text-slate-400 truncate max-w-[140px]" title={item.sha256_hash}>
                        {item.sha256_hash ? `${item.sha256_hash.slice(0, 12)}…` : '—'}
                      </td>
                      <td className="py-2.5 px-3 text-center">
                        <div className="flex items-center justify-center gap-2">
                          <button
                            type="button"
                            onClick={() => onVerifyQuote(item)}
                            className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200 font-bold cursor-pointer transition-all"
                            title="核验并记录为基准"
                          >
                            核验
                          </button>
                          <button
                            type="button"
                            onClick={() => onRefreshSingleQuote(item)}
                            className="text-[10px] px-1.5 py-0.5 rounded bg-sky-50 text-sky-700 hover:bg-sky-100 border border-sky-200 font-bold cursor-pointer transition-all"
                            title="重新拉取此标的行情"
                          >
                            重拉
                          </button>
                          {onNavigateToAnalytics && (
                            <button
                              type="button"
                              onClick={() => onNavigateToAnalytics(item.ticker)}
                              className="text-[11px] text-sky-600 hover:text-sky-800 font-bold hover:underline cursor-pointer"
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
