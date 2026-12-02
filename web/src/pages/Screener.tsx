import { type FormEvent, useState } from 'react'

import { api } from '../api'
import { Button, Field, inputClass, JobProgress, Message, PageHeader, Panel } from '../components'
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
    <div className="space-y-1 border-t border-line bg-canvas/40 px-6 py-4 text-sm text-muted">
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
          <div className="grid items-start gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <StrategySelect profile={profile} onChange={setSelected} settings={strategies} busy={busy} />
            {profile === 'current' && (
              <MethodSelects methods={methods} busy={busy} screening
                onChange={(change) => setMethodOverrides((previous) => ({ ...previous, ...change }))} />
            )}
          </div>
          {profile === 'current' && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4 accent-teal" checked={includeLarge}
                onChange={(e) => setIncludeLarge(e.target.checked)} />
              Include large and giant caps: the Market cap rule is skipped, Analysis still fails them on it
            </label>
          )}
          <div className="flex flex-wrap items-start gap-4">
            <div className="w-32">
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
            </div>
            <Button type="submit" className="mt-7" disabled={busy || !valid || !defaultReady}>
              {busy ? 'Searching…' : 'Search'}
            </Button>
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
            <div className="-m-4 overflow-x-auto sm:-m-6">
              <table className="w-full min-w-[640px] text-left">
                <thead className="text-sm text-muted">
                  <tr className="border-b border-line">
                    {cols.map((h, i) => (
                      <th key={h} className={`px-6 py-3 font-normal ${i >= 3 ? 'text-right' : ''}`}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                {result.hits.map((h, i) => {
                  const isOpen = open === h.ticker
                  return (
                    <tbody key={h.ticker} className="border-b border-line last:border-0">
                      <tr onClick={rowClick(() => setOpen(isOpen ? null : h.ticker))}
                        className={`cursor-pointer ${isOpen ? 'bg-well' : 'hover:bg-well/60'}`}>
                        <td className="px-6 py-3 text-muted">{i + 1}</td>
                        <td className="px-6 py-3">
                          <button
                            type="button"
                            className="flex items-center gap-2 font-semibold text-teal-tint hover:text-text"
                            onClick={() => setOpen(isOpen ? null : h.ticker)}
                            aria-expanded={isOpen}
                          >
                            <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"
                              className={`transition-transform ${isOpen ? 'rotate-90' : ''}`}>
                              <path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.5" />
                            </svg>
                            {h.ticker}
                          </button>
                        </td>
                        <td className="px-6 py-3">{h.market_cap ?? 'N/D'}</td>
                        <td className="px-6 py-3 text-right">{pct(h.quality.roic_pct)}</td>
                        <td className="px-6 py-3 text-right">{points(h.quality.margin_change_pt)}</td>
                        <td className="px-6 py-3 text-right font-semibold">{Math.round(h.score)}</td>
                      </tr>
                      {isOpen && (
                        <tr>
                          <td colSpan={cols.length} className="p-0">
                            <Note hit={h} n={result.passed} />
                          </td>
                        </tr>
                      )}
                    </tbody>
                  )
                })}
              </table>
            </div>
          )}
        </Panel>
      )}

      {/* outside the panel: the table's negative margin would slide under it */}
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
