// 估值参数页（GET/POST /api/valuation-params）

export type ValuationParamKind = 'membership' | 'industry_number' | 'readonly' | 'common'
/** pct：小数按百分数显示；pp：小数按百分点显示；x：倍数；空：原样 */
export type ValuationParamUnit = 'pct' | 'pp' | 'x' | ''

export interface GrowthEvidence {
  companies?: number
  sample_pairs?: number
  test_pairs?: number
  train_bias_pp?: number
  test_bias_pp?: number
  test_mae_pp?: number
  test_mae_corrected_pp?: number
  full_sample_bias_pp?: number
  same_direction?: boolean
  applied_correction?: number
  verdict?: string
}

export interface VolatilityEvidence {
  companies?: number
  revenue_change_volatility_pp?: number
  operating_margin_volatility_pp?: number
  revenue_drop_over_10pct_share?: number
  data_says_cyclical?: boolean
}

export interface CapexProxyEvidence {
  companies?: number
  median_ratio?: number
  p25_ratio?: number
  p75_ratio?: number
  loo_error_industry_pct?: number
  loo_error_market_pct?: number
  applied_ratio?: number
  verdict?: string
}

export interface IndustryParamSpec {
  key: string
  group: string
  label: string
  kind: ValuationParamKind
  unit: ValuationParamUnit
  min: number | null
  max: number | null
  hint: string
  explanation: string
  source: string
  evidence: '' | 'growth' | 'volatility' | 'capex_proxy'
  /** 参数文件原值是整数：页面只接受整数 */
  integer: boolean
}

export interface IndustryParamValue {
  key: string
  source_detail: string
  value: boolean | number | string | null
  base_value?: boolean | number | null
  edit_path?: string
  overridden?: boolean
  in_table?: boolean
  missing_text?: string
  notes?: string[]
  evidence?: GrowthEvidence | VolatilityEvidence | CapexProxyEvidence
}

export interface IndustryParams {
  industry_id: string
  name_zh: string
  sector: string
  sec_companies: number
  sample_tickers: string[]
  params: IndustryParamValue[]
  overridden_count: number
}

export interface CommonParam {
  key: string
  group: string
  label: string
  kind: 'common'
  unit: ValuationParamUnit
  min: number | null
  max: number | null
  value: boolean | number | null
  base_value: boolean | number | null
  edit_path: string
  overridden: boolean
  explanation: string
  source: string
  /** 参数文件原值是整数：页面只接受整数 */
  integer: boolean
}

export interface ParamOverride {
  path: string
  value: unknown
  base_value: unknown
}

export interface ParamHistoryItem {
  at: string
  path: string
  before: unknown
  after: unknown
  action: 'set' | 'reset'
  note: string
  /** 参数的中文名（行业表带行业名） */
  label: string
  unit: ValuationParamUnit
  /** 行业名单的变动：哪个行业加入或移出 */
  membership_changes: { industry: string; member: boolean }[]
}

export interface ValuationParamsCatalog {
  version: string
  /** 页面显示用：只留日期 */
  version_label?: string
  base_version: string
  overrides: ParamOverride[]
  history: ParamHistoryItem[]
  evidence: {
    version?: string
    generated_on?: string
    source?: string
    method?: { growth?: string; volatility?: string; capex_proxy?: string }
    survivorship_note?: string
  }
  calibration_status: string
  industry_param_specs: IndustryParamSpec[]
  industries: IndustryParams[]
  common: CommonParam[]
}

export type ValuationParamChange =
  | { action: 'set'; path: string; value: number | boolean; note?: string }
  | { action: 'membership'; path: string; industry: string; member: boolean; note?: string }
  | { action: 'reset'; path: string; industry?: string; note?: string }
  | { action: 'reset_all'; note?: string }

export interface ValuationParamChangeResult {
  change: { version: string; path: string; value: unknown }
  catalog: ValuationParamsCatalog
}
