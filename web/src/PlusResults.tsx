import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { PriceChart } from './charts/PriceChart'
import { ColumnCaption, InfoTip, Message, Panel, RecordPurchaseLink, TableViewport, VerdictBadge, WatchButton } from './components'
import { criterionInfo, displayName, ruleName } from './criteria'
import { fmt, pct } from './format'
import i18n from './i18n'
import type { PlusResult, PlusRun, Scorecard, Timing } from './types'

function phaseColor(phase: string) {
  if (phase === 'ENTRY') return 'text-pass'
  if (phase === 'AVOID' || phase === 'EXTENDED') return 'text-fail'
  return 'text-nd'
}

/** Readable name of a backend code (tier, phase, signal, status...) in the current language. */
function label(value: string) {
  const key = `enum.${value.toUpperCase()}`
  return i18n.exists(key)
    ? i18n.t(key)
    : value.toLowerCase().replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase())
}

const locale = () => (i18n.language === 'it' ? 'it-IT' : 'en-US')

function statusColor(status: string) {
  if (status === 'PASS' || status === 'PRIMARY') return 'text-pass'
  if (status === 'FAIL' || status === 'REJECT') return 'text-fail'
  if (status === 'NOT_APPLICABLE') return 'text-muted'
  return 'text-nd'
}

function metric(value: string | number | boolean | null) {
  if (typeof value === 'boolean') return i18n.t(value ? 'plus.yes' : 'plus.no')
  if (typeof value !== 'number') return value ?? 'N/D'
  return value.toLocaleString(locale(), { maximumFractionDigits: 4 })
}

function ScoreDetails({ card }: { card: Scorecard }) {
  const { t } = useTranslation()
  return (
    <div className="min-w-0 space-y-2">
      <h3 className="font-semibold">{t('plus.scorecard')}</h3>
      <dl className="flex flex-wrap gap-x-4 gap-y-1.5 text-sm">
        {Object.entries(card.blocks).map(([block, points]) => (
          <div key={block} className="flex items-baseline gap-1.5">
            <dt className="text-muted">{label(block)}</dt>
            <dd className="font-semibold whitespace-nowrap">{t('plus.pts', { n: points })}</dd>
          </div>
        ))}
        <div className="flex items-baseline gap-1.5">
          <dt className="text-muted">{t('plus.missingPoints')}<InfoTip name="Missing points" /></dt>
          <dd className="font-semibold whitespace-nowrap">{t('plus.pts', { n: card.missing_points })}</dd>
        </div>
        <div className="flex items-baseline gap-1.5">
          <dt className="text-muted">{t('plus.evaluated')}<InfoTip name="Criteria evaluated" /></dt>
          <dd className="font-semibold whitespace-nowrap">{t('plus.ofHundred', { n: card.criteria.reduce((sum, c) => sum + c.max, 0) })}</dd>
        </div>
      </dl>
      <CriteriaTable label={t('plus.scorecardCriteria')} criteria={card.criteria} />
    </div>
  )
}

function TimingDetails({ timing }: { timing: Timing }) {
  const { t } = useTranslation()
  return (
    <div className="min-w-0 space-y-2">
      <h3 className="font-semibold">
        {t('plus.entryTiming')}<InfoTip name="Timing" />: <span className={phaseColor(timing.phase)}>{label(timing.phase)}</span>{' '}
        <span className="font-normal text-muted">{t('plus.timingMissing', { score: fmt(timing.score, 1), n: timing.missing_points })}</span>
      </h3>
      <p className="text-sm text-muted">{i18n.exists(`plus.phase${timing.phase}`) ? `${t(`plus.phase${timing.phase}`)} ` : ''}{t('plus.informational')}</p>
      <CriteriaTable label={t('plus.timingCriteria')} criteria={timing.criteria} />
    </div>
  )
}

function CriteriaTable({ label: caption, criteria }: { label: string; criteria: Scorecard['criteria'] }) {
  const { t } = useTranslation()
  return (
      <TableViewport label={caption}>
        <table role="table" className="reflow-table scorecard-table w-full text-left text-sm">
          <thead role="rowgroup" className="border-b border-line text-muted">
            <tr role="row">
              <th role="columnheader" scope="col" className="w-1/3 py-1.5 pr-3 font-normal">{t('plus.colCriterion')}</th>
              <th role="columnheader" scope="col" className="w-28 py-1.5 pr-3 font-normal">{t('plus.colStatus')}</th>
              <th role="columnheader" scope="col" className="w-12 py-1.5 text-right font-normal">{t('plus.colPoints')}</th>
              <th role="columnheader" scope="col" className="py-1.5 pl-3 font-normal">{t('plus.colValues')}</th>
            </tr>
          </thead>
          <tbody role="rowgroup">
            {criteria.map((criterion) => (
              <tr key={criterion.id} role="row" className="border-b border-line last:border-0">
                <th role="rowheader" scope="row" className="py-1.5 pr-3 align-top font-semibold wrap-anywhere">
                  {ruleName(criterion.id)}{' '}
                  <span className="font-normal whitespace-nowrap text-muted">{criterion.id}</span>
                  <InfoTip name={criterion.id} text={criterionInfo(criterion.id)} />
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

function ResultDetail({ result, screening, onApiError }: {
  result: PlusResult
  screening: boolean
  onApiError?: (error: unknown) => void
}) {
  const { t } = useTranslation()
  const { base, signal, sizing, snapshot_observed_at: observed, sec_dilution: dilution } = result
  const classification = [result.sector, result.industry].filter(Boolean).join(' · ')
  const approximate = dilution?.share_precision ? '≈' : ''
  const openPassed = result.entry_reasons.includes('SIGNAL_OPEN_ALREADY_PASSED')
  const failed = [...result.universe, ...result.knockouts]
    .filter(({ status }) => status !== 'PASS' && status !== 'NOT_APPLICABLE')
  const pivot = signal?.pivot ?? base?.pivot
  const chartBase = signal?.base_type != null && signal.base_start && signal.base_end
    ? { type: signal.base_type, start: signal.base_start, end: signal.base_end }
    : base ?? undefined
  return (
    <div className="grid gap-3 border-t border-line bg-canvas/40 p-3 @min-[44rem]/panel:gap-4 @min-[44rem]/panel:p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h3 className="font-heading text-lg font-bold">{result.ticker}</h3>
            {!screening && <VerdictBadge verdict={result.verdict ?? (result.candidate ? 'BUY' : 'NO-BUY')} />}
          </div>
          {classification && <p className="text-sm text-muted">{classification}</p>}
          <p className="text-sm text-muted">
            {observed ? (
              <>{t('plus.snapshot')} <time dateTime={observed}>
                {new Date(observed).toLocaleString(locale(), {
                  timeZone: 'America/New_York', year: 'numeric', month: 'short',
                  day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
                })}
              </time></>
            ) : t('plus.snapshotNone')}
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
      {result.sec_rules?.length ? (
        <p className="text-sm text-muted">
          {t('plus.secFilled', { rules: result.sec_rules.join(', '), date: result.sec_quarter })}
        </p>
      ) : null}
      {dilution && (
        <p className="text-sm text-muted">
          {t('plus.koFound', { approx: approximate, shares: metric(dilution.shares), date: dilution.period_end })}{' '}
          {dilution.year_ago_shares !== null
            ? t('plus.koYearAgo', {
              approx: approximate, shares: metric(dilution.year_ago_shares),
              asOf: dilution.year_ago_period_end ? t('plus.koAsOf', { date: dilution.year_ago_period_end }) : '',
            })
            : t('plus.koNone')}{' '}
          <a className="text-teal-tint underline" href={dilution.filing_url} target="_blank" rel="noreferrer">
            {t('plus.filing')}
          </a>
        </p>
      )}
      {failed.length > 0 && (
        <div>
          <h3 className="mb-1 font-semibold">{t('plus.exclusion')}</h3>
          <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
            {failed.map(({ code, status, reason, value }) => (
              <li key={code}>
                <strong className={statusColor(status)}>{code}</strong>
                <InfoTip name={code} text={criterionInfo(code)} />{' '}
                {reason}{value !== null && ` (${metric(value)})`}
              </li>
            ))}
          </ul>
        </div>
      )}
      {!screening && result.entry_reasons.length > 0 && (
        <div>
          <h3 className="mb-1 font-semibold">{t('plus.entryChecks')}</h3>
          <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
            {result.entry_reasons.map((reason) => (
              <li key={reason}>
                {reason === 'SIGNAL_OPEN_ALREADY_PASSED' ? t('plus.expired')
                  : reason === 'QUOTE_OBSERVED_AFTER_CLOSE' ? t('plus.quoteAfterClose') : reason}
                <InfoTip name={reason} />
              </li>
            ))}
          </ul>
        </div>
      )}
      {!screening && signal && (
        <div>
          <h3 className="mb-1 font-semibold">{t('plus.signalOn', { kind: label(signal.kind), date: signal.signal_date })}</h3>
          <p className="text-sm text-muted">
            {t('plus.pivotLine', { source: label(signal.pivot_source), pivot: fmt(signal.pivot), low: fmt(signal.reference_low) })}
            {signal.base_type !== null && t('plus.baseType', { type: signal.base_type })}
          </p>
        </div>
      )}
      {!screening && base && !signal?.base_start && (result.bars.length < 2 || signal) && (
        <p className="text-sm text-muted">{t('plus.baseLine', { type: base.type, pivot: fmt(base.pivot) })}</p>
      )}
      {!screening && sizing && (
        <div>
          <h3 className="mb-1 font-semibold">{openPassed ? t('plus.sizingHistorical') : t('plus.sizingIndicative')}</h3>
          {!openPassed && (
            <p className="mb-2 text-sm text-muted">{t('plus.sizingNote')}</p>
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
                <dt className="text-sm text-muted">{displayName(name)}<InfoTip name={name} /></dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {sizing.reason && <p className="mt-2 text-sm text-nd">{label(sizing.reason)}</p>}
          <p className="mt-2 text-sm text-muted">{t('plus.portfolioChecks')}</p>
        </div>
      )}
      {!screening && <PriceChart ticker={result.ticker} bars={result.bars} base={chartBase}
        level={pivot === undefined ? undefined : { label: t('plus.pivot'), price: pivot }} />}
      {!screening && result.timing && <TimingDetails timing={result.timing} />}
      {result.scorecard && <ScoreDetails card={result.scorecard} />}
    </div>
  )
}

function ResultList({ results, screening, onApiError }: {
  results: PlusResult[]
  screening: boolean
  onApiError?: (error: unknown) => void
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState<string | null>(null)
  return (
    <TableViewport label={t('plus.tableLabel')}>
      <table role="table" className="reflow-table w-full text-left">
        <thead role="rowgroup" className="border-b border-line text-sm text-muted">
          <tr role="row">
            <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('plus.colTicker')}</th>
            <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('plus.colTier')}<InfoTip name="Tier" /></th>
            <th role="columnheader" scope="col" className="py-2 pr-4 text-right font-normal">{t('plus.colScore')}<InfoTip name="Score" /></th>
            {!screening && (
              <>
                <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('plus.colVerdict')}</th>
                <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('plus.colLevels')}<InfoTip name="Price levels" /></th>
                <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('plus.colSignal')}<InfoTip name="Signal" /></th>
                <th role="columnheader" scope="col" className="py-2 font-normal">{t('plus.colTiming')}<InfoTip name="Timing" /></th>
              </>
            )}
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
                  {tier ? label(tier) : r.error ? t('plus.dataError') : t('plus.excluded')}
                </td>
                <td role="cell" className="py-2 pr-4 text-right"><ColumnCaption>{t('plus.colScore')}</ColumnCaption>{fmt(r.scorecard?.score, 1)}</td>
                {!screening && (
                  <>
                    <td role="cell" className="py-2 pr-4">
                      <ColumnCaption>{t('plus.colVerdict')}</ColumnCaption>
                      <VerdictBadge verdict={r.verdict ?? (r.candidate ? 'BUY' : 'NO-BUY')} />
                    </td>
                    <td role="cell" className="py-2 pr-4 tabular-nums">
                      <ColumnCaption>{t('plus.colLevels')}</ColumnCaption>
                      {r.sizing ? (
                        <>
                          <span className="block whitespace-nowrap">{t('plus.entryLimit', { price: fmt(r.sizing.max_entry) })}</span>
                          <span className="block whitespace-nowrap text-sm text-muted">{t('plus.stop', { price: fmt(r.sizing.stop) })}</span>
                        </>
                      ) : <span className="text-muted">N/D</span>}
                    </td>
                    <td role="cell" className="py-2 pr-4 wrap-anywhere">
                      <ColumnCaption>{t('plus.colSignal')}</ColumnCaption>
                      {r.signal ? label(r.signal.kind) : <span className="text-muted">{t('plus.none')}</span>}
                    </td>
                    <td role="cell" className="py-2 wrap-anywhere">
                      <ColumnCaption>{t('plus.colTiming')}</ColumnCaption>
                      {r.timing ? (
                        <><span className={phaseColor(r.timing.phase)}>{label(r.timing.phase)}</span>{' '}
                          <span className="text-sm text-muted tabular-nums">{fmt(r.timing.score, 0)}</span></>
                      ) : <span className="text-muted">N/D</span>}
                    </td>
                  </>
                )}
              </tr>
              {expanded && (
                <tr role="row" className="reflow-detail">
                  <td role="cell" colSpan={screening ? 3 : 7} data-full className="p-0">
                    <ResultDetail result={r} screening={screening} onApiError={onApiError} />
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

export function PlusResults({
  run,
  screening = false,
  onApiError,
}: {
  run: PlusRun
  screening?: boolean
  onApiError?: (error: unknown) => void
}) {
  const { t } = useTranslation()
  const byTicker = new Map(run.results.map((result) => [result.ticker, result]))
  const shortlist = run.shortlist.flatMap((ticker) => byTicker.get(ticker) ?? [])
  const selected = new Set(run.shortlist)
  const results = screening ? shortlist : run.results
  const other = screening ? run.results.filter(({ ticker }) => !selected.has(ticker)) : []
  const source = run.fundamentals_source === 'yahoo' ? 'Yahoo Finance'
    : run.fundamentals_source === 'auto' ? 'Yahoo Finance + SEC EDGAR' : 'SEC EDGAR'
  const indexes = Object.entries(run.indexes_above_sma ?? {})
  const sample = Object.entries(run.sample)
  return (
    <Panel title={screening ? t('plus.shortlist') : t('plus.analysis')} aside={t('plus.weights', { source, version: run.weights_version, asOf: run.as_of })}>
      {screening ? (
        <p className="mb-4 text-sm text-muted">{t('plus.checked', { n: run.universe_size })}</p>
      ) : (
        <dl className="mb-4 flex flex-wrap gap-x-8 gap-y-2">
          <div>
            <dt className="text-sm text-muted">{t('plus.regime')}<InfoTip name="Market regime" /></dt>
            <dd className="font-semibold">{run.regime ? label(run.regime) : 'N/D'}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted">{indexes.length ? t('plus.indexesAbove') : t('plus.breadth')}</dt>
            <dd className="font-semibold">
              {indexes.length && run.breadth !== null
                ? t('plus.indexesValue', { n: indexes.filter(([, above]) => above === true).length, total: indexes.length })
                : pct(run.breadth === null ? null : run.breadth * 100)}
            </dd>
          </div>
          <div>
            <dt className="text-sm text-muted">{t('plus.liquid')}</dt>
            <dd className="font-semibold">{t('plus.liquidValue', { n: run.liquid_count, total: run.universe_size })}</dd>
          </div>
        </dl>
      )}
      {!screening && indexes.length > 0 && (
        <dl className="mb-4 flex flex-wrap gap-x-8 gap-y-2">
          {indexes.map(([name, above]) => (
            <div key={name}>
              <dt className="text-sm text-muted">{name}</dt>
              <dd>{above === null ? 'N/D' : above ? t('plus.aboveSma') : t('plus.belowSma')}</dd>
            </div>
          ))}
        </dl>
      )}
      {sample.length > 0 && (
        <details className="mb-5 text-sm">
          <summary className="cursor-pointer rounded-sm py-2 font-semibold text-teal-tint">{t('plus.sample')}</summary>
          <p className="max-w-[65ch] text-muted">{t('plus.sampleNote')}
            {run.sample_prefilter != null && ` ${t(run.sample_prefilter ? 'plus.prefilterOn' : 'plus.prefilterOff')}`}
            <InfoTip name="Sample composition" /></p>
          <ul className="my-2 grid gap-x-4 gap-y-1 sm:grid-cols-3 md:grid-cols-4">
            {sample.map(([ticker, band]) => (
              <li key={ticker}>{ticker} <span className="text-muted">{band}</span></li>
            ))}
          </ul>
        </details>
      )}
      {(run.data_gaps ?? []).map((gap) => (
        <Message key={gap.rule} kind="error">{t('plus.dataGap', { ...gap, source })}</Message>
      ))}
      {run.coverage_errors.length > 0 && (
        <details className="mb-4 text-sm text-nd">
          <summary className="cursor-pointer rounded-sm py-2">{t('plus.gaps', { n: run.coverage_errors.length })}</summary>
          <ul className="list-disc space-y-1 pl-5 text-muted">
            {run.coverage_errors.map((error) => <li key={error}>{error}</li>)}
          </ul>
        </details>
      )}
      {results.length > 0 ? <ResultList results={results} screening={screening} onApiError={onApiError} /> : (
        <Message kind="info">{screening ? t('plus.emptyShortlist') : t('plus.emptyRun')}</Message>
      )}
      {other.length > 0 && (
        <details className="mt-4">
          <summary className="cursor-pointer rounded-sm py-2 font-semibold text-teal-tint">
            {t('plus.others', { n: other.length })}
          </summary>
          <ResultList results={other} screening />
        </details>
      )}
    </Panel>
  )
}
