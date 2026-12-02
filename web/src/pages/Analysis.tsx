import { type FormEvent, useState } from 'react'

import { api } from '../api'
import {
  Button,
  CriteriaTable,
  Field,
  inputClass,
  JobProgress,
  Message,
  PageHeader,
  Panel,
  PlanDetails,
  RuleLegend,
  RuleMatrix,
  VerdictBadge,
  WatchButton,
} from '../components'
import { fmt, rowClick } from '../format'
import { PlusResults } from '../PlusResults'
import { entryModeLabels, growthBasisLabels, profileLabels } from '../strategy'
import { MethodSelects, StrategySelect } from '../StrategySelect'
import type { AnalyzeOut, Profile, RunMethodOverrides, RunMethods, Strategies, TickerAnalysis } from '../types'

function fundamentalRules(r: TickerAnalysis) {
  return [...r.fundamental, ...(r.earnings ? [r.earnings] : [])]
}

function Detail({ r, onApiError }: { r: TickerAnalysis; onApiError: (e: unknown) => void }) {
  return (
    <div className="border-t border-line bg-canvas/40 px-6 py-6">
      <div className="mb-6 flex flex-wrap items-center gap-4">
        <h3 className="font-heading text-xl font-bold">{r.ticker}</h3>
        <VerdictBadge verdict={r.verdict} />
        <span className="text-sm text-muted">
          Prices as of {r.data_date ?? 'N/D'}, fundamentals as of {r.fundamentals_date ?? 'N/D'}
        </span>
        <span className="ml-auto">
          <WatchButton ticker={r.ticker} onApiError={onApiError} />
        </span>
      </div>
      {r.error ? (
        <Message kind="error">Data error: {r.error}</Message>
      ) : (
        <div className="grid gap-8 xl:grid-cols-[1fr_360px]">
          <div className="flex min-w-0 flex-col gap-8">
            {r.reasons.length > 0 && (
              <div>
                <h3 className="mb-2 font-semibold text-muted">
                  {r.verdict === 'BUY*' ? 'BUY* (incomplete data): N/D allowed' : 'Why not BUY'}
                </h3>
                <ul className="list-disc space-y-1 pl-5">
                  {r.reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </div>
            )}
            <CriteriaTable title="Fundamental" items={fundamentalRules(r)} quality={r.quality} />
            <CriteriaTable title="Technical" items={r.technical} />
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
  run,
  onRun,
  onApiError,
}: {
  initialTickers: string // '#analysis/ABCD,EFGH' from the Screener: filled in, not run
  initialProfile?: Profile
  initialMethods?: RunMethods
  strategies: Strategies | null
  run: AnalyzeOut | null
  onRun: (run: AnalyzeOut) => void
  onApiError: (e: unknown) => void
}) {
  const [tickers, setTickers] = useState(initialTickers.split(',').join(' '))
  const [finvizUrl, setFinvizUrl] = useState('')
  const [allowMissing, setAllowMissing] = useState(false)
  const [selected, setSelected] = useState<Profile | undefined>(initialProfile)
  const [methodOverrides, setMethodOverrides] = useState<RunMethodOverrides>(initialMethods ?? {})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const profile = selected ?? strategies?.default_profile ?? 'current'
  const methods = { ...strategies?.default_methods, ...methodOverrides }
  const defaultReady = selected !== undefined || strategies !== null

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const list = tickers.split(/[\s,;]+/).filter(Boolean)
      onRun(await api.analyze(
        list, finvizUrl.trim() || null, profile === 'current' && allowMissing, profile,
        profile === 'current' ? methods : undefined,
      ))
      setOpen(null)
    } catch (err) {
      setError((err as Error).message)
      onApiError(err)
    } finally {
      setBusy(false)
    }
  }

  const entryLabel = run?.profile === 'baseline_course' ? 'Ref. entry' : 'Entry'
  const cols = ['Ticker', 'Verdict', 'Rules', entryLabel, 'Stop', 'Target', 'Shares']
  return (
    <>
      <PageHeader title="Analysis" aside={run && (
        <>
          <div>Data as of {run.improved?.as_of ?? run.data_date}</div>
          {run.methods && <div>{entryModeLabels[run.methods.entry_mode]} · {growthBasisLabels[run.methods.growth_basis]}</div>}
        </>
      )}>
        Checks US tickers against the selected strategy and builds a trade plan when data is available.
      </PageHeader>

      <Panel>
        <form onSubmit={submit} className="flex flex-col gap-6">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Tickers" hint="Separate with spaces or commas">
              <input className={inputClass} placeholder="HZO NIO" value={tickers}
                onChange={(e) => setTickers(e.target.value)} />
            </Field>
            <Field label="Finviz screener URL" hint="Optional: copy it from Finviz after setting the filters">
              <input className={inputClass} placeholder="https://finviz.com/screener.ashx?..." value={finvizUrl}
                onChange={(e) => setFinvizUrl(e.target.value)} />
            </Field>
          </div>
          <div className="grid items-start gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <StrategySelect profile={profile} onChange={setSelected} settings={strategies} busy={busy} />
            {profile === 'current' && (
              <MethodSelects methods={methods} busy={busy}
                onChange={(change) => setMethodOverrides((previous) => ({ ...previous, ...change }))} />
            )}
          </div>
          {profile === 'current' && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4 accent-teal" checked={allowMissing}
                onChange={(e) => setAllowMissing(e.target.checked)} />
              Missing fundamental data (N/D) does not block: verdict BUY* (incomplete data)
            </label>
          )}
          <Button type="submit" className="self-start" disabled={busy || !defaultReady || (!tickers.trim() && !finvizUrl.trim())}>
            {busy ? 'Analyzing…' : 'Analyze'}
          </Button>
        </form>
        <JobProgress job="analyze" busy={busy} />
        {error && <Message kind="error">{error}</Message>}
      </Panel>

      {run?.improved && <PlusResults run={run.improved} onApiError={onApiError} />}
      {run && !run.improved && (
        <Panel title={`${profileLabels[run.profile ?? 'current']} · ${run.results.length} tickers analyzed`} aside={<RuleLegend />}>
          <div className="-m-4 overflow-x-auto sm:-m-6">
            <table className="w-full min-w-[720px] text-left">
              <thead className="text-sm text-muted">
                <tr className="border-b border-line">
                  {cols.map((h, i) => (
                    <th key={h} className={`px-6 py-3 font-normal ${i >= 3 ? 'text-right' : ''}`}>
                      {h === 'Rules' ? (
                        <span title="Fundamental rules followed by technical rules">Rules</span>
                      ) : (
                        h
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              {run.results.map((r) => {
                const isOpen = open === r.ticker
                return (
                  <tbody key={r.ticker} className="border-b border-line last:border-0">
                    <tr onClick={rowClick(() => setOpen(isOpen ? null : r.ticker))}
                      className={`cursor-pointer ${isOpen ? 'bg-well' : 'hover:bg-well/60'}`}>
                      <td className="px-6 py-3">
                        <button
                          type="button"
                          className="flex items-center gap-2 font-semibold text-teal-tint hover:text-text"
                          onClick={() => setOpen(isOpen ? null : r.ticker)}
                          aria-expanded={isOpen}
                        >
                          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"
                            className={`transition-transform ${isOpen ? 'rotate-90' : ''}`}>
                            <path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.5" />
                          </svg>
                          {r.ticker}
                        </button>
                      </td>
                      <td className="px-6 py-3">
                        <VerdictBadge verdict={r.verdict} />
                      </td>
                      <td className="px-6 py-3">
                        {r.error ? (
                          <span className="text-sm text-fail">Data error</span>
                        ) : (
                          <RuleMatrix fundamental={fundamentalRules(r)} technical={r.technical} />
                        )}
                      </td>
                      <td className="px-6 py-3 text-right">
                        {fmt(r.plan?.entry)}
                        {r.plan?.setup_date && (
                          <time className="block text-sm whitespace-nowrap text-muted" dateTime={r.plan.setup_date}>
                            {r.plan.setup_date}
                          </time>
                        )}
                      </td>
                      <td className="px-6 py-3 text-right">{fmt(r.plan?.stop)}</td>
                      <td className="px-6 py-3 text-right">{fmt(r.plan?.target)}</td>
                      <td className="px-6 py-3 text-right">{r.plan?.shares ?? 'N/D'}</td>
                    </tr>
                    {isOpen && (
                      <tr>
                        <td colSpan={cols.length} className="p-0">
                          <Detail r={r} onApiError={onApiError} />
                        </td>
                      </tr>
                    )}
                  </tbody>
                )
              })}
            </table>
          </div>
        </Panel>
      )}

      {run && (
        <footer className="space-y-1 text-sm text-muted">
          <p>{run.disclaimer} Recheck entry and stop on the live price before trading.</p>
          {run.sources.map((s) => (
            <p key={s}>Source: {s}</p>
          ))}
          <p>{run.finviz_warning}</p>
        </footer>
      )}
    </>
  )
}
