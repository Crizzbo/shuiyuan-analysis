import { useCallback, useEffect, useMemo, useState } from 'react'
import type {
  CommonParam,
  ParamHistoryItem,
  GrowthEvidence,
  IndustryParamSpec,
  IndustryParamValue,
  IndustryParams,
  ValuationParamChange,
  ValuationParamUnit,
  ValuationParamsCatalog,
  VolatilityEvidence,
  CapexProxyEvidence,
} from '../types/api'
import { api, loadErrorOf } from '../services/api'
import { formatDeviceTime, formatNumber, formatPct } from '../utils/format'
import { getErrorMessage, showToast } from '../utils/toast'
import { ConfirmButton, LoadErrorNotice, PageHeader, RefreshIcon, SearchIcon, SettingsIcon } from './common'

interface ValuationParamsTabProps {
  refreshKey?: number
}

const CARD = 'rounded-xl border border-[var(--border-color)] bg-[var(--bg-card)]'
const CHIP = 'inline-flex items-center rounded-md px-1.5 py-0.5 text-xs font-semibold border'

/** 页面显示值：pp/pct 按百分数，x 加“倍” */
function formatValue(value: unknown, unit: ValuationParamUnit): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (typeof value !== 'number') return String(value)
  if (unit === 'pp') return `${formatNumber(value * 100, { digits: 2, signed: true })} 个百分点`
  if (unit === 'pct') return formatPct(value * 100, { digits: 2 })
  if (unit === 'x') return `${value} 倍`
  return String(value)
}

/** 输入框里的数：pp/pct 用百分数输入（最多 4 位小数），保存时换回小数 */
function toInput(value: unknown, unit: ValuationParamUnit): string {
  if (typeof value !== 'number') return ''
  return unit === 'pp' || unit === 'pct' ? String(Math.round(value * 1000000) / 10000) : String(value)
}

function fromInput(text: string, unit: ValuationParamUnit): number | null {
  const n = Number(text)
  if (text.trim() === '' || !Number.isFinite(n)) return null
  return unit === 'pp' || unit === 'pct' ? Math.round(n * 10000) / 1000000 : n
}

function inputSuffix(unit: ValuationParamUnit): string {
  return unit === 'pp' ? '个百分点' : unit === 'pct' ? '%' : unit === 'x' ? '倍' : ''
}

function rangeText(min: number | null, max: number | null, unit: ValuationParamUnit): string {
  if (min === null || max === null) return ''
  return `可填 ${toInput(min, unit)} 到 ${toInput(max, unit)}${inputSuffix(unit)}`
}

function NumberEditor({
  value, unit, min, max, integer, busy, onSave,
}: {
  value: unknown
  unit: ValuationParamUnit
  min: number | null
  max: number | null
  integer: boolean
  busy: boolean
  onSave: (v: number) => void
}) {
  const [text, setText] = useState(toInput(value, unit))
  useEffect(() => setText(toInput(value, unit)), [value, unit])
  const parsed = fromInput(text, unit)
  const outOfRange = parsed !== null && ((min !== null && parsed < min) || (max !== null && parsed > max))
  const notInteger = integer && parsed !== null && !Number.isInteger(parsed)
  const changed = parsed !== null && parsed !== value
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <input
        type="number"
        step={integer ? 1 : 'any'}
        value={text}
        onChange={(e) => setText(e.target.value)}
        className={`w-24 rounded-md border px-2 py-1 text-xs font-mono bg-[var(--surface-color)] text-[var(--text-primary)] ${outOfRange || notInteger ? 'border-rose-400' : 'border-[var(--border-color)]'}`}
        aria-label="参数值"
        title={rangeText(min, max, unit)}
      />
      <span className="text-xs text-[var(--text-muted)]">{inputSuffix(unit)}</span>
      {notInteger && <span className="text-xs text-rose-600 dark:text-rose-400">须为整数</span>}
      <button
        type="button"
        disabled={!changed || outOfRange || notInteger || parsed === null || busy}
        onClick={() => parsed !== null && onSave(parsed)}
        className="rounded-md border border-sky-400/70 px-2 py-1 text-xs font-semibold text-sky-700 dark:text-sky-300 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
      >
        保存
      </button>
    </div>
  )
}

function Toggle({ checked, busy, onChange, label }: { checked: boolean; busy: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="inline-flex items-center gap-2 cursor-pointer text-xs">
      <input type="checkbox" checked={checked} disabled={busy} onChange={(e) => onChange(e.target.checked)} aria-label={label} />
      <span className="text-[var(--text-secondary)]">{checked ? '是' : '否'}</span>
    </label>
  )
}

function GrowthEvidenceBlock({ ev }: { ev: GrowthEvidence }) {
  if (!ev || ev.companies === undefined) return <p className="text-xs text-[var(--text-muted)]">本行业在 SEC 年报样本里没有公司，未做检验。</p>
  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-1 text-xs">
      <span>样本公司 <b>{ev.companies}</b> 家，{ev.sample_pairs ?? '—'} 个公司年</span>
      <span>2016 年前偏差 <b>{ev.train_bias_pp ?? '—'}</b> 个百分点</span>
      <span>2017 年后偏差 <b>{ev.test_bias_pp ?? '—'}</b> 个百分点</span>
      <span>检验误差 <b>{ev.test_mae_pp ?? '—'} → {ev.test_mae_corrected_pp ?? '—'}</b></span>
      <span className="col-span-2 sm:col-span-4">
        结论：<b>{ev.verdict}</b>
        {ev.applied_correction ? `，采用 ${formatValue(ev.applied_correction, 'pp')}` : ''}
        <span className="text-[var(--text-muted)]">（偏差 = 按全市场规律预测减实际，正数表示规律偏高）</span>
      </span>
    </div>
  )
}

function VolatilityEvidenceBlock({ ev }: { ev: VolatilityEvidence }) {
  if (!ev || ev.companies === undefined) return <p className="text-xs text-[var(--text-muted)]">本行业在 SEC 年报样本里年份不足，未做检验。</p>
  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-1 text-xs">
      <span>样本公司 <b>{ev.companies}</b> 家</span>
      <span>营收逐年变化波动 <b>{ev.revenue_change_volatility_pp}</b> 个百分点</span>
      <span>营业利润率波动 <b>{ev.operating_margin_volatility_pp}</b> 个百分点</span>
      <span>营收单年降超 10% 的年份 <b>{Math.round((ev.revenue_drop_over_10pct_share ?? 0) * 100)}%</b></span>
      <span className="col-span-2 sm:col-span-4">数据上是否像周期行业：<b>{ev.data_says_cyclical ? '是' : '否'}</b></span>
    </div>
  )
}

function CapexProxyEvidenceBlock({ ev }: { ev: CapexProxyEvidence }) {
  if (!ev || ev.companies === undefined) return <p className="text-xs text-[var(--text-muted)]">本行业在 SEC 年报样本里没有资本开支与折旧都齐的公司，按全市场比值。</p>
  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-1 text-xs">
      <span>样本公司 <b>{ev.companies}</b> 家</span>
      <span>行业中位 <b>{formatValue(ev.median_ratio ?? null, 'x')}</b>（四分位 {formatValue(ev.p25_ratio ?? null, 'x')}–{formatValue(ev.p75_ratio ?? null, 'x')}）</span>
      <span>留一误差：本行业比值 <b>{ev.loo_error_industry_pct ?? '—'}%</b></span>
      <span>全市场比值 <b>{ev.loo_error_market_pct ?? '—'}%</b></span>
      <span className="col-span-2 sm:col-span-4">结论：<b>{ev.verdict}</b>，用 {formatValue(ev.applied_ratio ?? null, 'x')}
        <span className="text-[var(--text-muted)]">（误差 = 用其他公司的比值乘本公司折旧去估资本开支，与实际相差的中位）</span>
      </span>
    </div>
  )
}

function ParamRow({
  spec, item, industry, busy, onChange,
}: {
  spec: IndustryParamSpec
  item: IndustryParamValue
  industry: IndustryParams
  busy: boolean
  onChange: (c: ValuationParamChange) => void
}) {
  const [open, setOpen] = useState(false)
  const editable = spec.kind === 'membership' || spec.kind === 'industry_number'
  return (
    <div className="py-2.5 border-b border-[var(--border-color)] last:border-b-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-sm font-semibold text-[var(--text-primary)]">{spec.label}</span>
            {item.overridden && <span className={`${CHIP} border-amber-300 text-amber-700 dark:text-amber-300`}>本机已改</span>}
          </div>
          <div className="text-xs text-[var(--text-muted)]">
            出处：{spec.source}
            {item.source_detail ? `；本行业：${item.source_detail}` : ''}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {spec.kind === 'membership' && (
            <Toggle
              checked={Boolean(item.value)}
              busy={busy}
              label={spec.label}
              onChange={(v) => item.edit_path && onChange({ action: 'membership', path: item.edit_path, industry: industry.industry_id, member: v })}
            />
          )}
          {spec.kind === 'industry_number' && (
            <>
              {!item.in_table && <span className="text-xs text-[var(--text-muted)]">{item.missing_text}</span>}
              <NumberEditor
                value={item.value}
                unit={spec.unit}
                min={spec.min}
                max={spec.max}
                integer={spec.integer}
                busy={busy}
                onSave={(v) => item.edit_path && onChange({ action: 'set', path: item.edit_path, value: v })}
              />
            </>
          )}
          {spec.kind === 'readonly' && <span className="text-xs text-[var(--text-secondary)]">{String(item.value ?? '—')}</span>}
          {editable && item.overridden && item.edit_path && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onChange(spec.kind === 'membership'
                ? { action: 'reset', path: item.edit_path as string, industry: industry.industry_id }
                : { action: 'reset', path: item.edit_path as string })}
              className="text-xs underline text-[var(--text-muted)] cursor-pointer"
              title="撤销本机修改，回到参数文件原值"
            >
              撤销（原值 {formatValue(item.base_value, spec.unit)}）
            </button>
          )}
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            className="text-xs text-sky-700 dark:text-sky-300 cursor-pointer"
            aria-expanded={open}
          >
            {open ? '收起依据' : '看依据'}
          </button>
        </div>
      </div>
      {open && (
        <div className="mt-2 space-y-2 rounded-lg bg-[var(--surface-color)] p-2.5 text-[var(--text-secondary)]">
          {spec.hint && <p className="text-xs">{spec.hint}</p>}
          {spec.evidence === 'growth' && <GrowthEvidenceBlock ev={(item.evidence || {}) as GrowthEvidence} />}
          {spec.evidence === 'volatility' && <VolatilityEvidenceBlock ev={(item.evidence || {}) as VolatilityEvidence} />}
          {spec.evidence === 'capex_proxy' && <CapexProxyEvidenceBlock ev={(item.evidence || {}) as CapexProxyEvidence} />}
          {item.notes?.map((n) => <p key={n} className="text-xs">{n}</p>)}
          {spec.explanation && <p className="text-xs leading-relaxed whitespace-pre-wrap">{spec.explanation}</p>}
          {editable && spec.unit !== undefined && spec.min !== null && (
            <p className="text-xs text-[var(--text-muted)]">{rangeText(spec.min, spec.max, spec.unit)}</p>
          )}
        </div>
      )}
    </div>
  )
}

function CommonRow({ p, busy, onChange }: { p: CommonParam; busy: boolean; onChange: (c: ValuationParamChange) => void }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="py-2.5 border-b border-[var(--border-color)] last:border-b-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-sm font-semibold text-[var(--text-primary)]">{p.label}</span>
            {p.overridden && <span className={`${CHIP} border-amber-300 text-amber-700 dark:text-amber-300`}>本机已改</span>}
          </div>
          <div className="text-xs text-[var(--text-muted)]">出处：{p.source}</div>
        </div>
        <div className="flex items-center gap-2">
          {typeof p.value === 'boolean' ? (
            <Toggle checked={p.value} busy={busy} label={p.label} onChange={(v) => onChange({ action: 'set', path: p.edit_path, value: v })} />
          ) : (
            <NumberEditor value={p.value} unit={p.unit} min={p.min} max={p.max} integer={p.integer} busy={busy}
              onSave={(v) => onChange({ action: 'set', path: p.edit_path, value: v })} />
          )}
          {p.overridden && (
            <button type="button" disabled={busy} onClick={() => onChange({ action: 'reset', path: p.edit_path })}
              className="text-xs underline text-[var(--text-muted)] cursor-pointer">
              撤销（原值 {formatValue(p.base_value, p.unit)}）
            </button>
          )}
          {p.explanation && (
            <button type="button" onClick={() => setOpen((o) => !o)} className="text-xs text-sky-700 dark:text-sky-300 cursor-pointer" aria-expanded={open}>
              {open ? '收起说明' : '看说明'}
            </button>
          )}
        </div>
      </div>
      {open && <p className="mt-2 rounded-lg bg-[var(--surface-color)] p-2.5 text-xs leading-relaxed text-[var(--text-secondary)]">{p.explanation}</p>}
    </div>
  )
}

/** 修改记录：中文名 + 按页面单位写的前后值；行业名单写“某行业加入/移出某组” */
function historyText(h: ParamHistoryItem): string {
  const verb = h.action === 'reset' ? '撤销' : '修改'
  const label = h.label || '一项估值参数'
  const changes = h.membership_changes ?? []
  if (changes.length > 0) {
    return `${verb}：${changes.map((c) => `${c.industry}${c.member ? '加入' : '移出'}「${label}」名单`).join('；')}`
  }
  if (Array.isArray(h.before) || Array.isArray(h.after)) return `${verb}「${label}」名单`
  return `${verb}「${label}」：${formatValue(h.before, h.unit)} → ${formatValue(h.after, h.unit)}`
}

function industryBadges(ind: IndustryParams): string[] {
  const by = Object.fromEntries(ind.params.map((p) => [p.key, p]))
  const out: string[] = []
  const g = by.growth_correction?.value
  if (typeof g === 'number' && g !== 0) out.push(`增速${g < 0 ? '上调' : '下调'} ${formatNumber(Math.abs(g * 100), { digits: 1 })} 个百分点`)
  if (by.own_trailing_growth?.value === true) out.push('按自身增速')
  if (by.cyclical?.value === true) out.push('周期')
  if (by.low_risk?.value === true) out.push('低风险')
  return out
}

export function ValuationParamsTab({ refreshKey }: ValuationParamsTabProps = {}) {
  const [catalog, setCatalog] = useState<ValuationParamsCatalog | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [view, setView] = useState<'industry' | 'common'>('industry')
  const [selected, setSelected] = useState('software')
  const [query, setQuery] = useState('')
  const [reloadTick, setReloadTick] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    api.getValuationParams(controller.signal)
      .then((res) => {
        setError(loadErrorOf(res))
        if (res.ok) setCatalog(res.data)
      })
      .catch((err) => {
        if (!controller.signal.aborted) setError(getErrorMessage(err))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [refreshKey, reloadTick])

  const apply = useCallback(async (change: ValuationParamChange) => {
    setBusy(true)
    try {
      const res = await api.updateValuationParam(change)
      if (!res.ok) {
        showToast({ type: 'error', title: '修改没有保存', message: res.error?.message || '服务没有接受这次修改' })
        return
      }
      setCatalog(res.data.catalog)
      showToast(change.action === 'reset' || change.action === 'reset_all'
        ? { type: 'success', title: '已撤销', message: '之后的估值按参数文件原值计算' }
        : { type: 'success', title: '已保存', message: '之后的估值按新参数计算' })
    } catch (err) {
      showToast({ type: 'error', title: '修改没有保存', message: getErrorMessage(err) })
    } finally {
      setBusy(false)
    }
  }, [])

  const specs = useMemo(() => Object.fromEntries((catalog?.industry_param_specs ?? []).map((s) => [s.key, s])), [catalog])
  const industries = useMemo(() => {
    const q = query.trim().toLowerCase()
    return (catalog?.industries ?? []).filter((i) => !q || i.name_zh.toLowerCase().includes(q) || i.industry_id.includes(q) || i.sample_tickers.some((t) => t.toLowerCase() === q))
  }, [catalog, query])
  const current = catalog?.industries.find((i) => i.industry_id === selected) ?? industries[0]
  const groups = useMemo(() => {
    const out: Record<string, IndustryParamValue[]> = {}
    for (const p of current?.params ?? []) {
      const g = specs[p.key]?.group ?? '其他'
      ;(out[g] ||= []).push(p)
    }
    return out
  }, [current, specs])
  const commonGroups = useMemo(() => {
    const out: Record<string, CommonParam[]> = {}
    for (const p of catalog?.common ?? []) (out[p.group] ||= []).push(p)
    return out
  }, [catalog])

  const overrideCount = catalog?.overrides.length ?? 0

  return (
    <div className="space-y-4" data-testid="valuation-params-tab">
      <PageHeader
        icon={<SettingsIcon />}
        title="估值参数"
        badges={catalog && (
          <>
            <span className={`${CHIP} border-[var(--border-color)] text-[var(--text-secondary)]`}>参数更新于 {catalog.version_label || catalog.version.split('.')[0]}</span>
            {overrideCount > 0 && <span className={`${CHIP} border-amber-300 text-amber-700 dark:text-amber-300`}>本机修改 {overrideCount} 项</span>}
          </>
        )}
        description="每个行业估值用的参数、取值出处与历史年报检验结果；在这里修改只存在本机，随时可撤销"
        actions={
          <>
            {overrideCount > 0 && (
              <ConfirmButton
                label="撤销全部修改"
                confirmLabel="撤销全部"
                title="撤销全部本机修改，回到参数文件原值"
                onConfirm={() => apply({ action: 'reset_all' })}
                className="rounded-lg border border-[var(--border-color)] px-2.5 py-1 text-xs"
              />
            )}
            <button type="button" onClick={() => setReloadTick((t) => t + 1)} className="rounded-lg border border-[var(--border-color)] px-2.5 py-1 text-xs inline-flex items-center gap-1 cursor-pointer">
              <RefreshIcon /> 重新读取
            </button>
          </>
        }
      />

      <LoadErrorNotice message={error} hasStaleData={Boolean(catalog)} subject="估值参数" onRetry={() => setReloadTick((t) => t + 1)} />
      {loading && !catalog && <p className="text-xs text-[var(--text-muted)]">正在读取估值参数…</p>}

      {catalog && (
        <>
          <section className={`${CARD} p-3 text-xs text-[var(--text-secondary)] space-y-1`}>
            <p><b>行业检验的数据：</b>{catalog.evidence.source || '尚未生成行业检验结果'}{catalog.evidence.generated_on ? `（${catalog.evidence.generated_on} 生成）` : ''}</p>
            {catalog.evidence.method?.growth && <p><b>增速修正怎么定：</b>{catalog.evidence.method.growth}</p>}
            {catalog.evidence.method?.volatility && <p><b>周期性怎么看：</b>{catalog.evidence.method.volatility}</p>}
            {catalog.evidence.method?.capex_proxy && <p><b>资本开支按折旧估：</b>{catalog.evidence.method.capex_proxy}</p>}
            {catalog.evidence.survivorship_note && <p className="text-[var(--text-muted)]">{catalog.evidence.survivorship_note}</p>}
          </section>

          <div className="flex gap-1.5" role="tablist">
            {(['industry', 'common'] as const).map((v) => (
              <button key={v} type="button" role="tab" aria-selected={view === v} onClick={() => setView(v)}
                className={`rounded-lg px-3 py-1 text-xs font-semibold border cursor-pointer ${view === v ? 'border-sky-400 text-sky-700 dark:text-sky-300 bg-sky-50 dark:bg-sky-950/40' : 'border-[var(--border-color)] text-[var(--text-secondary)]'}`}>
                {v === 'industry' ? `按行业（${catalog.industries.length} 个）` : `所有行业通用（${catalog.common.length} 项）`}
              </button>
            ))}
          </div>

          {view === 'industry' && current && (
            <div className="grid grid-cols-1 lg:grid-cols-[260px_1fr] gap-4">
              <aside className={`${CARD} p-2 space-y-2 max-h-[40vh] overflow-y-auto lg:max-h-[75vh]`}>
                <label className="flex items-center gap-1.5 rounded-md border border-[var(--border-color)] px-2 py-1">
                  <SearchIcon />
                  <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="行业名或股票代码"
                    className="w-full bg-transparent text-xs outline-none text-[var(--text-primary)]" aria-label="查找行业" />
                </label>
                <ul className="space-y-0.5">
                  {industries.map((ind) => (
                    <li key={ind.industry_id}>
                      <button type="button" onClick={() => setSelected(ind.industry_id)} aria-current={ind.industry_id === current.industry_id ? 'true' : undefined}
                        className={`w-full text-left rounded-md px-2 py-1.5 cursor-pointer ${ind.industry_id === current.industry_id ? 'bg-sky-50 dark:bg-sky-950/40' : 'hover:bg-[var(--surface-color)]'}`}>
                        <div className="flex items-center justify-between gap-1">
                          <span className="text-sm font-semibold text-[var(--text-primary)]">{ind.name_zh}</span>
                          {ind.overridden_count > 0 && <span className="text-xs text-amber-600">已改 {ind.overridden_count}</span>}
                        </div>
                        <div className="flex flex-wrap gap-1 mt-0.5">
                          {industryBadges(ind).map((b) => <span key={b} className="text-xs text-[var(--text-muted)]">{b}</span>)}
                        </div>
                      </button>
                    </li>
                  ))}
                </ul>
              </aside>

              <section className={`${CARD} p-3`}>
                <div className="pb-2 mb-1 border-b border-[var(--border-color)]">
                  <h2 className="text-sm font-bold text-[var(--text-primary)]">{current.name_zh}</h2>
                  <p className="text-xs text-[var(--text-muted)]">
                    SEC 年报检验样本 {current.sec_companies} 家{current.sample_tickers.length ? `：${current.sample_tickers.join('、')}${current.sec_companies > current.sample_tickers.length ? ' 等' : ''}` : ''}
                  </p>
                </div>
                {Object.entries(groups).map(([group, items]) => (
                  <div key={group} className="mt-2">
                    <h3 className="text-xs font-bold uppercase tracking-wide text-[var(--text-muted)]">{group}</h3>
                    {items.map((item) => specs[item.key] && (
                      <ParamRow key={`${current.industry_id}:${item.key}`} spec={specs[item.key]} item={item} industry={current} busy={busy} onChange={apply} />
                    ))}
                  </div>
                ))}
              </section>
            </div>
          )}

          {view === 'common' && (
            <section className={`${CARD} p-3`}>
              {Object.entries(commonGroups).map(([group, items]) => (
                <div key={group} className="mt-2 first:mt-0">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-[var(--text-muted)]">{group}</h3>
                  {items.map((p) => <CommonRow key={p.key} p={p} busy={busy} onChange={apply} />)}
                </div>
              ))}
            </section>
          )}

          {catalog.history.length > 0 && (
            <section className={`${CARD} p-3`}>
              <h3 className="text-xs font-bold text-[var(--text-primary)] mb-1.5">最近的修改</h3>
              <ul className="space-y-0.5 text-xs text-[var(--text-secondary)]">
                {catalog.history.slice(0, 12).map((h, i) => (
                  <li key={`${h.at}-${i}`}>
                    <span className="text-[var(--text-muted)]">{formatDeviceTime(h.at)}</span> {historyText(h)}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  )
}
