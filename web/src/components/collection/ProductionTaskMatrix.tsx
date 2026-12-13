/**
 * @deprecated 2026-12-13 起停用，采集中心改用 ./TaskBoard。
 * 本文件自带两份任务名单（UNIFIED_PIPELINES、TASK_USER_FACING_MAP），与后端任务清单各写各的；
 * 文案里的任务数与家数是写死的。保留仅供对照，不再被任何页面引用，确认后可删除。
 */
import { useState } from 'react'
import type { TaskSchedulerRun, TaskSchedulerTask } from '../../types/api'
import {
  BarChartIcon,
  ChevronDownIcon,
  ChevronUpIcon,
  GlobeIcon,
  ShieldCheckIcon,
  TrendUpIcon,
  ZapIcon,
} from '../common'

interface ProductionTaskMatrixProps {
  tasks: TaskSchedulerTask[]
  allRuns: TaskSchedulerRun[]
  runningTaskId: string | null
  showRunsHistory: boolean
  onToggleRunsHistory: () => void
  onConfigureTask: (taskId: string) => void
  onToggleSchedule: (taskId: string, enabled: boolean) => void
  onRunTask: (task: TaskSchedulerTask, customTicker?: string) => void
  onRunPipeline?: (pipelineName: string, subTasks: TaskSchedulerTask[], customTicker?: string) => void
  onNavigateToLogsRun?: (runId: string) => void
}

type PipelineIconKey = 'globe' | 'trend' | 'zap' | 'chart' | 'shield'

function renderPipelineIcon(key: PipelineIconKey) {
  switch (key) {
    case 'globe':
      return <GlobeIcon className="w-5 h-5 text-indigo-500" />
    case 'trend':
      return <TrendUpIcon className="w-5 h-5 text-sky-500" />
    case 'zap':
      return <ZapIcon className="w-5 h-5 text-amber-500" />
    case 'chart':
      return <BarChartIcon className="w-5 h-5 text-cyan-500" />
    case 'shield':
      return <ShieldCheckIcon className="w-5 h-5 text-emerald-500" />
  }
}

interface UnifiedPipelineDef {
  id: string
  name: string
  tag: string
  iconKey: PipelineIconKey
  description: string
  primaryTaskId: string
  subTaskIds: string[]
  recommendedSchedule: string
}

const UNIFIED_PIPELINES: UnifiedPipelineDef[] = [
  {
    id: 'MACRO_CORRIDOR',
    name: '全球宏观流动性与资金成本走廊',
    tag: '宏观与利率中枢',
    iconKey: 'globe',
    description: '跟踪 10 年期美债收益率、美联储政策利差、恐慌指数 VIX 及全市场 1.48 万只标的均线宽度，研判大盘系统性风险与资产估值折现锚点。',
    primaryTaskId: 'INDICATOR_UPDATE',
    subTaskIds: ['INDICATOR_UPDATE'],
    recommendedSchedule: '实时感知 · 每小时自动重算',
  },
  {
    id: 'MARKET_QUOTES',
    name: '全市场股票行情实时同步与新鲜度守卫',
    tag: '美日万家行情入账',
    iconKey: 'trend',
    description: '多通道并发同步美股与日股 14,800+ 只标的的实时报价与收盘数据，严密前置拦截过期陈旧行情，确保交易决策依据绝对真实。',
    primaryTaskId: 'FULL_UNIVERSE_COLLECT',
    subTaskIds: ['FULL_UNIVERSE_COLLECT', 'QUOTE_COLLECT', 'US_CLOSE', 'JP_CLOSE'],
    recommendedSchedule: '盘前盘中高频流式同步',
  },
  {
    id: 'EVENT_RADAR',
    name: '权威监管披露与重大投资情报雷达',
    tag: '官方事件穿透',
    iconKey: 'zap',
    description: '即时抓取 SEC 8-K/10-K、日本东证 (JPX) 及美联储官方权威公报，AI 深度提炼微观商业影响并精准锁定受波及上市公司，隔离市场谣言。',
    primaryTaskId: 'OFFICIAL_NEWS',
    subTaskIds: ['OFFICIAL_NEWS'],
    recommendedSchedule: '全天候脉冲监控 · 权威核验',
  },
  {
    id: 'SCREENING_PIPELINE',
    name: '趋势宽度扫描与主升浪高胜率买点初筛',
    tag: 'SEPA&VCP 选股池',
    iconKey: 'chart',
    description: '基于历史交易日 K 线与量价结构，全自动甄选处于机构主力建仓拉升的第二阶段主升浪、且波动收窄 (VCP) 临近突破的高胜率个股。',
    primaryTaskId: 'STOCK_SCREENING',
    subTaskIds: ['US_DAILY', 'JP_DAILY', 'STOCK_SCREENING'],
    recommendedSchedule: '美股 08:00 / 日股 07:30 / 盘后更新',
  },
  {
    id: 'FINANCE_AUDIT_MODELS',
    name: '官方财报防伪审查与买方深度估值引擎',
    tag: '安全边际与内在价值',
    iconKey: 'shield',
    description: '核验官方原始财务报表勾稽平衡，排查财务粉饰风险 (Beneish M-Score)，自动运行多阶段 DCF 与反向折现估值走廊，确立买入安全边际。',
    primaryTaskId: 'FINANCE_CALC',
    subTaskIds: ['FINANCE_CALC', 'LOCAL_AUDIT', 'INCREMENTAL_COLLECT', 'STOCK_DOSSIER_COLLECT'],
    recommendedSchedule: '每日开盘前核算 · 动态微调',
  },
]

const TASK_USER_FACING_MAP: Record<string, { title: string; desc: string }> = {
  QUOTE_COLLECT: { title: '核心监控标的实时报价更新', desc: '更新科技巨头与重点自选池实时价格' },
  FULL_UNIVERSE_COLLECT: { title: '美日全市场万家标的行情同步', desc: '全量同步近 1.5 万家上市公司最新收盘底账' },
  US_CLOSE: { title: '美股全盘收盘价与估值校准', desc: '收盘价公布后采集美股全名录收盘价，再更新市场校准与重点个股估值' },
  JP_CLOSE: { title: '日股全盘收盘价与估值校准', desc: '东证收盘价公布后采集全名录收盘价，再更新市场校准与重点个股估值' },
  US_DAILY: { title: '美股收盘日线抽取与时序平账', desc: '抽取并校验美股全量历史 OHLCV 日 K 线' },
  JP_DAILY: { title: '日股收盘日线抽取与时序平账', desc: '抽取并校验日股全量历史 OHLCV 日 K 线' },
  OFFICIAL_NEWS: { title: '官方公告与突发投资情报提炼', desc: '解析 SEC、东证与美联储披露中的微观商业实质' },
  STOCK_SCREENING: { title: '全市场主升浪形态与买点发现', desc: '扫描 SEPA 趋势模板与 VCP 收缩临界候选' },
  INDICATOR_UPDATE: { title: '宏观基准利率与市场宽度走廊', desc: '测算美债收益率、利差与全市场均线分布' },
  FINANCE_CALC: { title: '官方三表财务指标与24大量化模型', desc: '核算多阶段DCF、杜邦拆解与资本成本WACC' },
  LOCAL_AUDIT: { title: '本地财报刚性平账与决策账本验签', desc: '执行资产负债表平衡检验与历史预测存证' },
  INCREMENTAL_COLLECT: { title: '官方监管缺失财报定向补数', desc: '扫描缺失 10-K 或日线的标的并建立补数队列' },
  STOCK_DOSSIER_COLLECT: { title: '指定重点标的全维度深度研报生产', desc: '一键拉取并生成指定标的深度档案' },
}

export function ProductionTaskMatrix({
  tasks,
  allRuns,
  runningTaskId,
  showRunsHistory,
  onToggleRunsHistory,
  onConfigureTask,
  onToggleSchedule,
  onRunTask,
  onRunPipeline,
  onNavigateToLogsRun,
}: ProductionTaskMatrixProps) {
  const [viewMode, setViewMode] = useState<'streamlined' | 'all'>('streamlined')
  const [dossierTicker, setDossierTicker] = useState('NVDA')

  const taskMap = new Map(tasks.map(t => [t.id, t]))

  return (
    <div className="ice-panel rounded-2xl p-5 space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-[var(--border-color)] gap-3">
        <div className="space-y-0.5">
          <h2 className="text-sm font-bold text-[var(--text-primary)] flex flex-wrap items-center gap-2">
            <span className="p-1.5 rounded-lg bg-sky-50 dark:bg-sky-950/50 text-sky-600 dark:text-sky-400 border border-sky-200/70 dark:border-sky-500/30">
              <ShieldCheckIcon className="w-4 h-4" />
            </span>
            生产调度任务矩阵 (投研流水线)
            <span className="text-xs font-normal text-[var(--text-muted)]">
              ({viewMode === 'streamlined' ? '5 大标准化闭环流水线' : '11 项底层原子任务'})
            </span>
          </h2>
          <p className="text-[11px] text-[var(--text-secondary)]">
            {viewMode === 'streamlined'
              ? '面向投资决策：将 11 项技术原子调度归并为 5 大闭环业务流水线，实现从宏观风向、行情入账到深度估值的一键生产'
              : '底层原子控制：按数据维度独立调度，支持对每一项底层抓取、日线抽取与审计脚本实施精细化控制'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* 模式切换按钮 */}
          <div className="inline-flex rounded-lg p-0.5 bg-[var(--bg-card)] border border-[var(--border-color)] text-xs">
            <button
              type="button"
              onClick={() => setViewMode('streamlined')}
              className={`px-2.5 py-1 rounded-md font-semibold transition-all cursor-pointer ${
                viewMode === 'streamlined'
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-2xs'
                  : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              5 大标准化闭环（推荐）
            </button>
            <button
              type="button"
              onClick={() => setViewMode('all')}
              className={`px-2.5 py-1 rounded-md font-semibold transition-all cursor-pointer ${
                viewMode === 'all'
                  ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-2xs'
                  : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              11 项原子任务
            </button>
          </div>

          <button
            type="button"
            onClick={onToggleRunsHistory}
            className="px-3 py-1 rounded-lg text-xs font-bold text-sky-700 dark:text-sky-300 bg-sky-50 dark:bg-sky-950/50 hover:bg-sky-100 dark:hover:bg-sky-900/50 border border-sky-200 dark:border-sky-500/35 cursor-pointer flex items-center gap-1"
          >
            <span>{showRunsHistory ? '收起执行流水' : '流水记录'}</span>
            {showRunsHistory ? <ChevronUpIcon className="w-3.5 h-3.5" /> : <ChevronDownIcon className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      {/* 视图 1：5 大标准化闭环流水线（推荐） */}
      {viewMode === 'streamlined' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {UNIFIED_PIPELINES.map(pipeline => {
            const matchedTasks = pipeline.subTaskIds
              .map(id => taskMap.get(id))
              .filter((t): t is TaskSchedulerTask => Boolean(t))
            const primaryTask = taskMap.get(pipeline.primaryTaskId) || matchedTasks[0]
            const isAnyRunning = matchedTasks.some(t => runningTaskId === t.id)
            const allEnabled = matchedTasks.every(t => t.enabled !== false)

            return (
              <div
                key={pipeline.id}
                className="ice-block rounded-2xl p-4 flex flex-col justify-between gap-3 hover:border-sky-400/60 dark:hover:border-sky-500/50 transition-colors"
              >
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <span className="p-2 rounded-xl bg-sky-50/90 dark:bg-sky-950/50 border border-sky-200/70 dark:border-sky-500/30 shrink-0">
                        {renderPipelineIcon(pipeline.iconKey)}
                      </span>
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="font-bold text-sm text-[var(--text-primary)]">{pipeline.name}</h3>
                          <span className="text-[10px] text-sky-700 dark:text-sky-300 bg-sky-50 dark:bg-sky-950/50 px-2 py-0.5 rounded font-mono font-semibold border border-sky-200 dark:border-sky-500/35">
                            {pipeline.tag}
                          </span>
                        </div>
                        <div className="text-[11px] text-[var(--text-muted)] font-mono mt-0.5">
                          推荐排程：{pipeline.recommendedSchedule}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      {(matchedTasks.length > 0 || primaryTask) && (
                        <button
                          type="button"
                          disabled={isAnyRunning}
                          onClick={() =>
                            onRunPipeline
                              ? onRunPipeline(pipeline.name, matchedTasks, dossierTicker)
                              : primaryTask && onRunTask(primaryTask, dossierTicker)
                          }
                          className="px-3 py-1.5 rounded-lg text-xs font-bold bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white shadow-xs cursor-pointer disabled:opacity-50"
                          title={`批量触发全链路子任务: ${matchedTasks.map((m) => m.id).join(' → ')}`}
                        >
                          {isAnyRunning ? '运行中…' : `执行管线 (${matchedTasks.length})`}
                        </button>
                      )}
                    </div>
                  </div>

                  <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                    {pipeline.description}
                  </p>
                </div>

                {/* 聚合原子任务列表 */}
                <div className="pt-2 border-t border-[var(--border-color)]/70 space-y-1.5">
                  <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)]">
                    <span className="font-medium text-[var(--text-secondary)]">包含原子任务 ({matchedTasks.length})</span>
                    <span className="text-[10px]">
                      状态: {allEnabled ? (
                        <span className="text-emerald-700 dark:text-emerald-300 font-bold">全部就绪开启</span>
                      ) : (
                        <span className="text-amber-700 dark:text-amber-300 font-bold">部分暂停</span>
                      )}
                    </span>
                  </div>

                  <div className="space-y-1.5">
                    {matchedTasks.map(subTask => {
                      const meta = TASK_USER_FACING_MAP[subTask.id]
                      const displayName = meta?.title || subTask.name
                      return (
                        <div
                          key={subTask.id}
                          className="flex items-center justify-between p-2 rounded-lg bg-[var(--surface-color)]/70 border border-[var(--border-color)]/70 text-xs gap-2"
                        >
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span className="font-semibold text-[var(--text-primary)] truncate" title={displayName}>
                              {displayName}
                            </span>
                            <span className="text-[10px] text-[var(--text-muted)] font-mono px-1 rounded bg-[var(--bg-card)] border border-[var(--border-color)] shrink-0">
                              {subTask.dimension}
                            </span>
                          </div>

                          <div className="flex items-center gap-1 shrink-0">
                            {subTask.id === 'STOCK_DOSSIER_COLLECT' && (
                              <input
                                type="text"
                                value={dossierTicker}
                                onChange={(e) => setDossierTicker(e.target.value.toUpperCase())}
                                placeholder="代码"
                                title="指定单票采集目标代码（如 NVDA / 8035）"
                                className="w-16 px-1.5 py-0.5 rounded text-[10px] font-mono bg-[var(--bg-card)] border border-sky-300/70 dark:border-sky-500/40 text-[var(--text-primary)] uppercase"
                              />
                            )}
                            <button
                              type="button"
                              onClick={() => onConfigureTask(subTask.id)}
                              className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] border border-[var(--border-color)] cursor-pointer"
                            >
                              配置
                            </button>
                            <button
                              type="button"
                              onClick={() => void onToggleSchedule(subTask.id, subTask.enabled ?? true)}
                              className={`px-1.5 py-0.5 rounded text-[10px] font-semibold border cursor-pointer ${
                                subTask.enabled !== false
                                  ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35 hover:bg-emerald-100 dark:hover:bg-emerald-900/50'
                                  : 'bg-[var(--bg-card)] text-[var(--text-muted)] border-[var(--border-color)] hover:text-[var(--text-primary)]'
                              }`}
                            >
                              {subTask.enabled !== false ? '开启' : '暂停'}
                            </button>
                            <button
                              type="button"
                              disabled={runningTaskId === subTask.id}
                              onClick={() => void onRunTask(subTask, subTask.id === 'STOCK_DOSSIER_COLLECT' ? dossierTicker : undefined)}
                              className="px-2 py-0.5 rounded text-[10px] font-bold bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 hover:bg-sky-100 dark:hover:bg-sky-900/50 border border-sky-200 dark:border-sky-500/35 cursor-pointer disabled:opacity-50"
                            >
                              {runningTaskId === subTask.id ? '…' : '触发'}
                            </button>
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* 视图 2：11 项底层独立原子任务网格 */}
      {viewMode === 'all' && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {tasks.map(task => {
            const meta = TASK_USER_FACING_MAP[task.id]
            const displayName = meta?.title || task.name
            const desc = meta?.desc
            return (
              <div
                key={task.id}
                className="ice-block rounded-xl p-3.5 flex items-center justify-between gap-3 shadow-2xs"
              >
                <div className="space-y-0.5 min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="font-bold text-xs text-[var(--text-primary)] truncate" title={displayName}>{displayName}</span>
                    <span className="text-[10px] px-1.5 py-0.2 rounded bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-500/35 font-mono">
                      {task.dimension}
                    </span>
                  </div>
                  {desc && <div className="text-[11px] text-[var(--text-secondary)] truncate">{desc}</div>}
                  <div className="text-[10px] text-[var(--text-muted)] font-mono">{task.schedule}</div>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  {task.id === 'STOCK_DOSSIER_COLLECT' && (
                    <input
                      type="text"
                      value={dossierTicker}
                      onChange={(e) => setDossierTicker(e.target.value.toUpperCase())}
                      placeholder="代码"
                      title="指定单票采集目标代码（如 NVDA / 8035）"
                      className="w-16 px-1.5 py-1 rounded text-[11px] font-mono bg-[var(--surface-color)] border border-sky-300/70 dark:border-sky-500/40 text-[var(--text-primary)] uppercase"
                    />
                  )}
                  <button
                    type="button"
                    onClick={() => onConfigureTask(task.id)}
                    className="px-2 py-1 rounded text-[11px] font-medium bg-[var(--surface-color)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] border border-[var(--border-color)] cursor-pointer"
                    title="参数配置"
                  >
                    配置
                  </button>
                  <button
                    type="button"
                    onClick={() => void onToggleSchedule(task.id, task.enabled ?? true)}
                    className={`px-2 py-1 rounded text-[11px] font-medium border cursor-pointer ${
                      task.enabled !== false
                        ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35 hover:bg-emerald-100 dark:hover:bg-emerald-900/50'
                        : 'bg-[var(--surface-color)] text-[var(--text-muted)] border-[var(--border-color)] hover:text-[var(--text-primary)]'
                    }`}
                    title="切换定时调度"
                  >
                    {task.enabled !== false ? '已开启' : '已暂停'}
                  </button>
                  <button
                    type="button"
                    disabled={runningTaskId === task.id}
                    onClick={() => void onRunTask(task, task.id === 'STOCK_DOSSIER_COLLECT' ? dossierTicker : undefined)}
                    className="px-2.5 py-1 rounded text-[11px] font-bold bg-sky-50 dark:bg-sky-950/50 hover:bg-sky-100 dark:hover:bg-sky-900/50 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-500/35 cursor-pointer disabled:opacity-50"
                  >
                    {runningTaskId === task.id ? '运行中…' : '立即执行'}
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* 展开任务历史流水 */}
      {showRunsHistory && (
        <div className="pt-2 border-t border-[var(--border-color)] space-y-2">
          <div className="text-xs font-bold text-[var(--text-primary)]">最近流水线执行记录:</div>
          <div className="divide-y divide-[var(--border-color)]/50 rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)] overflow-hidden font-mono text-xs max-h-60 overflow-y-auto">
            {allRuns.length === 0 ? (
              <div className="p-4 text-center text-[var(--text-muted)]">暂无执行流水记录</div>
            ) : (
              allRuns.slice(0, 15).map((run) => {
                const detailMsg = run.error || run.result?.error || run.result?.message || ''
                return (
                  <div key={run.run_id} className="p-2.5 flex items-center justify-between gap-2 hover:bg-sky-50/40 dark:hover:bg-sky-900/20">
                    <div className="space-y-0.5 min-w-0">
                      <div className="font-bold text-[var(--text-primary)] flex items-center gap-2">
                        <span>{run.task}</span>
                        {run.slot && (
                          <span className="text-[10px] px-1.5 py-0.2 rounded bg-sky-100 dark:bg-sky-900/50 text-sky-700 dark:text-sky-300">
                            {run.slot}
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-[var(--text-muted)] flex flex-wrap items-center gap-2">
                        <span>{run.created_at}</span>
                        {onNavigateToLogsRun ? (
                          <button
                            type="button"
                            onClick={() => onNavigateToLogsRun(run.run_id)}
                            className="text-sky-600 dark:text-sky-400 hover:underline cursor-pointer"
                            title="跳转到系统日志检索该 Run ID 详细输出"
                          >
                            Run ID: {run.run_id.slice(0, 8)} (看日志 &gt;)
                          </button>
                        ) : (
                          <span>Run ID: {run.run_id.slice(0, 8)}</span>
                        )}
                      </div>
                      {detailMsg && (
                        <div className={`text-[10px] font-sans truncate max-w-2xl ${run.status === 'FAILED' ? 'text-rose-600 dark:text-rose-400' : 'text-[var(--text-secondary)]'}`} title={String(detailMsg)}>
                          {String(detailMsg)}
                        </div>
                      )}
                    </div>
                    <div className="text-right shrink-0">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold border ${
                        run.status === 'SUCCESS'
                          ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                          : run.status === 'FAILED'
                          ? 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
                          : 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                      }`}>
                        {run.status}
                      </span>
                    </div>
                  </div>
                )
              })
            )}
          </div>
        </div>
      )}
    </div>
  )
}
