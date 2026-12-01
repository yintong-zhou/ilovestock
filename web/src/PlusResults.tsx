import { useEffect, useRef, useState } from 'react'

import { Message, Panel, WatchButton } from './components'
import { fmt, pct } from './format'
import type { PlusResult, PlusRun, Scorecard } from './types'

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
  const ref = useRef<HTMLCanvasElement>(null)
  const { ticker, bars, base, signal } = result
  const pivot = signal?.pivot ?? base?.pivot
  const baseStart = signal?.base_start ?? base?.start
  const baseEnd = signal?.base_end ?? base?.end
  const baseType = signal?.base_type ?? base?.type

  useEffect(() => {
    const canvas = ref.current
    const context = canvas?.getContext('2d')
    if (!canvas || !context || bars.length < 2) return

    function draw() {
      if (!canvas || !context) return
      const { width, height } = canvas.getBoundingClientRect()
      if (!width || !height) return
      const dpr = window.devicePixelRatio || 1
      canvas.width = Math.round(width * dpr)
      canvas.height = Math.round(height * dpr)
      context.scale(dpr, dpr)

      const style = getComputedStyle(canvas)
      const pad = 12
      const closes = bars.map(({ close }) => close)
      const lo = Math.min(...closes, pivot ?? Infinity)
      const hi = Math.max(...closes, pivot ?? -Infinity)
      const x = (index: number) => pad + (index / (bars.length - 1)) * (width - 2 * pad)
      const y = (price: number) => hi === lo
        ? height / 2
        : pad + (1 - (price - lo) / (hi - lo)) * (height - 2 * pad)

      if (baseStart && baseEnd) {
        const start = bars.findIndex(({ date }) => date >= baseStart)
        const after = bars.findIndex(({ date }) => date > baseEnd)
        const stop = after === -1 ? bars.length - 1 : after - 1
        if (start >= 0 && stop > start) {
          context.fillStyle = style.getPropertyValue('--color-navy').trim()
          context.fillRect(x(start), pad, x(stop) - x(start), height - 2 * pad)
        }
      }

      if (pivot !== undefined) {
        context.beginPath()
        context.strokeStyle = style.getPropertyValue('--color-nd').trim()
        context.setLineDash([5, 5])
        context.moveTo(x(0), y(pivot))
        context.lineTo(x(bars.length - 1), y(pivot))
        context.stroke()
        context.setLineDash([])
      }

      context.beginPath()
      context.strokeStyle = style.getPropertyValue('--color-teal-tint').trim()
      context.lineWidth = 2
      context.moveTo(x(0), y(closes[0]))
      closes.slice(1).forEach((close, i) => context.lineTo(x(i + 1), y(close)))
      context.stroke()
    }

    draw()
    const observer = new ResizeObserver(draw)
    observer.observe(canvas)
    return () => observer.disconnect()
  }, [bars, pivot, baseStart, baseEnd])

  if (bars.length < 2) return null
  const first = bars[0]
  const last = bars[bars.length - 1]
  return (
    <figure>
      <canvas ref={ref} className="block h-40 w-full rounded-sm bg-well" role="img"
        aria-label={`${ticker} daily closing prices in US dollars. The caption lists the plotted dates and levels.`} />
      <figcaption className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
        <span>Close ${fmt(first.close)} on {first.date} to ${fmt(last.close)} on {last.date}</span>
        {pivot !== undefined && <span>Dashed pivot ${fmt(pivot)}</span>}
        {baseStart && baseEnd && (
          <span>Shaded type {baseType} base from {baseStart} to {baseEnd}</span>
        )}
      </figcaption>
    </figure>
  )
}

function ScoreDetails({ card }: { card: Scorecard }) {
  return (
    <>
      <dl className="flex flex-wrap gap-x-8 gap-y-3">
        {Object.entries(card.blocks).map(([block, points]) => (
          <div key={block}>
            <dt className="text-sm text-muted">{label(block)}</dt>
            <dd className="font-semibold">{points} pts</dd>
          </div>
        ))}
        <div>
          <dt className="text-sm text-muted">Weight with missing data</dt>
          <dd className="font-semibold">{card.missing_points} pts</dd>
        </div>
      </dl>
      <div>
        <table className="w-full table-fixed text-left text-sm sm:table-auto">
          <thead className="border-b border-line text-muted">
            <tr>
              <th scope="col" className="w-[30%] py-2 pr-1 font-normal sm:w-auto sm:pr-3">Criterion</th>
              <th scope="col" className="w-[18%] py-2 pr-1 font-normal sm:w-auto sm:pr-3">Status</th>
              <th scope="col" className="w-[14%] py-2 text-right font-normal sm:w-auto sm:pr-3">Points</th>
              <th scope="col" className="py-2 pl-2 font-normal sm:pl-4">Values</th>
            </tr>
          </thead>
          <tbody>
            {card.criteria.map((criterion) => (
              <tr key={criterion.id} className="border-b border-line last:border-0">
                <th scope="row" className="py-2 pr-1 align-top font-semibold sm:pr-3">
                  {ruleNames[criterion.id] ?? criterion.id}{' '}
                  <span className="font-normal whitespace-nowrap text-muted">{criterion.id}</span>
                </th>
                <td className={`py-2 pr-1 align-top break-words sm:pr-3 ${statusColor(criterion.status)}`}>{label(criterion.status)}</td>
                <td className="py-2 text-right align-top sm:pr-3">{criterion.points}/{criterion.max}</td>
                <td className="py-2 pl-2 align-top break-words text-muted sm:pl-4">
                  {Object.entries(criterion.values).map(([key, value]) => (
                    <div key={key}>{label(key)} {metric(value)}</div>
                  ))}
                  {criterion.reason && <div>{criterion.reason}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function ResultDetail({ result, onApiError }: { result: PlusResult; onApiError?: (error: unknown) => void }) {
  const { base, signal, sizing, snapshot_observed_at: observed } = result
  const classification = [result.sector, result.industry].filter(Boolean).join(' · ')
  const openPassed = result.entry_reasons.includes('SIGNAL_OPEN_ALREADY_PASSED')
  const failed = [...result.universe, ...result.knockouts]
    .filter(({ status }) => status !== 'PASS' && status !== 'NOT_APPLICABLE')
  return (
    <div className="space-y-5 border-t border-line bg-canvas/40 p-3 sm:p-6">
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
        {onApiError && <WatchButton ticker={result.ticker} onApiError={onApiError} />}
      </div>
      {result.error && <Message kind="error">{result.error}</Message>}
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
          <dl className="grid gap-x-5 gap-y-2 sm:grid-cols-3">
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
      {result.scorecard && <ScoreDetails card={result.scorecard} />}
    </div>
  )
}

function ResultList({ results, onApiError }: { results: PlusResult[]; onApiError?: (error: unknown) => void }) {
  const [open, setOpen] = useState<string | null>(null)
  return (
    <div>
      <table className="w-full table-fixed text-left text-sm sm:table-auto sm:text-base">
        <thead className="border-b border-line text-sm text-muted">
          <tr>
            <th scope="col" className="w-[22%] py-2 pr-2 font-normal sm:w-auto sm:pr-4">Ticker</th>
            <th scope="col" className="w-[22%] py-2 pr-2 font-normal sm:w-auto sm:pr-4">Tier</th>
            <th scope="col" className="w-[15%] py-2 pr-2 text-right font-normal sm:w-auto sm:pr-4">Score</th>
            <th scope="col" className="w-[20%] py-2 pr-2 text-right font-normal sm:w-auto sm:pr-4">RS percentile</th>
            <th scope="col" className="py-2 font-normal">Signal</th>
          </tr>
        </thead>
        {results.map((r) => {
          const expanded = open === r.ticker
          const tier = r.scorecard?.tier
          return (
            <tbody key={r.ticker} className="border-b border-line last:border-0">
              <tr>
                <th scope="row" className="pr-2 sm:pr-4">
                  <button type="button" className="min-h-11 rounded-sm text-left font-semibold text-teal-tint hover:underline"
                    aria-expanded={expanded} onClick={() => setOpen(expanded ? null : r.ticker)}>
                    <span aria-hidden="true" className="mr-1 inline-block w-2 sm:mr-2 sm:w-3">{expanded ? '−' : '+'}</span>
                    {r.ticker}
                  </button>
                </th>
                <td className={`py-2 pr-2 break-words sm:pr-4 ${tier ? statusColor(tier) : 'text-muted'}`}>
                  {tier ? label(tier) : r.error ? 'Data error' : 'Excluded'}
                </td>
                <td className="py-2 pr-2 text-right sm:pr-4">{fmt(r.scorecard?.score, 1)}</td>
                <td className="py-2 pr-2 text-right sm:pr-4">{pct(r.rs_percentile === null ? null : r.rs_percentile * 100)}</td>
                <td className="py-2 break-words">
                  {r.signal ? label(r.signal.kind) : <span className="text-muted">None</span>}
                  {r.candidate && <span className="block text-sm text-pass">Candidate</span>}
                </td>
              </tr>
              {expanded && <tr><td colSpan={5} className="p-0"><ResultDetail result={r} onApiError={onApiError} /></td></tr>}
            </tbody>
          )
        })}
      </table>
    </div>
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
  return (
    <Panel title={screening ? '3Q+ shortlist' : '3Q+ analysis'} aside={`Weights ${run.weights_version} · ${run.as_of}`}>
      <dl className="mb-4 flex flex-wrap gap-x-8 gap-y-2">
        <div>
          <dt className="text-sm text-muted">Market regime</dt>
          <dd className="font-semibold">{label(run.regime)}</dd>
        </div>
        <div>
          <dt className="text-sm text-muted">Breadth</dt>
          <dd className="font-semibold">{pct(run.breadth === null ? null : run.breadth * 100)}</dd>
        </div>
        <div>
          <dt className="text-sm text-muted">Liquid universe</dt>
          <dd className="font-semibold">{run.liquid_count} of {run.universe_size} sampled</dd>
        </div>
      </dl>
      <details className="mb-5 text-sm">
        <summary className="cursor-pointer rounded-sm py-2 font-semibold text-teal-tint">Sample composition</summary>
        <p className="max-w-[65ch] text-muted">Breadth and rankings use the liquid stocks in this Finviz sample.</p>
        <ul className="my-2 grid gap-x-4 gap-y-1 sm:grid-cols-3 md:grid-cols-4">
          {Object.entries(run.sample).map(([ticker, band]) => (
            <li key={ticker}>{ticker} <span className="text-muted">{band}</span></li>
          ))}
        </ul>
        {run.coverage_errors.length > 0 && (
          <p className="text-muted">Coverage errors {run.coverage_errors.join(', ')}</p>
        )}
      </details>
      {run.coverage_errors.length > 0 && (
        <p className="mb-4 text-sm text-nd">Coverage is incomplete. See sample composition for details.</p>
      )}
      {results.length > 0 ? <ResultList results={results} onApiError={onApiError} /> : (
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
