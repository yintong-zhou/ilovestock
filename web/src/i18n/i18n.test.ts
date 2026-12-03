import { describe, expect, it } from 'vitest'

import { en } from './en'
import { it as italian } from './it'

const keys = (o: object, p = ''): string[] =>
  Object.entries(o).flatMap(([k, v]) => (typeof v === 'object' ? keys(v, `${p}${k}.`) : [`${p}${k}`]))

describe('translations', () => {
  it('italian has exactly the english keys', () => {
    expect(keys(italian).sort()).toEqual(keys(en).sort())
  })
  it('keeps the disclaimer in every language', () => {
    expect(en.disclaimer).toMatch(/not financial advice/)
    expect(italian.disclaimer).toMatch(/non è consulenza finanziaria/)
  })
})
