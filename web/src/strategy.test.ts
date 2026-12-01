import { describe, expect, it } from 'vitest'

import { analysisHash, parseHash } from './strategy'

describe('Screener to Analysis navigation', () => {
  it('carries the strategy used for the results and the exact ticker list', () => {
    const hash = analysisHash(['BRK.B', 'AAPL'], 'improved')
    expect(parseHash(hash)).toEqual({ page: 'analysis', arg: 'BRK.B,AAPL', profile: 'improved' })
  })

  it('keeps existing links and ignores an unknown strategy segment', () => {
    expect(parseHash('#analysis/HZO%2CNIO').arg).toBe('HZO,NIO')
    expect(parseHash('#analysis/HZO/unknown').profile).toBeUndefined()
    expect(parseHash('#history/HZO').page).toBe('history')
  })

  it('handles malformed links without breaking navigation', () => {
    expect(parseHash('#analysis/%E0%A4%A').arg).toBe('')
  })
})
