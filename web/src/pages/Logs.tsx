import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api } from '../api'
import { Button, ColumnCaption, Field, inputClass, Message, PageHeader, Panel, TableViewport } from '../components'
import { Dropdown } from '../Dropdown'
import { download, rowClick } from '../format'
import type { LogOut, LogRow } from '../types'

const LEVEL: Record<string, string> = { WARNING: 'text-nd', ERROR: 'text-fail', CRITICAL: 'text-fail' }
const COLUMNS = ['time', 'level', 'where', 'ticker', 'message'] as const
const PAGE_SIZES = [25, 50, 100]
const INITIAL_VIEW = { query: '', level: '', ticker: '', page: 0, size: PAGE_SIZES[0] }
type View = typeof INITIAL_VIEW

function LogTable({ rows, start, open, onToggle }: {
  rows: LogRow[]
  start: number
  open: number | null
  onToggle: (index: number) => void
}) {
  const { t } = useTranslation()
  return (
    <TableViewport label={t('logs.tableLabel')}>
      <table role="table" className="reflow-table w-full text-left text-sm">
        <thead role="rowgroup" className="text-muted">
          <tr role="row" className="border-b border-line">
            {COLUMNS.map((column) => (
              <th key={column} role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t(column === 'ticker' ? 'common.ticker' : `logs.${column}`)}</th>
            ))}
          </tr>
        </thead>
        {rows.map((row, offset) => {
          const index = start + offset
          const isOpen = open === index
          const toggle = () => onToggle(index)
          return (
            <tbody key={index} role="rowgroup" className="border-b border-line/60 last:border-0">
              <tr role="row" onClick={rowClick(toggle)} className={`cursor-pointer align-top ${isOpen ? 'bg-well' : 'hover:bg-well/60'}`}>
                <td role="cell" className="py-3 pr-4 whitespace-nowrap">
                  <button type="button" className="flex items-center gap-2 text-left text-teal-tint hover:text-text"
                    onClick={toggle} aria-expanded={isOpen}>
                    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"
                      className={`shrink-0 transition-transform ${isOpen ? 'rotate-90' : ''}`}>
                      <path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.5" />
                    </svg>
                    {row.time.replace('T', ' ')}
                  </button>
                </td>
                <td role="cell" className={`py-3 pr-4 font-semibold ${LEVEL[row.level] ?? ''}`}>{row.level}</td>
                <td role="cell" className="py-3 pr-4 wrap-anywhere text-muted">
                  <ColumnCaption>{t('logs.source')}</ColumnCaption>{row.where.replace(/^ilovestock\./, '')}
                </td>
                <td role="cell" className="py-3 pr-4">{row.ticker && <><ColumnCaption>{t('common.ticker')}</ColumnCaption>{row.ticker}</>}</td>
                <td role="cell" data-full className="py-3 wrap-anywhere">{row.message}</td>
              </tr>
              {isOpen && (
                <tr role="row" className="reflow-detail">
                  <td role="cell" colSpan={COLUMNS.length} data-full className="pb-4">
                    {row.details ? (
                      <pre className="rounded-sm bg-well p-4 text-xs leading-relaxed wrap-anywhere whitespace-pre-wrap text-muted">
                        {row.details}
                      </pre>
                    ) : (
                      <p className="text-muted">{t('logs.noDetails')}</p>
                    )}
                  </td>
                </tr>
              )}
            </tbody>
          )
        })}
      </table>
    </TableViewport>
  )
}

export default function Logs({ onApiError }: { onApiError: (e: unknown) => void }) {
  const { t } = useTranslation()
  const [log, setLog] = useState<LogOut | null>(null)
  const [view, setView] = useState(INITIAL_VIEW)
  const [open, setOpen] = useState<number | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.log().then(setLog, (e: Error) => {
      setError(e.message)
      onApiError(e)
    })
  }, [onApiError])

  function updateView(change: Partial<View>) {
    setView((previous) => ({ ...previous, page: 0, ...change }))
    setOpen(null)
  }

  async function csv() {
    setError('')
    try {
      download(await api.logCsv(), 'ilovestock-log.csv')
    } catch (e) {
      setError((e as Error).message)
      onApiError(e)
    }
  }

  const { query, level, ticker, size } = view
  const { shown, levels, tickers } = useMemo(() => {
    const rows = log?.rows ?? []
    const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean)
    const shown = rows.filter((row) => {
      if ((level && row.level !== level) || (ticker && row.ticker !== ticker)) return false
      if (terms.length === 0) return true
      const text = [row.time, row.level, row.where, row.ticker, row.message, row.details].join(' ').toLowerCase()
      return terms.every((term) => text.includes(term))
    })
    return {
      shown,
      levels: [...new Set(rows.map((row) => row.level).filter(Boolean))].sort(),
      tickers: [...new Set(rows.map((row) => row.ticker).filter(Boolean))].sort(),
    }
  }, [log, query, level, ticker])
  const pages = Math.max(1, Math.ceil(shown.length / size))
  const page = Math.min(view.page, pages - 1)
  const start = page * size
  const pageRows = shown.slice(start, start + size)
  const hasFilters = Boolean(query.trim() || level || ticker)
  const clearFilters = () => updateView({ query: '', level: '', ticker: '' })
  return (
    <>
      <PageHeader title={t('nav.logs')} aside={log && t('logs.entries', { count: log.rows.length })}>
        {t('logs.subtitle')}
      </PageHeader>
      {error && <Message kind="error">{error}</Message>}
      {!log && !error && <p role="status" className="text-muted">{t('logs.loading')}</p>}
      {log && (
        <Panel>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-4">
            <p className="min-w-0 text-sm break-all text-muted">{t('logs.file', { path: log.path })}</p>
            <Button type="button" variant="quiet" className="touch-action" disabled={log.rows.length === 0} onClick={csv}>
              {t('logs.csv')}
            </Button>
          </div>
          {log.rows.length > 0 && (
            <div role="search" aria-label={t('logs.filterLabel')} className="form-grid log-filters mb-4 grid-cols-2 border-y border-line py-4 @min-[52rem]/panel:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_auto]">
              <Field label={t('logs.search')}>
                <input type="search" className={inputClass} value={query} placeholder={t('logs.searchPlaceholder')}
                  onChange={(e) => updateView({ query: e.target.value })} />
              </Field>
              <Field label={t('logs.level')}>
                <Dropdown value={level} onChange={(level) => updateView({ level })}
                  options={[{ value: '', label: t('logs.allLevels') }, ...levels.map((value) => ({ value, label: value }))]} />
              </Field>
              <Field label={t('common.ticker')}>
                <Dropdown value={ticker} onChange={(ticker) => updateView({ ticker })}
                  options={[{ value: '', label: t('logs.allTickers') }, ...tickers.map((value) => ({ value, label: value }))]} />
              </Field>
              <div className="form-action">
                <Button type="button" variant="quiet" disabled={!hasFilters} onClick={clearFilters}>{t('logs.clear')}</Button>
              </div>
            </div>
          )}
          {log.rows.length === 0 ? (
            <Message kind="info">{t('logs.none')}</Message>
          ) : pageRows.length === 0 ? (
            <Message kind="info">{t('logs.noMatch')}</Message>
          ) : (
            <>
              <LogTable rows={pageRows} start={start} open={open}
                onToggle={(index) => setOpen((previous) => previous === index ? null : index)} />
              <nav aria-label={t('logs.pagesLabel')} className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-3 border-t border-line pt-4">
                <p role="status" className="mr-auto text-sm text-muted">
                  {t('logs.range', { from: start + 1, to: start + pageRows.length, total: shown.length })}{hasFilters && t('logs.matching', { total: log.rows.length })}
                </p>
                <div className="flex items-center gap-2 text-sm text-muted">
                  <label htmlFor="log-page-size">{t('logs.rowsPerPage')}</label>
                  <Dropdown id="log-page-size" value={size} compact
                    options={PAGE_SIZES.map((value) => ({ value, label: String(value) }))}
                    onChange={(size) => updateView({ size })} />
                </div>
                <div className="flex items-center gap-2">
                  <Button type="button" variant="quiet" className="touch-action h-8 px-3 text-sm" disabled={page === 0}
                    onClick={() => updateView({ page: page - 1 })}>{t('logs.previous')}</Button>
                  <span className="text-sm whitespace-nowrap text-muted">{t('logs.page', { page: page + 1, pages })}</span>
                  <Button type="button" variant="quiet" className="touch-action h-8 px-3 text-sm" disabled={page === pages - 1}
                    onClick={() => updateView({ page: page + 1 })}>{t('logs.next')}</Button>
                </div>
              </nav>
            </>
          )}
        </Panel>
      )}
    </>
  )
}
