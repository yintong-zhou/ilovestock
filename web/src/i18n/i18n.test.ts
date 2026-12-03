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

// Every literal key passed to t() / i18nKey in the sources must exist in the English table.
const sources = import.meta.glob('../**/*.{ts,tsx}', { query: '?raw', import: 'default', eager: true }) as Record<string, string>

describe('translation keys used in the sources', () => {
  it('all exist', () => {
    const lookup = (key: string) => key.split('.').reduce<unknown>((o, k) => (o as Record<string, unknown> | undefined)?.[k], en)
    const missing: string[] = []
    for (const [path, text] of Object.entries(sources)) {
      if (path.includes('.test.') || path.includes('/i18n/')) continue
      for (const [, key] of text.matchAll(/\b(?:t\(|i18nKey=)\s*['"]([a-zA-Z]+\.[A-Za-z_]+)['"]/g)) {
        if (typeof lookup(key) !== 'string' && typeof lookup(`${key}_other`) !== 'string') missing.push(`${path}: ${key}`)
      }
    }
    expect(Object.keys(sources).length).toBeGreaterThan(10)
    expect(missing).toEqual([])
  })
})
