import { Fragment, useCallback, useEffect, useState } from 'react'

import { api } from '../api'
import { Button, ColumnCaption, Message, PageHeader, Panel, RuleGroup, TableViewport, VerdictBadge } from '../components'
import { download, fmt, groups, latestByTicker, today, toHistory, when } from '../format'
import type { HistoryRow } from '../types'

const MAX = 50 // watchlist.MAX on the server

function Level({ label, value, color }: { label: string; value: number | null; color: string }) {
  return (
    <td role="cell" className={`py-3 pr-4 text-right ${value === null ? 'text-muted' : color}`}>
      <ColumnCaption>{label}</ColumnCaption>{fmt(value)}
    </td>
  )
}

export default function Watchlist({ onApiError }: { onApiError: (e: unknown) => void }) {
  const [tickers, setTickers] = useState<string[] | null>(null)
  const [latest, setLatest] = useState(new Map<string, HistoryRow>())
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
  const loadHistory = useCallback(
    () => api.history().then((rows) => setLatest(new Map(latestByTicker(rows).map((r) => [r.ticker, r]))), fail),
    [fail],
  )

  useEffect(() => {
    api.watchlist().then(setTickers, fail)
    loadHistory()
  }, [fail, loadHistory])

  // Same rules and settings as the Analysis page; the new analysis lands in History like any other.
  async function refresh(ticker: string) {
    setBusy((b) => [...b, ticker])
    setFailed((f) => ({ ...f, [ticker]: '' }))
    try {
      const [r] = (await api.analyze([ticker], null, false, 'current')).results
      if (r.error) setFailed((f) => ({ ...f, [ticker]: r.error! }))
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

  // Tickers never analyzed have nothing saved: they are left out of the PDF.
  const ids = (tickers ?? []).flatMap((t) => latest.get(t)?.id ?? [])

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
        Stocks you might buy. Refresh runs the analysis again on the latest close and saves it in History.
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
              Download PDF
            </Button>
          </div>
          <TableViewport label="Watchlist tickers">
            <table role="table" className="reflow-table w-full text-left text-sm">
              <thead role="rowgroup" className="text-muted">
                <tr role="row" className="border-b border-line">
                  {['Ticker', 'Verdict', 'Fundamental', 'Technical', 'Price', 'Entry', 'Stop', 'Target', 'Last analysis'].map((column, i) => (
                    <th key={column} role="columnheader" scope="col" className={`py-2 pr-4 font-normal ${i >= 4 && i <= 7 ? 'text-right' : ''}`}>{column}</th>
                  ))}
                  <th role="columnheader" scope="col" className="py-2 font-normal"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {tickers.map((t) => {
                  const row = latest.get(t)
                  const working = busy.includes(t)
                  return (
                    <Fragment key={t}>
                      <tr role="row" onClick={toHistory(t)} className="cursor-pointer border-b border-line/60 hover:bg-white/5">
                        <th role="rowheader" scope="row" className="py-3 pr-4">
                          <a href={`#history/${encodeURIComponent(t)}`} className={`font-semibold ${link}`}>{t}</a>
                        </th>
                        {row ? (
                          <>
                            <td role="cell" className="py-3 pr-4"><VerdictBadge verdict={row.verdict} /></td>
                            <td role="cell" className="py-3 pr-4">
                              <ColumnCaption>Fundamental</ColumnCaption><RuleGroup title="Fundamental" items={groups(row.criteria).fundamental} />
                            </td>
                            <td role="cell" className="py-3 pr-4">
                              <ColumnCaption>Technical</ColumnCaption><RuleGroup title="Technical" items={groups(row.criteria).technical} />
                            </td>
                            <Level label="Price" value={row.price} color="text-text" />
                            <Level label="Entry" value={row.entry} color="text-text" />
                            <Level label="Stop" value={row.stop} color="text-fail" />
                            <Level label="Target" value={row.target} color="text-pass" />
                            <td role="cell" data-full className="py-3 pr-4 whitespace-nowrap text-muted">
                              <ColumnCaption>Last analysis</ColumnCaption><time dateTime={row.analyzed_at}>{when(row.analyzed_at)}</time>
                            </td>
                          </>
                        ) : (
                          <td role="cell" colSpan={8} data-full className="py-3 pr-4 text-muted">No saved analysis: Refresh runs one.</td>
                        )}
                        <td role="cell" data-full className="py-3">
                          <span className="flex flex-wrap gap-2 @min-[44rem]/table-viewport:justify-end">
                            <Button variant="quiet" className="touch-action h-8 px-3 text-sm" disabled={working} onClick={() => refresh(t)}>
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
                          <td role="cell" colSpan={10} data-full className="pb-3 text-fail">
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
