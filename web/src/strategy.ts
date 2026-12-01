import type { Page } from './Sidebar'
import type { Profile } from './types'

export const profileLabels: Record<Profile, string> = {
  current: 'Current 3Q',
  baseline_course: '3Q Course (YoY)',
  improved: '3Q+',
}

const pages: Page[] = [
  'dashboard', 'portfolio', 'screener', 'analysis', 'history', 'watchlist', 'log', 'settings',
]

export function parseHash(hash: string): { page: Page; arg: string; profile: Profile | undefined } {
  const [name, encoded = '', profile] = hash.slice(1).split('/')
  const page = pages.find((item) => item === name) ?? 'dashboard'
  let arg = ''
  try {
    arg = decodeURIComponent(encoded)
  } catch {
    // A malformed argument should leave the page usable.
  }
  const selected = page === 'analysis' && Object.hasOwn(profileLabels, profile)
    ? profile as Profile
    : undefined
  return { page, arg, profile: selected }
}

export function analysisHash(tickers: string[], profile: Profile): string {
  return `#analysis/${encodeURIComponent(tickers.join(','))}/${profile}`
}
