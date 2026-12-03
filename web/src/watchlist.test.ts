import { expect, it } from 'vitest'

import { watchlistAnalyses } from './format'
import type { ArchivedAnalysis, HistoryRow } from './types'

const picking = (ticker: string): HistoryRow => ({
  id: `picking-${ticker}`, ticker, analyzed_at: '2026-12-01T10:00:00', profile: 'current',
  data_date: '2026-11-30', verdict: 'NO-BUY', price: 44, entry: null, stop: null, target: null,
  shares: null, reasons: [], criteria: [], note: '', edited_at: null,
})

const plus = (ticker: string, analyzed_at: string, outcome = 'Entry candidate'): ArchivedAnalysis => ({
  id: `plus-${ticker}-${analyzed_at}`, ticker, analyzed_at, profile: 'improved', outcome,
})

it('uses the most recent usable analysis across strategies for each ticker', () => {
  const rows = watchlistAnalyses(
    [picking('AAA'), picking('BBB')],
    [
      plus('AAA', '2026-12-03T10:00:00', 'Data error'),
      plus('AAA', '2026-12-02T10:00:00'),
      plus('BBB', '2026-11-30T10:00:00'),
      plus('CCC', '2026-12-03T10:00:00', 'Data error'),
    ],
  )
  expect(rows.get('AAA')?.id).toBe('plus-AAA-2026-12-02T10:00:00')
  expect(rows.get('BBB')?.profile).toBe('current')
  expect(rows.get('CCC')?.profile).toBe('improved')
  expect(rows.has('DDD')).toBe(false)
})
