/**
 * 水源分析终端统一格式化与中文语义映射库 (Format & Chinese Terminology SSOT)
 * 遵循 DOC-42 规范：
 * 1. 日志和运行状态统一使用用户设备的系统当地时间：YYYY-MM-DD HH:mm:ss（UTC+XX:XX）
 * 2. 面向用户的分级、状态、筛选项、提示和失败原因统一使用自然中文语义
 */

import { TONE_BADGE, TONE_TEXT } from './marketTone'

/**
 * 消息的重要级别：名称、说明与样式只在这里定义一次，事件页的卡片、筛选项与各处徽章共用。
 * 名称与说明须与 config/news_sources.json 的 importance_levels 一致（scripts/test_dashboard_honesty.py 核对）。
 */
export const EVENT_LEVELS = [
  { id: 'P0', label: '极高影响', hint: '可能冲击整个市场或公司存续的消息', badge: 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800', accent: 'rose' },
  { id: 'P1', label: '重要关注', hint: '业绩、重大合同、并购、管理层变动等', badge: 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800', accent: 'amber' },
  { id: 'P2', label: '一般披露', hint: '公司治理、融资安排等一般披露', badge: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700', accent: 'cyan' },
  { id: 'P3', label: '例行资讯', hint: '例行公告与日常披露', badge: 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 border border-slate-200 dark:border-slate-700', accent: 'slate' },
] as const

/**
 * 将任意 ISO 8601 或时间戳转换为客户端设备的系统当地时间
 * 输出范式：2026-11-14 09:42:07（UTC+09:00）
 */
export function formatDeviceTime(value?: string | number | null): string {
  if (!value) return ''
  const strVal = String(value).trim()
  if (!strVal || strVal === '时间未提供' || strVal === '未知' || strVal === '待补数' || strVal === '待同步') return ''

  // 若仅包含纯日期 (如 2026-11-14)
  if (/^\d{4}-\d{2}-\d{2}$/.test(strVal)) {
    return strVal
  }

  const date = new Date(strVal)
  if (Number.isNaN(date.valueOf())) return strVal

  const pad = (n: number) => String(n).padStart(2, '0')
  const Y = date.getFullYear()
  const M = pad(date.getMonth() + 1)
  const D = pad(date.getDate())
  const h = pad(date.getHours())
  const m = pad(date.getMinutes())
  const s = pad(date.getSeconds())

  // 获取当地时区偏移 (UTC+XX:XX 或 UTC-XX:XX)
  const offsetMin = -date.getTimezoneOffset()
  const sign = offsetMin >= 0 ? '+' : '-'
  const absMin = Math.abs(offsetMin)
  const tzH = pad(Math.floor(absMin / 60))
  const tzM = pad(absMin % 60)
  const tzStr = `UTC${sign}${tzH}:${tzM}`

  return `${Y}-${M}-${D} ${h}:${m}:${s}（${tzStr}）`
}

/**
 * 中文语义字典：全量机器代号转业务直觉中文
 */
export const CHINESE_LABELS: Record<string, string> = {
  // 1. 任务与流水线执行状态
  IDLE: '待机就绪',
  QUEUED: '排队中',
  RUNNING: '运行中',
  STOPPING: '正在安全暂停',
  STOPPED: '已安全暂停',
  SUCCESS: '已完成',
  PARTIAL_SUCCESS: '部分完成',
  FAILED: '执行失败',
  BLOCKED: '待核查',
  CANCELLED: '已取消',
  WAITING_DEPENDENCY: '等待前置任务',
  WAITING: '等待前一阶段',
  SKIPPED: '没有执行',
  CONFIGURED: '配置已更新',
  SUBMITTED: '已提交',
  scheduled: '定时触发',
  manual: '手动触发',

  // 2. 数据状态（行情时效文字不在此处：统一由后端按 config/quote_freshness_labels.json 生成 freshness.text_zh）
  NO_FILING: '缺少财报',
  READY: '数据已就绪',
  ARCHIVED_BASELINE: '基线归档',
  EMPTY: '待初筛',
  collected: '已归档',
  no_data: '暂无数据',
  network_error: '网络失败',
  upstream_error: '上游失败',
  browser_required: '待官方原文核验',

  // 3. 事件与情报分级
  ...Object.fromEntries(EVENT_LEVELS.map((level) => [level.id, level.label])),
  Confirmed_Fact: '官方原文',
  Issuer_Statement: '公司自家发布',
  Corroborated_Report: '媒体报道',
  Unregistered_Source: '来源未登记',
  Unverified_Rumor: '待核实传闻',
  Debunked: '已证伪',
  Pending_Verification: '待核验',
  ARCHIVED: '已归档',

  // 4. 财务与审计平账
  BALANCED: '报表勾稽平衡',
  UNBALANCED: '报表勾稽异常',
  AUDITED: '官方财报已审计',
  UNAUDITED: '未审计财报',
  VALID: '验签通过',
  INVALID: '验签失败',
  PENDING_SYNC: '待同步',
  UPLOADED: '已上传',
  UPLOAD_FAILED: '上传失败',

  // 5. 任务名称不在这里写：由后端按 config/scheduler_tasks.json 下发（任务看板的 name、日志的 task_name）
  MASTER: '总启动',

  // 6. 市场与交易时段
  ALL: '全部市场',
  US: '美股市场 (SEC)',
  JP: '日股市场 (JPX)',
  pre_market: '盘前交易',
  after_hours: '盘后交易',
}

/**
 * 翻译机器代号为自然中文
 */
export function toChinese(key?: string | null): string {
  if (!key) return ''
  return CHINESE_LABELS[key] || key
}

/**
 * 数字统一格式（2026-12-06 起）：缺值一律显示“—”，不显示 0、NaN 或空白；均带千分位。
 * 金额按市场取币种与小数位（美股 $ 两位小数、日股 ¥ 取整）；市场不明时不加币种符号。
 * 页面组件不再直接调用 toFixed / toLocaleString，由 scripts/verify_display_honesty.py 检查。
 */
export const MISSING_VALUE = '—'

const MONEY_STYLE: Record<string, { symbol: string; digits: number }> = {
  US: { symbol: '$', digits: 2 },
  JP: { symbol: '¥', digits: 0 },
}
const UNKNOWN_MONEY_STYLE = { symbol: '', digits: 2 }

interface NumberStyle {
  digits?: number
  signed?: boolean
}

const isFiniteNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)

const moneyStyle = (market?: string | null) => MONEY_STYLE[String(market ?? '').toUpperCase()] ?? UNKNOWN_MONEY_STYLE

// 四舍五入后为 0 的不带正负号，避免出现“-0”“+0.00”
function signOf(v: number, digits: number, signed: boolean): string {
  if (Number(Math.abs(v).toFixed(digits)) === 0) return ''
  return v < 0 ? '-' : signed ? '+' : ''
}

export function currencySymbol(market?: string | null): string {
  return moneyStyle(market).symbol
}

/** 千分位数字；signed 时正数带“+”。 */
export function formatNumber(v: number | null | undefined, { digits = 0, signed = false }: NumberStyle = {}): string {
  if (!isFiniteNumber(v)) return MISSING_VALUE
  const body = Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
  return `${signOf(v, digits, signed)}${body}`
}

/** 金额：按市场取币种符号与小数位；signed 时正数带“+”，负数为“-$1,234.50”。 */
export function formatMoney(v: number | null | undefined, market?: string | null, { digits, signed = false }: NumberStyle = {}): string {
  if (!isFiniteNumber(v)) return MISSING_VALUE
  const style = moneyStyle(market)
  const places = digits ?? style.digits
  return `${signOf(v, places, signed)}${style.symbol}${formatNumber(Math.abs(v), { digits: places })}`
}

/**
 * 只知道币种符号时的价格（通用图表组件）：$ / ¥ 按对应市场的小数位；其他符号原样加在前面、两位小数；空符号只显示数字。
 */
export function formatPrice(v: number | null | undefined, symbol = ''): string {
  const market = Object.keys(MONEY_STYLE).find((m) => MONEY_STYLE[m].symbol === symbol)
  if (market) return formatMoney(v, market)
  const body = formatNumber(v, { digits: 2 })
  return body === MISSING_VALUE ? body : `${symbol}${body}`
}

/** 百分比：输入已是百分数（12.3 表示 12.3%）。 */
export function formatPct(v: number | null | undefined, { digits = 1, signed = false }: NumberStyle = {}): string {
  const body = formatNumber(v, { digits, signed })
  return body === MISSING_VALUE ? body : `${body}%`
}

/** 涨跌方向：正为涨、负为跌、恰好为 0 为平；缺值为 null（不着涨跌色） */
export type ChangeDirection = 'up' | 'down' | 'flat'

export function changeDirection(v: number | null | undefined): ChangeDirection | null {
  if (v === null || v === undefined || !Number.isFinite(v)) return null
  return v > 0 ? 'up' : v < 0 ? 'down' : 'flat'
}

/**
 * 后端只给了“是否上涨”（0 也算上涨）时，用读数本身把恰好为 0 的改成“平”。
 * value 可以是数字或“+0.00%”这样的文字；读不出数字时按 isUp 判断。
 */
export function directionFromFlag(isUp: boolean | null | undefined, value?: number | string | null): ChangeDirection | null {
  if (isUp === null || isUp === undefined) return null
  const num = typeof value === 'string' ? Number.parseFloat(value) : value
  if (num === 0) return 'flat'
  return isUp ? 'up' : 'down'
}

/** 平（恰好为 0）的文字色与徽章：与 utils/marketTone.ts 的“持平为灰”同一套颜色 */
export const FLAT_TONE_TEXT = TONE_TEXT.flat
export const FLAT_TONE_BADGE = TONE_BADGE.flat

/**
 * 涨跌文字色（红涨蓝跌，0 为中性灰）：全站唯一入口，颜色定义在 index.css 的 --tone-rise-text / --tone-fall-text。
 * 传数字时正为涨、负为跌、恰好为 0 为平；传布尔值时 true 为涨；也可直接传方向。
 */
export function changeToneClass(up: number | boolean | ChangeDirection): string {
  const dir: ChangeDirection =
    typeof up === 'boolean' ? (up ? 'up' : 'down') : typeof up === 'number' ? (changeDirection(up) ?? 'flat') : up
  return dir === 'up' ? 'text-rise' : dir === 'down' ? 'text-fall' : FLAT_TONE_TEXT
}

/** 涨跌徽章底色（与 changeToneClass 同一套判断）：涨 flame-badge、跌 frost-badge、平为中性灰 */
export function changeBadgeClass(dir: ChangeDirection): string {
  return dir === 'up' ? 'flame-badge' : dir === 'down' ? 'frost-badge' : FLAT_TONE_BADGE
}

/** 倍数（估值倍数、量比等）：12.3x；缺值“—”。 */
export function formatMultiple(v: number | null | undefined, { digits = 1 }: NumberStyle = {}): string {
  const body = formatNumber(v, { digits })
  return body === MISSING_VALUE ? body : `${body}x`
}

const COMPACT_STEPS: { min: number; div: number; unit: string }[] = [
  { min: 1e9, div: 1e9, unit: 'B' },
  { min: 1e6, div: 1e6, unit: 'M' },
]

/**
 * 大额金额缩写：-$1.23B、$456.7M，不足百万显示千分位整数。
 * symbol 由调用方给出（财报金额按报表币种，可能不同于交易市场）；digits 只作用于 B/M 缩写。
 */
export function formatCompactMoney(v: number | null | undefined, symbol = '', { digits = 2, signed = false }: NumberStyle = {}): string {
  if (!isFiniteNumber(v)) return MISSING_VALUE
  const abs = Math.abs(v)
  const step = COMPACT_STEPS.find((s) => abs >= s.min)
  const body = step ? `${formatNumber(abs / step.div, { digits })}${step.unit}` : formatNumber(abs)
  return `${signOf(v, step ? digits : 0, signed)}${symbol}${body}`
}

const CURRENCY_NAMES: Record<string, string> = { USD: '美元', JPY: '日元' }

const CHINESE_STEPS: { min: number; div: number; unit: string; digits: number }[] = [
  { min: 1e12, div: 1e12, unit: '万亿', digits: 2 },
  { min: 1e8, div: 1e8, unit: '亿', digits: 1 },
  { min: 1e4, div: 1e4, unit: '万', digits: 0 },
  { min: 0, div: 1, unit: '', digits: 0 },
]

/** 大数的中文写法，后面跟计量名：1.2 万亿日元、31.4 亿美元、245.1 亿股。 */
export function formatChineseAmount(v: number | null | undefined, measure = ''): string {
  if (!isFiniteNumber(v)) return MISSING_VALUE
  const abs = Math.abs(v)
  const step = CHINESE_STEPS.find((s) => abs >= s.min) ?? CHINESE_STEPS[CHINESE_STEPS.length - 1]
  return `${signOf(v, step.digits, false)}${formatNumber(abs / step.div, { digits: step.digits })} ${step.unit}${measure}`
}

/** 财报金额：按币种代码取中文币名；币种不认识时原样附在后面。 */
export function formatChineseMoney(v: number | null | undefined, currency = ''): string {
  return formatChineseAmount(v, CURRENCY_NAMES[currency.toUpperCase()] ?? currency)
}

/** 成交量：亿 / 万为单位，不足一万显示千分位整数；非正数视为缺值。 */
export function formatVolume(v: number | null | undefined): string {
  if (!isFiniteNumber(v) || v <= 0) return MISSING_VALUE
  if (v >= 1e8) return `${formatNumber(v / 1e8, { digits: 2 })}亿`
  if (v >= 1e4) return `${formatNumber(v / 1e4, { digits: 1 })}万`
  return formatNumber(v)
}

/** 图表坐标、输入框数值：按位数四舍五入后仍是数字（不加千分位、不加单位），不用于页面文字。 */
export function roundTo(v: number, digits = 2): number {
  const k = 10 ** digits
  return Math.round(v * k) / k
}

/**
 * 获取执行状态样式与中文
 */
export function getStatusBadge(status?: string): { text: string; cls: string } {
  switch (status) {
    case 'RUNNING':
      return { text: '运行中', cls: 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-500/40 animate-pulse' }
    case 'QUEUED':
      return { text: '排队中', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700' }
    case 'SUCCESS':
      return { text: '已完成', cls: 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-700' }
    case 'PARTIAL_SUCCESS':
      return { text: '部分完成', cls: 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-700' }
    case 'FAILED':
      return { text: '执行失败', cls: 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-700' }
    case 'STOPPED':
      return { text: '已停止', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 border border-slate-200 dark:border-slate-700' }
    case 'STOPPING':
      return { text: '正在停止', cls: 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-700' }
    case 'BLOCKED':
      return { text: '待核查', cls: 'bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-700' }
    case 'CANCELLED':
      return { text: '已取消', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 border border-slate-200 dark:border-slate-700' }
    default:
      return { text: toChinese(status) || '待机就绪', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700' }
  }
}

/**
 * 转换数组或按空白切分的字符串为字符串数组 (SSOT)
 */
export function toList(val?: string[] | string | null): string[] {
  if (!val) return []
  if (Array.isArray(val)) return val
  return String(val).split(/\s+/).filter(Boolean)
}

/** 事件重要级别的徽章：名称与样式取自 EVENT_LEVELS，不认识的级别按最低一级显示 */
export function getSeverityBadge(sev?: string): { text: string; cls: string } {
  const level = EVENT_LEVELS.find((l) => l.id === String(sev || '').toUpperCase()) ?? EVENT_LEVELS[EVENT_LEVELS.length - 1]
  return { text: level.label, cls: level.badge }
}

/**
 * 核实状态徽章。文字以后端给出的 label 为准（取自消息来源登记表 config/news_sources.json）；
 * 没有传 label 的旧调用处用下面的同名文字。样式只按状态标识区分。
 */
export function getVerificationBadge(status?: string, label?: string): { text: string; cls: string } {
  const pick = (text: string, cls: string) => ({ text: label || text, cls })
  switch (status) {
    case 'Confirmed_Fact':
      return pick('官方原文', 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800')
    case 'Issuer_Statement':
      // 公司官方博客、新闻室：来源属实，内容是公司自述，不与监管披露用同一个标签
      return pick('公司自家发布', 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800')
    case 'Corroborated_Report':
      return pick('媒体报道', 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700')
    case 'Unregistered_Source':
      return pick('来源未登记', 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800')
    case 'Unverified_Rumor':
      return pick('待核实传闻', 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800')
    case 'Debunked':
      return pick('已证伪', 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800')
    default:
      return pick('已归档', 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 border border-slate-200 dark:border-slate-700')
  }
}

/**
 * 事件分类显示名：事件雷达的中文分类名由后端给出（category_zh，SSOT），调用方优先传入它；
 * 已是中文的直接显示，个别旧接口仍给英文代号时查下表，查不到就不显示，绝不把英文代号露给用户。
 */
export function formatEventCategory(cat?: string): string {
  if (!cat) return ''
  const c = String(cat).trim()
  if (/[一-鿿]/.test(c)) return c
  const map: Record<string, string> = {
    State_Policy_Regulatory: '监管政策',
    Corporate_Filing_Disclosure: '公司法定申报',
    Corporate_Official_Release: '公司官方发布',
    CentralBank_Liquidity_FX_Shock: '央行利率',
    Geopolitical_Conflict: '地缘局势',
    Physical_Plant_Disruption: '突发停工',
    Supply_Chain_Shortage: '供应链',
    Corporate_Earnings_Event: '公司财报',
    Technology_Breakthrough: '前沿技术',
    Executive_Leadership_Change: '高管变动',
    Other_Macro_Event: '宏观综合',
    Macro_Monetary: '宏观流动性',
    Regulatory_Compliance: '监管合规',
    Corporate_Action: '公司动态',
    general_market: '综合市场',
    earnings: '企业财报',
    macro: '宏观经济',
    technology: '前沿技术',
    General: '',
  }
  return map[c] ?? ''
}

/**
 * 信源权威可信度分级转换为专业中文标签 (SSOT)
 */
export function formatCredibilityTier(tier?: string): { text: string; cls: string } {
  const t = String(tier || '').trim()
  switch (t) {
    case 'Tier1_Official_Regulatory':
      return { text: '官方原发 (一级)', cls: 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-700' }
    case 'Tier2_Issuer_Direct':
      return { text: '企业直发 (二级)', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700' }
    case 'Tier3_Mainstream_Wire':
      return { text: '主流财经 (三级)', cls: 'bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800' }
    case 'Tier4_Public_Flash_Social':
      return { text: '公开快讯 (四级)', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 border border-slate-200 dark:border-slate-700' }
    default:
      return { text: t ? '已归档' : '', cls: 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 border border-slate-200 dark:border-slate-700' }
  }
}

/**
 * 来源地址的主机名（兜底显示用）。
 * 发布方的名称以后端按消息来源登记表给出的 source_publisher 为准；这里原先另有一份主机名到名称的对照表，
 * 与登记表重复且说法不一致（例如把公司官网称作“官方”），已撤掉。
 */
export function formatSourceName(source?: string): string {
  if (!source) return ''
  const s = String(source).trim()
  if (!/^https?:\/\//.test(s)) return s
  try {
    return new URL(s).hostname.toLowerCase().replace(/^www\./, '')
  } catch {
    return s
  }
}

/**
 * 过滤内部占位实体并去重限制数量 (SSOT)
 */
export function cleanEntityList(entities?: string | string[], max: number = 3): string[] {
  const list = toList(entities)
  const ignored = new Set([
    '未知实体', '未知主体', '未知', 'unknown', '通用产业', '通用主体', '通用', '无', 'none', 'null', 'n/a',
    '未指定', '未分类', '未匹配'
  ])
  const result: string[] = []
  const seen = new Set<string>()

  for (const ent of list) {
    let clean = String(ent).trim()
    clean = clean.replace(/^(\p{Extended_Pictographic}|\uFE0F|\s)+/u, '').trim()
    if (!clean || ignored.has(clean.toLowerCase())) continue
    if (!seen.has(clean)) {
      seen.add(clean)
      result.push(clean)
    }
    if (result.length >= max) break
  }
  return result
}

// 公司简称 → 代码：由 services/companyNames.ts 拉到后端名称表后写入，这里不另写名字
let entityTickerAliases: Record<string, string> = {}

export function setEntityTickerAliases(aliases: Record<string, string>): void {
  entityTickerAliases = aliases
}

const NON_STOCK_ENTITIES = new Set([
  'FED', 'FOMC', 'ECB', 'BOJ', 'PBOC', 'BOE', 'IMF', 'WTO', 'OECD',
  'SEC', 'TDNET', 'EDINET', 'EDGAR', 'FRED', 'FINRA', 'CFTC', 'DOJ', 'FTC',
  'GDP', 'CPI', 'PCE', 'PPI', 'NFP', 'TIPS', 'SOFR', 'EFFR',
  'US', 'JP', 'EU', 'UK', 'CN', 'ALL', 'NONE', 'UNKNOWN', 'UNKNOWN_CO', 'MACRO',
])

/**
 * 从实体展示文本（如 "苹果 (AAPL)" 或 "英伟达(NVDA)"）提取规范标的代码
 */
export function extractCanonicalTicker(raw?: string | null): string {
  const s = String(raw || '').trim()
  if (!s) return ''
  const parenMatch = s.match(/[（(]([A-Za-z0-9.\-^_]{1,12})[)）]/)
  if (parenMatch && parenMatch[1]) {
    return parenMatch[1].trim().toUpperCase()
  }
  const upper = s.toUpperCase()
  const aliased = entityTickerAliases[s] || entityTickerAliases[upper]
  if (aliased) {
    return aliased
  }
  if (/^[A-Za-z0-9.\-^]{1,12}$/.test(s)) {
    return upper
  }
  return ''
}

/**
 * 判断实体标签是否代表可跳转至个股深度分析页的上市证券/ETF/指数代码
 */
export function isLikelyTradableTicker(raw?: string | null): boolean {
  const canonical = extractCanonicalTicker(raw)
  if (!canonical) return false
  if (NON_STOCK_ENTITIES.has(canonical)) return false
  return /^[A-Z0-9.\-^]{1,12}$/.test(canonical)
}

