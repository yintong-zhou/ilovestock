import { expect, it } from 'vitest'

import { criterionInfo, ruleNames } from './criteria'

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
