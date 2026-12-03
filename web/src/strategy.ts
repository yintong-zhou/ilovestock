import i18n from './i18n'
import type { Page } from './Sidebar'
import type { Profile, RunMethodOverrides, RunMethods } from './types'

export const profileLabels: Record<Profile, string> = {
  current: 'iGrowth Picking',
  improved: 'iGrowth+',
}

export function savedStrategyLabel(profile: Profile | 'baseline_course'): string {
  return profile === 'baseline_course' ? '3Q Course (legacy)' : profileLabels[profile]
}

// Getters, so the text follows the current language each time a component renders.
export const entryModeLabels: Record<RunMethods['entry_mode'], string> = {
  get breakout() { return i18n.t('strategy.breakout') },
  get pullback() { return i18n.t('strategy.pullback') },
  get restart() { return i18n.t('strategy.restart') },
}

export const growthBasisLabels: Record<RunMethods['growth_basis'], string> = {
  get qoq() { return i18n.t('strategy.qoq') },
  get yoy() { return i18n.t('strategy.yoy') },
}

const pages: Page[] = [
  'dashboard', 'portfolio', 'screener', 'analysis', 'history', 'watchlist', 'logs', 'settings',
]

export function parseHash(hash: string) {
  const [name, encoded = '', profile, entry, growth] = hash.slice(1).split('/')
  const page = name === 'log' ? 'logs' : pages.find((item) => item === name) ?? 'dashboard'
  let arg = ''
  try {
    arg = decodeURIComponent(encoded)
  } catch {
    // A malformed argument should leave the page usable.
  }
  let selected: Profile | undefined
  let methods: RunMethodOverrides | undefined
  if (page === 'analysis' && profile === 'baseline_course') {
    selected = 'current'
    methods = { growth_basis: 'yoy' }
  } else if (page === 'analysis' && Object.hasOwn(profileLabels, profile)) {
    selected = profile as Profile
    if (selected === 'current' && Object.hasOwn(entryModeLabels, entry) && Object.hasOwn(growthBasisLabels, growth)) {
      methods = { entry_mode: entry as RunMethods['entry_mode'], growth_basis: growth as RunMethods['growth_basis'] }
    }
  }
  return { page, arg, profile: selected, methods }
}

export function analysisHash(tickers: string[], profile: Profile, methods?: RunMethods | null): string {
  const route = `#analysis/${encodeURIComponent(tickers.join(','))}/${profile}`
  return profile === 'current' && methods ? `${route}/${methods.entry_mode}/${methods.growth_basis}` : route
}
