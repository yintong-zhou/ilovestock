import { motion } from 'motion/react'
import type { ReactNode } from 'react'

export type Page = 'dashboard' | 'portfolio' | 'screener' | 'analysis' | 'history' | 'watchlist' | 'logs' | 'settings'

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">
      {children}
    </svg>
  )
}

type NavItem = { page: Page; label: string; icon: ReactNode }

const NAV: NavItem[] = [
  { page: 'dashboard', label: 'Dashboard', icon: <Icon><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></Icon> },
  { page: 'portfolio', label: 'Portfolio', icon: <Icon><rect x="3" y="7" width="18" height="13" rx="2" /><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" /></Icon> },
  { page: 'screener', label: 'Screener', icon: <Icon><path d="M3 4h18l-7 8v6l-4 2v-8z" /></Icon> },
  { page: 'analysis', label: 'Analysis', icon: <Icon><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></Icon> },
  { page: 'history', label: 'History', icon: <Icon><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></Icon> },
  { page: 'watchlist', label: 'Watchlist', icon: <Icon><path d="M6 3h12v18l-6-4-6 4z" /></Icon> },
  { page: 'logs', label: 'Logs', icon: <Icon><path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01" /></Icon> },
]

const SETTINGS: NavItem = {
  page: 'settings', label: 'Settings',
  icon: <Icon><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1" /></Icon>,
}

function NavLink({ item, page, compact = false }: { item: NavItem; page: Page; compact?: boolean }) {
  const active = page === item.page
  return (
    <a
      href={`#${item.page}`}
      aria-current={active ? 'page' : undefined}
      className={`relative flex h-10 items-center gap-2 rounded-sm whitespace-nowrap transition-colors md:h-9 md:focus-visible:outline-offset-[-2px] ${
        compact ? 'px-2 md:px-3' : 'px-3'
      } ${active ? 'bg-surface-hover font-semibold text-text' : 'text-secondary hover:bg-panel hover:text-text'}`}
    >
      {active && <motion.span layoutId="active-navigation" aria-hidden="true"
        className="pointer-events-none absolute inset-x-3 bottom-0 h-0.5 rounded-sm bg-teal-tint md:inset-y-2 md:left-0 md:h-auto md:w-0.5" />}
      {item.icon}
      <span className={compact ? 'max-[359px]:sr-only' : undefined}>{item.label}</span>
    </a>
  )
}

export function Wordmark() {
  return (
    <span className="inline-flex items-center gap-2 font-heading text-lg font-bold">
      <img src="/logo.png" alt="" width={28} height={28} />
      iLoveStock
    </span>
  )
}

/** Left column on desktop, top bar below 768px. */
export default function Sidebar({ page, onLock }: { page: Page; onLock: () => void }) {
  return (
    <nav
      aria-label="Main"
      className="grid grid-cols-[1fr_auto] items-center border-b border-line bg-well md:fixed md:inset-y-0 md:left-0 md:flex md:w-60 md:flex-col md:items-stretch md:border-r md:border-b-0"
    >
      <div className="flex h-14 items-center px-4 md:h-20 md:shrink-0 md:px-6">
        <Wordmark />
      </div>
      <ul className="col-span-2 row-start-2 flex gap-1 overflow-x-auto px-4 py-2 md:flex-1 md:flex-col md:overflow-x-hidden md:overflow-y-auto">
        {NAV.map((item) => <li key={item.page}><NavLink item={item} page={page} /></li>)}
      </ul>
      <div className="col-start-2 row-start-1 flex items-center gap-1 px-2 md:shrink-0 md:flex-col md:items-stretch md:border-t md:border-line md:p-4">
        <NavLink item={SETTINGS} page={page} compact />
        <button
          onClick={onLock}
          className="flex h-10 items-center gap-2 rounded-sm px-2 text-secondary transition-colors hover:bg-panel hover:text-text md:h-9 md:px-3"
        >
          <Icon><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></Icon>
          Lock
        </button>
        <p className="mt-2 hidden px-3 text-sm leading-snug text-muted md:block">
          Educational screening tool, not financial advice.
        </p>
      </div>
    </nav>
  )
}
