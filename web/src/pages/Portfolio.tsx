import { type FormEvent, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api } from '../api'
import { Button, ColumnCaption, Field, inputClass, Message, PageHeader, Panel, TableViewport } from '../components'
import type { PortfolioPosition } from '../types'

const sharesFormat = new Intl.NumberFormat('en-US', { maximumFractionDigits: 12 })
const priceFormat = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 8 })

export default function Portfolio({ initialTicker, onApiError }: {
  initialTicker: string
  onApiError: (e: unknown) => void
}) {
  const { t } = useTranslation()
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
      setError(t('portfolio.invalid'))
      return
    }
    const save = editing ? api.editPosition : api.recordPurchase
    if (await change(() => save(position), t('portfolio.saved', { ticker: position.ticker }))) reset()
  }

  async function remove(symbol: string) {
    if (!window.confirm(t('portfolio.confirmRemove', { ticker: symbol }))) return
    if (await change(() => api.removePosition(symbol), t('portfolio.removed', { ticker: symbol }))) {
      if (editing && ticker === symbol) reset()
    }
  }

  return (
    <>
      <PageHeader title={t('nav.portfolio')}>{t('portfolio.subtitle')}</PageHeader>
      <Panel title={editing ? t('portfolio.editTitle', { ticker }) : t('portfolio.recordTitle')}>
        <form onSubmit={submit} className="space-y-4">
          <div className="form-grid @min-[34rem]/panel:grid-cols-3">
            <Field label={t('common.ticker')}>
              <input className={inputClass} required maxLength={10} value={ticker} readOnly={editing}
                autoComplete="off" spellCheck={false} onChange={(e) => setTicker(e.target.value)} />
            </Field>
            <Field label={t('portfolio.shares')}>
              <input ref={sharesInput} className={inputClass} type="number" step="any" required
                value={shares} onChange={(e) => setShares(e.target.value)} />
            </Field>
            <Field label={t('portfolio.avgPriceUsd')}>
              <input className={inputClass} type="number" step="any" required
                value={averagePrice} onChange={(e) => setAveragePrice(e.target.value)} />
            </Field>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" className="touch-action" disabled={busy || positions === null}>
              {editing ? t('portfolio.savePosition') : t('portfolio.record')}
            </Button>
            {editing && <Button type="button" variant="quiet" disabled={busy} onClick={reset}>{t('common.cancel')}</Button>}
          </div>
        </form>
        {error && <Message kind="error">{error}</Message>}
        {message && <Message kind="info">{message}</Message>}
      </Panel>
      {!positions && !error && <p role="status" className="text-muted">{t('portfolio.loading')}</p>}
      {positions && (
        <Panel title={t('portfolio.positions')}>
          {positions.length === 0 ? <p className="text-muted">{t('portfolio.none')}</p> : (
            <TableViewport label={t('portfolio.tableLabel')}>
              <table role="table" className="reflow-table w-full text-left text-sm">
                <thead role="rowgroup" className="text-muted">
                  <tr role="row" className="border-b border-line">
                    <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('common.ticker')}</th>
                    <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('portfolio.shares')}</th>
                    <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('portfolio.avgPrice')}</th>
                    <th role="columnheader" scope="col" className="py-2 font-normal">{t('common.actions')}</th>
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
                        <ColumnCaption>{t('portfolio.shares')}</ColumnCaption>{sharesFormat.format(position.shares)}
                      </td>
                      <td role="cell" className="py-3 pr-4 tabular-nums">
                        <ColumnCaption>{t('portfolio.avgPrice')}</ColumnCaption>{priceFormat.format(position.average_price)}
                      </td>
                      <td role="cell" data-full className="py-3">
                        <div className="flex flex-wrap gap-2">
                          <Button type="button" variant="quiet" className="touch-action" disabled={busy}
                            aria-label={t('portfolio.editAria', { ticker: position.ticker })} onClick={() => edit(position)}>{t('common.edit')}</Button>
                          <Button type="button" variant="quiet" className="touch-action hover:border-fail hover:text-fail"
                            disabled={busy} aria-label={t('portfolio.removeAria', { ticker: position.ticker })}
                            onClick={() => { void remove(position.ticker) }}>{t('common.remove')}</Button>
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
