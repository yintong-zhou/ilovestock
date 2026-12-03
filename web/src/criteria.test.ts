import { expect, it } from 'vitest'

import { criterionInfo, ruleNames, termInfo } from './criteria'

// Names produced by src/ilovestock/rules (iGrowth Picking), for both growth bases.
const picking = [
  'Sales growth QOQ', 'Sales growth YOY', 'EPS growth QOQ', 'EPS growth YOY', 'ROE', 'Institutional own %',
  'Institutional transactions', 'Dividend yield', 'Market cap', 'Next earnings', 'After last earnings',
  'Relative strength vs S&P 500 (w)', 'Donchian 10w', 'Consolidation 10w', 'Breakout volume', 'DMI 18d', 'SMA 200d', 'Quality',
]

it('explains every criterion of both strategies', () => {
  const missing = [...picking, ...Object.keys(ruleNames)].filter((key) => !criterionInfo(key))
  expect(missing).toEqual([])
  expect(criterionInfo('Something new')).toBeUndefined()
})

// Columns, states and entry-check codes shown by iGrowth+ and the Screener (src/ilovestock/plus.py).
it('explains the iGrowth+ columns and every entry check', () => {
  const keys = [
    'Tier', 'Score', 'Signal', 'Price levels', 'Timing', 'Market regime', 'Binding limit', 'Quality score', 'ROIC',
    'Op. margin Δ (1y)', 'REJECT', 'INSUFFICIENT_DATA', 'SECONDARY_NOT_ENABLED', 'PRIMARY_SIGNAL_EXISTS',
    'PRIMARY_SIGNAL_COVERAGE_MISSING_DATA', 'RISK_OFF', 'REGIME_MISSING_DATA', 'RELATIVE_STRENGTH',
    'RELATIVE_STRENGTH_MISSING_DATA', 'SMA_TREND', 'SMA_TREND_MISSING_DATA', 'ADX_FILTER', 'ADX_FILTER_MISSING_DATA',
    'EARNINGS_BLACKOUT', 'EARNINGS_CALENDAR_MISSING_DATA', 'EARNINGS_DATE_STALE', 'NO_ENTRY_SIGNAL',
    'SIGNAL_MISSING_DATA', 'SIZING_MISSING_DATA', 'SKIPPED_CHASE', 'STOP_TOO_WIDE',
    'Missing points', 'Criteria evaluated', 'Reference entry (USD)', 'Max entry at open (USD)', 'Sample composition',
    'Evaluation', 'Technical', 'Fundamental', 'Rules', 'Entry point', 'Growth basis',
  ]
  expect(keys.filter((key) => !termInfo(key))).toEqual([])
  expect(termInfo('Timing')).toContain('Avoid')
})

