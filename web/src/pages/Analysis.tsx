import { type FormEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api } from '../api'
import { PriceChart } from '../charts/PriceChart'
import {
  Button,
  ColumnCaption,
  CriteriaTable,
  Field,
  InfoTip,
  inputClass,
  JobProgress,
  Message,
  PageHeader,
  Panel,
  PlanDetails,
  RecordPurchaseLink,
  RuleLegend,
  RuleMatrix,
  TableViewport,
  VerdictBadge,
  WatchButton,
} from '../components'
import { fmt, rowClick } from '../format'
import { PlusResults } from '../PlusResults'
import { entryModeLabels, growthBasisLabels, profileLabels } from '../strategy'
import { MethodSelects, StrategySelect } from '../StrategySelect'
import type { AnalyzeOut, Profile, RunMethodOverrides, Strategies, TickerAnalysis } from '../types'
import type { Run } from '../useRun'

function fundamentalRules(r: TickerAnalysis) {
  return [...r.fundamental, ...(r.earnings ? [r.earnings] : [])]
}

function Detail({ r, onApiError }: { r: TickerAnalysis; onApiError: (e: unknown) => void }) {
  const { t } = useTranslation()
  return (
    <div className="border-t border-line bg-canvas/40 p-3 sm:p-5">
      <div className="mb-6 flex flex-wrap items-center gap-4">
        <h3 className="font-heading text-xl font-bold">{r.ticker}</h3>
        <VerdictBadge verdict={r.verdict} />
        <span className="text-sm text-muted">
          {t('analysis.prices', { prices: r.data_date ?? 'N/D', fundamentals: r.fundamentals_date ?? 'N/D' })}
        </span>
        <span className="ml-auto flex flex-wrap items-center gap-2">
          <WatchButton ticker={r.ticker} onApiError={onApiError} />
          {!r.error && <RecordPurchaseLink ticker={r.ticker} />}
        </span>
      </div>
      {r.error ? (
        <Message kind="error">{t('analysis.dataError', { error: r.error })}</Message>
      ) : (
        <div className="grid gap-6 @min-[64rem]/panel:grid-cols-[minmax(0,1fr)_20rem]">
          <div className="flex min-w-0 flex-col gap-6">
            <PriceChart ticker={r.ticker} bars={r.bars}
              level={r.plan ? { label: t('analysis.entry'), price: r.plan.entry } : undefined} />
            {r.reasons.length > 0 && (
              <div>
                <h3 className="mb-2 font-semibold text-muted">
                  {r.verdict === 'BUY*' ? t('analysis.incomplete') : t('analysis.whyNot')}
                </h3>
                <ul className="list-disc space-y-1 pl-5">
                  {r.reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </div>
            )}
            <CriteriaTable title={t('analysis.fundamental')} items={fundamentalRules(r)} quality={r.quality} />
            <CriteriaTable title={t('analysis.technical')} items={r.technical} />
          </div>
          {r.plan && <PlanDetails plan={r.plan} />}
        </div>
      )}
    </div>
  )
}

export default function Analysis({
  initialTickers,
  initialProfile,
  initialMethods,
  strategies,
  job,
  onApiError,
}: {
  initialTickers: string // '#analysis/ABCD,EFGH' from the Screener: filled in, not run
  initialProfile?: Profile
  initialMethods?: RunMethodOverrides
  strategies: Strategies | null
  job: Run<AnalyzeOut>
  onApiError: (e: unknown) => void
}) {
  const { t } = useTranslation()
  const [tickers, setTickers] = useState(initialTickers.split(',').join(' '))
  const [finvizUrl, setFinvizUrl] = useState('')
  const [allowMissing, setAllowMissing] = useState(false)
  const [selected, setSelected] = useState<Profile | undefined>(initialProfile)
  const [methodOverrides, setMethodOverrides] = useState<RunMethodOverrides>(initialMethods ?? {})
  const [open, setOpen] = useState<string | null>(null)
  const { result: run, error, id, stopped, stopping, start, stop } = job
  const busy = id !== null
  const profile = selected ?? strategies?.default_profile ?? 'current'
  const methods = { ...strategies?.default_methods, ...methodOverrides }
  const defaultReady = selected !== undefined || strategies !== null

  function submit(e: FormEvent) {
    e.preventDefault()
    const list = tickers.split(/[\s,;]+/).filter(Boolean)
    setOpen(null)
    void start((runId) => api.analyze(
      list, finvizUrl.trim() || null, profile === 'current' && allowMissing, profile,
      profile === 'current' ? methods : undefined, runId,
    ))
  }

  // English names key the info popovers; the visible header is translated.
  const cols = [['Ticker', t('common.ticker')], ['Verdict', t('analysis.colVerdict')], ['Rules', t('analysis.colRules')],
    ['Entry', t('analysis.entry')], ['Stop', t('analysis.colStop')], ['Target', t('analysis.colTarget')], ['Shares', t('analysis.colShares')]]
  return (
    <>
      <PageHeader title={t('nav.analysis')} aside={run && (
        <>
          <div>{t('analysis.dataAsOf', { date: run.improved?.as_of ?? run.data_date })}</div>
          {run.methods && <div>{entryModeLabels[run.methods.entry_mode]} · {growthBasisLabels[run.methods.growth_basis]}</div>}
        </>
      )}>
        {t('analysis.subtitle')}
      </PageHeader>

      <Panel>
        <form onSubmit={submit} className="flex flex-col gap-6">
          <div className="form-grid @min-[28rem]/panel:grid-cols-2">
            <Field label={t('analysis.tickers')} hint={t('analysis.tickersHint')}>
              <input className={inputClass} placeholder="HZO NIO" value={tickers}
                onChange={(e) => setTickers(e.target.value)} />
            </Field>
            <Field label={t('analysis.finvizUrl')} hint={t('analysis.finvizHint')}>
              <input className={inputClass} placeholder="https://finviz.com/screener.ashx?..." value={finvizUrl}
                onChange={(e) => setFinvizUrl(e.target.value)} />
            </Field>
          </div>
          <div className="form-grid strategy-fields">
            <StrategySelect profile={profile} onChange={setSelected} settings={strategies} busy={busy} />
            {profile === 'current' && (
              <MethodSelects methods={methods} busy={busy}
                onChange={(change) => setMethodOverrides((previous) => ({ ...previous, ...change }))} />
            )}
          </div>
          {profile === 'current' && (
            <label className="flex items-start gap-2 text-sm leading-5">
              <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-teal" checked={allowMissing}
                onChange={(e) => setAllowMissing(e.target.checked)} />
              {t('analysis.allowMissing')}
            </label>
          )}
          <Button type="submit" className="touch-action self-start" disabled={busy || !defaultReady || (!tickers.trim() && !finvizUrl.trim())}>
            {busy ? t('analysis.analyzing') : t('analysis.analyze')}
          </Button>
        </form>
        <JobProgress key={id} job="analyze" runId={id} stopping={stopping} onStop={stop} />
        {stopped && <Message kind="info">{t('analysis.stopped')}</Message>}
        {error && <Message kind="error">{error}</Message>}
      </Panel>

      {run?.improved && <PlusResults run={run.improved} onApiError={onApiError} />}
      {run && !run.improved && (
        <Panel title={t('analysis.title', { strategy: profileLabels[run.profile ?? 'current'], n: run.results.length })} aside={<RuleLegend />}>
          <TableViewport label={t('analysis.tableLabel')}>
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
              {run.results.map((r) => {
                const isOpen = open === r.ticker
                return (
                  <tbody key={r.ticker} role="rowgroup" className="border-b border-line last:border-0">
                    <tr role="row" onClick={rowClick(() => setOpen(isOpen ? null : r.ticker))}
                      className={`cursor-pointer ${isOpen ? 'bg-well' : 'hover:bg-well/60'}`}>
                      <th role="rowheader" scope="row" className="py-3 pr-4">
                        <button
                          type="button"
                          className="touch-action flex items-center gap-2 font-semibold text-teal-tint hover:text-text"
                          onClick={() => setOpen(isOpen ? null : r.ticker)}
                          aria-expanded={isOpen}
                        >
                          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"
                            className={`transition-transform ${isOpen ? 'rotate-90' : ''}`}>
                            <path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.5" />
                          </svg>
                          {r.ticker}
                        </button>
                      </th>
                      <td role="cell" className="py-3 pr-4">
                        <VerdictBadge verdict={r.verdict} />
                      </td>
                      <td role="cell" data-full className="py-3 pr-4">
                        <ColumnCaption>{t('analysis.colRules')}</ColumnCaption>
                        {r.error ? (
                          <span className="text-sm text-fail">{t('analysis.noData')}</span>
                        ) : (
                          <RuleMatrix fundamental={fundamentalRules(r)} technical={r.technical} />
                        )}
                      </td>
                      <td role="cell" className="py-3 pr-4 text-right">
                        <ColumnCaption>{t('analysis.entry')}</ColumnCaption>
                        {fmt(r.plan?.entry)}
                        {r.plan?.setup_date && (
                          <time className="block text-sm whitespace-nowrap text-muted" dateTime={r.plan.setup_date}>
                            {r.plan.setup_date}
                          </time>
                        )}
                      </td>
                      <td role="cell" className="py-3 pr-4 text-right"><ColumnCaption>{t('analysis.colStop')}</ColumnCaption>{fmt(r.plan?.stop)}</td>
                      <td role="cell" className="py-3 pr-4 text-right"><ColumnCaption>{t('analysis.colTarget')}</ColumnCaption>{fmt(r.plan?.target)}</td>
                      <td role="cell" className="py-3 text-right"><ColumnCaption>{t('analysis.colShares')}</ColumnCaption>{r.plan?.shares ?? 'N/D'}</td>
                    </tr>
                    {isOpen && (
                      <tr role="row" className="reflow-detail">
                        <td role="cell" colSpan={cols.length} data-full className="p-0">
                          <Detail r={r} onApiError={onApiError} />
                        </td>
                      </tr>
                    )}
                  </tbody>
                )
              })}
            </table>
          </TableViewport>
        </Panel>
      )}

      {run && (
        <footer className="space-y-1 text-sm text-muted">
          <p>{t('analysis.footer', { disclaimer: run.disclaimer })}</p>
          {run.sources.map((s) => (
            <p key={s}>{t('analysis.source', { source: s })}</p>
          ))}
          {run.finviz_warning && <p>{run.finviz_warning}</p>}
        </footer>
      )}
    </>
  )
}
