// Mirrors the API's Pydantic/dataclass models (src/ilovestock/api/app.py, models.py).

export type Status = 'PASS' | 'FAIL' | 'N/D'
export type Verdict = 'BUY' | 'BUY*' | 'NO-BUY'
export type Profile = 'current' | 'improved'

export interface RunMethods {
  entry_mode: 'breakout' | 'pullback' | 'restart'
  growth_basis: 'yoy' | 'qoq'
}

export type RunMethodOverrides = Partial<RunMethods>

export interface Strategies {
  default_profile: Profile
  profiles: Record<Profile, string>
  edgar_configured: boolean
  plus_source: PlusSource
  default_methods?: RunMethods | null
  plus_sample?: PlusSample | null // iGrowth+ sample in strategies.toml
}

export interface PlusSample {
  sample_prefilter: boolean
  sample_per_band: number
}

type MetricValue = number | string | boolean | null

export interface Check {
  code: string
  status: string
  reason: string
  value: number | string | null
}

export interface Scorecard {
  score: number | null
  tier: string
  missing_points: number
  blocks: Record<string, number>
  criteria: {
    id: string
    status: string
    points: number
    max: number
    values: Record<string, MetricValue>
    reason: string
  }[]
}

export interface Timing {
  score: number
  phase: string
  missing_points: number
  criteria: Scorecard['criteria']
}

export interface Signal {
  kind: string
  pivot: number
  pivot_source: string
  reference_low: number
  chase_reference: number
  signal_date: string
  base_type: number | null
  base_start: string | null
  base_end: string | null
}

export interface Sizing {
  entry: number | null
  max_entry: number | null
  stop: number | null
  risk_per_share: number | null
  shares: number
  binding_constraint: string | null
  risk_eur: number | null
  value_eur: number | null
  reason: string | null
}

export interface PriceBar {
  date: string
  close: number
}

export type PlusSource = 'yahoo' | 'auto' | 'sec'

export interface PlusResult {
  ticker: string
  price: number | null
  sector: string | null
  industry: string | null
  market_cap: number | null
  snapshot_observed_at?: string | null
  sec_dilution?: {
    period_end: string
    shares: number
    filing_url: string
    year_ago_period_end: string | null
    year_ago_shares: number | null
    share_precision?: number
  } | null
  sec_rules?: string[] // auto mode: rules scored on SEC EDGAR values
  sec_quarter?: string | null
  universe: Check[]
  knockouts: Check[]
  scorecard: Scorecard | null
  rs_percentile: number | null
  base?: { type: number; pivot: number; start: string; end: string } | null
  signal: Signal | null
  timing?: Timing | null
  sizing: Sizing | null
  entry_reasons: string[]
  candidate: boolean
  verdict?: Verdict | null
  bars: PriceBar[]
  error: string | null
}

export interface DataGap {
  rule: string
  missing: number
  checked: number
}

export interface PlusRun {
  as_of: string
  fundamentals_source?: PlusSource
  indexes_above_sma?: Record<string, boolean | null>
  weights_version: string
  regime: string | null
  breadth: number | null
  universe_size: number
  liquid_count: number | null
  coverage_errors: string[]
  sample: Record<string, string>
  sample_prefilter?: boolean | null // screens only
  data_gaps?: DataGap[] // rules missing for most stocks: a source outage
  results: PlusResult[]
  shortlist: string[]
}

export interface CriterionResult {
  name: string
  status: Status
  value: number | string | null
  threshold: string
  note: string
}

export interface TradePlan {
  entry: number
  stop: number
  target: number | null
  shares: number
  max_loss: number
  effective_risk: number
  position_value: number
  binding: string
  risk_band: string
  trailing_stop_10w: number | null
  trailing_stop_8w: number | null
  discarded: string | null
  info: string[]
  setup_date?: string | null
}

/** Informative: is the growth profitable? Never changes the verdict (models.Quality). */
export interface Quality {
  roic_pct: number | null
  margin_pct: number | null
  margin_year_ago_pct: number | null
  margin_change_pt: number | null
}

export interface TickerAnalysis {
  ticker: string
  verdict: Verdict
  reasons: string[]
  fundamental: CriterionResult[]
  technical: CriterionResult[]
  earnings: CriterionResult | null
  plan: TradePlan | null
  data_date: string | null
  error: string | null
  price: number | null
  fundamentals_date: string | null
  quality: Quality | null
  bars?: PriceBar[]
}

export interface AnalyzeOut {
  disclaimer: string
  sources: string[]
  data_date: string
  finviz_warning: string
  results: TickerAnalysis[]
  profile: Profile
  improved: PlusRun | null
  methods?: RunMethods | null
}

/** One stock from the screener (src/ilovestock/screener.py). */
export interface ScreenHit {
  ticker: string
  market_cap: string | null
  quality: Quality
  score: number
  roic_rank: number | null
  margin_rank: number | null
}

export interface ScreenOut {
  disclaimer: string
  finviz_warning: string
  screened_on: string
  include_large: boolean // the Market cap rule was skipped
  candidates: number
  passed: number
  errors: string[]
  hits: ScreenHit[]
  profile: Profile
  improved: PlusRun | null
  methods?: RunMethods | null
}

/** Latest step of a long run. total 0: unknown; started_at: epoch seconds;
 * eta_seconds: null until it can be estimated. */
export interface Progress {
  text: string
  done: number
  total: number
  started_at?: number | null
  eta_seconds?: number | null
}

export interface Running {
  screen: Progress | null
  analyze: Progress | null
}

/** One row of the error log (src/ilovestock/errorlog.py). */
export interface LogRow {
  time: string
  level: string
  where: string
  ticker: string
  message: string
  details: string
}

export interface LogOut {
  path: string
  rows: LogRow[] // newest first
}

/** One saved analysis of one ticker (src/ilovestock/history.py). */
export interface HistoryRow {
  id: string
  analyzed_at: string
  data_date: string | null
  ticker: string
  profile: 'current'
  verdict: Verdict
  price: number | null
  entry: number | null
  stop: number | null
  target: number | null
  shares: number | null
  reasons: string[]
  criteria: CriterionResult[]
  note: string
  edited_at: string | null
}

export interface ArchivedAnalysis extends Pick<HistoryRow, 'id' | 'ticker' | 'analyzed_at'> {
  profile: 'improved' | 'baseline_course'
  outcome: string
  evaluation?: {
    verdict: Verdict | null
    price: number | null
    entry: number | null
    stop: number | null
    target: number | null
    tier: string | null
    score: number | null
    timing_phase: string | null
    timing_score: number | null
    signal: string | null
    exclusion: string | null
    entry_reason: string | null
    criteria: CriterionResult[]
  } | null
}

export type HistoryEdit = Partial<Pick<HistoryRow, 'verdict' | 'price' | 'entry' | 'stop' | 'target' | 'shares' | 'note'>>

export interface PortfolioPosition {
  ticker: string
  shares: number
  average_price: number
}

export interface PinStatus {
  configured: boolean
  unlocked: boolean
}

export interface AppConfig extends RunMethods {
  capital: number
  risk_pct: number
  max_position_pct: number
  r_multiple: number
  sales_growth_min: number
  eps_growth_min: number
  roe_min: number
  institutional_own_max: number
  nano_max: number
  micro_max: number
  small_max: number
  mid_max: number
  large_max: number
  max_candidates: number
  max_candidates_large: number
  proxies: string[]
  sec_contact_email: string
  plus_source: PlusSource
}
