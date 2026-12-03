import { motion, useReducedMotion } from 'motion/react'
import { useState } from 'react'

import { computeSparklineDomain, computeSparklinePoints } from './charts/bklitSparkline'
import { ColumnCaption, Message, Panel, RecordPurchaseLink, TableViewport, WatchButton } from './components'
import { fmt, pct } from './format'
import type { PlusResult, PlusRun, Scorecard, Timing } from './types'

const ruleNames: Record<string, string> = {
  'G-01': 'Revenue growth',
  'G-02': 'EPS growth',
  'G-03': 'Growth acceleration',
  'G-04': 'Estimate revisions',
  'G-05': 'Earnings surprise',
  'Q-01': 'Return on capital',
  'Q-02': 'Gross margin',
  'Q-03': 'Operating margin',
  'Q-04': 'Cash conversion',
  'Q-05': 'Free cash flow',
  'Q-06': 'Share dilution',
  'Q-07': 'Insider ownership or purchases',
  'V-01': 'Valuation rank',
  'V-02': 'Forward PEG',
  'V-03': 'Rule of 40',
  'V-04': 'Growth implied by price',
  'M-01': 'Relative strength rank',
  'M-02': 'Price trend',
  'M-03': 'Near yearly high',
  'M-04': 'Institutional ownership and purchases',
  'M-05': 'Sector strength',
  'M-06': 'Post-earnings price and volume',
  'T-01': 'Market regime',
  'T-02': 'Price trend',
  'T-03': 'Relative strength line',
  'T-04': 'Position against the pivot',
  'T-05': 'Volume confirmation',
  'T-06': 'Earnings window',
}

const phaseNotes: Record<string, string> = {
  ENTRY: 'A setup triggered at the last close.',
  EXPIRED: 'A setup triggered, but the next opening has already passed.',
  BLOCKED: 'A setup triggered, but an entry rule blocks it. See the entry status.',
  WATCH: 'Price is near the pivot. Wait for a breakout on volume.',
  EXTENDED: 'Price is too far above the pivot. Wait for a pullback or a new base.',
  EARLY: 'Price is well below the pivot. The setup is still forming.',
  WAIT_EARNINGS: 'Earnings are due soon. Wait for the release.',
  AVOID: 'The market regime or the 200-day trend is against an entry.',
  MISSING_DATA: 'Some inputs are unavailable, so the moment cannot be judged.',
}

function phaseColor(phase: string) {
  if (phase === 'ENTRY') return 'text-pass'
  if (phase === 'AVOID' || phase === 'EXTENDED') return 'text-fail'
  return 'text-nd'
}

function label(value: string) {
  return value.toLowerCase().replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase())
}

function statusColor(status: string) {
  if (status === 'PASS' || status === 'PRIMARY') return 'text-pass'
  if (status === 'FAIL' || status === 'REJECT') return 'text-fail'
  if (status === 'NOT_APPLICABLE') return 'text-muted'
  return 'text-nd'
}

function metric(value: string | number | boolean | null) {
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value !== 'number') return value ?? 'N/D'
  return value.toLocaleString('en-US', { maximumFractionDigits: 4 })
}

function SetupChart({ result }: { result: PlusResult }) {
  const reduceMotion = useReducedMotion()
  const { ticker, bars, base, signal } = result
  const pivot = signal?.pivot ?? base?.pivot
  const baseStart = signal?.base_start ?? base?.start
  const baseEnd = signal?.base_end ?? base?.end
  const baseType = signal?.base_type ?? base?.type

  if (bars.length < 2) return null
  const width = 640
  const height = 160
  const pad = 12
  const closes = bars.map(({ close }) => close)
  const domain = computeSparklineDomain(pivot === undefined ? closes : [...closes, pivot])
  const { points, yOf } = computeSparklinePoints(closes, width, height, pad, domain)
  const start = baseStart ? bars.findIndex(({ date }) => date >= baseStart) : -1
  const after = baseEnd ? bars.findIndex(({ date }) => date > baseEnd) : -1
  const stop = after === -1 ? bars.length - 1 : after - 1
  const hasBase = Boolean(baseEnd) && start >= 0 && stop > start
  const [min, max] = domain
  const ticks = [max, (min + max) / 2, min]
  const first = bars[0]
  const last = bars[bars.length - 1]

  return (
    <figure>
      <div className="grid h-36 grid-cols-[minmax(0,1fr)_auto] rounded-sm border border-line bg-well @min-[28rem]/panel:h-40" role="img"
        aria-label={`${ticker} daily closing prices in US dollars. The caption lists the plotted dates and levels.`}>
        <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" className="block size-full" aria-hidden="true">
          {hasBase && (
            <rect x={points[start].x} y={pad} width={points[stop].x - points[start].x} height={height - 2 * pad}
              className="fill-navy/70" />
          )}
          {ticks.map((tick) => (
            <line key={tick} x1={pad} x2={width - pad} y1={yOf(tick)} y2={yOf(tick)}
              className="stroke-line" vectorEffect="non-scaling-stroke" />
          ))}
          {pivot !== undefined && (
            <line x1={pad} x2={width - pad} y1={yOf(pivot)} y2={yOf(pivot)}
              className="stroke-nd" strokeDasharray="5 5" vectorEffect="non-scaling-stroke" />
          )}
          <motion.polyline points={points.map(({ x, y }) => `${x},${y}`).join(' ')}
            className="fill-none stroke-teal-tint" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"
            vectorEffect="non-scaling-stroke" initial={reduceMotion ? false : { pathLength: 0 }}
            animate={{ pathLength: 1 }} transition={{ duration: reduceMotion ? 0 : 0.4 }} />
        </svg>
        <div className="flex flex-col justify-between py-1 pr-3 text-right text-xs text-muted" aria-hidden="true">
          {ticks.map((tick) => <span key={tick}>${fmt(tick)}</span>)}
        </div>
      </div>
      <figcaption className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
        <span>Close ${fmt(first.close)} on {first.date} to ${fmt(last.close)} on {last.date}</span>
        {pivot !== undefined && <span>Dashed pivot ${fmt(pivot)}</span>}
        {hasBase && (
          <span>Shaded type {baseType} base from {baseStart} to {baseEnd}</span>
        )}
      </figcaption>
    </figure>
  )
}

function ScoreDetails({ card }: { card: Scorecard }) {
  return (
    <div className="min-w-0 space-y-2">
      <h3 className="font-semibold">Scorecard</h3>
      <dl className="flex flex-wrap gap-x-4 gap-y-1.5 text-sm">
        {Object.entries(card.blocks).map(([block, points]) => (
          <div key={block} className="flex items-baseline gap-1.5">
            <dt className="text-muted">{label(block)}</dt>
            <dd className="font-semibold whitespace-nowrap">{points} pts</dd>
          </div>
        ))}
        <div className="flex items-baseline gap-1.5">
          <dt className="text-muted">Missing points</dt>
          <dd className="font-semibold whitespace-nowrap">{card.missing_points} pts</dd>
        </div>
        <div className="flex items-baseline gap-1.5">
          <dt className="text-muted">Criteria evaluated</dt>
          <dd className="font-semibold whitespace-nowrap">{card.criteria.reduce((sum, c) => sum + c.max, 0)} of 100 pts</dd>
        </div>
      </dl>
      <CriteriaTable label="Scorecard criteria" criteria={card.criteria} />
    </div>
  )
}

function TimingDetails({ timing }: { timing: Timing }) {
  return (
    <div className="min-w-0 space-y-2">
      <h3 className="font-semibold">
        Entry timing: <span className={phaseColor(timing.phase)}>{label(timing.phase)}</span>{' '}
        <span className="font-normal text-muted">· {fmt(timing.score, 1)}/100 · missing {timing.missing_points} pts</span>
      </h3>
      <p className="text-sm text-muted">{phaseNotes[timing.phase] ?? ''} Informational: it does not change the candidate decision.</p>
      <CriteriaTable label="Entry timing criteria" criteria={timing.criteria} />
    </div>
  )
}

function CriteriaTable({ label: caption, criteria }: { label: string; criteria: Scorecard['criteria'] }) {
  return (
      <TableViewport label={caption}>
        <table role="table" className="reflow-table scorecard-table w-full text-left text-sm">
          <thead role="rowgroup" className="border-b border-line text-muted">
            <tr role="row">
              <th role="columnheader" scope="col" className="w-1/3 py-1.5 pr-3 font-normal">Criterion</th>
              <th role="columnheader" scope="col" className="w-28 py-1.5 pr-3 font-normal">Status</th>
              <th role="columnheader" scope="col" className="w-12 py-1.5 text-right font-normal">Points</th>
              <th role="columnheader" scope="col" className="py-1.5 pl-3 font-normal">Values</th>
            </tr>
          </thead>
          <tbody role="rowgroup">
            {criteria.map((criterion) => (
              <tr key={criterion.id} role="row" className="border-b border-line last:border-0">
                <th role="rowheader" scope="row" className="py-1.5 pr-3 align-top font-semibold wrap-anywhere">
                  {ruleNames[criterion.id] ?? criterion.id}{' '}
                  <span className="font-normal whitespace-nowrap text-muted">{criterion.id}</span>
                </th>
                <td role="cell" className={`scorecard-status py-1.5 pr-3 align-top wrap-anywhere ${statusColor(criterion.status)}`}>{label(criterion.status)}</td>
                <td role="cell" className="scorecard-points py-1.5 text-right align-top whitespace-nowrap tabular-nums">{criterion.points}/{criterion.max}</td>
                <td role="cell" data-full className="py-1.5 pl-3 align-top wrap-anywhere text-muted">
                  <div className="flex flex-wrap gap-x-3 gap-y-0.5">
                    {Object.entries(criterion.values).map(([key, value]) => (
                      <span key={key} className="min-w-0">
                        {label(key)} <span className="text-secondary tabular-nums">{metric(value)}</span>
                      </span>
                    ))}
                  </div>
                  {criterion.reason && <p>{criterion.reason}</p>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableViewport>
  )
}

function ResultDetail({ result, onApiError }: { result: PlusResult; onApiError?: (error: unknown) => void }) {
  const { base, signal, sizing, snapshot_observed_at: observed, sec_dilution: dilution } = result
  const classification = [result.sector, result.industry].filter(Boolean).join(' · ')
  const approximate = dilution?.share_precision ? '≈' : ''
  const openPassed = result.entry_reasons.includes('SIGNAL_OPEN_ALREADY_PASSED')
  const failed = [...result.universe, ...result.knockouts]
    .filter(({ status }) => status !== 'PASS' && status !== 'NOT_APPLICABLE')
  return (
    <div className="grid gap-3 border-t border-line bg-canvas/40 p-3 @min-[44rem]/panel:gap-4 @min-[44rem]/panel:p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="font-heading text-lg font-bold">{result.ticker}</h3>
          {classification && <p className="text-sm text-muted">{classification}</p>}
          <p className="text-sm text-muted">
            {observed ? (
              <>Company snapshot observed <time dateTime={observed}>
                {new Date(observed).toLocaleString('en-US', {
                  timeZone: 'America/New_York', year: 'numeric', month: 'short',
                  day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
                })}
              </time></>
            ) : 'Company snapshot observation time unavailable.'}
          </p>
        </div>
        {onApiError && (
          <div className="flex flex-wrap items-center gap-2">
            <WatchButton ticker={result.ticker} onApiError={onApiError} />
            {!result.error && <RecordPurchaseLink ticker={result.ticker} />}
          </div>
        )}
      </div>
      {result.error && <Message kind="error">{result.error}</Message>}
      {dilution && (
        <p className="text-sm text-muted">
          KO-03 found {approximate}{metric(dilution.shares)} diluted shares for {dilution.period_end}.{' '}
          {dilution.year_ago_shares !== null ? (
            <>
              The year-ago quarter had {approximate}{metric(dilution.year_ago_shares)}
              {dilution.year_ago_period_end && ` as of ${dilution.year_ago_period_end}`}.
            </>
          ) : 'Comparable year-ago quarter unavailable.'}{' '}
          <a className="text-teal-tint underline" href={dilution.filing_url} target="_blank" rel="noreferrer">
            SEC EDGAR filing
          </a>
        </p>
      )}
      {failed.length > 0 && (
        <div>
          <h3 className="mb-1 font-semibold">Exclusion checks</h3>
          <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
            {failed.map(({ code, status, reason, value }) => (
              <li key={code}>
                <strong className={statusColor(status)}>{code}</strong>{' '}
                {reason}{value !== null && ` (${metric(value)})`}
              </li>
            ))}
          </ul>
        </div>
      )}
      {result.entry_reasons.length > 0 && (
        <div>
          <h3 className="mb-1 font-semibold">Entry checks</h3>
          <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
            {result.entry_reasons.map((reason) => (
              <li key={reason}>
                {reason === 'SIGNAL_OPEN_ALREADY_PASSED' ? 'The scheduled opening has passed. This setup has expired.' : reason}
              </li>
            ))}
          </ul>
        </div>
      )}
      {signal && (
        <div>
          <h3 className="mb-1 font-semibold">{label(signal.kind)} on {signal.signal_date}</h3>
          <p className="text-sm text-muted">
            {label(signal.pivot_source)} pivot ${fmt(signal.pivot)}. Reference low ${fmt(signal.reference_low)}.
            {signal.base_type !== null && ` Base type ${signal.base_type}.`}
          </p>
        </div>
      )}
      {base && !signal?.base_start && (result.bars.length < 2 || signal) && (
        <p className="text-sm text-muted">Type {base.type} base. Detected pivot ${fmt(base.pivot)}.</p>
      )}
      {sizing && (
        <div>
          <h3 className="mb-1 font-semibold">{openPassed ? 'Historical sizing reference' : 'Indicative size for the next open'}</h3>
          {!openPassed && (
            <p className="mb-2 text-sm text-muted">Opening price pending. Size is indicative at the reference price.</p>
          )}
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 @min-[32rem]/panel:grid-cols-3">
            {[
              ['Reference entry (USD)', fmt(sizing.entry)],
              ['Max entry at open (USD)', fmt(sizing.max_entry)],
              ['Stop (USD)', fmt(sizing.stop)],
              ['Risk per share (USD)', fmt(sizing.risk_per_share)],
              ['Shares', fmt(sizing.shares, 0)],
              ['Binding limit', sizing.binding_constraint ? label(sizing.binding_constraint) : 'N/D'],
              ['Position value (EUR)', fmt(sizing.value_eur)],
              ['Position risk (EUR)', fmt(sizing.risk_eur)],
            ].map(([name, value]) => (
              <div key={name}>
                <dt className="text-sm text-muted">{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {sizing.reason && <p className="mt-2 text-sm text-nd">{label(sizing.reason)}</p>}
          <p className="mt-2 text-sm text-muted">Portfolio checks require actual positions and available cash.</p>
        </div>
      )}
      <SetupChart result={result} />
      {result.timing && <TimingDetails timing={result.timing} />}
      {result.scorecard && <ScoreDetails card={result.scorecard} />}
    </div>
  )
}

function ResultList({ results, showRanks = true, onApiError }: {
  results: PlusResult[]
  showRanks?: boolean
  onApiError?: (error: unknown) => void
}) {
  const [open, setOpen] = useState<string | null>(null)
  return (
    <TableViewport label="iGrowth+ results">
      <table role="table" className="reflow-table w-full text-left">
        <thead role="rowgroup" className="border-b border-line text-sm text-muted">
          <tr role="row">
            <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">Ticker</th>
            <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">Tier</th>
            <th role="columnheader" scope="col" className="py-2 pr-4 text-right font-normal">Score</th>
            {showRanks && <th role="columnheader" scope="col" className="py-2 pr-4 text-right font-normal">RS percentile</th>}
            <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">Signal</th>
            <th role="columnheader" scope="col" className="py-2 font-normal">Timing</th>
          </tr>
        </thead>
        {results.map((r) => {
          const expanded = open === r.ticker
          const tier = r.scorecard?.tier
          return (
            <tbody key={r.ticker} role="rowgroup" className="border-b border-line last:border-0">
              <tr role="row">
                <th role="rowheader" scope="row" className="pr-4">
                  <button type="button" className="min-h-11 rounded-sm text-left font-semibold text-teal-tint hover:underline"
                    aria-expanded={expanded} onClick={() => setOpen(expanded ? null : r.ticker)}>
                    <span aria-hidden="true" className="mr-1 inline-block w-2 sm:mr-2 sm:w-3">{expanded ? '−' : '+'}</span>
                    {r.ticker}
                  </button>
                </th>
                <td role="cell" className={`py-2 pr-4 wrap-anywhere ${tier ? statusColor(tier) : 'text-muted'}`}>
                  {tier ? label(tier) : r.error ? 'Data error' : 'Excluded'}
                </td>
                <td role="cell" className="py-2 pr-4 text-right"><ColumnCaption>Score</ColumnCaption>{fmt(r.scorecard?.score, 1)}</td>
                {showRanks && (
                  <td role="cell" className="py-2 pr-4 text-right">
                    <ColumnCaption>RS percentile</ColumnCaption>{pct(r.rs_percentile === null ? null : r.rs_percentile * 100)}
                  </td>
                )}
                <td role="cell" className="py-2 pr-4 wrap-anywhere">
                  <ColumnCaption>Signal</ColumnCaption>
                  {r.signal ? label(r.signal.kind) : <span className="text-muted">None</span>}
                  {r.candidate && <span className="block text-sm text-pass">Candidate</span>}
                </td>
                <td role="cell" className="py-2 wrap-anywhere">
                  <ColumnCaption>Timing</ColumnCaption>
                  {r.timing ? (
                    <><span className={phaseColor(r.timing.phase)}>{label(r.timing.phase)}</span>{' '}
                      <span className="text-sm text-muted tabular-nums">{fmt(r.timing.score, 0)}</span></>
                  ) : <span className="text-muted">N/D</span>}
                </td>
              </tr>
              {expanded && (
                <tr role="row" className="reflow-detail">
                  <td role="cell" colSpan={showRanks ? 6 : 5} data-full className="p-0"><ResultDetail result={r} onApiError={onApiError} /></td>
                </tr>
              )}
            </tbody>
          )
        })}
      </table>
    </TableViewport>
  )
}

export function PlusResults({
  run,
  screening = false,
  onApiError,
}: {
  run: PlusRun
  screening?: boolean
  onApiError?: (error: unknown) => void
}) {
  const byTicker = new Map(run.results.map((result) => [result.ticker, result]))
  const shortlist = run.shortlist.flatMap((ticker) => byTicker.get(ticker) ?? [])
  const selected = new Set(run.shortlist)
  const results = screening ? shortlist : run.results
  const other = screening ? run.results.filter(({ ticker }) => !selected.has(ticker)) : []
  const source = run.fundamentals_source === 'yahoo' ? 'Yahoo Finance' : 'SEC EDGAR'
  const indexes = Object.entries(run.indexes_above_sma ?? {})
  const sample = Object.entries(run.sample)
  return (
    <Panel title={screening ? 'iGrowth+ shortlist' : 'iGrowth+ analysis'} aside={`${source} · Weights ${run.weights_version} · ${run.as_of}`}>
      <dl className="mb-4 flex flex-wrap gap-x-8 gap-y-2">
        <div>
          <dt className="text-sm text-muted">Market regime</dt>
          <dd className="font-semibold">{label(run.regime)}</dd>
        </div>
        <div>
          <dt className="text-sm text-muted">{indexes.length ? 'Indexes above SMA' : 'Breadth'}</dt>
          <dd className="font-semibold">
            {indexes.length && run.breadth !== null
              ? `${indexes.filter(([, above]) => above === true).length} of ${indexes.length}`
              : pct(run.breadth === null ? null : run.breadth * 100)}
          </dd>
        </div>
        <div>
          <dt className="text-sm text-muted">Liquid universe</dt>
          <dd className="font-semibold">{run.liquid_count} of {run.universe_size} evaluated</dd>
        </div>
      </dl>
      {indexes.length > 0 && (
        <dl className="mb-4 flex flex-wrap gap-x-8 gap-y-2">
          {indexes.map(([name, above]) => (
            <div key={name}>
              <dt className="text-sm text-muted">{name}</dt>
              <dd>{above === null ? 'N/D' : above ? 'Above SMA' : 'At or below SMA'}</dd>
            </div>
          ))}
        </dl>
      )}
      {sample.length > 0 && (
        <details className="mb-5 text-sm">
          <summary className="cursor-pointer rounded-sm py-2 font-semibold text-teal-tint">Sample composition</summary>
          <p className="max-w-[65ch] text-muted">Stock rankings use the liquid stocks in this Finviz sample.</p>
          <ul className="my-2 grid gap-x-4 gap-y-1 sm:grid-cols-3 md:grid-cols-4">
            {sample.map(([ticker, band]) => (
              <li key={ticker}>{ticker} <span className="text-muted">{band}</span></li>
            ))}
          </ul>
        </details>
      )}
      {run.coverage_errors.length > 0 && (
        <details className="mb-4 text-sm text-nd">
          <summary className="cursor-pointer rounded-sm py-2">Data coverage gaps ({run.coverage_errors.length})</summary>
          <ul className="list-disc space-y-1 pl-5 text-muted">
            {run.coverage_errors.map((error) => <li key={error}>{error}</li>)}
          </ul>
        </details>
      )}
      {!screening && sample.length === 0 && results.length > 0 && (
        <p className="mb-4 max-w-[65ch] text-sm text-muted">
          Analysis leaves out the criteria ranked against the Screener sample (V-01, M-01, M-05),
          so the Screener can give the same stock a different score and tier.
        </p>
      )}
      {results.length > 0 ? <ResultList results={results} showRanks={sample.length > 0} onApiError={onApiError} /> : (
        <Message kind="info">{screening ? 'The shortlist is empty for this run.' : 'No tickers were evaluated.'}</Message>
      )}
      {other.length > 0 && (
        <details className="mt-4">
          <summary className="cursor-pointer rounded-sm py-2 font-semibold text-teal-tint">
            Other evaluated stocks ({other.length})
          </summary>
          <ResultList results={other} />
        </details>
      )}
    </Panel>
  )
}
