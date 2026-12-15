import { useState } from 'react'
import type { CompanyAnalysisData, ComprehensiveFinanceSuiteData, KnowledgeOpenTarget } from '../../types/api'
import {
  InfoTooltip,
  RefreshIcon,
  CheckIcon,
  ChevronDownIcon,
  ChevronUpIcon,
} from '../common'
import { formatNumber } from '../../utils/format'

interface QuantMetricsSuiteCardProps {
  suite24Data: ComprehensiveFinanceSuiteData | null
  analysis?: CompanyAnalysisData | null
  loadingSuite24: boolean
  selectedTicker: string
  onReloadSuite24: (ticker: string) => void
  onOpenKnowledge?: (target?: KnowledgeOpenTarget) => void
}

export function QuantMetricsSuiteCard({
  suite24Data,
  analysis,
  loadingSuite24,
  selectedTicker,
  onReloadSuite24,
  onOpenKnowledge,
}: QuantMetricsSuiteCardProps) {
  const [suiteCategoryFilter, setSuiteCategoryFilter] = useState<string>('ALL')
  const [expandedModelIds, setExpandedModelIds] = useState<Record<string, boolean>>({})
  const [allModelsExpanded, setAllModelsExpanded] = useState<boolean>(false)
  const [showDetailedIndicators, setShowDetailedIndicators] = useState<boolean>(false)

  // 提取核心量化指标与底账平账状态用于文字与状态卡动态反映
  const allModels = suite24Data?.models || []
  const modelsMap = allModels.reduce<Record<string, ComprehensiveFinanceSuiteData['models'][number]>>((acc, m) => {
    acc[m.model_id] = m
    return acc
  }, {})
  const verifiedCount = allModels.filter((m) => m.status === 'CALCULATED_VERIFIED').length
  // 算出了结果但有输入是代理变量或固定假设（不算已核验）
  const estimatedCount = allModels.filter((m) => m.status === 'CALCULATED_ESTIMATED').length
  const partialCount = allModels.filter((m) => m.status === 'SINGLE_PERIOD_PARTIAL').length
  const nonCorpCount = allModels.filter((m) => m.status === 'NOT_APPLICABLE_NON_CORPORATE').length
  const outOfBoundsCount = allModels.filter((m) => m.status === 'OUTSIDE_BOUNDS').length
  const calculatedTotal = verifiedCount + estimatedCount + partialCount
  const isCalculated = (status?: string) => status === 'CALCULATED_VERIFIED' || status === 'CALCULATED_ESTIMATED'
  const pendingCount = Math.max(0, allModels.length - calculatedTotal - outOfBoundsCount - nonCorpCount)

  const finAudit = analysis?.quantitative_probes?.financial_audit
  const isNonCorp =
    analysis?.asset_category === 'Broad_Or_Sector_ETF' ||
    analysis?.asset_category === 'Gold_And_Commodity' ||
    nonCorpCount > 0 ||
    analysis?.quantitative_probes?.forensics_m_score_probe?.status === 'NOT_APPLICABLE_NON_CORPORATE'
  const bsBalanced = finAudit?.balance_sheet_balanced

  const boundaryTile =
    calculatedTotal + nonCorpCount === allModels.length && allModels.length > 0
      ? {
          value: nonCorpCount > 0 ? `${calculatedTotal}/${allModels.length} 非企业适配` : partialCount > 0 ? `${calculatedTotal}/${allModels.length} 全部完算` : '全量收敛',
          sub: `${verifiedCount} 实算 · ${estimatedCount > 0 ? `${estimatedCount} 按估算输入 · ` : ''}${partialCount > 0 ? `${partialCount} 单期估算 · ` : ''}${nonCorpCount > 0 ? `${nonCorpCount} 项免测` : '零边界异常'}`,
          color: 'text-emerald-700 dark:text-emerald-300',
        }
      : calculatedTotal > 0
        ? {
            value: `${calculatedTotal}/${allModels.length} 已测算`,
            sub: `${outOfBoundsCount > 0 ? `${outOfBoundsCount} 项超边界 · ` : ''}${nonCorpCount > 0 ? `${nonCorpCount} 免测 · ` : ''}${pendingCount} 项按实据隔离`,
            color: 'text-sky-700 dark:text-sky-300',
          }
        : {
            value: '待补输入',
            sub: '按实据严格隔离，未填充默认值',
            color: 'text-amber-700 dark:text-amber-300',
          }

  const balanceTile =
    bsBalanced === true
      ? {
          value: '严格平账',
          sub: '资产 = 负债 + 股东权益',
          color: 'text-emerald-700 dark:text-emerald-300',
          reflection: '期末资产总计严格等于负债与股东权益合计，报表勾稽准确。',
        }
      : bsBalanced === false
        ? {
            value: '平账偏差',
            sub: `差额 ${finAudit?.balance_sheet_abs_diff ?? '待复核'}`,
            color: 'text-rose-700 dark:text-rose-300',
            reflection: '检测到资产与负债+权益存在差额，请核对官方原始三表底稿。',
          }
        : isNonCorp
          ? {
              value: '非公司主体',
              sub: 'ETF / 实物商品不适用公司三表',
              color: 'text-purple-700 dark:text-purple-300',
              reflection: 'ETF 与实物贵金属资产适用净值穿透与实际利率定价，非企业资产负债表架构。',
            }
          : {
              value: '待补三表',
              sub: '缺少完整官方三表原档',
              color: 'text-amber-700 dark:text-amber-300',
              reflection: '当前标的三表底稿尚不完整，已对依赖财报的衍生模型实施诚实隔离。',
            }

  const mDcf = modelsMap['multistage_dcf']
  const mReverseDcf = modelsMap['reverse_dcf']
  const mWacc = modelsMap['wacc']
  const mDupont = modelsMap['dupont_ratio']
  const mAltman = modelsMap['altman_z_score']
  const mBuffett = modelsMap['buffett_owner_earnings']

  return (
    <div id="sec-models-25" className="scroll-mt-16">
      <div className="space-y-4">
        {loadingSuite24 ? (
          <div className="ice-panel p-12 text-center text-xs text-[var(--text-muted)] rounded-2xl space-y-3">
            <div className="w-8 h-8 border-3 border-sky-500 border-t-transparent rounded-full animate-spin mx-auto" />
            <div className="text-sm font-semibold text-[var(--text-primary)]">
              正在穿透核验 25 项核心金融量化指标…
            </div>
            <p className="text-xs text-[var(--text-secondary)]">
              涵盖现金流折现、隐含增速、资本成本WACC、违约距离KMV、Altman破产预警、会计报表勾稽核验与巴菲特所有者收益
            </p>
          </div>
        ) : suite24Data ? (
          <div className="ice-panel rounded-2xl p-4 md:p-5 space-y-4">
            {/* 顶栏：标题 + 重新测算 */}
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 pb-3 border-b border-[var(--border-color)]">
              <div className="flex items-center gap-3">
                <span className="w-2.5 h-2.5 rounded-full bg-sky-500 shadow-[0_0_8px_rgba(14,165,233,0.45)]" />
                <div>
                  <div className="text-sm font-bold text-[var(--text-primary)] flex flex-wrap items-center gap-2">
                    <span>核心金融量化指标体系</span>
                    <span className="text-xs px-2 py-0.5 rounded bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-slate-700 font-medium font-mono">
                      {suite24Data.total_models} 项指标
                    </span>
                    {onOpenKnowledge && (
                      <button
                        type="button"
                        onClick={() => onOpenKnowledge({ category: 'metric' })}
                        className="text-xs px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 font-medium cursor-pointer transition-colors"
                      >
                        📖 指标公式辞典
                      </button>
                    )}
                    <span className="text-xs px-2 py-0.5 rounded bg-[var(--bg-card)] text-[var(--text-primary)] border border-[var(--border-color)] font-mono font-bold">
                      {suite24Data.ticker}
                    </span>
                  </div>
                  <div className="text-xs text-[var(--text-muted)] mt-0.5">
                    覆盖估值定价、资本效率、偿债信用、现金流与市场动力学 25 项核心量化指标
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void onReloadSuite24(selectedTicker)}
                  className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-[var(--border-color)] hover:border-sky-300 dark:hover:border-sky-500/40 flex items-center gap-1.5 transition-all cursor-pointer shadow-xs"
                >
                  <RefreshIcon className="w-3.5 h-3.5" />
                  <span>重新核算指标</span>
                </button>
              </div>
            </div>

            {/* 4 大核心维度指示条 */}
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 pt-0.5">
              {[
                {
                  id: 'coverage',
                  title: '分析指标覆盖',
                  value: `${suite24Data.total_models} 项指标`,
                  sub: `${calculatedTotal} 项已算出读数`,
                  valColor: 'text-[var(--text-primary)]',
                  role: '指标完整度',
                  detail: '覆盖估值定价、资本成本、偿债预警、财报质量、流动性与现金流。',
                  param_reflection: `共 ${suite24Data.total_models} 项，其中 ${calculatedTotal} 项已用官方财报或日线算出读数，其余缺数据或不适用，逐项状态见“计算模型边界”。`,
                },
                {
                  id: 'latency',
                  title: '数据测算响应',
                  value: `${formatNumber(suite24Data.total_execution_ms, { digits: 1 })} ms`,
                  sub: '本机计算耗时',
                  valColor: 'text-[var(--text-primary)]',
                  role: '计算性能',
                  detail: '由底层量化计算引擎在本机算出，不发起网络请求。',
                  param_reflection: `本次在本机计算共耗时 ${formatNumber(suite24Data.total_execution_ms, { digits: 1 })} 毫秒。耗时只说明计算快慢，与行情、财报是否最新无关，数据日期以页面标注为准。`,
                },
                {
                  id: 'boundary',
                  title: '计算模型边界',
                  value: boundaryTile.value,
                  sub: boundaryTile.sub,
                  valColor: boundaryTile.color,
                  role: '模型稳定性',
                  detail: '内嵌无套利条件、极值收敛与参数合法性约束，缺失真实底稿的模型自动保持待补隔离，严禁虚构默认值。',
                  param_reflection: `当前 ${verifiedCount} 项实算${estimatedCount > 0 ? `、${estimatedCount} 项按估算输入计算` : ''}${partialCount > 0 ? `、${partialCount} 项单期估算` : ''}${nonCorpCount > 0 ? `、${nonCorpCount} 项非企业免测` : ''}${outOfBoundsCount > 0 ? `、${outOfBoundsCount} 项超收敛区间` : ''}，${pendingCount} 项因待补底稿/OHLCV 而诚实隔离。`,
                },
                {
                  id: 'balance',
                  title: '资产负债表勾稽',
                  value: balanceTile.value,
                  sub: balanceTile.sub,
                  valColor: balanceTile.color,
                  role: '报表核对',
                  detail: '官方财报资产负债表三表勾稽平衡核验（非企业资产如 ETF/贵金属自动标识豁免）。',
                  param_reflection: balanceTile.reflection,
                },
              ].map((item) => {
                return (
                  <div
                    key={item.id}
                    className="ice-block p-3 rounded-xl relative group flex flex-col justify-between"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <div className="text-xs text-[var(--text-muted)] font-medium">{item.title}</div>
                      <InfoTooltip
                        title={`${item.title} 详细说明`}
                        size="sm"
                        tone="ice"
                        panelClassName="w-64 p-3"
                      >
                        <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5 mb-1.5">
                          <span className="font-bold text-xs text-[var(--text-primary)]">
                            {item.title}
                          </span>
                          <span className="text-xs px-1.5 py-0.2 rounded bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-slate-700 font-medium shrink-0">
                            {item.role}
                          </span>
                        </div>
                        <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                          {item.detail}
                        </p>
                        <div className="mt-2 p-2 rounded-lg bg-[var(--bg-card)]/80 border border-[var(--border-color)]/60 text-xs text-[var(--text-secondary)] leading-relaxed">
                          <span className="font-semibold text-[var(--text-primary)]">【参数反映情况】：</span>
                          {item.param_reflection}
                        </div>
                      </InfoTooltip>
                    </div>
                    <div className={`text-sm font-bold font-mono ${item.valColor} mt-1`}>
                      {item.value}
                    </div>
                    <div className="text-xs text-[var(--text-secondary)] mt-0.5">{item.sub}</div>
                  </div>
                )
              })}
            </div>

            {/* 核心量化指标 · 投研文字总览 */}
            <div className="ice-block rounded-xl p-4 md:p-5 space-y-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[var(--border-color)]/60">
                <div className="flex items-center gap-2">
                  <span className="w-2 h-2 rounded-full bg-sky-500" />
                  <h4 className="text-xs font-bold text-[var(--text-primary)]">
                    核心量化指标 · 投研文字总览
                  </h4>
                </div>
                <span className="text-xs px-2 py-0.5 rounded-full font-bold bg-sky-50/90 dark:bg-sky-950/40 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-sky-500/30 font-mono">
                  25 项指标交叉核算
                </span>
              </div>

              {/* 4 大维度文字剖析卡片 */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                {/* 1. 估值定价与预期差 */}
                <div className="p-3.5 rounded-xl bg-[var(--surface-color)] border border-[var(--border-color)]/70 space-y-2">
                  <div className="flex items-center justify-between font-bold text-[var(--text-primary)]">
                    <span className="flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-sky-400" />
                      <span>估值定价与市场预期差</span>
                    </span>
                    <span className="text-xs font-mono text-[var(--text-secondary)]">
                      {isCalculated(mDcf?.status) ? (mDcf.output_summary?.split('·')?.[0]?.trim() || 'DCF已实算') : isNonCorp ? '非企业免测' : '待补三表'}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                    {mReverseDcf?.output_summary ? `${mReverseDcf.output_summary}。` : ''}
                    {mDcf?.executive_takeaway || '暂不可用'}
                  </p>
                </div>

                {/* 2. 资本效率与杜邦拆解 */}
                <div className="p-3.5 rounded-xl bg-[var(--surface-color)] border border-[var(--border-color)]/70 space-y-2">
                  <div className="flex items-center justify-between font-bold text-[var(--text-primary)]">
                    <span className="flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-sky-400" />
                      <span>资本效率与杜邦拆解</span>
                    </span>
                    <span className="text-xs font-mono text-[var(--text-secondary)]">
                      {isCalculated(mDupont?.status) ? (mDupont.output_summary?.split('·')?.[0]?.trim() || 'ROE已核验') : mDupont?.status === 'NOT_APPLICABLE_NON_CORPORATE' ? '非企业免测' : '待补三表'}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                    {mWacc?.output_summary ? `${mWacc.output_summary}。` : ''}
                    {mDupont?.executive_takeaway || '暂不可用'}
                  </p>
                </div>

                {/* 3. 偿债信用与资产负债表勾稽 */}
                <div className="p-3.5 rounded-xl bg-[var(--surface-color)] border border-[var(--border-color)]/70 space-y-2">
                  <div className="flex items-center justify-between font-bold text-[var(--text-primary)]">
                    <span className="flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-sky-400" />
                      <span>资产负债结构与偿债分析</span>
                    </span>
                    <span className="text-xs font-mono text-[var(--text-secondary)]">
                      {balanceTile.value}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                    {mAltman?.output_summary ? `${mAltman.output_summary}。` : ''}
                    {balanceTile.reflection}
                  </p>
                </div>

                {/* 4. 现金流创造与盈利质量 */}
                <div className="p-3.5 rounded-xl bg-[var(--surface-color)] border border-[var(--border-color)]/70 space-y-2">
                  <div className="flex items-center justify-between font-bold text-[var(--text-primary)]">
                    <span className="flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-sky-400" />
                      <span>自由现金流与盈利质量</span>
                    </span>
                    <span className="text-xs font-mono text-[var(--text-secondary)]">
                      {isCalculated(mBuffett?.status) ? (mBuffett.output_summary?.split('·')?.[0]?.trim() || '盈余已实算') : mBuffett?.status === 'NOT_APPLICABLE_NON_CORPORATE' ? '非企业免测' : '待补三表'}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                    {mBuffett?.output_summary ? `${mBuffett.output_summary}。` : ''}
                    {mBuffett?.executive_takeaway || '暂不可用'}
                  </p>
                </div>
              </div>
            </div>

            {/* 详细指标展开/折叠控制器 */}
            <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pt-1 border-t border-[var(--border-color)]/60">
              <div className="text-xs text-[var(--text-muted)]">
                {showDetailedIndicators
                  ? '当前已展开 25 项量化指标详细底稿与测算参数，支持按分类过滤与多参数下钻'
                  : '25 项量化指标详细测算底稿已默认折叠，如需详细查看具体参数请点击右侧展开'}
              </div>

              <button
                type="button"
                onClick={() => setShowDetailedIndicators(!showDetailedIndicators)}
                className={`px-4 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer flex items-center gap-2 shadow-sm ${
                  showDetailedIndicators
                    ? 'bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] border border-[var(--border-color)]'
                    : 'bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white'
                }`}
              >
                <span>{showDetailedIndicators ? '▲ 收起 25 项量化指标详细底稿' : '▼ 展开查看 25 项量化指标详细底稿 (点击展开)'}</span>
                {showDetailedIndicators ? <ChevronUpIcon className="w-3.5 h-3.5" /> : <ChevronDownIcon className="w-3.5 h-3.5" />}
              </button>
            </div>

            {/* 当展开时，呈现分类筛选器与 25 项指标卡片明细 */}
            {showDetailedIndicators && (
              <div className="space-y-4 pt-3 border-t border-[var(--border-color)]/60">
                {/* 分类筛选器与全量展开/收起按钮 */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-xs text-[var(--text-muted)] font-medium mr-1">分类过滤:</span>
                    {[
                      { key: 'ALL', label: '全部指标 (25)' },
                      { key: '估值走廊模型群', label: '估值走廊指标 (7)' },
                      { key: '资本成本与杜邦拆解群', label: '资本效率与杜邦 (5)' },
                      { key: '信用与破产预警群', label: '信用与破产预警 (2)' },
                      { key: '法证与舞弊排查群', label: '财报质量与勾稽 (3)' },
                      { key: '微观流动性与波动率群', label: '流动性与波动率 (2)' },
                      { key: '资产配置与衍生品群', label: '资产配置与衍生品 (4)' },
                      { key: '趋势选股与形态收敛群', label: '形态选股与突破 (1)' },
                      { key: '商业质量与所有者收益群', label: '所有者收益与商业质量 (1)' },
                    ].map(cat => (
                      <button
                        key={cat.key}
                        type="button"
                        onClick={() => setSuiteCategoryFilter(cat.key)}
                        className={`text-xs px-2.5 py-1 rounded-lg transition-all cursor-pointer font-medium ${
                          suiteCategoryFilter === cat.key
                            ? 'bg-gradient-to-r from-sky-600 to-blue-600 text-white shadow-sm'
                            : 'bg-[var(--bg-card)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] border border-[var(--border-color)] hover:border-sky-300 dark:hover:border-sky-500/40'
                        }`}
                      >
                        {cat.label}
                      </button>
                    ))}
                  </div>

                  <button
                    type="button"
                    onClick={() => setAllModelsExpanded(!allModelsExpanded)}
                    className="text-xs px-3 py-1 rounded-lg bg-[var(--bg-card)] hover:bg-sky-50 dark:hover:bg-sky-900/30 text-[var(--text-secondary)] hover:text-sky-700 dark:hover:text-sky-300 border border-[var(--border-color)] transition-all font-medium cursor-pointer shrink-0 flex items-center gap-1"
                  >
                    <span>{allModelsExpanded ? '收起全部参数矩阵' : '全量展开参数矩阵'}</span>
                    {allModelsExpanded ? <ChevronUpIcon className="w-3 h-3" /> : <ChevronDownIcon className="w-3 h-3" />}
                  </button>
                </div>

                {/* 25 项指标卡片网格 */}
                <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
                  {suite24Data.models
                    .filter(m => suiteCategoryFilter === 'ALL' || m.category === suiteCategoryFilter)
                    .map((m, idx) => {
                      const isExpanded = expandedModelIds[m.model_id] ?? allModelsExpanded
                      const params = m.parameter_interpretations || []

                      return (
                        <div
                          key={m.model_id}
                          className="ice-block hover:border-sky-400/60 dark:hover:border-sky-500/50 rounded-xl p-4 flex flex-col justify-between transition-all space-y-3"
                        >
                          <div className="space-y-3">
                            {/* 卡片顶部：编号、指标名称、感叹号与状态 */}
                            <div className="flex items-start justify-between gap-2">
                              <div className="flex items-center gap-2 relative min-w-0">
                                <span className="text-xs font-mono font-bold px-1.5 py-0.5 rounded bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/80 dark:border-slate-700 shrink-0">
                                  #{idx + 1 < 10 ? `0${idx + 1}` : idx + 1}
                                </span>
                                <h5 className="text-xs font-bold text-[var(--text-primary)] leading-tight truncate">
                                  {m.name_zh}
                                </h5>

                                <InfoTooltip
                                  title={`${m.name_zh} 指标定位与参数反映情况`}
                                  size="sm"
                                  tone="ice"
                                  panelClassName="w-80 p-3.5 space-y-2"
                                >
                                  <div className="flex items-center justify-between border-b border-[var(--border-color)]/60 pb-1.5">
                                    <div className="flex items-center gap-1.5 min-w-0">
                                      <span className="font-mono font-bold text-xs text-[var(--text-primary)]">
                                        #{idx + 1}
                                      </span>
                                      <span className="text-xs font-bold text-[var(--text-primary)] truncate">
                                        {m.name_zh}
                                      </span>
                                    </div>
                                    <span className="text-xs px-1.5 py-0.2 rounded bg-sky-50/90 dark:bg-slate-800/90 text-sky-700 dark:text-sky-300 border border-sky-200/70 dark:border-slate-700 font-medium shrink-0">
                                      {m.category}
                                    </span>
                                  </div>

                                  <div className="text-xs text-[var(--text-secondary)] leading-relaxed space-y-0.5">
                                    <span className="text-xs font-bold text-[var(--text-primary)] block">【指标用途与金融含义】：</span>
                                    <p>{m.theory_origin}</p>
                                  </div>

                                  {m.executive_takeaway && (
                                    <div className="text-xs text-[var(--text-secondary)] leading-relaxed bg-[var(--bg-card)]/80 border-l-2 border-sky-500 p-2 rounded-r-lg space-y-0.5">
                                      <span className="text-xs font-bold text-sky-700 dark:text-sky-300 block">【投研研判与启示】：</span>
                                      <p>{m.executive_takeaway}</p>
                                    </div>
                                  )}

                                  {m.core_param_reflection && (
                                    <div className="text-xs text-[var(--text-secondary)] leading-relaxed bg-[var(--bg-card)]/80 p-2 rounded-lg border border-[var(--border-color)]/60 space-y-1">
                                      <span className="text-xs font-bold text-[var(--text-primary)] block">【核心参数反映情况】：</span>
                                      <p>{m.core_param_reflection}</p>
                                    </div>
                                  )}
                                </InfoTooltip>
                              </div>

                              <div className="flex items-center gap-1.5 shrink-0">
                                <span className="text-xs px-1.5 py-0.2 rounded font-mono text-[var(--text-muted)] bg-[var(--surface-color)] border border-[var(--border-color)]">
                                  {formatNumber(m.execution_ms, { digits: 1 })} ms
                                </span>
                                <span
                                  className={`flex items-center gap-0.5 text-xs px-1.5 py-0.2 rounded font-semibold border ${
                                    m.status === 'CALCULATED_VERIFIED'
                                      ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                                      : m.status === 'CALCULATED_ESTIMATED'
                                        ? 'bg-teal-50 dark:bg-teal-950/50 text-teal-700 dark:text-teal-300 border-teal-200 dark:border-teal-500/35'
                                      : m.status === 'SINGLE_PERIOD_PARTIAL'
                                        ? 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-500/35'
                                        : m.status === 'NOT_APPLICABLE_NON_CORPORATE'
                                          ? 'bg-purple-50 dark:bg-purple-950/50 text-purple-700 dark:text-purple-300 border-purple-200 dark:border-purple-500/35'
                                          : m.status === 'OUTSIDE_BOUNDS'
                                            ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                                            : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                                  }`}
                                >
                                  {m.status === 'CALCULATED_VERIFIED' && <CheckIcon className="w-2.5 h-2.5" />}
                                  <span>
                                    {m.status === 'CALCULATED_VERIFIED'
                                      ? '已核验'
                                      : m.status === 'CALCULATED_ESTIMATED'
                                        ? '按估算输入计算'
                                      : m.status === 'SINGLE_PERIOD_PARTIAL'
                                        ? '单期估算'
                                        : m.status === 'NOT_APPLICABLE_NON_CORPORATE'
                                          ? '非企业免测'
                                          : m.status === 'OUTSIDE_BOUNDS'
                                            ? '超收敛区间'
                                            : '待补数据'}
                                  </span>
                                </span>
                              </div>
                            </div>

                            {/* 测算成果摘要 */}
                            <div className="p-2 rounded-lg bg-[var(--surface-color)] border border-[var(--border-color)]/70 flex items-center justify-between gap-2">
                              <div className="min-w-0">
                                <div className="text-xs text-[var(--text-muted)] font-medium">测算成果</div>
                                <div className="text-xs font-mono font-bold text-[var(--text-primary)] truncate mt-0.5">
                                  {m.output_summary}
                                </div>
                              </div>
                              <span className="text-xs px-1.5 py-0.2 rounded bg-[var(--bg-card)] text-[var(--text-secondary)] border border-[var(--border-color)] font-medium shrink-0">
                                {m.category.replace('群', '')}
                              </span>
                            </div>

                            {/* 含估算输入时写明哪些输入是估算的 */}
                            {m.estimated_inputs && m.estimated_inputs.length > 0 && (
                              <div className="text-xs text-teal-700 dark:text-teal-300 leading-relaxed">
                                估算输入：{m.estimated_inputs.join('；')}
                              </div>
                            )}

                            {/* 多参数结构化解读矩阵 */}
                            {params.length > 0 && (
                              <div className="space-y-2 pt-1 border-t border-[var(--border-color)]/50">
                                <div className="flex items-center justify-between text-xs">
                                  <span className="font-semibold text-[var(--text-secondary)] text-xs flex items-center gap-1">
                                    <span>参数构成 ({params.length} 项)</span>
                                  </span>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setExpandedModelIds(prev => ({
                                          ...prev,
                                          [m.model_id]: !isExpanded,
                                        }))
                                      }}
                                      className="text-xs text-sky-700 dark:text-sky-300 hover:text-sky-900 dark:hover:text-sky-100 font-medium cursor-pointer flex items-center gap-1"
                                    >
                                      <span>{isExpanded ? '收起参数' : '展开参数解读'}</span>
                                      {isExpanded ? <ChevronUpIcon className="w-3 h-3" /> : <ChevronDownIcon className="w-3 h-3" />}
                                    </button>
                                  </div>

                                  {isExpanded && (
                                    <div className="space-y-2 pt-1">
                                      {params.map((param, pIdx) => {
                                        const statusBg =
                                          param.status_level === 'safe'
                                            ? 'bg-sky-50 dark:bg-sky-950/40 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-500/35'
                                            : param.status_level === 'warning'
                                            ? 'bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                                            : param.status_level === 'critical'
                                            ? 'bg-rose-50 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-500/35'
                                            : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700'

                                        const statusText =
                                          param.status_level === 'safe'
                                            ? '正常'
                                            : param.status_level === 'warning'
                                            ? '关注'
                                            : param.status_level === 'critical'
                                            ? '警惕'
                                            : '参考'

                                        return (
                                          <div
                                            key={param.param_key || pIdx}
                                            className="bg-[var(--surface-color)] border border-[var(--border-color)]/70 rounded-lg p-2.5 space-y-1.5 text-xs"
                                          >
                                            <div className="flex flex-wrap items-center justify-between gap-2">
                                              <div className="flex items-center gap-1.5 min-w-0">
                                                <span className="font-bold text-[var(--text-primary)] text-xs">
                                                  {param.param_name}
                                                </span>
                                                <span className="text-xs font-mono text-[var(--text-muted)]">
                                                  ({param.param_key})
                                                </span>
                                              </div>
                                              <div className="flex items-center gap-1.5 shrink-0">
                                                <span className="font-mono font-bold text-xs text-[var(--text-primary)]">
                                                  {param.param_value}
                                                </span>
                                                <span className={`text-xs px-1.5 py-0.2 rounded border font-medium ${statusBg}`}>
                                                  {statusText}
                                                </span>
                                              </div>
                                            </div>

                                            <div className="text-xs text-[var(--text-muted)] flex items-center gap-1.5">
                                              <span>基准:</span>
                                              <span className="font-mono text-[var(--text-primary)]">{param.benchmark_range}</span>
                                            </div>

                                            <div className="text-xs text-[var(--text-secondary)] bg-[var(--bg-card)] p-1.5 rounded border border-[var(--border-color)]/40 leading-relaxed">
                                              <span className="text-[var(--text-primary)] font-semibold">【参数反映情况】：</span>
                                              {param.economic_intuition}
                                            </div>

                                            <div className="text-xs text-[var(--text-primary)] leading-relaxed pl-2 border-l-2 border-sky-400/70 py-0.5">
                                              <span className="text-sky-700 dark:text-sky-300 font-semibold">【分析启示】：</span>
                                              {param.decision_implication}
                                            </div>
                                        </div>
                                      )
                                    })}
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                        </div>
                      )
                    })}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="ice-panel p-10 text-center text-xs text-[var(--text-muted)] rounded-2xl space-y-3">
            <div className="text-sm font-semibold text-[var(--text-primary)]">
              尚未加载标的 {selectedTicker} 的量化指标数据
            </div>
            <button
              type="button"
              onClick={() => void onReloadSuite24(selectedTicker)}
              className="px-4 py-2 rounded-xl bg-gradient-to-r from-sky-600 to-blue-600 hover:from-sky-500 hover:to-blue-500 text-white font-bold text-xs cursor-pointer shadow-sm transition-all"
            >
              立即全量运算 25 项量化指标
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
