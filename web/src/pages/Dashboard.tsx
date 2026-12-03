import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api } from '../api'
import BlockerChart from '../charts/BlockerChart'
import { Message, PageHeader, Panel, RuleLegend, RuleMatrix, VerdictBadge } from '../components'
import { groups, latestByTicker, toHistory, when } from '../format'
import type { HistoryRow, Verdict } from '../types'

const RECENT = 10
const TICKER_COLUMNS = 'grid grid-cols-[3.5rem_4.5rem_minmax(0,1fr)] items-center gap-x-2 sm:grid-cols-[4rem_5rem_minmax(0,1fr)]'

export default function Dashboard({ onApiError }: { onApiError: (e: unknown) => void }) {
  const { t } = useTranslation()
  const [rows, setRows] = useState<HistoryRow[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.history().then(
      (all) => setRows(latestByTicker(all)),
      (e: Error) => {
        setError(e.message)
        onApiError(e)
      },
    )
  }, [onApiError])

  if (!rows?.length) {
    return (
      <>
        <PageHeader title={t('nav.dashboard')}>{t('dashboard.intro')}</PageHeader>
        {error && <Message kind="error">{error}</Message>}
        {rows && (
          <Panel title={t('dashboard.emptyTitle')}>
            <p className="max-w-[52ch] text-muted">{t('dashboard.emptyBody')}</p>
            <a className="mt-4 inline-flex h-10 items-center rounded-sm bg-teal-tint px-4 font-semibold text-canvas transition-colors hover:bg-text" href="#analysis">
              {t('dashboard.analyzeCta')}
            </a>
          </Panel>
        )}
        {!rows && !error && <p role="status" className="text-muted">{t('dashboard.loading')}</p>}
      </>
    )
  }

  const counts: Record<Verdict, number> = { BUY: 0, 'BUY*': 0, 'NO-BUY': 0 }
  // How often each criterion blocked a BUY: the method's bottlenecks across your tickers.
  const blocking = new Map<string, number>()
  for (const r of rows) {
    counts[r.verdict] += 1
    if (r.verdict !== 'NO-BUY') continue // BUY* reasons are allowed N/D, not blockers
    for (const name of new Set(r.reasons.map((reason) => reason.split(':')[0]))) {
      blocking.set(name, (blocking.get(name) ?? 0) + 1)
    }
  }
  const ranked = [...blocking.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
  const stats = [
    { label: t('dashboard.tickersAnalyzed'), value: rows.length, color: 'text-text' },
    { label: 'BUY', value: counts.BUY, color: 'text-pass' },
    { label: t('dashboard.buyIncomplete'), value: counts['BUY*'], color: 'text-nd' },
    { label: 'NO-BUY', value: counts['NO-BUY'], color: 'text-text' },
  ]

  return (
    <>
      <PageHeader title={t('nav.dashboard')} aside={<time dateTime={rows[0].analyzed_at}>{t('dashboard.lastAnalysis', { when: when(rows[0].analyzed_at) })}</time>}>
        {t('dashboard.intro')}
      </PageHeader>

      <dl className="mb-6 grid grid-cols-2 overflow-hidden rounded-md border border-line bg-panel @min-[36rem]/workspace:grid-cols-4">
        {stats.map(({ label, value, color }) => (
          <div key={label} className="min-w-0 border-line px-4 py-3 not-last:border-r @max-[36rem]/workspace:even:border-r-0 @max-[36rem]/workspace:nth-[-n+2]:border-b @min-[36rem]/workspace:px-6 @min-[36rem]/workspace:py-4">
            <dt className="text-sm text-secondary">{label}</dt>
            <dd className={`mt-1 text-3xl leading-tight font-semibold ${color}`}>{value.toLocaleString('en-US')}</dd>
          </div>
        ))}
      </dl>

      <div className="grid items-start gap-6 @min-[63rem]/workspace:grid-cols-[minmax(0,6fr)_minmax(0,5fr)] [&>section]:mb-0">
        <Panel title={t('dashboard.blockers')} aside={t('dashboard.tickersAnalyzedCount', { count: rows.length.toLocaleString('en-US') })}>
          {ranked.length === 0 ? (
            <p className="text-muted">{t('dashboard.noBlockers')}</p>
          ) : (
            <BlockerChart ranked={ranked} total={rows.length} />
          )}
        </Panel>

        <Panel title={t('dashboard.latest')} aside={<RuleLegend />}>
          <div className={`${TICKER_COLUMNS} border-b border-line px-2 pb-2 text-sm text-muted`} aria-hidden="true">
            <span>{t('dashboard.ticker')}</span>
            <span>{t('dashboard.verdict')}</span>
            <span>{t('dashboard.criteria')}</span>
          </div>
          <ul className="flex flex-col">
            {rows.slice(0, RECENT).map((r) => {
              const { fundamental, technical } = groups(r.criteria)
              return (
                <li key={r.ticker} onClick={toHistory(r.ticker)}
                  className={`${TICKER_COLUMNS} min-h-11 cursor-pointer border-b border-line px-2 py-2 transition-colors last:border-0 hover:bg-surface-hover focus-within:bg-surface-hover`}>
                  <a href={`#history/${encodeURIComponent(r.ticker)}`} className="min-w-0 wrap-break-word font-semibold text-teal-tint hover:underline">
                    {r.ticker}
                  </a>
                  <span>
                    <VerdictBadge verdict={r.verdict} />
                  </span>
                  <RuleMatrix fundamental={fundamental} technical={technical} />
                </li>
              )
            })}
          </ul>
          <p className="mt-3 border-t border-line pt-4 text-sm">
            <a href="#history" className="font-semibold text-teal-tint underline-offset-4 hover:underline">{t('dashboard.viewHistory')}</a>
          </p>
        </Panel>
      </div>
    </>
  )
}
