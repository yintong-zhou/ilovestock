import { type FormEvent, useState } from 'react'

import { api } from '../api'
import { Button, ColumnCaption, Field, InfoTip, inputClass, JobProgress, Message, PageHeader, Panel, TableViewport } from '../components'
import { download, pct, points, rowClick } from '../format'
import { PlusResults } from '../PlusResults'
import { analysisHash, growthBasisLabels, profileLabels } from '../strategy'
import { MethodSelects, StrategySelect } from '../StrategySelect'
import type { Profile, RunMethodOverrides, ScreenHit, ScreenOut, Strategies } from '../types'
import type { Run } from '../useRun'

const MAX_RESULTS = 50 // the list goes to Analysis, which takes at most 50 tickers

function rank(r: number | null, n: number) {
  return r === null ? 'N/D' : `#${r} of ${n}`
}

function Note({ hit, n }: { hit: ScreenHit; n: number }) {
  const q = hit.quality
  return (
    <div className="space-y-1 border-t border-line bg-canvas/40 p-3 text-sm text-muted sm:p-4">
      <p>
        ROIC {pct(q.roic_pct)} → {rank(hit.roic_rank, n)}
      </p>
      <p>
        Operating margin {pct(q.margin_year_ago_pct)} → {pct(q.margin_pct)} vs the same quarter last year (
        {points(q.margin_change_pt)}) → {rank(hit.margin_rank, n)}
      </p>
      <p>Score = average of the two ranks as percentiles, 0–100 (100 = best, 0 = worst of the {n})</p>
    </div>
  )
}

/** Same content as the terminal's watchlist file: one ticker per line. */
function downloadWatchlist(out: ScreenOut) {
  const tickers = out.improved?.shortlist ?? out.hits.map((h) => h.ticker)
  const strategy = profileLabels[out.profile ?? 'current']
  const header = `# ilovestock screen ${out.screened_on}, ${strategy}, ${tickers.length} tickers. ${out.disclaimer}`
  const text = [header, ...tickers].join('\n') + '\n'
  download(new Blob([text], { type: 'text/plain' }), `screen-${out.screened_on}.txt`)
}

export default function Screener({
  job,
  strategies,
}: {
  job: Run<ScreenOut>
  strategies: Strategies | null
}) {
  const [max, setMax] = useState(20)
  const [includeLarge, setIncludeLarge] = useState(false)
  const [selected, setSelected] = useState<Profile>()
  const [methodOverrides, setMethodOverrides] = useState<RunMethodOverrides>({})
  const [open, setOpen] = useState<string | null>(null)
  const { result, error, id, stopped, stopping, start, stop } = job
  const busy = id !== null
  const valid = Number.isInteger(max) && max >= 1 && max <= MAX_RESULTS
  const profile = selected ?? strategies?.default_profile ?? 'current'
  const methods = { ...strategies?.default_methods, ...methodOverrides }
  const defaultReady = selected !== undefined || strategies !== null
  const tickers = result?.improved?.shortlist ?? result?.hits.map((h) => h.ticker) ?? []

  function submit(e: FormEvent) {
    e.preventDefault()
    setOpen(null)
    void start((runId) => api.screen(
      max, profile === 'current' && includeLarge, profile,
      profile === 'current' ? methods : undefined, runId,
    ))
  }

  const cols = ['#', 'Ticker', 'Market cap', 'ROIC', 'Op. margin Δ (1y)', 'Quality score']
  return (
    <>
      <PageHeader title="Screener" aside={result && `Screened on ${result.screened_on}`}>
        Finds and ranks US-listed stocks using the selected strategy.
      </PageHeader>

      <Panel>
        <form onSubmit={submit} className="flex flex-col gap-6">
          <div className="form-grid strategy-fields">
            <StrategySelect profile={profile} onChange={setSelected} settings={strategies} busy={busy} />
            {profile === 'current' && (
              <MethodSelects methods={methods} busy={busy} screening
                onChange={(change) => setMethodOverrides((previous) => ({ ...previous, ...change }))} />
            )}
          </div>
          {profile === 'current' && (
            <label className="flex items-start gap-2 text-sm leading-5">
              <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-teal" checked={includeLarge}
                onChange={(e) => setIncludeLarge(e.target.checked)} />
              Include large and giant caps: the Market cap rule is skipped, Analysis still fails them on it
            </label>
          )}
          <div className="form-grid grid-cols-[8rem_auto] justify-start">
            <Field label="Max results" hint={`1 to ${MAX_RESULTS}`}>
              <input
                type="number"
                min={1}
                max={MAX_RESULTS}
                className={inputClass}
                value={Number.isNaN(max) ? '' : max}
                onChange={(e) => setMax(e.target.valueAsNumber)}
              />
            </Field>
            <div className="form-action">
              <Button type="submit" disabled={busy || !valid || !defaultReady}>
                {busy ? 'Searching…' : 'Search'}
              </Button>
            </div>
          </div>
        </form>
        {busy && profile !== 'improved' && <Message kind="info">Checking each candidate takes a few seconds. The maximum number of candidates is in Settings.</Message>}
        <JobProgress key={id} job="screen" runId={id} stopping={stopping} onStop={stop} />
        {stopped && <Message kind="info">Screening stopped.</Message>}
        {error && <Message kind="error">{error}</Message>}
      </Panel>

      {result?.improved && <PlusResults run={result.improved} screening />}
      {result && !result.improved && (
        <Panel
          title={`${result.passed} stocks pass every fundamental rule${result.include_large ? ' except Market cap' : ''} · showing the top ${result.hits.length} by quality score`}
          aside={[
            profileLabels[result.profile ?? 'current'],
            result.methods && growthBasisLabels[result.methods.growth_basis],
            `${result.candidates} candidates from Finviz`,
          ].filter(Boolean).join(' · ')}
        >
          {result.hits.length === 0 ? (
            <Message kind="info">No stock passes every fundamental rule.</Message>
          ) : (
            <TableViewport label="Screener results">
              <table role="table" className="reflow-table w-full text-left">
                <thead role="rowgroup" className="text-sm text-muted">
                  <tr role="row" className="border-b border-line">
                    {cols.map((h, i) => (
                      <th key={h} role="columnheader" scope="col" className={`py-3 pr-4 font-normal last:pr-0 ${i >= 3 ? 'text-right' : ''}`}>
                        {h}<InfoTip name={h} />
                      </th>
                    ))}
                  </tr>
                </thead>
                {result.hits.map((h, i) => {
                  const isOpen = open === h.ticker
                  return (
                    <tbody key={h.ticker} role="rowgroup" className="border-b border-line last:border-0">
                      <tr role="row" onClick={rowClick(() => setOpen(isOpen ? null : h.ticker))}
                        className={`cursor-pointer ${isOpen ? 'bg-well' : 'hover:bg-well/60'}`}>
                        <td role="cell" className="py-3 pr-4 text-muted"><ColumnCaption>Rank</ColumnCaption>{i + 1}</td>
                        <th role="rowheader" scope="row" className="py-3 pr-4">
                          <button
                            type="button"
                            className="touch-action flex items-center gap-2 font-semibold text-teal-tint hover:text-text"
                            onClick={() => setOpen(isOpen ? null : h.ticker)}
                            aria-expanded={isOpen}
                          >
                            <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"
                              className={`transition-transform ${isOpen ? 'rotate-90' : ''}`}>
                              <path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.5" />
                            </svg>
                            {h.ticker}
                          </button>
                        </th>
                        <td role="cell" className="py-3 pr-4"><ColumnCaption>Market cap</ColumnCaption>{h.market_cap ?? 'N/D'}</td>
                        <td role="cell" className="py-3 pr-4 text-right"><ColumnCaption>ROIC</ColumnCaption>{pct(h.quality.roic_pct)}</td>
                        <td role="cell" className="py-3 pr-4 text-right"><ColumnCaption>Op. margin Δ (1y)</ColumnCaption>{points(h.quality.margin_change_pt)}</td>
                        <td role="cell" className="py-3 text-right font-semibold"><ColumnCaption>Quality score</ColumnCaption>{Math.round(h.score)}</td>
                      </tr>
                      {isOpen && (
                        <tr role="row" className="reflow-detail">
                          <td role="cell" colSpan={cols.length} data-full className="p-0">
                            <Note hit={h} n={result.passed} />
                          </td>
                        </tr>
                      )}
                    </tbody>
                  )
                })}
              </table>
            </TableViewport>
          )}
        </Panel>
      )}

      {result && !result.improved && result.errors.length > 0 && (
        <div className="mb-6 -mt-4">
          <Message kind="info">
            Skipped for data errors: {result.errors.join(', ')}.{' '}
            <a href="#logs" className="underline hover:text-text">Details in Logs</a>
          </Message>
        </div>
      )}

      {result && tickers.length > 0 && (
        <div className="mb-6 flex flex-wrap gap-3">
          <Button type="button" onClick={() => { window.location.hash = analysisHash(tickers, result.profile ?? 'current', result.methods) }}>
            Analyze these {tickers.length}
          </Button>
          <Button type="button" variant="quiet" onClick={() => downloadWatchlist(result)}>
            Save as watchlist
          </Button>
        </div>
      )}

      {result && (
        <footer className="space-y-1 text-sm text-muted">
          <p>{result.disclaimer}</p>
          <p>{result.finviz_warning}</p>
          {!result.improved && <p>Only stocks with complete Finviz data are searched.</p>}
        </footer>
      )}
    </>
  )
}
