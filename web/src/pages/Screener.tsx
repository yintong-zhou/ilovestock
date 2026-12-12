import { type FormEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api } from '../api'
import { Button, ColumnCaption, Field, InfoTip, inputClass, JobProgress, Message, PageHeader, Panel, TableViewport } from '../components'
import { download, pct, points, rowClick } from '../format'
import { PlusResults } from '../PlusResults'
import { analysisHash, growthBasisLabels, profileLabels } from '../strategy'
import { MethodSelects, StrategySelect } from '../StrategySelect'
import type { PlusSample, Profile, RunMethodOverrides, ScreenHit, ScreenOut, Strategies } from '../types'
import type { Run } from '../useRun'

const MAX_RESULTS = 50 // the list goes to Analysis, which takes at most 50 tickers
const MAX_PER_BAND = 100 // iGrowth+ sample, same limit as strategies.toml

function Note({ hit, n }: { hit: ScreenHit; n: number }) {
  const { t } = useTranslation()
  const q = hit.quality
  const rank = (r: number | null) => r === null ? 'N/D' : `#${t('screener.rank', { rank: r, n })}`
  return (
    <div className="space-y-1 border-t border-line bg-canvas/40 p-3 text-sm text-muted sm:p-4">
      <p>
        {t('screener.roicLine', { roic: pct(q.roic_pct), rank: rank(hit.roic_rank) })}
      </p>
      <p>
        {t('screener.marginLine', { from: pct(q.margin_year_ago_pct), to: pct(q.margin_pct), change: points(q.margin_change_pt), rank: rank(hit.margin_rank) })}
      </p>
      <p>{t('screener.scoreLine', { n })}</p>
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
  const { t } = useTranslation()
  const [max, setMax] = useState(20)
  const [includeLarge, setIncludeLarge] = useState(false)
  const [selected, setSelected] = useState<Profile>()
  const [methodOverrides, setMethodOverrides] = useState<RunMethodOverrides>({})
  const [sampleOverrides, setSampleOverrides] = useState<Partial<PlusSample>>({})
  const [open, setOpen] = useState<string | null>(null)
  const { result, error, id, stopped, stopping, start, stop } = job
  const busy = id !== null
  const profile = selected ?? strategies?.default_profile ?? 'current'
  const methods = { ...strategies?.default_methods, ...methodOverrides }
  const sample = { ...strategies?.plus_sample, ...sampleOverrides }
  const perBand = sample.sample_per_band
  const valid = Number.isInteger(max) && max >= 1 && max <= MAX_RESULTS && (profile !== 'improved'
    || perBand === undefined || (Number.isInteger(perBand) && perBand >= 1 && perBand <= MAX_PER_BAND))
  const defaultReady = selected !== undefined || strategies !== null
  const tickers = result?.improved?.shortlist ?? result?.hits.map((h) => h.ticker) ?? []

  function submit(e: FormEvent) {
    e.preventDefault()
    setOpen(null)
    void start((runId) => api.screen(
      max, profile === 'current' && includeLarge, profile,
      profile === 'current' ? methods : undefined, profile === 'improved' ? sample : undefined, runId,
    ))
  }

  // English names key the info popovers; the visible header is translated.
  const cols = [['#', '#'], ['Ticker', t('common.ticker')], ['Market cap', t('screener.colCap')], ['ROIC', 'ROIC'],
    ['Op. margin Δ (1y)', t('screener.colMargin')], ['Quality score', t('screener.colScore')]]
  return (
    <>
      <PageHeader title={t('nav.screener')} aside={result && t('screener.screenedOn', { date: result.screened_on })}>
        {t('screener.subtitle')}
      </PageHeader>

      <Panel>
        <form onSubmit={submit} className="flex flex-col gap-6">
          <div className="form-grid strategy-fields">
            <StrategySelect profile={profile} onChange={setSelected} settings={strategies} busy={busy} />
            {profile === 'current' && (
              <MethodSelects methods={methods} busy={busy} screening
                onChange={(change) => setMethodOverrides((previous) => ({ ...previous, ...change }))} />
            )}
            {profile === 'improved' && (
              <Field label={t('screener.perBand')} hint={t('screener.perBandHint', { max: MAX_PER_BAND })}>
                <input
                  type="number"
                  min={1}
                  max={MAX_PER_BAND}
                  className={inputClass}
                  disabled={busy}
                  value={perBand === undefined || Number.isNaN(perBand) ? '' : perBand}
                  onChange={(e) => setSampleOverrides((previous) => ({ ...previous, sample_per_band: e.target.valueAsNumber }))}
                />
              </Field>
            )}
          </div>
          {profile === 'improved' && (
            <label className="flex items-start gap-2 text-sm leading-5">
              <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-teal" disabled={busy}
                checked={sample.sample_prefilter ?? false}
                onChange={(e) => setSampleOverrides((previous) => ({ ...previous, sample_prefilter: e.target.checked }))} />
              {t('screener.prefilter')}
            </label>
          )}
          {profile === 'current' && (
            <label className="flex items-start gap-2 text-sm leading-5">
              <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-teal" checked={includeLarge}
                onChange={(e) => setIncludeLarge(e.target.checked)} />
              {t('screener.includeLarge')}
            </label>
          )}
          <div className="form-grid grid-cols-[8rem_auto] justify-start">
            <Field label={t('screener.maxResults')} hint={t('screener.maxHint', { max: MAX_RESULTS })}>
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
                {busy ? t('screener.searching') : t('screener.search')}
              </Button>
            </div>
          </div>
        </form>
        {busy && profile !== 'improved' && <Message kind="info">{t('screener.slowNote')}</Message>}
        <JobProgress key={id} job="screen" runId={id} stopping={stopping} onStop={stop} />
        {stopped && <Message kind="info">{t('screener.stopped')}</Message>}
        {error && <Message kind="error">{error}</Message>}
      </Panel>

      {result?.improved && <PlusResults run={result.improved} screening />}
      {result && !result.improved && (
        <Panel
          title={t('screener.passTitle', { passed: result.passed, except: result.include_large ? t('screener.exceptCap') : '', shown: result.hits.length })}
          aside={[
            profileLabels[result.profile ?? 'current'],
            result.methods && growthBasisLabels[result.methods.growth_basis],
            t('screener.candidates', { n: result.candidates }),
          ].filter(Boolean).join(' · ')}
        >
          {result.hits.length === 0 ? (
            <Message kind="info">{t('screener.noPass')}</Message>
          ) : (
            <TableViewport label={t('screener.tableLabel')}>
              <table role="table" className="reflow-table w-full text-left">
                <thead role="rowgroup" className="text-sm text-muted">
                  <tr role="row" className="border-b border-line">
                    {cols.map(([h, label], i) => (
                      <th key={h} role="columnheader" scope="col" className={`py-3 pr-4 font-normal last:pr-0 ${i >= 3 ? 'text-right' : ''}`}>
                        {label}<InfoTip name={h} />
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
                        <td role="cell" className="py-3 pr-4 text-muted"><ColumnCaption>{t('screener.colRank')}</ColumnCaption>{i + 1}</td>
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
                        <td role="cell" className="py-3 pr-4"><ColumnCaption>{t('screener.colCap')}</ColumnCaption>{h.market_cap ?? 'N/D'}</td>
                        <td role="cell" className="py-3 pr-4 text-right"><ColumnCaption>ROIC</ColumnCaption>{pct(h.quality.roic_pct)}</td>
                        <td role="cell" className="py-3 pr-4 text-right"><ColumnCaption>{t('screener.colMargin')}</ColumnCaption>{points(h.quality.margin_change_pt)}</td>
                        <td role="cell" className="py-3 text-right font-semibold"><ColumnCaption>{t('screener.colScore')}</ColumnCaption>{Math.round(h.score)}</td>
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
            {t('screener.skipped', { list: result.errors.join(', ') })}{' '}
            <a href="#logs" className="underline hover:text-text">{t('screener.logsLink')}</a>
          </Message>
        </div>
      )}

      {result && tickers.length > 0 && (
        <div className="mb-6 flex flex-wrap gap-3">
          <Button type="button" onClick={() => { window.location.hash = analysisHash(tickers, result.profile ?? 'current', result.methods) }}>
            {t('screener.analyzeThese', { n: tickers.length })}
          </Button>
          <Button type="button" variant="quiet" onClick={() => downloadWatchlist(result)}>
            {t('screener.saveWatchlist')}
          </Button>
        </div>
      )}

      {result && (
        <footer className="space-y-1 text-sm text-muted">
          <p>{result.disclaimer}</p>
          <p>{result.finviz_warning}</p>
          {!result.improved && <p>{t('screener.finvizOnly')}</p>}
        </footer>
      )}
    </>
  )
}
