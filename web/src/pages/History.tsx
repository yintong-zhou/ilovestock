import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import AnalysisSummaryTable from '../AnalysisSummaryTable'
import { api } from '../api'
import { Button, CriteriaTable, Field, InfoTip, inputClass, Message, PageHeader, Panel, RecordPurchaseLink, RuleGroup, StatusText, TableViewport, VerdictBadge, WatchButton } from '../components'
import { Dropdown } from '../Dropdown'
import { download, fmt, groups, latestByTicker, today, toHistory, when } from '../format'
import { savedStrategyLabel } from '../strategy'
import type { ArchivedAnalysis, CriterionResult, HistoryEdit, HistoryRow, Status, Verdict } from '../types'

const VERDICTS: Verdict[] = ['BUY', 'BUY*', 'NO-BUY']
const NUMBER_FIELDS = ['price', 'entry', 'stop', 'target'] as const

function byTicker(rows: HistoryRow[]): Map<string, HistoryRow[]> {
  const groups = new Map<string, HistoryRow[]>()
  for (const r of [...rows].sort((a, b) => a.analyzed_at.localeCompare(b.analyzed_at))) {
    groups.set(r.ticker, [...(groups.get(r.ticker) ?? []), r])
  }
  return groups // each ticker: oldest first
}

const FILTERS = ['All tickers', 'Fundamentals all PASS', 'Technical all PASS', 'Both'] as const
type Filter = (typeof FILTERS)[number]
const FILTER_LABEL: Record<Filter, string> = {
  'All tickers': 'history.filterAll',
  'Fundamentals all PASS': 'history.filterFundamental',
  'Technical all PASS': 'history.filterTechnical',
  Both: 'history.filterBoth',
}
const PAGE_SIZES = [25, 50]
/** Ticker list state, kept by History: opening a ticker and coming back keeps filter and page. */
type View = { filter: Filter; size: number; page: number }

const CHECKBOX = 'size-4 cursor-pointer accent-teal align-middle'

const allPass = (items: CriterionResult[]) => items.length > 0 && items.every((c) => c.status === 'PASS')

function keep(filter: Filter, f: boolean, t: boolean) {
  return { 'All tickers': true, 'Fundamentals all PASS': f, 'Technical all PASS': t, Both: f && t }[filter]
}

function TickerList({ rows, view, onView, onPdf, onDelete }: {
  rows: HistoryRow[]
  view: View
  onView: (v: View) => void
  onPdf: (ids: string[]) => void
  onDelete: (ids: string[]) => Promise<void>
}) {
  const { t } = useTranslation()
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const tickers = [...byTicker(rows)]
    .map(([ticker, list]) => ({ ticker, last: list.at(-1)!, count: list.length, ...groups(list.at(-1)!.criteria) }))
    .sort((a, b) => b.last.analyzed_at.localeCompare(a.last.analyzed_at))
  const shown = tickers.filter((t) => keep(view.filter, allPass(t.fundamental), allPass(t.technical)))
  const pages = Math.max(1, Math.ceil(shown.length / view.size))
  const page = Math.min(view.page, pages - 1) // a delete can leave the page past the end
  const start = page * view.size
  const slice = shown.slice(start, start + view.size)

  // Only tickers the active filter shows count: a filter change never deletes hidden ones.
  const chosen = new Set(shown.filter((t) => selected.has(t.ticker)).map((t) => t.ticker))
  const onPage = slice.map((t) => t.ticker)
  const pageAll = onPage.every((t) => selected.has(t))
  const pageSome = onPage.some((t) => selected.has(t))
  function toggle(list: string[], on: boolean) {
    const next = new Set(selected)
    for (const t of list) {
      if (on) next.add(t)
      else next.delete(t)
    }
    setSelected(next)
  }
  function remove() {
    // the ids on screen, not the tickers: an analysis saved meanwhile (e.g. from the CLI) stays
    const ids = rows.filter((r) => chosen.has(r.ticker)).map((r) => r.id)
    const what = chosen.size === 1 ? [...chosen][0] : t('history.tickersCount', { n: chosen.size })
    if (window.confirm(t('history.confirmDeleteMany', { n: ids.length, what })))
      onDelete(ids).then(() => setSelected(new Set()), () => {})
  }

  return (
    <Panel title={t('history.pickingTitle')} aside={t('history.analysesCount', { n: rows.length })}>
      <div className="mb-4 flex flex-wrap items-center gap-4">
        <div role="group" aria-label={t('history.show')} className="grid w-full grid-cols-2 gap-px overflow-hidden rounded-sm border border-line bg-line @min-[34rem]/panel:flex @min-[34rem]/panel:w-auto">
          {FILTERS.map((f) => (
            <button key={f} type="button" aria-pressed={view.filter === f}
              onClick={() => onView({ ...view, filter: f, page: 0 })}
              className={`touch-action min-h-10 px-2 py-2 text-sm leading-tight focus-visible:-outline-offset-2 @min-[34rem]/panel:px-4 ${
                view.filter === f ? 'bg-teal font-semibold text-white' : 'bg-panel text-muted hover:text-text'}`}>
              {t(FILTER_LABEL[f])}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2 text-sm whitespace-nowrap text-muted @min-[48rem]/panel:ml-auto">
          <label htmlFor="history-page-size">{t('history.rowsPerPage')}</label>
          <Dropdown id="history-page-size" value={view.size} compact
            options={PAGE_SIZES.map((value) => ({ value, label: String(value) }))}
            onChange={(size) => onView({ ...view, size, page: 0 })} />
        </div>
        <Button type="button" variant="quiet" className="touch-action" disabled={shown.length === 0} onClick={() => onPdf(shown.map((t) => t.last.id))}>
          {t('history.pdf')}
        </Button>
        <Button type="button" variant="quiet" className="touch-action hover:border-fail hover:text-fail" disabled={chosen.size === 0} onClick={remove}>
          {t('history.deleteSelected')}{chosen.size > 0 && ` (${chosen.size})`}
        </Button>
      </div>
      {shown.length === 0 ? (
        <p className="text-muted">
          {t('history.noMatch')}{' '}
          <button type="button" className="text-teal-tint hover:underline" onClick={() => onView({ ...view, filter: 'All tickers', page: 0 })}>
            {t('history.showAll')}
          </button>
        </p>
      ) : (
        <>
          <TableViewport label={t('history.tableLabel')}>
            <table className="w-full text-left text-sm">
              <thead className="text-muted">
                <tr className="border-b border-line">
                  <th className="w-8 py-2 pr-2 font-normal">
                    <input type="checkbox" className={CHECKBOX} aria-label={t('history.selectPage')}
                      checked={pageAll} ref={(el) => { if (el) el.indeterminate = pageSome && !pageAll }}
                      onChange={(e) => toggle(onPage, e.target.checked)} />
                  </th>
                  <th className="py-2 pr-4 font-normal">{t('common.ticker')}</th>
                  <th scope="col" className="py-2 pr-4 font-normal">{t('history.colStrategy')}</th>
                  <th className="py-2 pr-4 font-normal">{t('history.colLastVerdict')}</th>
                  <th className="py-2 pr-4 font-normal">{t('history.colFundamental')}<InfoTip name="Fundamental" /></th>
                  <th className="py-2 pr-4 font-normal">{t('history.colTechnical')}<InfoTip name="Technical" /></th>
                  <th className="py-2 pr-4 text-right font-normal">{t('history.colAnalyses')}</th>
                  <th className="py-2 font-normal">{t('history.colLast')}</th>
                </tr>
              </thead>
              <tbody>
                {slice.map(({ ticker, last, count, fundamental, technical }) => (
                  <tr key={ticker} onClick={toHistory(ticker)} className="cursor-pointer border-b border-line/60 last:border-0 hover:bg-white/5">
                    <td className="py-3 pr-2">
                      <input type="checkbox" className={CHECKBOX} aria-label={t('history.selectOne', { ticker })}
                        checked={selected.has(ticker)} onChange={(e) => toggle([ticker], e.target.checked)} />
                    </td>
                    <td className="py-3 pr-4">
                      <a href={`#history/${encodeURIComponent(ticker)}`} className="font-semibold text-teal-tint hover:underline">
                        {ticker}
                      </a>
                    </td>
                    <td className="py-3 pr-4 font-semibold whitespace-nowrap">{savedStrategyLabel(last.profile)}</td>
                    <td className="py-3 pr-4"><VerdictBadge verdict={last.verdict} /></td>
                    <td className="py-3 pr-4"><RuleGroup title={t('history.colFundamental')} items={fundamental} /></td>
                    <td className="py-3 pr-4"><RuleGroup title={t('history.colTechnical')} items={technical} /></td>
                    <td className="py-3 pr-4 text-right">{count}</td>
                    <td className="py-3 whitespace-nowrap text-muted">{when(last.analyzed_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableViewport>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <span className="text-sm text-muted">
              {t('history.range', { from: start + 1, to: start + slice.length, total: shown.length })}
            </span>
            <Button variant="quiet" className="ml-auto h-8 px-3 text-sm" disabled={page === 0}
              onClick={() => onView({ ...view, page: page - 1 })}>
              {t('history.previous')}
            </Button>
            <Button variant="quiet" className="h-8 px-3 text-sm" disabled={page === pages - 1}
              onClick={() => onView({ ...view, page: page + 1 })}>
              {t('history.next')}
            </Button>
          </div>
        </>
      )}
    </Panel>
  )
}

/** Verdict, criteria status and price changes since the previous analysis. */
function Changes({ cur, prev }: { cur: HistoryRow; prev: HistoryRow }) {
  const { t } = useTranslation()
  const before = new Map(prev.criteria.map((c) => [c.name, c.status]))
  const flips = cur.criteria.filter((c) => before.has(c.name) && before.get(c.name) !== c.status)
  const items = [
    ...(cur.verdict !== prev.verdict
      ? [<span key="v" className="flex items-center gap-2">{t('history.verdictChange')} <VerdictBadge verdict={prev.verdict} /> → <VerdictBadge verdict={cur.verdict} /></span>]
      : []),
    ...flips.map((c) => (
      <span key={c.name}>
        {c.name}<InfoTip name={c.name} /> <StatusText status={before.get(c.name) as Status} /> → <StatusText status={c.status} />
      </span>
    )),
    ...(cur.price !== prev.price ? [<span key="p">{t('history.priceChange', { from: fmt(prev.price), to: fmt(cur.price) })}</span>] : []),
  ]
  return (
    <div className="ml-4 border-l-2 border-teal-tint/60 py-3 pl-4 text-sm">
      <p className="mb-1 text-muted">{t('history.changedSince', { when: when(prev.analyzed_at) })}</p>
      {items.length ? (
        <div className="flex flex-wrap gap-x-6 gap-y-2">{items}</div>
      ) : (
        <p className="text-muted">{t('history.nothing')}</p>
      )}
    </div>
  )
}

function EditForm({ row, onSave, onCancel }: { row: HistoryRow; onSave: (c: HistoryEdit) => Promise<void>; onCancel: () => void }) {
  const { t } = useTranslation()
  const text = (v: number | null) => (v === null ? '' : String(v))
  const [verdict, setVerdict] = useState<Verdict>(row.verdict)
  const [numbers, setNumbers] = useState(Object.fromEntries(NUMBER_FIELDS.map((k) => [k, text(row[k])])))
  const [shares, setShares] = useState(text(row.shares))
  const [note, setNote] = useState(row.note)
  const [error, setError] = useState('')

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError('')
    const num = (v: string) => (v.trim() === '' ? null : Number(v))
    try {
      await onSave({
        verdict,
        ...Object.fromEntries(NUMBER_FIELDS.map((k) => [k, num(numbers[k])])),
        shares: num(shares),
        note,
      })
    } catch (err) {
      setError((err as Error).message)
    }
  }

  return (
    <form onSubmit={submit} className="mt-4 border-t border-line pt-4">
      <p className="mb-4 text-sm text-muted">
        {t('history.editNote')}
      </p>
      <div className="form-grid grid-cols-2 @min-[28rem]/history-card:grid-cols-3 @min-[44rem]/history-card:grid-cols-6">
        <Field label={t('history.fieldVerdict')}>
          <Dropdown value={verdict} onChange={setVerdict}
            options={VERDICTS.map((value) => ({ value, label: value }))} />
        </Field>
        {NUMBER_FIELDS.map((k) => (
          <Field key={k} label={t(`history.field${k[0].toUpperCase()}${k.slice(1)}`)}>
            <input className={inputClass} type="number" step="0.01" min="0" value={numbers[k]}
              onChange={(e) => setNumbers({ ...numbers, [k]: e.target.value })} />
          </Field>
        ))}
        <Field label={t('history.fieldShares')}>
          <input className={inputClass} type="number" step="1" min="0" value={shares} onChange={(e) => setShares(e.target.value)} />
        </Field>
      </div>
      <div className="mt-4">
        <Field label={t('history.fieldNote')}>
          <textarea className={inputClass} rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder={t('history.notePlaceholder')} />
        </Field>
      </div>
      {error && <Message kind="error">{error}</Message>}
      <div className="mt-4 flex gap-2">
        <Button type="submit">{t('history.save')}</Button>
        <Button type="button" variant="quiet" onClick={onCancel}>{t('history.cancel')}</Button>
      </div>
    </form>
  )
}

function AnalysisCard({ row, onEdit, onDelete }: { row: HistoryRow; onEdit: (c: HistoryEdit) => Promise<void>; onDelete: () => void }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(false)
  const levels: [string, string][] = [
    [t('history.fieldPrice'), fmt(row.price)],
    [t('history.fieldEntry'), fmt(row.entry)],
    [t('history.fieldStop'), fmt(row.stop)],
    [t('history.fieldTarget'), fmt(row.target)],
    [t('history.fieldShares'), row.shares === null ? 'N/D' : String(row.shares)],
  ]
  return (
    <article className="@container/history-card min-w-0 rounded-md border border-line bg-panel p-4 sm:p-6">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h3 className="font-semibold">{when(row.analyzed_at)}</h3>
        <span className="text-sm font-semibold">{savedStrategyLabel(row.profile)}</span>
        <VerdictBadge verdict={row.verdict} />
        <span className="text-sm text-muted">{t('history.dataAsOf', { date: row.data_date ?? 'N/D' })}</span>
        {row.edited_at && (
          <span className="rounded-sm border border-nd/60 px-2 py-0.5 text-xs font-semibold text-nd" title={t('history.editedTitle')}>
            {t('history.edited', { when: when(row.edited_at) })}
          </span>
        )}
        <div className="flex w-full flex-wrap gap-2 @min-[44rem]/history-card:ml-auto @min-[44rem]/history-card:w-auto">
          <Button variant="quiet" className="touch-action h-8 px-3 text-sm" onClick={() => setOpen(!open)} aria-expanded={open}>
            {open ? t('history.hideCriteria') : t('history.criteria')}
          </Button>
          <Button variant="quiet" className="touch-action h-8 px-3 text-sm" onClick={() => setEditing(!editing)}>{t('history.edit')}</Button>
          <Button variant="quiet" className="touch-action h-8 px-3 text-sm hover:border-fail hover:text-fail" onClick={onDelete}>{t('history.delete')}</Button>
        </div>
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-4 @min-[32rem]/history-card:grid-cols-5">
        {levels.map(([label, value]) => (
          <div key={label}>
            <dt className="text-sm text-muted">{label}</dt>
            <dd className="mt-1 text-lg font-semibold wrap-anywhere">{value}</dd>
          </div>
        ))}
      </dl>
      {row.note && <p className="mt-4 rounded-sm bg-well px-4 py-2 text-sm wrap-anywhere whitespace-pre-wrap">{row.note}</p>}
      {open && (
        <div className="mt-6 flex flex-col gap-6">
          {row.reasons.length > 0 && (
            <div>
              <h4 className="mb-2 font-semibold text-muted">{row.verdict === 'BUY*' ? t('history.ndAllowed') : t('history.whyNot')}</h4>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {row.reasons.map((r) => <li key={r}>{r}</li>)}
              </ul>
            </div>
          )}
          <CriteriaTable title={t('history.criteriaAt')} items={row.criteria} />
        </div>
      )}
      {editing && (
        <EditForm row={row} onCancel={() => setEditing(false)}
          onSave={async (c) => { await onEdit(c); setEditing(false) }} />
      )}
    </article>
  )
}

export default function History({ ticker, onApiError }: { ticker: string; onApiError: (e: unknown) => void }) {
  const { t } = useTranslation()
  const [rows, setRows] = useState<HistoryRow[] | null>(null)
  const [archived, setArchived] = useState<ArchivedAnalysis[]>([])
  const [error, setError] = useState('')
  const [clearing, setClearing] = useState(false)
  const [cleared, setCleared] = useState(false)
  const [view, setView] = useState<View>({ filter: 'All tickers', size: PAGE_SIZES[0], page: 0 })

  const load = useCallback(() =>
    Promise.all([api.history(), api.archivedAnalyses()]).then(
      ([history, archive]) => {
        setRows(history)
        setArchived(archive)
      },
      (e: Error) => {
        setError(e.message)
        onApiError(e)
      },
    ), [onApiError])

  useEffect(() => { void load() }, [load])

  async function pdf(ids: string[]) {
    setError('')
    try {
      download(await api.historyPdf('History', ids), `ilovestock-history-${today()}.pdf`)
    } catch (err) {
      setError((err as Error).message)
      onApiError(err)
    }
  }

  async function act(action: () => Promise<unknown>) {
    setError('')
    try {
      await action()
      await load()
    } catch (err) {
      setError((err as Error).message)
      onApiError(err)
      throw err // the edit form shows it next to the fields
    }
  }

  async function clearHistory() {
    if (!window.confirm(t('history.confirmClear'))) return
    setClearing(true)
    setCleared(false)
    try {
      await act(async () => {
        await api.clearHistory()
        setRows([])
        setArchived([])
      })
      setCleared(true)
    } catch {
      await load()
    } finally {
      setClearing(false)
    }
  }

  const list = rows && ticker ? [...(byTicker(rows).get(ticker) ?? [])].reverse() : []
  const archivedRows = ticker ? archived.filter((row) => row.ticker === ticker) : latestByTicker(archived)

  return (
    <>
      <PageHeader title={ticker ? t('history.title', { ticker }) : t('nav.history')} aside={ticker ? (
        <span className="flex flex-wrap items-center gap-3">
          <WatchButton ticker={ticker} onApiError={onApiError} />
          {(list.length > 0 || archivedRows.length > 0) && <RecordPurchaseLink ticker={ticker} />}
          <a href="#history" className="text-teal-tint hover:underline">{t('history.allTickers')}</a>
        </span>
      ) : (
        <Button type="button" variant="quiet" className="touch-action hover:border-fail hover:text-fail"
          disabled={clearing || rows === null || (rows.length === 0 && archived.length === 0)}
          onClick={() => { void clearHistory() }}>
          {clearing ? t('history.clearing') : t('history.clear')}
        </Button>
      )}>
        {ticker
          ? t('history.introTicker')
          : t('history.intro')}
      </PageHeader>
      {error && <Message kind="error">{error}</Message>}
      {cleared && !ticker && <Message kind="info">{t('history.cleared')}</Message>}
      {rows === null && !error && <p role="status" className="text-muted">{t('history.loading')}</p>}
      {rows && (ticker ? list.length === 0 : rows.length === 0) && archivedRows.length === 0 && (
        <Panel>
          <p className="text-muted">
            {ticker ? t('history.noneFor', { ticker }) : (
              <>{t('history.noneBefore')}<a href="#analysis" className="text-teal-tint hover:underline">{t('history.analyzeLink')}</a></>
            )}
          </p>
        </Panel>
      )}
      {!ticker && rows && rows.length > 0 && (
        <TickerList rows={rows} view={view} onView={setView} onPdf={pdf}
          onDelete={(ids) => act(() => api.deleteHistoryMany(ids))} />
      )}
      {list.length > 0 && (
        <>
          <div className="mb-4 flex justify-end">
            <Button variant="quiet" className="hover:border-fail hover:text-fail"
              onClick={() => {
                if (window.confirm(t('history.confirmDeleteTicker', { n: list.length, ticker })))
                  act(() => api.deleteTickerHistory(ticker)).catch(() => {})
              }}>
              {t('history.deletePicking')}
            </Button>
          </div>
          <div className="mb-6 flex flex-col">
            {list.map((row, i) => (
              <div key={row.id}>
                <AnalysisCard row={row}
                  onEdit={(c) => act(() => api.editHistory(row.id, c))}
                  onDelete={() => {
                    if (window.confirm(t('history.confirmDeleteOne', { when: when(row.analyzed_at) })))
                      act(() => api.deleteHistory(row.id)).catch(() => {})
                  }} />
                {list[i + 1] && <Changes cur={row} prev={list[i + 1]} />}
              </div>
            ))}
          </div>
        </>
      )}
      {archivedRows.length > 0 && (
        <Panel title={ticker ? t('history.archivedTicker') : t('history.archivedAll')}>
          <AnalysisSummaryTable rows={archivedRows} showTicker={!ticker} />
        </Panel>
      )}
    </>
  )
}
