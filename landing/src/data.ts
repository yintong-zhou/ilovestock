export type Status = 'PASS' | 'FAIL' | 'N/D'

export const REPO = 'https://github.com/yintong-zhou/ilovestock'

export const STRATEGIES = [
  {
    name: 'Current 3Q',
    description: 'The default profile. It checks business growth, earnings dates and price action against a set of rules.',
  },
  {
    name: '3Q Course (YoY)',
    description: 'The original course baseline. It compares growth with the same quarter a year earlier and checks for a weekly breakout.',
  },
  {
    name: '3Q+',
    description: 'It screens for liquidity and financial health, then scores growth, quality, valuation and momentum. Market conditions and entry signals determine whether a stock is a candidate.',
  },
] as const

export interface Row {
  name: string
  value: string
  status: Status
}

export interface Sample {
  ticker: string
  rows: Row[]
  buy: boolean
}

// Illustrative values only: no thresholds or parameters of the method are published here.
export const SAMPLES: Sample[] = [
  {
    ticker: 'SMPL',
    buy: true,
    rows: [
      { name: 'Sales growth', value: '24.6%', status: 'PASS' },
      { name: 'Earnings growth', value: '31.2%', status: 'PASS' },
      { name: 'Return on equity', value: '18.4%', status: 'PASS' },
      { name: 'Dividend', value: 'none', status: 'PASS' },
      { name: 'Next earnings', value: '21 days', status: 'PASS' },
      { name: 'Relative strength', value: 'strong', status: 'PASS' },
      { name: 'Breakout', value: 'confirmed', status: 'PASS' },
      { name: 'Volume', value: '1.8x', status: 'PASS' },
    ],
  },
  {
    ticker: 'DEMO',
    buy: false,
    rows: [
      { name: 'Sales growth (YoY)', value: '12.1%', status: 'FAIL' },
      { name: 'Earnings growth (YoY)', value: '28.0%', status: 'PASS' },
      { name: 'Return on equity', value: 'no data', status: 'N/D' },
      { name: 'Dividend', value: 'none', status: 'PASS' },
      { name: 'Next earnings', value: '6 days', status: 'FAIL' },
      { name: 'Relative strength', value: 'strong', status: 'PASS' },
      { name: 'Breakout', value: 'confirmed', status: 'PASS' },
      { name: 'Volume', value: '0.8x', status: 'FAIL' },
    ],
  },
]

// Illustrative 3Q+ scorecard. The point totals here are example results.
export const SCORECARD = [
  ['Growth', 24],
  ['Quality', 25],
  ['Valuation', 14],
  ['Momentum', 15],
] as const

// Illustrative weekly closes: a run-up, a pause, then a breakout.
export const CLOSES = [
  8.6, 8.8, 8.7, 8.9, 8.8, 9.1, 9.0, 9.4, 9.8, 10.2, 10.1, 10.6, 11.0, 11.4, 11.8, 12.0, 11.8, 12.1, 11.9, 12.2,
  11.9, 12.1, 11.8, 12.0, 12.2, 12.4,
]
export const PLAN = { entry: 12.4, stop: 11.55, target: 14.6, shares: 120 }

// Illustrative shortlist for the 3Q+ profile.
export const RANKING = [
  { name: 'Company A', tier: 'Primary', signal: 'Breakout', score: 84 },
  { name: 'Company B', tier: 'Primary', signal: 'Pullback', score: 76 },
  { name: 'Company C', tier: 'Primary', signal: '—', score: 73 },
  { name: 'Company D', tier: 'Secondary', signal: '—', score: 64 },
]
