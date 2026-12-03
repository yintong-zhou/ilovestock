import { Fragment, useCallback, useEffect, useRef, useState } from 'react'

import { api } from '../api'
import { Button, ColumnCaption, InfoTip, Message, PageHeader, Panel, RuleGroup, TableViewport, VerdictBadge } from '../components'
import { download, fmt, groups, today, toHistory, watchlistAnalyses, when } from '../format'
import { savedStrategyLabel } from '../strategy'
import type { Profile } from '../types'

const MAX = 50 // watchlist.MAX on the server

function Level({ label, value, color, ceiling }: {
  label: string
  value: number | null
  color: string
  ceiling?: boolean
}) {
  return (
    <>
      <dt className="whitespace-nowrap text-muted">{label}</dt>
      <dd className={`whitespace-nowrap text-right tabular-nums ${value === null ? 'text-muted' : color}`}>
        {ceiling && value !== null && '≤ '}{fmt(value)}
      </dd>
    </>
  )
}

export default function Watchlist({ onApiError, defaultProfile }: {
  onApiError: (e: unknown) => void
  defaultProfile?: Profile
}) {
  const [tickers, setTickers] = useState<string[] | null>(null)
  const [latest, setLatest] = useState<ReturnType<typeof watchlistAnalyses> | null>(null)
  const historyRequest = useRef(0)
  const [busy, setBusy] = useState<string[]>([])
  const [failed, setFailed] = useState<Record<string, string>>({})
  const [error, setError] = useState('')

  const fail = useCallback(
    (e: unknown) => {
      setError((e as Error).message)
      onApiError(e)
    },
    [onApiError],
  )
  const loadHistory = useCallback(async () => {
    const request = ++historyRequest.current
    try {
      const [current, archived] = await Promise.all([api.history(), api.archivedAnalyses(true)])
      if (request === historyRequest.current) setLatest(watchlistAnalyses(current, archived))
    } catch (e) {
      if (request === historyRequest.current) fail(e)
    }
  }, [fail])

  useEffect(() => {
    api.watchlist().then(setTickers, fail)
    loadHistory()
  }, [fail, loadHistory])

  async function refresh(ticker: string) {
    const savedProfile = latest?.get(ticker)?.profile
    const legacy = savedProfile === 'baseline_course'
    const profile = legacy ? 'current' : savedProfile ?? defaultProfile
    setBusy((b) => [...b, ticker])
    setFailed((f) => ({ ...f, [ticker]: '' }))
    try {
      const run = await api.analyze([ticker], null, false, profile, legacy ? { growth_basis: 'yoy' } : undefined)
      const result = run.improved?.results[0] ?? run.results[0]
      if (!result) throw new Error('No analysis result returned.')
      if (result.error) {
        const message = result.error
        setFailed((f) => ({ ...f, [ticker]: message }))
        return
      }
      await loadHistory()
    } catch (e) {
      setFailed((f) => ({ ...f, [ticker]: (e as Error).message }))
      onApiError(e)
    } finally {
      setBusy((b) => b.filter((t) => t !== ticker))
    }
  }

  async function remove(ticker: string) {
    setError('')
    try {
      setTickers(await api.unwatch(ticker))
    } catch (e) {
      fail(e)
    }
  }

  const savedRows = (tickers ?? []).flatMap((ticker) => latest?.get(ticker) ?? [])
  const ids = savedRows.flatMap((row) => row.profile === 'current' ? row.id : [])
  const hasArchived = savedRows.some((row) => row.profile !== 'current')

  async function pdf() {
    setError('')
    try {
      download(await api.historyPdf('Watchlist', ids), `ilovestock-watchlist-${today()}.pdf`)
    } catch (e) {
      fail(e)
    }
  }

  const link = 'text-teal-tint hover:underline'
  return (
    <>
      <PageHeader title="Watchlist" aside={tickers && `${tickers.length} of ${MAX}`}>
        Refresh reruns each ticker’s saved strategy using the latest available data.
      </PageHeader>
      {error && <Message kind="error">{error}</Message>}
      {tickers === null ? null : tickers.length === 0 ? (
        <Panel>
          <p className="text-muted">
            Your watchlist is empty. Open a result in <a href="#analysis" className={link}>Analysis</a> or a ticker
            in <a href="#history" className={link}>History</a> and choose Add to watchlist.
          </p>
        </Panel>
      ) : (
        <Panel>
          <div className="mb-4 flex justify-end">
            <Button type="button" variant="quiet" disabled={ids.length === 0} onClick={pdf}>
              {hasArchived ? 'Download iGrowth Picking PDF' : 'Download PDF'}
            </Button>
          </div>
          <TableViewport label="Watchlist tickers">
            <table role="table" className="reflow-table w-full text-left text-sm">
              <thead role="rowgroup" className="text-muted">
                <tr role="row" className="border-b border-line">
                  {['Ticker', 'Strategy', 'Verdict', 'Evaluation', 'Technical', 'Prices (USD)', 'Last analysis'].map((column) => (
                    <th key={column} role="columnheader" scope="col" className="py-2 pr-4 font-normal">{column}<InfoTip name={column} /></th>
                  ))}
                  <th role="columnheader" scope="col" className="py-2 font-normal"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {tickers.map((t) => {
                  const row = latest?.get(t)
                  const profile = row?.profile ?? defaultProfile
                  const evaluation = row?.profile === 'current' ? row : row?.evaluation
                  const criteria = groups(evaluation?.criteria ?? [])
                  const plus = row?.profile === 'improved' ? row.evaluation : undefined
                  const working = busy.includes(t)
                  return (
                    <Fragment key={t}>
                      <tr role="row" onClick={toHistory(t)} className="cursor-pointer border-b border-line/60 hover:bg-white/5">
                        <th role="rowheader" scope="row" className="py-3 pr-4">
                          <a href={`#history/${encodeURIComponent(t)}`} className={`font-semibold ${link}`}>{t}</a>
                        </th>
                        <td role="cell" className="py-3 pr-4 font-semibold">
                          <ColumnCaption>Strategy</ColumnCaption>
                          {profile ? savedStrategyLabel(profile) : 'App default'}
                          {!row && profile && <span className="ml-1 font-normal text-muted">(default)</span>}
                        </td>
                        {row ? (
                          <>
                            <td role="cell" className="py-3 pr-4">
                              <ColumnCaption>Verdict</ColumnCaption>
                              {evaluation?.verdict ? <VerdictBadge verdict={evaluation.verdict} />
                                : <span className="text-muted">{row.profile === 'current' ? 'N/D' : row.outcome}</span>}
                            </td>
                            <td role="cell" className="py-3 pr-4">
                              <ColumnCaption>{row.profile === 'improved' ? 'Scorecard' : 'Fundamental'}</ColumnCaption>
                              {row.profile === 'improved' ? (
                                plus?.tier ? (
                                  <><span className="block font-semibold">{plus.tier.replaceAll('_', ' ')}</span>
                                    <span className="text-muted tabular-nums">{fmt(plus.score, 1)} / 100</span></>
                                ) : plus?.exclusion ? (
                                  <><span className="block font-semibold">Excluded</span>
                                    <span className="text-muted">{plus.exclusion}</span></>
                                ) : <span className="text-muted">N/D</span>
                              ) : (
                                criteria.fundamental.length > 0
                                  ? <RuleGroup title="Fundamental" items={criteria.fundamental} />
                                  : <span className="text-muted">N/D</span>
                              )}
                            </td>
                            <td role="cell" className="py-3 pr-4">
                              <ColumnCaption>Technical</ColumnCaption>
                              {row.profile === 'improved' ? (
                                plus?.timing_phase ? (
                                  <><span className="block font-semibold">{plus.timing_phase.replaceAll('_', ' ')} · {fmt(plus.timing_score, 0)}</span>
                                    <span className="text-muted">{(plus.signal ?? plus.entry_reason)?.replaceAll('_', ' ')}</span></>
                                ) : <span className="text-muted">{plus?.entry_reason?.replaceAll('_', ' ') ?? 'N/D'}</span>
                              ) : (
                                criteria.technical.length > 0
                                  ? <RuleGroup title="Technical" items={criteria.technical} />
                                  : <span className="text-muted">N/D</span>
                              )}
                            </td>
                            <td role="cell" className="py-3 pr-4">
                              <ColumnCaption>Prices (USD)</ColumnCaption>
                              <dl className="inline-grid grid-cols-[auto_auto] gap-x-2">
                                <Level label="Close" value={evaluation?.price ?? null} color="text-text" />
                                <Level label={row.profile === 'improved' ? 'Open limit' : 'Entry'}
                                  value={evaluation?.entry ?? null} color="text-text" ceiling={row.profile === 'improved'} />
                                <Level label="Stop" value={evaluation?.stop ?? null} color="text-fail" />
                                {row.profile !== 'improved' && <Level label="Target" value={evaluation?.target ?? null} color="text-pass" />}
                              </dl>
                            </td>
                            <td role="cell" className="py-3 pr-4 text-muted">
                              <ColumnCaption>Last analysis</ColumnCaption>
                              <time dateTime={row.analyzed_at}>{when(row.analyzed_at)}</time>
                            </td>
                          </>
                        ) : (
                          <td role="cell" colSpan={5} data-full className="py-3 pr-4 text-muted">
                            {latest ? 'No saved analysis. Refresh uses the default strategy.' : 'Loading saved analysis…'}
                          </td>
                        )}
                        <td role="cell" data-full className="py-3">
                          <span className="flex flex-wrap gap-2 @min-[44rem]/table-viewport:justify-end">
                            <Button variant="quiet" className="touch-action h-8 px-3 text-sm" disabled={working || latest === null}
                              aria-label={`Refresh ${t}`} onClick={() => refresh(t)}>
                              {working ? 'Refreshing…' : 'Refresh'}
                            </Button>
                            <Button variant="quiet" className="touch-action h-8 px-3 text-sm hover:border-fail hover:text-fail" disabled={working}
                              onClick={() => remove(t)}>
                              Remove
                            </Button>
                          </span>
                        </td>
                      </tr>
                      {failed[t] && (
                        <tr role="row" className="border-b border-line/60">
                          <td role="cell" colSpan={8} data-full className="pb-3 text-fail">
                            <span role="alert">{row ? 'Refresh failed, the last saved analysis is still shown' : 'Refresh failed'}: {failed[t]}</span>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </TableViewport>
        </Panel>
      )}
    </>
  )
}
