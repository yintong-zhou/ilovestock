import { type FormEvent, useEffect, useRef, useState } from 'react'

import { api } from '../api'
import { Button, ColumnCaption, Field, inputClass, Message, PageHeader, Panel, TableViewport } from '../components'
import type { PortfolioPosition } from '../types'

const sharesFormat = new Intl.NumberFormat('en-US', { maximumFractionDigits: 12 })
const priceFormat = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 8 })

export default function Portfolio({ initialTicker, onApiError }: {
  initialTicker: string
  onApiError: (e: unknown) => void
}) {
  const [positions, setPositions] = useState<PortfolioPosition[] | null>(null)
  const [ticker, setTicker] = useState(initialTicker)
  const [shares, setShares] = useState('')
  const [averagePrice, setAveragePrice] = useState('')
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const sharesInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let active = true
    api.portfolio().then(
      (rows) => { if (active) setPositions(rows) },
      (e: Error) => {
        if (!active) return
        setError(e.message)
        onApiError(e)
      },
    )
    return () => { active = false }
  }, [onApiError])

  function reset() {
    setTicker('')
    setShares('')
    setAveragePrice('')
    setEditing(false)
  }

  function edit(position: PortfolioPosition) {
    setTicker(position.ticker)
    setShares(String(position.shares))
    setAveragePrice(String(position.average_price))
    setEditing(true)
    setError('')
    setMessage('')
    sharesInput.current?.focus()
  }

  async function change(action: () => Promise<PortfolioPosition[]>, success: string) {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      setPositions(await action())
      setMessage(success)
      return true
    } catch (e) {
      setError((e as Error).message)
      onApiError(e)
      return false
    } finally {
      setBusy(false)
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    const position = {
      ticker: ticker.trim().toUpperCase(),
      shares: Number(shares),
      average_price: Number(averagePrice),
    }
    if (!position.ticker || !(position.shares > 0) || !(position.average_price > 0)) {
      setError('Enter a ticker, a positive share count and a positive average purchase price.')
      return
    }
    const save = editing ? api.editPosition : api.recordPurchase
    if (await change(() => save(position), `Position saved for ${position.ticker}.`)) reset()
  }

  async function remove(symbol: string) {
    if (!window.confirm(`Remove ${symbol} from your portfolio?`)) return
    if (await change(() => api.removePosition(symbol), `Removed ${symbol} from your portfolio.`)) {
      if (editing && ticker === symbol) reset()
    }
  }

  return (
    <>
      <PageHeader title="Portfolio">Record stocks you have purchased.</PageHeader>
      <Panel title={editing ? `Edit ${ticker} position` : 'Record a purchase'}>
        <form onSubmit={submit} className="space-y-4">
          <div className="form-grid @min-[34rem]/panel:grid-cols-3">
            <Field label="Ticker">
              <input className={inputClass} required maxLength={10} value={ticker} readOnly={editing}
                autoComplete="off" spellCheck={false} onChange={(e) => setTicker(e.target.value)} />
            </Field>
            <Field label="Shares held">
              <input ref={sharesInput} className={inputClass} type="number" step="any" required
                value={shares} onChange={(e) => setShares(e.target.value)} />
            </Field>
            <Field label="Average purchase price (USD)">
              <input className={inputClass} type="number" step="any" required
                value={averagePrice} onChange={(e) => setAveragePrice(e.target.value)} />
            </Field>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" className="touch-action" disabled={busy || positions === null}>
              {editing ? 'Save position' : 'Record purchase'}
            </Button>
            {editing && <Button type="button" variant="quiet" disabled={busy} onClick={reset}>Cancel</Button>}
          </div>
        </form>
        {error && <Message kind="error">{error}</Message>}
        {message && <Message kind="info">{message}</Message>}
      </Panel>
      {!positions && !error && <p role="status" className="text-muted">Loading positions…</p>}
      {positions && (
        <Panel title="Positions">
          {positions.length === 0 ? <p className="text-muted">No positions recorded yet.</p> : (
            <TableViewport label="Portfolio positions">
              <table role="table" className="reflow-table w-full text-left text-sm">
                <thead role="rowgroup" className="text-muted">
                  <tr role="row" className="border-b border-line">
                    <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">Ticker</th>
                    <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">Shares held</th>
                    <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">Average purchase price</th>
                    <th role="columnheader" scope="col" className="py-2 font-normal">Actions</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {positions.map((position) => (
                    <tr role="row" key={position.ticker} className="border-b border-line last:border-0">
                      <th role="rowheader" scope="row" className="py-3 pr-4">
                        <a className="text-teal-tint hover:underline" href={`#history/${encodeURIComponent(position.ticker)}`}>
                          {position.ticker}
                        </a>
                      </th>
                      <td role="cell" className="py-3 pr-4 tabular-nums">
                        <ColumnCaption>Shares held</ColumnCaption>{sharesFormat.format(position.shares)}
                      </td>
                      <td role="cell" className="py-3 pr-4 tabular-nums">
                        <ColumnCaption>Average purchase price</ColumnCaption>{priceFormat.format(position.average_price)}
                      </td>
                      <td role="cell" data-full className="py-3">
                        <div className="flex flex-wrap gap-2">
                          <Button type="button" variant="quiet" className="touch-action" disabled={busy}
                            aria-label={`Edit ${position.ticker} position`} onClick={() => edit(position)}>Edit</Button>
                          <Button type="button" variant="quiet" className="touch-action hover:border-fail hover:text-fail"
                            disabled={busy} aria-label={`Remove ${position.ticker} position`}
                            onClick={() => { void remove(position.ticker) }}>Remove</Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableViewport>
          )}
        </Panel>
      )}
    </>
  )
}
