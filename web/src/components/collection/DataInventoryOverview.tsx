import type { CollectionOverviewData } from '../../types/api'
import {
  CompassIcon,
  CpuIcon,
  DatabaseIcon,
  GlobeIcon,
  TargetIcon,
  TrendUpIcon,
  ZapIcon,
} from '../common'
import { MISSING_VALUE, formatDeviceTime, formatNumber, formatPct, roundTo } from '../../utils/format'

interface DataInventoryOverviewProps {
  overview: CollectionOverviewData | null
  operationTab: 'quotes' | 'reconciliation' | 'filings_queue'
  onSelectOperationTab: (tab: 'quotes' | 'reconciliation' | 'filings_queue') => void
  onAudit?: () => void
}

export function DataInventoryOverview({
  overview,
  operationTab,
  onSelectOperationTab,
  onAudit,
}: DataInventoryOverviewProps) {
  const inventory = overview?.data_type_inventory
  const hasInv = Boolean(inventory)
  const universeTotal = inventory?.universe?.total ?? 0
  const usCount = inventory?.universe?.us_count ?? 0
  const jpCount = inventory?.universe?.jp_count ?? 0
  const usUniversePct = universeTotal > 0 ? roundTo((usCount / universeTotal) * 100, 1) : 0
  const jpUniversePct = universeTotal > 0 ? roundTo((jpCount / universeTotal) * 100, 1) : 0

  // 覆盖率分母 = 美股公司总数（后端按 SEC CIK 去重给出），不是"已入库 + 待补队列"
  const filingsCovered = inventory?.filings?.covered_companies ?? 0
  const filingsTotal = inventory?.filings?.universe_companies ?? 0
  const filingsCovPct = filingsTotal > 0 ? roundTo((filingsCovered / filingsTotal) * 100, 1) : 0

  // 后端取不到真实数时为 null，显示“—”，进度条按 0 画
  const screeningTotal = inventory?.screening?.total_chunks ?? null
  const usChunks = inventory?.screening?.us_chunks ?? null
  const jpChunks = inventory?.screening?.jp_chunks ?? null
  const usScreenPct = screeningTotal && usChunks != null ? roundTo((usChunks / screeningTotal) * 100, 1) : 0
  const jpScreenPct = screeningTotal && jpChunks != null ? roundTo((jpChunks / screeningTotal) * 100, 1) : 0

  const ledgerTotal = inventory?.ledger?.total ?? null
  const ledgerActive = inventory?.ledger?.active ?? null
  const ledgerActivePct = ledgerTotal && ledgerActive != null ? roundTo((ledgerActive / ledgerTotal) * 100, 1) : 0
  const macroSeries = inventory?.macro?.total_series ?? null
  const knowledgeModels = inventory?.knowledge?.models ?? null

  return (
    <div className="space-y-2.5">
      <div className="flex items-center justify-between px-1">
        <h2 className="text-xs font-bold uppercase tracking-wider text-[var(--text-muted)] flex items-center gap-1.5">
          <span className="w-1.5 h-1.5 rounded-full bg-sky-500 animate-pulse" />
          <span>全市场数据盘点</span>
        </h2>
        <span className="text-xs text-[var(--text-muted)] font-mono flex items-center gap-1">
          <span>最后更新：</span>
          <span className="text-[var(--text-secondary)] font-semibold">{formatDeviceTime(overview?.readiness?.latest_timestamp_utc) || MISSING_VALUE}</span>
        </span>
      </div>

      {/* 8 张卡在 1440 宽下每张只有 165 像素，底部说明被拆成三四行；改成 1536 以上才一行 8 张 */}
      <div className="grid grid-cols-2 sm:grid-cols-4 2xl:grid-cols-8 gap-3">
        {/* 1. 标的池索引 */}
        <div
          onClick={() => onSelectOperationTab('reconciliation')}
          title="点击查看全市场行情与财报校准概览"
          className={`ice-block rounded-xl p-3 shadow-2xs space-y-1.5 border-t-2 border-t-blue-500 cursor-pointer hover:border-blue-400 transition-all ${
            operationTab === 'reconciliation' ? 'ring-2 ring-blue-400/80 bg-blue-50/40 dark:bg-sky-950/40' : ''
          }`}
        >
          <div className="text-xs text-[var(--text-muted)] font-medium flex items-center gap-1">
            <CompassIcon className="w-3.5 h-3.5 text-blue-500 shrink-0" />
            <span className="truncate">覆盖的上市股票</span>
          </div>
          <div className="text-xl font-black font-mono text-[var(--text-primary)] leading-tight">
            {hasInv ? formatNumber(universeTotal) : '--'}
          </div>
          {/* 动态比例进度条 */}
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 flex overflow-hidden">
              <div
                className="bg-blue-500 h-full transition-all"
                style={{ width: `${usUniversePct}%` }}
                title={`美股标的: ${formatNumber(usCount)} (${formatPct(usUniversePct)})`}
              />
              <div
                className="bg-amber-400 h-full transition-all"
                style={{ width: `${jpUniversePct}%` }}
                title={`日股标的: ${formatNumber(jpCount)} (${formatPct(jpUniversePct)})`}
              />
            </div>
            <div className="flex flex-wrap justify-between items-center gap-x-2 text-xs font-mono text-[var(--text-muted)] [&>span]:whitespace-nowrap">
              <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-blue-500" />{hasInv ? `美 ${formatPct(usUniversePct)}` : '--'}</span>
              <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-amber-400" />{hasInv ? `日 ${formatPct(jpUniversePct)}` : '--'}</span>
            </div>
          </div>
        </div>

        {/* 2. 官方财报原档 */}
        <div
          onClick={() => onSelectOperationTab('filings_queue')}
          title="点击查看待补充官方财报清单"
          className={`ice-block rounded-xl p-3 shadow-2xs space-y-1.5 border-t-2 border-t-sky-500 cursor-pointer hover:border-sky-400 transition-all ${
            operationTab === 'filings_queue' ? 'ring-2 ring-sky-400/80 bg-sky-50/40 dark:bg-sky-950/40' : ''
          }`}
        >
          <div className="text-xs text-[var(--text-muted)] font-medium flex items-center gap-1">
            <DatabaseIcon className="w-3.5 h-3.5 text-sky-500 shrink-0" />
            <span className="truncate">官方财报库</span>
          </div>
          <div className="text-xl font-black font-mono text-sky-700 dark:text-sky-300 leading-tight">
            {hasInv ? formatNumber(inventory?.filings?.total ?? 0) : '--'}
          </div>
          {/* 动态覆盖率进度条 */}
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
              <div
                className="bg-sky-500 h-full rounded-full transition-all"
                style={{ width: `${filingsCovPct}%` }}
                title={`已归档官方财报的美股公司占比: ${formatPct(filingsCovPct)}（日股官方财报尚未接入）`}
              />
            </div>
            <div className="flex flex-wrap justify-between items-center gap-x-2 text-xs font-mono text-[var(--text-muted)] [&>span]:whitespace-nowrap">
              <span className="text-sky-700 dark:text-sky-300 font-bold">{hasInv ? `美股 ${formatPct(filingsCovPct)} 覆盖` : '载入中'}</span>
              <span>{hasInv ? `${formatNumber(filingsCovered)}/${formatNumber(filingsTotal)}` : '--'} 家</span>
            </div>
          </div>
        </div>

        {/* 3. 行情数据资产 */}
        <div
          onClick={() => onSelectOperationTab('quotes')}
          title="点击打开批量更新报价"
          className={`ice-block rounded-xl p-3 shadow-2xs space-y-1.5 border-t-2 border-t-emerald-500 cursor-pointer hover:border-emerald-400 transition-all ${
            operationTab === 'quotes' ? 'ring-2 ring-emerald-400/80 bg-emerald-50/30 dark:bg-emerald-950/30' : ''
          }`}
        >
          <div className="text-xs text-[var(--text-muted)] font-medium flex items-center gap-1">
            <TrendUpIcon className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
            <span className="truncate">报价</span>
          </div>
          <div className="text-xl font-black font-mono text-emerald-700 dark:text-emerald-300 leading-tight">
            {hasInv ? formatNumber(inventory?.quotes?.total ?? 0) : '--'}
          </div>
          {/* 进度条与新鲜度 */}
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
              <div
                className="bg-emerald-500 h-full rounded-full transition-all"
                style={{ width: `${inventory?.quotes?.precision_pass_rate_pct ?? 0}%` }}
                title={`交易时钟核验通过率: ${formatPct(inventory?.quotes?.precision_pass_rate_pct)}`}
              />
            </div>
            <div className="flex flex-wrap justify-between items-center gap-x-2 text-xs font-mono text-[var(--text-muted)] [&>span]:whitespace-nowrap">
              <span className="text-emerald-700 dark:text-emerald-300 font-bold">{hasInv ? formatPct(inventory?.quotes?.precision_pass_rate_pct) : '--'} 达标</span>
              <span>{hasInv ? (inventory?.quotes?.active_pool ?? 0) : '--'} 重点监控标的</span>
            </div>
          </div>
        </div>

        {/* 4. 初筛切片产物 */}
        <div className="ice-block rounded-xl p-3 shadow-2xs space-y-1.5 border-t-2 border-t-indigo-500">
          <div className="text-xs text-[var(--text-muted)] font-medium flex items-center gap-1">
            <ZapIcon className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
            <span className="truncate">趋势与形态初筛结果</span>
          </div>
          <div className="text-xl font-black font-mono text-indigo-700 dark:text-indigo-300 leading-tight">
            {hasInv ? formatNumber(screeningTotal) : '--'}
          </div>
          {/* 动态切片分布进度条 */}
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 flex overflow-hidden">
              <div
                className="bg-indigo-500 h-full transition-all"
                style={{ width: `${usScreenPct}%` }}
                title={`美股分组: ${formatNumber(usChunks)} (${formatPct(usScreenPct)})`}
              />
              <div
                className="bg-teal-400 h-full transition-all"
                style={{ width: `${jpScreenPct}%` }}
                title={`日股分组: ${formatNumber(jpChunks)} (${formatPct(jpScreenPct)})`}
              />
            </div>
            <div className="flex flex-wrap justify-between items-center gap-x-2 text-xs font-mono text-[var(--text-muted)] [&>span]:whitespace-nowrap">
              <span className="text-indigo-700 dark:text-indigo-300 font-bold">美股 {hasInv ? formatNumber(usChunks) : '--'} 组</span>
              <span className="text-teal-700 dark:text-teal-300 font-bold">日股 {hasInv ? formatNumber(jpChunks) : '--'} 组</span>
            </div>
          </div>
        </div>

        {/* 5. 宏观基准利率 */}
        <div
          onClick={() => onSelectOperationTab('quotes')}
          title="点击查看宏观利率与基准快照"
          className="ice-block rounded-xl p-3 shadow-2xs space-y-1.5 border-t-2 border-t-teal-500 cursor-pointer hover:border-teal-400 transition-all"
        >
          <div className="text-xs text-[var(--text-muted)] font-medium flex items-center gap-1">
            <GlobeIcon className="w-3.5 h-3.5 text-teal-500 shrink-0" />
            <span className="truncate">宏观与基准利率</span>
          </div>
          <div className="text-xl font-black font-mono text-teal-700 dark:text-teal-300 leading-tight">
            {hasInv ? formatNumber(macroSeries) : '--'}
          </div>
          {/* 进度条与序列就绪 */}
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
              <div className="bg-teal-500 h-full rounded-full transition-all" style={{ width: `${hasInv && (macroSeries ?? 0) > 0 ? 100 : 0}%` }} title={`核心利率序列就绪: ${formatNumber(macroSeries)}`} />
            </div>
            <div className="flex flex-wrap justify-between items-center gap-x-2 text-xs font-mono text-[var(--text-muted)] [&>span]:whitespace-nowrap">
              <span className="text-teal-700 dark:text-teal-300 font-bold">{hasInv ? `${formatNumber(macroSeries)} 序列` : '--'} 就绪</span>
              <span>通胀保值债与利差</span>
            </div>
          </div>
        </div>

        {/* 6. 突发事件雷达 */}
        <div className="ice-block rounded-xl p-3 shadow-2xs space-y-1.5 border-t-2 border-t-rose-500">
          <div className="text-xs text-[var(--text-muted)] font-medium flex items-center gap-1">
            <ZapIcon className="w-3.5 h-3.5 text-rose-500 shrink-0" />
            <span className="truncate">消息来源</span>
          </div>
          <div className="text-xl font-black font-mono text-rose-600 dark:text-rose-400 leading-tight">
            {hasInv ? (inventory?.events?.channels ?? 0) : '--'} <span className="text-xs font-normal">个</span>
          </div>
          {/* 进度条与通道活跃度 */}
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
              <div className="bg-rose-500 h-full rounded-full transition-all" style={{ width: `${hasInv && (inventory?.events?.channels ?? 0) > 0 ? 100 : 0}%` }} />
            </div>
            <div className="flex flex-wrap justify-between items-center gap-x-2 text-xs font-mono text-[var(--text-muted)] [&>span]:whitespace-nowrap">
              <span className="text-rose-700 dark:text-rose-300 font-bold">{hasInv ? (inventory?.events?.channels ?? 0) : '--'} 个来源</span>
              <span>{hasInv ? formatNumber(inventory?.events?.processed_hashes ?? 0) : '--'} 篇已核实资讯</span>
            </div>
          </div>
        </div>

        {/* 7. 历史投研决策存证 */}
        <div
          onClick={onAudit}
          title="点击前往合规审计，查看决策账本的复盘与验签"
          className="ice-block rounded-xl p-3 shadow-2xs space-y-1.5 border-t-2 border-t-cyan-500 cursor-pointer hover:border-cyan-400 transition-all"
        >
          <div className="text-xs text-[var(--text-muted)] font-medium flex items-center gap-1">
            <TargetIcon className="w-3.5 h-3.5 text-cyan-500 shrink-0" />
            <span className="truncate">决策账本</span>
          </div>
          <div className="text-xl font-black font-mono text-cyan-700 dark:text-cyan-300 leading-tight">
            {hasInv ? formatNumber(ledgerTotal) : '--'}
          </div>
          {/* 动态活跃度进度条 */}
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 flex overflow-hidden">
              <div
                className="bg-cyan-500 h-full transition-all"
                style={{ width: `${ledgerActivePct}%` }}
                title={`活跃跟踪: ${formatNumber(ledgerActive)} (${formatPct(ledgerActivePct)})`}
              />
              <div
                className="bg-indigo-400 h-full transition-all"
                style={{ width: `${ledgerTotal ? roundTo(Math.max(0, 100 - ledgerActivePct), 1) : 0}%` }}
                title={`结案复盘: ${formatNumber(inventory?.ledger?.resolved)}`}
              />
            </div>
            <div className="flex flex-wrap justify-between items-center gap-x-2 text-xs font-mono text-[var(--text-muted)] [&>span]:whitespace-nowrap">
              <span className="text-cyan-700 dark:text-cyan-300 font-bold">{hasInv ? `${ledgerTotal ? formatPct(ledgerActivePct) : MISSING_VALUE} 活跃` : '载入中'}</span>
              <span>{hasInv ? formatNumber(inventory?.ledger?.unique_tickers) : '--'} 标的</span>
            </div>
          </div>
        </div>

        {/* 8. 行业知识模型库 */}
        <div className="ice-block rounded-xl p-3 shadow-2xs space-y-1.5 border-t-2 border-t-violet-500">
          <div className="text-xs text-[var(--text-muted)] font-medium flex items-center gap-1">
            <CpuIcon className="w-3.5 h-3.5 text-violet-500 shrink-0" />
            <span className="truncate">行业知识库</span>
          </div>
          <div className="text-xl font-black font-mono text-violet-700 dark:text-violet-300 leading-tight">
            {hasInv ? formatNumber(knowledgeModels) : '--'} <span className="text-xs font-normal">模型</span>
          </div>
          {/* 进度条与覆盖度 */}
          <div className="space-y-1">
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
              <div className="bg-violet-500 h-full rounded-full transition-all" style={{ width: `${hasInv && (knowledgeModels ?? 0) > 0 ? 100 : 0}%` }} title={`已装配模型: ${formatNumber(knowledgeModels)}`} />
            </div>
            <div className="flex flex-wrap justify-between items-center gap-x-2 text-xs font-mono text-[var(--text-muted)] [&>span]:whitespace-nowrap">
              <span className="text-violet-700 dark:text-violet-300 font-bold">{hasInv ? formatNumber(inventory?.knowledge?.industries) : '--'} 细分行业</span>
              <span>{hasInv ? formatNumber(inventory?.knowledge?.metrics) : '--'} 指标</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
