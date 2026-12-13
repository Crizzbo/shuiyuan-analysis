import React from 'react'
import type { MultiAssetProfile } from '../../types/api'
import { BarChartIcon, CoinsIcon, GlobeIcon, RocketIcon, ShieldCheckIcon, TargetIcon, ZapIcon } from '../common'
import { formatMultiple, formatNumber, formatPct } from '../../utils/format'

interface MultiAssetPenetrationCardProps {
  profile?: MultiAssetProfile | null
  ticker: string
  companyName: string
  hasFinancials?: boolean
  onSelectTicker?: (ticker: string) => void
}

export const MultiAssetPenetrationCard: React.FC<MultiAssetPenetrationCardProps> = ({
  profile,
  ticker,
  companyName,
  hasFinancials = false,
  onSelectTicker,
}) => {
  if (!profile) return null

  const cat = profile.asset_category
  const isETF = cat === 'Broad_Or_Sector_ETF' || Boolean(profile.etf_profile)
  const isCommodity = cat === 'Gold_And_Commodity' || Boolean(profile.commodity_profile)
  const isDividend = cat === 'Dividend_And_Defensive' || Boolean(profile.dividend_profile)
  const isGrowth = !isETF && !isCommodity && !isDividend

  return (
    <section id="sec-multi-asset" className="ice-panel p-6 rounded-2xl space-y-6 shadow-xs">
      {/* 顶栏身份标识与资产分类勋章 */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-sky-200/60 dark:border-sky-800/50">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-[#0284c7] via-[#0369a1] to-[#082f49] border border-[#38bdf8]/40 flex items-center justify-center text-white shadow-xs shrink-0">
            {isETF ? (
              <BarChartIcon className="w-5 h-5 text-sky-200" />
            ) : isCommodity ? (
              <CoinsIcon className="w-5 h-5 text-amber-300" />
            ) : isDividend ? (
              <ShieldCheckIcon className="w-5 h-5 text-emerald-300" />
            ) : (
              <RocketIcon className="w-5 h-5 text-sky-200" />
            )}
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-base font-bold text-[var(--text-primary)]">
                {isETF ? '全球核心指数与主题 ETF 穿透深度分析' : isCommodity ? '黄金与特级贵金属宏观穿透分析' : isDividend ? '高质量自由现金流红利安全分析' : '高成长科技先锋资产评估'}
              </h3>
              <span
                className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                  isETF
                    ? 'bg-purple-100 dark:bg-purple-950/50 text-purple-800 dark:text-purple-300 border-purple-200 dark:border-purple-500/35'
                    : isCommodity
                    ? 'bg-amber-100 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-500/35'
                    : isDividend
                    ? 'bg-emerald-100 dark:bg-emerald-950/50 text-emerald-800 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/35'
                    : 'bg-blue-100 dark:bg-sky-950/50 text-blue-800 dark:text-sky-300 border-blue-200 dark:border-sky-500/35'
                }`}
              >
                {profile.category_name_zh}
              </span>
            </div>
            <p className="text-xs text-[var(--text-secondary)] mt-0.5">
              {isETF
                ? '穿透前十大成分股重叠度、综合费率跟踪误差、风格因子与宏观降息敏感度'
                : isCommodity
                ? '穿透实物金银交割标准、10年期 TIPS 真实利率弹性、央行去美元化储备配置'
                : isDividend
                ? '股息安全边际、自由现金流对分红的覆盖倍数、下行波动与防御能力'
                : '纯本地 0-Token 执行第二阶段主升浪与 VCP 波动收缩形态评估'}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-muted)] font-mono">
          <span>
            资产代码: <span className="font-bold text-[var(--text-primary)]">{ticker}</span> ({companyName})
          </span>
          {profile.data_basis_zh && (
            <span className="px-2 py-0.5 rounded bg-[var(--bg-muted)] text-[10px] text-[var(--text-secondary)] border border-[var(--border-subtle)] font-sans">
              口径: {profile.data_basis_zh}
            </span>
          )}
        </div>
      </div>

      {/* 1. 全球核心指数与主题 ETF 专用穿透面板 */}
      {isETF && profile.etf_profile && (
        <div className="space-y-6">
          {/* 四维核心量化指标卡片 */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="p-3.5 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
              <div className="text-[11px] text-[var(--text-secondary)]">跟踪基准指数</div>
              <div className="text-sm font-bold text-[var(--text-primary)] mt-1 truncate" title={profile.etf_profile.benchmark_index}>
                {profile.etf_profile.benchmark_index}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">再平衡: {profile.etf_profile.rebalance_frequency}</div>
            </div>

            <div className="ice-block p-3.5 rounded-xl">
              <div className="text-[11px] text-[var(--text-secondary)]">综合费率与跟踪误差</div>
              <div className="text-sm font-bold text-purple-700 dark:text-purple-300 mt-1">
                {profile.etf_profile.expense_ratio_pct != null ? formatPct(profile.etf_profile.expense_ratio_pct, { digits: 2 }) : '待核验'}
                {profile.etf_profile.tracking_error_bps != null && (
                  <span className="text-xs font-normal text-[var(--text-secondary)] ml-1">
                    / {profile.etf_profile.tracking_error_bps} bps
                  </span>
                )}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">
                {profile.etf_profile.expense_ratio_pct != null ? '招募说明书基准费率' : '待补公开基金费率披露'}
              </div>
            </div>

            <div className="ice-block p-3.5 rounded-xl">
              <div className="text-[11px] text-[var(--text-secondary)]">资产规模 (AUM) / 持仓数</div>
              <div className="text-sm font-bold text-[var(--text-primary)] mt-1">
                {profile.etf_profile.aum_billions != null ? `$${formatNumber(profile.etf_profile.aum_billions, { digits: 1 })}B` : '待归档'}
                {profile.etf_profile.holdings_count != null && (
                  <span className="text-xs font-normal text-[var(--text-secondary)] ml-1">
                    ({profile.etf_profile.holdings_count}只)
                  </span>
                )}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">
                {profile.etf_profile.aum_billions != null ? '公开规模披露基准' : '未抓包逐日份额规模'}
              </div>
            </div>

            <div className="ice-block p-3.5 rounded-xl">
              <div className="text-[11px] text-[var(--text-secondary)]">Beta 系数 / 股息率</div>
              <div className="text-sm font-bold text-[var(--text-primary)] mt-1">
                {profile.etf_profile.style_factors?.beta_to_sp500 != null
                  ? formatNumber(profile.etf_profile.style_factors.beta_to_sp500, { digits: 2 })
                  : '待测算'}
                {profile.etf_profile.style_factors?.dividend_yield_pct != null && (
                  <span className="text-xs font-normal text-emerald-700 dark:text-emerald-300 ml-1">
                    / {formatPct(profile.etf_profile.style_factors.dividend_yield_pct, { digits: 2 })}
                  </span>
                )}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">
                久期:{' '}
                {profile.etf_profile.style_factors?.interest_rate_duration_years != null
                  ? profile.etf_profile.style_factors.interest_rate_duration_years > 0
                    ? `${profile.etf_profile.style_factors.interest_rate_duration_years}年`
                    : '无久期损耗'
                  : '待披露'}
              </div>
            </div>
          </div>

          {/* 前十大重仓成分股穿透表 */}
          <div className="ice-block p-4 rounded-xl space-y-3">
            <div className="flex items-center justify-between">
              <div className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
                <TargetIcon className="w-4 h-4 text-sky-500 shrink-0" />
                <span>穿透前十大核心重仓成分股与权重分布 (Top 10 Holdings)</span>
              </div>
              <span className="text-[11px] text-[var(--text-secondary)]">
                {profile.etf_profile.top_holdings.length > 0
                  ? `前十集中度: ${formatPct(profile.etf_profile.top_holdings.reduce((acc, h) => acc + h.weight_pct, 0), { digits: 1 })}`
                  : '成分股明细待补全'}
              </span>
            </div>

            {profile.etf_profile.top_holdings.length === 0 ? (
              <div className="px-3 py-4 rounded-lg bg-[var(--bg-muted)]/60 border border-dashed border-[var(--border-color)] text-xs text-[var(--text-secondary)] text-center">
                当前未抓取到该基金/指数的前十大成分股官方持仓权重，已拦截占位模拟数据，不生成虚假重仓清单。
              </div>
            ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-[var(--border-color)] text-[var(--text-secondary)]">
                    <th className="py-2 px-2 font-medium w-10">序号</th>
                    <th className="py-2 px-3 font-medium w-24">标的代码</th>
                    <th className="py-2 px-3 font-medium">成分股名称</th>
                    <th className="py-2 px-3 font-medium text-right w-24">持仓权重</th>
                    <th className="py-2 px-3 font-medium w-48">权重占比分布可视化</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-color)]">
                  {profile.etf_profile.top_holdings.map((holding, idx) => (
                    <tr
                      key={holding.ticker}
                      onClick={() => onSelectTicker?.(holding.ticker)}
                      className={`hover:bg-sky-50/60 dark:hover:bg-sky-900/30 transition-colors ${onSelectTicker ? 'cursor-pointer' : ''}`}
                      title={onSelectTicker ? `点击跳转分析成分股 ${holding.ticker}` : undefined}
                    >
                      <td className="py-2 px-2 text-[var(--text-muted)] font-mono">{idx + 1}</td>
                      <td className="py-2 px-3 font-mono font-bold text-sky-700 dark:text-sky-300 underline decoration-dotted underline-offset-2">
                        {holding.ticker} →
                      </td>
                      <td className="py-2 px-3 text-[var(--text-primary)] font-medium">{holding.name}</td>
                      <td className="py-2 px-3 text-right font-mono font-semibold text-purple-700 dark:text-purple-300">
                        {formatPct(holding.weight_pct, { digits: 1 })}
                      </td>
                      <td className="py-2 px-3">
                        <div className="w-full bg-slate-100 dark:bg-slate-800 h-2 rounded-full overflow-hidden border border-slate-200 dark:border-slate-700">
                          <div
                            className="bg-purple-600 h-full rounded-full"
                            style={{ width: `${Math.min(holding.weight_pct * 4, 100)}%` }}
                          />
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            )}
          </div>

          {/* 宏观降息敏感度与风格雷达 */}
          <div className="ice-block p-4 rounded-xl border-t-2 border-t-purple-500 space-y-2">
            <div className="text-xs font-bold text-purple-800 dark:text-purple-300 flex items-center gap-1.5">
              <ZapIcon className="w-4 h-4 text-purple-600 dark:text-purple-400" />
              <span>宏观降息敏感度与风格因子传导研判</span>
            </div>
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
              {profile.etf_profile.rate_cut_sensitivity}
            </p>
            <div className="flex flex-wrap items-center gap-2 pt-1 text-[11px] text-purple-700 dark:text-purple-300">
              <span className="px-2 py-0.5 rounded bg-[var(--surface-color)] border border-purple-200 dark:border-purple-800">
                风格定位: {profile.etf_profile.style_factors?.market_cap_style || '指数/主题穿透待归档'}
              </span>
              <span className="px-2 py-0.5 rounded bg-[var(--surface-color)] border border-purple-200 dark:border-purple-800">
                标普500相关性:{' '}
                {profile.etf_profile.style_factors?.beta_to_sp500 != null
                  ? profile.etf_profile.style_factors.beta_to_sp500 >= 1.0
                    ? '高贝塔放大'
                    : '低贝塔防御'
                  : '相关性待测算'}
              </span>
            </div>
          </div>
        </div>
      )}

      {/* 2. 黄金与特级贵金属大宗商品专用穿透面板 */}
      {isCommodity && profile.commodity_profile && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="p-3.5 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
              <div className="text-[11px] text-[var(--text-secondary)]">
                {profile.commodity_profile.live_10y_nominal_yield_pct != null
                  ? '10Y 实际(TIPS) / 名义利率'
                  : '真实利率负弹性 (10Y TIPS)'}
              </div>
              <div className="text-sm font-bold text-amber-700 mt-1">
                {profile.commodity_profile.real_yield_10y_tips_pct != null
                  ? formatPct(profile.commodity_profile.real_yield_10y_tips_pct, { digits: 2 })
                  : '待核验'}
                {profile.commodity_profile.real_yield_elasticity != null && (
                  <span className="text-xs font-normal text-[var(--text-secondary)] ml-1">
                    (弹性: {formatNumber(profile.commodity_profile.real_yield_elasticity, { digits: 2 })})
                  </span>
                )}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">
                {profile.commodity_profile.live_10y_nominal_yield_pct != null
                  ? `美债10Y实时(^TNX): ${formatPct(profile.commodity_profile.live_10y_nominal_yield_pct, { digits: 2 })}`
                  : '真实利率下行直接提振估值'}
              </div>
            </div>

            <div className="p-3.5 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
              <div className="text-[11px] text-[var(--text-secondary)]">全球金银比 (Gold/Silver)</div>
              <div className="text-sm font-bold text-[var(--text-primary)] mt-1">
                {profile.commodity_profile.gold_silver_ratio != null
                  ? formatNumber(profile.commodity_profile.gold_silver_ratio, { digits: 1 })
                  : '待联立实时报价'}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">
                {profile.commodity_profile.gold_silver_ratio != null
                  ? '基于 GLD/SLV 或大宗实时比价映射'
                  : '需同时具备 GLD 与 SLV 实时行情'}
              </div>
            </div>

            <div className="p-3.5 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
              <div className="text-[11px] text-[var(--text-secondary)]">实物现货交割溢价</div>
              <div className="text-sm font-bold text-emerald-700 mt-1">
                {profile.commodity_profile.physical_premium_pct != null
                  ? formatPct(profile.commodity_profile.physical_premium_pct, { digits: 2, signed: true })
                  : '待核验'}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">COMEX/伦敦现货交割参考</div>
            </div>

            <div className="p-3.5 rounded-lg bg-[var(--bg-card)] border border-[var(--border-color)]">
              <div className="text-[11px] text-[var(--text-secondary)]">对冲评级 / AISC成本</div>
              <div className="text-sm font-bold text-[var(--text-primary)] mt-1 truncate" title={profile.commodity_profile.inflation_hedge_rating ?? ''}>
                {profile.commodity_profile.aisc_cost_per_oz != null
                  ? `$${profile.commodity_profile.aisc_cost_per_oz}/oz`
                  : 'Tier-0 货币替代'}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">
                {profile.commodity_profile.aisc_cost_per_oz != null ? '特级金矿采矿全维持成本' : '实物贵金属储备框架'}
              </div>
            </div>
          </div>

          {/* 实物储备与金库仓储交付标准 */}
          <div className="ice-block p-4 rounded-xl space-y-3">
            <div className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
              <ShieldCheckIcon className="w-4 h-4 text-amber-500 shrink-0" />
              <span>实物交割标准与金库仓储穿透 (Allocated Vault Delivery)</span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div className="p-3 rounded-lg bg-[var(--surface-color)] border border-[var(--border-color)] space-y-1">
                <div className="text-[var(--text-secondary)]">资产属性与实物背书</div>
                <div className="font-semibold text-[var(--text-primary)]">{profile.commodity_profile.asset_sub_type}</div>
                <div className="text-[11px] text-[var(--text-muted)] mt-0.5">{profile.commodity_profile.backing_type}</div>
              </div>
              <div className="p-3 rounded-lg bg-[var(--surface-color)] border border-[var(--border-color)] space-y-1">
                <div className="text-[var(--text-secondary)]">金库物理托管地与安全性</div>
                <div className="font-semibold text-[var(--text-primary)]">{profile.commodity_profile.vault_location || '未披露'}</div>
                <div className="text-[11px] text-[var(--text-muted)] mt-0.5">{profile.commodity_profile.inflation_hedge_rating}</div>
              </div>
            </div>
          </div>

          {/* 主权央行去美元化储备配置趋势 */}
          <div className="p-4 rounded-xl bg-amber-50/70 dark:bg-amber-950/35 border border-amber-200 dark:border-amber-500/35 space-y-2">
            <div className="text-xs font-bold text-amber-900 dark:text-amber-200 flex items-center gap-1.5">
              <GlobeIcon className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
              <span>主权央行去美元化储备配置动向</span>
            </div>
            <p className="text-xs text-amber-800 dark:text-amber-200/90 leading-relaxed">
              {profile.commodity_profile.central_bank_buying_trend}
            </p>
          </div>
        </div>
      )}

      {/* 3. 高质量自由现金流红利防御资产专用面板 */}
      {isDividend && profile.dividend_profile && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="ice-block p-3.5 rounded-xl">
              <div className="text-[11px] text-[var(--text-secondary)]">股息收益率 (Dividend Yield)</div>
              <div className="text-sm font-bold text-emerald-700 dark:text-emerald-300 mt-1">
                {profile.dividend_profile.dividend_yield_pct != null
                  ? formatPct(profile.dividend_profile.dividend_yield_pct, { digits: 2 })
                  : '待归档'}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">
                {profile.dividend_profile.dividend_yield_pct != null ? '红利防御核心收益基准' : '待补公开派息年化股息率'}
              </div>
            </div>

            <div className="ice-block p-3.5 rounded-xl">
              <div className="text-[11px] text-[var(--text-secondary)]">股利支付率 (Payout Ratio)</div>
              <div className="text-sm font-bold text-[var(--text-primary)] mt-1">
                {profile.dividend_profile.payout_ratio_pct != null
                  ? formatPct(profile.dividend_profile.payout_ratio_pct, { digits: 1 })
                  : '待归档'}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">
                {profile.dividend_profile.payout_ratio_pct != null ? '股息分配健康度参考' : '需三表派息与净利润核验'}
              </div>
            </div>

            <div className="ice-block p-3.5 rounded-xl">
              <div className="text-[11px] text-[var(--text-secondary)]">FCF 自由现金流覆盖倍数</div>
              <div className="text-sm font-bold text-emerald-700 dark:text-emerald-300 mt-1">
                {profile.dividend_profile.free_cash_flow_coverage_ratio != null
                  ? formatMultiple(profile.dividend_profile.free_cash_flow_coverage_ratio, { digits: 1 })
                  : '待核算'}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">经营现金流覆盖稳定性</div>
            </div>

            <div className="ice-block p-3.5 rounded-xl">
              <div className="text-[11px] text-[var(--text-secondary)]">连续分红增长年限</div>
              <div className="text-sm font-bold text-[var(--text-primary)] mt-1">
                {profile.dividend_profile.consecutive_dividend_growth_years != null
                  ? `${profile.dividend_profile.consecutive_dividend_growth_years} 年`
                  : '待归档'}
              </div>
              <div className="text-[10px] text-[var(--text-muted)] mt-1">
                {profile.dividend_profile.downside_volatility_pct != null
                  ? `下行半方差: ${formatPct(profile.dividend_profile.downside_volatility_pct, { digits: 1 })}`
                  : '下行半方差: 待日线长序列测算'}
              </div>
            </div>
          </div>

          <div className="ice-block p-4 rounded-xl border-t-2 border-t-emerald-500 space-y-2">
            <div className="text-xs font-bold text-emerald-800 dark:text-emerald-300 flex items-center gap-1.5">
              <ShieldCheckIcon className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
              <span>防御护城河与安全边际</span>
            </div>
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
              {profile.dividend_profile.defensive_moat_type}
            </p>
          </div>
        </div>
      )}

      {/* 4. 高成长动量股常规状态提示 */}
      {isGrowth && (
        <div className="ice-block p-4 rounded-xl border-t-2 border-t-sky-500 space-y-2">
          <div className="text-xs font-bold text-sky-800 dark:text-sky-300 flex items-center gap-1.5">
            <RocketIcon className="w-4 h-4 text-sky-600 dark:text-sky-400" />
            <span>高成长与科技先锋专有评估通道</span>
          </div>
          <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
            {hasFinancials
              ? '该标的已接入 SEPA 经典主升浪与 VCP 形态分析，并已归档官方三表底稿与多阶段 DCF 估值走廊（见下方各专业分析模块）。'
              : '该标的已进入高成长与科技先锋通道，当前官方三表尚在补齐流程中；已提供行业知识定性定位、日线均线探针及自定义参数试算工具。'}
          </p>
        </div>
      )}
    </section>
  )
}
export default MultiAssetPenetrationCard
