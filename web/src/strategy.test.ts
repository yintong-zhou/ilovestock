import { describe, expect, it } from 'vitest'

import { analysisHash, parseHash } from './strategy'

describe('Screener to Analysis navigation', () => {
  it('carries the strategy used for the results and the exact ticker list', () => {
    const hash = analysisHash(['BRK.B', 'AAPL'], 'improved')
    expect(parseHash(hash)).toMatchObject({ page: 'analysis', arg: 'BRK.B,AAPL', profile: 'improved' })
  })

  it('carries the methods used for an iGrowth Picking screen', () => {
    const methods = { entry_mode: 'pullback', growth_basis: 'yoy' } as const
    expect(parseHash(analysisHash(['BRK.B', 'AAPL'], 'current', methods))).toEqual({
      page: 'analysis', arg: 'BRK.B,AAPL', profile: 'current', methods,
    })
    expect(parseHash(analysisHash(['AAPL'], 'improved', methods)).methods).toBeUndefined()
    expect(parseHash('#analysis/AAPL/current/pullback/invalid').methods).toBeUndefined()
  })

  it('keeps existing links and ignores an unknown strategy segment', () => {
    expect(parseHash('#analysis/HZO%2CNIO').arg).toBe('HZO,NIO')
    expect(parseHash('#analysis/HZO/baseline_course')).toMatchObject({
      page: 'analysis', arg: 'HZO', profile: 'current', methods: { growth_basis: 'yoy' },
    })
    expect(parseHash('#analysis/HZO/unknown').profile).toBeUndefined()
    expect(parseHash('#history/HZO').page).toBe('history')
  })

  it('opens Logs from the current and previous links', () => {
    expect(parseHash('#logs').page).toBe('logs')
    expect(parseHash('#log').page).toBe('logs')
  })

  it('handles malformed links without breaking navigation', () => {
    expect(parseHash('#analysis/%E0%A4%A').arg).toBe('')
  })
})
