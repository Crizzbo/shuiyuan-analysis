import type { CompanyAnalysisData } from '../../types/api'
import { ContractionWaveform } from '../common'

interface QuantitativeProbesCardProps {
  probes: CompanyAnalysisData['quantitative_probes'] | undefined
  assetCategory?: string | null
}

export function QuantitativeProbesCard({ probes, assetCategory }: QuantitativeProbesCardProps) {
  const isNonCorp =
    assetCategory === 'Broad_Or_Sector_ETF' ||
    assetCategory === 'Gold_And_Commodity' ||
    probes?.forensics_m_score_probe?.status === 'NOT_APPLICABLE_NON_CORPORATE' ||
    probes?.credit_kmv_probe?.status === 'NOT_APPLICABLE_NON_CORPORATE'
  const ohlcv = probes?.timing_and_ohlcv_probe
  const sepa = ohlcv?.sepa_telemetry
  const recentCloses = ohlcv?.recent_closes
  const recentDates = ohlcv?.recent_dates
  const archivePeriod = ohlcv?.archive_period
  const currencySym = (sepa?.currency || ohlcv?.currency) === 'JPY' ? '¥' : '$'
  const pivot = sepa?.pivot_price ?? sepa?.pivot_buy_point ?? null
  const currentPrice = sepa?.current_price ?? (recentCloses && recentCloses.length > 0 ? recentCloses[recentCloses.length - 1] : null)
  const vcpCode = sepa?.vcp_contraction_footprint || (recentCloses && recentCloses.length > 0 ? `${recentCloses.length}D` : undefined)

  return (
    <div id="sec-probes" className="scroll-mt-16 ice-panel rounded-2xl p-5 space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-[var(--border-color)]">
        <div className="flex items-center gap-2">
          <span className="w-2.5 h-2.5 rounded-full bg-sky-500 shadow-[0_0_8px_rgba(14,165,233,0.45)]" />
          <h3 className="text-sm font-bold text-[var(--text-primary)]">
            财务结构与定量诊断探针
          </h3>
        </div>
        <span className="text-xs text-[var(--text-muted)]">
          6 大买方级量化审查：报表真伪勾稽 · 债务违约风险 · 趋势形态买点 · 财务舞弊排查 · 市场隐含成长 · 存货周转效率
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* 1. 资产负债表会计恒等式核验 */}
        {(() => {
          const fa = probes?.financial_audit
          const hasAudited = Boolean(fa?.has_audited_statement)
          const balanced = fa?.balance_sheet_balanced === true
          const badgeCls = isNonCorp
            ? 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-500/35'
            : !hasAudited
              ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-500/35'
              : balanced
                ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/35'
                : 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-500/35'
          const badgeLabel = isNonCorp
            ? '非公司实体免审'
            : !hasAudited
              ? '待补官方三表'
              : balanced
                ? '勾稽通过 · 报表无篡改'
                : '勾稽待复核'
          const headline = isNonCorp
            ? 'ETF / 实物资产不适用公司三表'
            : !hasAudited
              ? '本地暂缺经审计三表原档'
              : balanced
                ? '资产 = 负债 + 权益 (100% 平账)'
                : '资产负债表存在勾稽异常'
          return (
            <div className="ice-block rounded-xl p-4 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[var(--text-primary)]">1. 财报真伪与勾稽核验</span>
                  <span className={`text-[10px] px-2 py-0.5 rounded font-semibold ${badgeCls}`}>
                    {badgeLabel}
                  </span>
                </div>
                <div className="text-base font-bold font-mono text-[var(--text-primary)] mt-2">
                  {headline}
                </div>
              </div>
              <div className="text-[11px] text-[var(--text-muted)] mt-2 pt-2 border-t border-[var(--border-color)]/40 truncate">
                {isNonCorp
                  ? '按净值穿透 / 实物与宏观因子框架定价'
                  : !hasAudited
                    ? '已拦截无底账默认假设；请从采集中心补齐 SEC/东证三表'
                    : `底账来源：${fa?.source_filing || '等待官方原档'}`}
              </div>
              {fa?.scheduled_calculation && (
                <div className="text-xs text-[var(--text-muted)] mt-1.5" title={fa.scheduled_calculation.source_path}>
                  期末总资产收益率 (ROA) <strong className="text-[var(--text-primary)]">{(fa.scheduled_calculation.roa * 100).toFixed(2)}%</strong>
                  <span className="ml-2">报告期 {fa.scheduled_calculation.period}</span>
                </div>
              )}
            </div>
          )
        })()}

        {/* 2. 信用风险与偿债能力 (KMV-Merton) */}
        {(() => {
          const ck = probes?.credit_kmv_probe
          const dd = ck?.distance_to_default_DD
          const st = ck?.status
          const isNonCorpCredit = isNonCorp || st === 'NOT_APPLICABLE_NON_CORPORATE'
          const hasDD = typeof dd === 'number' && Number.isFinite(dd)
          const badgeCls = isNonCorpCredit
            ? 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-500/35'
            : hasDD
              ? dd >= 3.0
                ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/35'
                : 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-500/35'
              : 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-500/35'
          const badgeLabel = isNonCorpCredit
            ? '非企业实体不适用'
            : hasDD
              ? dd >= 3.0
                ? '信用极优 · 违约风险低'
                : '留意偿债波动'
              : st === 'REQUIRES_JP_RF_BASELINE'
                ? '待补JPY基准利率'
                : '待补债务与股本'
          const headline = isNonCorpCredit
            ? '无公司有息债务与违约结构'
            : hasDD
              ? `违约安全距离 ${dd.toFixed(1)} σ`
              : '暂缓违约距离推演'
          const footerText = isNonCorpCredit
            ? ck?.note || 'ETF/大宗信托不适用企业违约距离模型'
            : hasDD
              ? `${ck?.volatility_basis_zh || 'KMV 测算'} · 资产安全缓冲已实算`
              : ck?.note || '缺少完整有息负债、市值或无风险利率基准，暂不做违约结论'
          return (
            <div className="ice-block rounded-xl p-4 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-1.5">
                  <span className="text-xs font-semibold text-[var(--text-primary)]">2. 债务偿付与违约安全度</span>
                  <span className={`text-[10px] px-2 py-0.5 rounded font-semibold shrink-0 ${badgeCls}`}>
                    {badgeLabel}
                  </span>
                </div>
                <div className="text-base font-bold font-mono text-[var(--text-primary)] mt-2">
                  {headline}
                </div>
              </div>
              <div className="text-[11px] text-[var(--text-secondary)] mt-2 pt-2 border-t border-[var(--border-color)]/40 truncate" title={footerText}>
                {footerText}
              </div>
            </div>
          )
        })()}

        {/* 3. 趋势形态与买点结构 (OHLCV 真实走势与 VCP 收敛) */}
        <div className="ice-block rounded-xl p-3 flex flex-col justify-between space-y-2">
          <div className="flex items-center justify-between px-1">
            <span className="text-xs font-semibold text-[var(--text-primary)]">3. 技术买点与价格走势</span>
            <span
              className={`text-[10px] px-2 py-0.5 rounded font-semibold border ${
                sepa?.is_stage_2 === true
                  ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                  : ohlcv?.status === 'HISTORICAL_ARCHIVE_SERIES'
                  ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                  : 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-500/35'
              }`}
            >
              {sepa?.is_stage_2 === true
                ? '第二阶段主升浪'
                : sepa?.is_stage_2 === false
                ? '均线整固观察'
                : ohlcv?.status === 'HISTORICAL_ARCHIVE_SERIES'
                ? '历史归档序列'
                : '待补日线OHLCV'}
            </span>
          </div>
          <ContractionWaveform
            contractions={sepa?.contractions}
            priceSeries={recentCloses}
            priceDates={recentDates}
            archivePeriod={archivePeriod}
            currencySymbol={currencySym}
            status={ohlcv?.status}
            pivotPrice={pivot}
            currentPrice={currentPrice}
            vcpCode={vcpCode}
            isStage2={sepa?.is_stage_2}
            className="border-0 p-0 bg-transparent shadow-none"
          />
          <div className="text-[11px] text-[var(--text-secondary)] pt-1.5 border-t border-[var(--border-color)]/40 truncate" title={ohlcv?.note}>
            {ohlcv?.note || '待补充历史 OHLCV 日线以核算均线与 VCP 结构'}
          </div>
        </div>

        {/* 4. 法证会计与防舞弊诊断 (Beneish M-Score 8因子) */}
        {(() => {
          const ms = probes?.forensics_m_score_probe
          const isNonCorp = ms?.status === 'NOT_APPLICABLE_NON_CORPORATE'
          const isNoFilings = ms?.status === 'NOT_APPLICABLE_NO_FILINGS' || ms?.status === 'NOT_APPLICABLE'
          const hasScore = !isNonCorp && !isNoFilings && typeof ms?.m_score === 'number'
          const isPartialComp = ms?.data_completeness === 'SINGLE_PERIOD_PARTIAL'
          const badgeText = ms?.is_manipulation_suspect
            ? '存在粉饰风险 (需警惕)'
            : isNonCorp
              ? '非企业实体不适用'
              : isNoFilings
                ? '待补官方三表'
                : hasScore
                  ? isPartialComp
                    ? '单期推演稳健'
                    : '双期审计稳健'
                  : '排查中'
          const badgeCls = ms?.is_manipulation_suspect
            ? 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-500/35'
            : hasScore
              ? isPartialComp
                ? 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-500/35'
                : 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/35'
              : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700'
          const headline = isNonCorp
            ? '不适用企业会计法证排查'
            : isNoFilings
              ? '已拦截无底稿演算'
              : hasScore
                ? `M-Score ${ms!.m_score!.toFixed(3)} (安全线 < -1.78)`
                : 'Beneish 8因子待就绪'
          const footer =
            ms?.note ||
            ms?.comparison_basis_zh ||
            ms?.interpretation_zh ||
            '需具备官方已审计企业三表方可开展 Beneish 8因子排查'
          return (
            <div className="ice-block rounded-xl p-4 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-1.5">
                  <span className="text-xs font-semibold text-[var(--text-primary)]">4. 财务舞弊与粉饰排查</span>
                  <span className={`text-[10px] px-2 py-0.5 rounded font-semibold shrink-0 ${badgeCls}`}>
                    {badgeText}
                  </span>
                </div>
                <div className="text-base font-bold font-mono text-[var(--text-primary)] mt-2">
                  {headline}
                </div>
              </div>
              <div className="text-[11px] text-[var(--text-secondary)] mt-2 pt-2 border-t border-[var(--border-color)]/40 truncate" title={footer}>
                {footer}
              </div>
            </div>
          )
        })()}

        {/* 5. 反向 DCF 市场预期增速 (Reverse DCF 5-Year Implied FCF CAGR) */}
        {(() => {
          const rdcf = probes?.reverse_dcf_probe
          const status = rdcf?.status
          const g = rdcf?.implied_fcf_growth_5y_pct
          let badgeText = '待输入正向FCF'
          let badgeCls = 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700'
          let headline = '暂无收敛结果'
          if (status === 'CONVERGED' && typeof g === 'number') {
            const gStr = `${g >= 0 ? '+' : ''}${g}%`
            headline = `未来 5 年 FCF 年化增速预期 ${gStr}`
            if (g <= 0) {
              badgeText = '隐含负增长/折价'
              badgeCls = 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/35'
            } else if (g <= 12) {
              badgeText = '预期温和合理'
              badgeCls = 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-500/35'
            } else if (g <= 25) {
              badgeText = '计入中高增长'
              badgeCls = 'bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-500/35'
            } else {
              badgeText = '市场成长预期苛刻'
              badgeCls = 'bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-500/35'
            }
          } else if (status === 'NOT_APPLICABLE_NON_CORPORATE') {
            badgeText = '非企业实体不适用'
            badgeCls = 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-500/35'
            headline = '无企业 FCF 反推结构'
          } else if (status === 'REQUIRES_JP_RF_BASELINE') {
            badgeText = '待配置JPY无风险利率'
            headline = '暂缺 JGB 10Y 官方基准'
          } else if (status === 'OUT_OF_BOUNDS' || status === 'OUTSIDE_BOUNDS') {
            badgeText = '超出收敛区间'
            headline = '隐含增速超出 -40%~+90%'
          }
          const footerText = rdcf?.summary_zh || rdcf?.note || '需具备真实正向自由现金流、现价与同币种无风险利率方可推演'
          return (
            <div className="ice-block rounded-xl p-4 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-1.5">
                  <span className="text-xs font-semibold text-[var(--text-primary)]">5. 股价隐含成长预期</span>
                  <span className={`text-[10px] px-2 py-0.5 rounded font-semibold shrink-0 ${badgeCls}`}>
                    {badgeText}
                  </span>
                </div>
                <div className="text-base font-bold font-mono text-[var(--text-primary)] mt-2">
                  {headline}
                </div>
              </div>
              <div className="text-[11px] text-[var(--text-secondary)] mt-2 pt-2 border-t border-[var(--border-color)]/40 truncate" title={footerText}>
                {footerText}
              </div>
            </div>
          )
        })()}

        {/* 6. 存货运转与周转天数 (DIO Efficiency Probe) */}
        {(() => {
          const dio = probes?.inventory_dio_probe
          const isNonCorpDio = isNonCorp || dio?.status === 'NOT_APPLICABLE_NON_CORPORATE'
          const hasDio = dio?.estimated_dio_days !== undefined
          return (
            <div className="ice-block rounded-xl p-4 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[var(--text-primary)]">6. 存货运转与滞销风险</span>
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded font-semibold ${
                      isNonCorpDio
                        ? 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-500/35'
                        : hasDio
                          ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/35'
                          : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700'
                    }`}
                  >
                    {isNonCorpDio ? '非企业实体不适用' : hasDio ? '供应链运转健康' : '轻资产/无实体存货'}
                  </span>
                </div>
                <div className="text-base font-bold font-mono text-[var(--text-primary)] mt-2">
                  {isNonCorpDio
                    ? '不适用实体存货周转'
                    : hasDio
                      ? `周转 ${dio?.estimated_dio_days} 天 (营收占比 ${dio?.inventory_to_revenue_pct}%)`
                      : '轻资产/未披露存货'}
                </div>
              </div>
              <div className="text-[11px] text-[var(--text-secondary)] mt-2 pt-2 border-t border-[var(--border-color)]/40 truncate">
                {dio?.inventory_to_revenue_pct !== undefined
                  ? `存货运营良好：${dio?.dio_health || '无下游压货或大额存货跌价风险'}`
                  : dio?.note || '无实体库存或三表未单独拆分'}
              </div>
            </div>
          )
        })()}
      </div>
    </div>
  )
}
