import { motion, useReducedMotion } from 'motion/react'
import { type ButtonHTMLAttributes, cloneElement, type ReactElement, type ReactNode, useEffect, useId, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api } from './api'
import { criterionInfo, displayName, termInfo } from './criteria'
import { fmt, progressLabels, qualityText } from './format'
import type { CriterionResult, Progress, Quality, Running, Status, TradePlan, Verdict } from './types'

export function PageHeader({ title, aside, children }: { title: string; aside?: ReactNode; children?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-2 border-b border-line pb-4 sm:mb-8 sm:pb-6">
      <div className="min-w-0">
        <h1 className="font-heading text-2xl leading-tight font-bold tracking-tight sm:text-3xl">{title}</h1>
        {children && <p className="mt-2 max-w-[65ch] text-muted">{children}</p>}
      </div>
      {aside && <div className="min-w-0 text-sm wrap-anywhere text-muted">{aside}</div>}
    </header>
  )
}

export function Panel({ title, aside, children }: { title?: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="mb-6 min-w-0 rounded-md border border-line bg-panel">
      {title && (
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2 border-b border-line px-4 py-4 sm:px-6">
          <h2 className="min-w-0 text-lg font-semibold wrap-anywhere">{title}</h2>
          {aside && <div className="min-w-0 text-sm wrap-anywhere text-muted">{aside}</div>}
        </div>
      )}
      <div className="@container/panel min-w-0 p-4 sm:p-6">{children}</div>
    </section>
  )
}

export function TableViewport({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div role="region" aria-label={label} tabIndex={0} className="table-viewport">
      {children}
    </div>
  )
}

/** An "i" button that opens a short explanation of a criterion or term. Shows nothing for unknown names. */
export function InfoTip({ name, text = criterionInfo(name) ?? termInfo(name) }: { name: string; text?: string }) {
  const { t } = useTranslation()
  const id = useId()
  if (!text) return null
  return (
    <>
      <button type="button" popoverTarget={id} aria-label={t('ui.about', { name: displayName(name) })} className="info-tip"
        onClick={(event) => {
          event.stopPropagation() // rows that open on click must stay put
          const tip = document.getElementById(id)
          if (!tip) return
          const anchor = event.currentTarget.getBoundingClientRect()
          const { clientHeight, clientWidth } = document.documentElement
          const width = Math.min(288, clientWidth - 16)
          const above = anchor.top > clientHeight / 2
          Object.assign(tip.style, {
            width: `${width}px`,
            left: `${Math.max(8, Math.min(anchor.left - 8, clientWidth - width - 8))}px`,
            top: above ? 'auto' : `${anchor.bottom + 6}px`,
            bottom: above ? `${clientHeight - anchor.top + 6}px` : 'auto',
            maxHeight: `${(above ? anchor.top : clientHeight - anchor.bottom) - 14}px`,
          })
          // A fixed popover would drift away from its icon: close it on scroll.
          const close = () => tip.hidePopover()
          window.addEventListener('scroll', close, { capture: true, once: true })
          window.addEventListener('resize', close, { once: true })
        }}>
        {/* Lucide "info" icon (ISC license): an SVG has no font metrics to push it off center. */}
        <svg width="1.0625em" height="1.0625em" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <circle cx="12" cy="12" r="10" />
          <path d="M12 16v-4" />
          <path d="M12 8h.01" />
        </svg>
      </button>
      <div id={id} popover="auto" className="info-popover" onClick={(event) => event.stopPropagation()}>
        <strong className="block text-text">{displayName(name)}</strong>
        {text}
      </div>
    </>
  )
}

export function ColumnCaption({ children }: { children: ReactNode }) {
  return <span aria-hidden="true" className="column-caption">{children}</span>
}

export function Button({
  children,
  variant = 'primary',
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'quiet' }) {
  const style =
    variant === 'primary'
      ? 'bg-teal-tint text-canvas hover:bg-text'
      : 'border border-line text-text hover:border-muted hover:bg-surface-hover'
  return (
    <button
      className={`h-10 rounded-sm px-4 font-semibold whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${style} ${className}`}
      {...props}
    >
      {children}
    </button>
  )
}

/** Adds or removes one ticker. Reads the list itself, so any page can show it. */
export function WatchButton({ ticker, onApiError }: { ticker: string; onApiError: (e: unknown) => void }) {
  const { t } = useTranslation()
  const [list, setList] = useState<string[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.watchlist().then(setList, (e: Error) => {
      setError(e.message)
      onApiError(e)
    })
  }, [onApiError])

  const watched = list?.includes(ticker) ?? false
  async function toggle() {
    setError('')
    try {
      setList(await (watched ? api.unwatch(ticker) : api.watch(ticker)))
    } catch (err) {
      setError((err as Error).message)
      onApiError(err)
    }
  }

  return (
    <span className="inline-flex items-center gap-2">
      <Button variant="quiet" className="h-8 px-3 text-sm" disabled={list === null} onClick={toggle}>
        {watched ? t('ui.watchRemove') : t('ui.watchAdd')}
      </Button>
      {error && <span role="alert" className="text-sm text-fail">{error}</span>}
    </span>
  )
}

export function RecordPurchaseLink({ ticker }: { ticker: string }) {
  const { t } = useTranslation()
  return (
    <a className="touch-action inline-flex min-h-9 items-center rounded-sm border border-line px-3 text-sm font-semibold text-text hover:border-muted hover:bg-surface-hover"
      href={`#portfolio/${encodeURIComponent(ticker)}`}>
      {t('ui.recordPurchase')}
    </a>
  )
}

export function Field({ label, hint, info, children }: {
  label: string
  hint?: string
  info?: string // English key of the explanation when the label is translated
  children: ReactElement<{ id?: string; 'aria-describedby'?: string }>
}) {
  const fieldId = useId()
  const id = children.props.id ?? fieldId
  const descriptionId = hint ? `${fieldId}-hint` : undefined
  return (
    <div className="form-field">
      {termInfo(info ?? label) ? (
        <div className="flex items-center">
          <label htmlFor={id} className="text-sm leading-5 font-semibold">{label}</label>
          <InfoTip name={info ?? label} />
        </div>
      ) : (
        <label htmlFor={id} className="text-sm leading-5 font-semibold">{label}</label>
      )}
      {cloneElement(children, { id, 'aria-describedby': descriptionId ?? children.props['aria-describedby'] })}
      {hint && <span id={descriptionId} className="text-sm leading-5 text-muted">{hint}</span>}
    </div>
  )
}

export const inputClass = 'form-control'

export function Message({ kind, children }: { kind: 'error' | 'info'; children: ReactNode }) {
  const style = kind === 'error' ? 'border-fail/50 text-fail' : 'border-teal-tint/50 text-teal-tint'
  return (
    <p role={kind === 'error' ? 'alert' : 'status'} className={`mt-4 rounded-sm border bg-well px-4 py-2 wrap-anywhere ${style}`}>
      {children}
    </p>
  )
}

/** Phase text and bar of the screen or analysis running on the server. Polls while a run is active, and
 * once on mount: a run started before the page opened (or left and reopened) shows until it ends. */
export function JobProgress({ job, runId, stopping, onStop }: {
  job: keyof Running
  runId: string | null
  stopping: boolean
  onStop: () => void
}) {
  const { t } = useTranslation()
  const reduceMotion = useReducedMotion()
  const [step, setStep] = useState<Progress | null>(null)
  const [now, setNow] = useState(() => Date.now() / 1000)

  useEffect(() => {
    let stopped = false
    let timer: number | undefined
    const next = (running: boolean) => {
      if (!stopped && running) timer = window.setTimeout(poll, 1000)
    }
    function poll() {
      api.progress(runId ?? undefined).then(
        (r) => {
          if (stopped) return
          setNow(Date.now() / 1000)
          setStep(r[job])
          next(runId !== null || r[job] !== null)
        },
        () => next(runId !== null), // the run's own request reports errors
      )
    }
    poll()
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [job, runId])

  const active = step !== null
  useEffect(() => {
    if (!active) return
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 1000)
    return () => window.clearInterval(timer)
  }, [active])

  const stop = runId && (
    <Button type="button" variant="quiet" disabled={!step || stopping} onClick={onStop}>
      {stopping ? t('ui.stopping') : t('ui.stop')}
    </Button>
  )
  if (!step) return stop ? <div className="mt-4 flex justify-end">{stop}</div> : null
  const labels = progressLabels(step, now)
  const pct = step.total ? Math.round((step.done / step.total) * 100) : null
  return (
    <div className="mt-4 flex items-start gap-4">
      <div className="min-w-0 flex-1">
        <div className="mb-2 flex justify-between gap-4 text-sm">
          <span className="min-w-0 break-words">{step.text}</span>
          {pct === null ? (
            <span className="shrink-0 text-muted">{t('ui.inProgress')}</span>
          ) : (
            <span className="font-semibold text-teal-tint">{pct}%</span>
          )}
        </div>
        <div role="progressbar" aria-label={step.text} aria-valuemin={0} aria-valuemax={100}
          aria-valuenow={pct ?? undefined} aria-valuetext={labels.valueText} className="h-2 overflow-hidden rounded-sm bg-line">
          {pct !== null && (
            <motion.div className="h-full origin-left bg-teal-tint" initial={false}
              animate={{ scaleX: pct / 100 }} transition={reduceMotion ? { duration: 0 } : undefined} />
          )}
        </div>
        <div className="mt-2 flex justify-between gap-4 text-sm text-muted">
          <span>{labels.counter}</span>
          <span>{labels.timing}</span>
        </div>
      </div>
      {stop}
    </div>
  )
}

const STATUS_TEXT: Record<Status, string> = { PASS: 'text-pass', FAIL: 'text-fail', 'N/D': 'text-nd' }
const STATUS_FILL: Record<Status, string> = { PASS: 'bg-pass', FAIL: 'bg-fail', 'N/D': 'bg-nd' }

export function StatusText({ status }: { status: Status }) {
  return <span className={`font-semibold ${STATUS_TEXT[status]}`}>{status}</span>
}

export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  const style = { BUY: 'bg-pass/10 text-pass', 'BUY*': 'bg-nd/10 text-nd', 'NO-BUY': 'bg-surface-hover text-secondary' }[verdict]
  return (
    <span className={`inline-block rounded-sm px-2 py-0.5 text-sm font-semibold whitespace-nowrap ${style}`}>
      {verdict}
    </span>
  )
}

const passed = (items: CriterionResult[]) => items.filter((c) => c.status === 'PASS').length
const cells = (items: CriterionResult[]) =>
  items.map((c) => (
    <span
      key={c.name}
      title={`${displayName(c.name)}: ${c.status}${c.value === null ? '' : ` (${c.value})`}${criterionInfo(c.name) ? `
${criterionInfo(c.name)}` : ''}`}
      className={`size-2 rounded-[2px] ${STATUS_FILL[c.status]}`}
    />
  ))

/** One cell per rule, fundamental then technical: the method at a glance. */
export function RuleMatrix({ fundamental, technical }: { fundamental: CriterionResult[]; technical: CriterionResult[] }) {
  const { t } = useTranslation()
  const label = t('ui.matrixLabel', { fp: passed(fundamental), ft: fundamental.length, tp: passed(technical), tt: technical.length })
  return (
    <span role="img" aria-label={label} className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
      {fundamental.length > 0 && <span className="flex flex-wrap gap-0.5 sm:gap-1">{cells(fundamental)}</span>}
      {technical.length > 0 && <span className="flex flex-wrap gap-0.5 sm:gap-1">{cells(technical)}</span>}
    </span>
  )
}

/** One group of rules and how many pass, e.g. "6/7". */
export function RuleGroup({ title, items }: { title: string; items: CriterionResult[] }) {
  const { t } = useTranslation()
  return (
    <span role="img" aria-label={t('ui.groupLabel', { title, passed: passed(items), n: items.length })} className="inline-flex items-center gap-2">
      <span className="flex gap-1">{cells(items)}</span>
      <span className="text-sm text-muted">
        {passed(items)}/{items.length}
      </span>
    </span>
  )
}

export function RuleLegend() {
  return (
    <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-1">
      {(['PASS', 'FAIL', 'N/D'] as Status[]).map((s) => (
        <span key={s} className="inline-flex items-center gap-1.5">
          <span className={`size-2 rounded-[2px] ${STATUS_FILL[s]}`} />
          {s}
        </span>
      ))}
    </span>
  )
}

export function CriteriaTable({
  title,
  items,
  quality,
}: {
  title: string
  items: CriterionResult[]
  quality?: Quality | null // shown last, outside the criteria: never part of the verdict
}) {
  const { t } = useTranslation()
  return (
    <div>
      <h3 className="mb-2 font-semibold text-muted">{title}</h3>
      <TableViewport label={title}>
        <table role="table" className="reflow-table criteria-table w-full table-fixed text-left text-sm">
          <colgroup>
            <col className="w-[26%]" />
            <col className="w-[22%]" />
            <col className="w-[18%]" />
            <col className="w-[10%]" />
            <col />
          </colgroup>
          <thead role="rowgroup" className="text-muted">
            <tr role="row" className="border-b border-line">
              {['colCriterion', 'colValue', 'colThreshold', 'colStatus', 'colNote'].map((label, index) => (
                <th key={label} role="columnheader" scope="col"
                  className={`py-2 font-normal not-last:pr-4 ${index === 1 ? 'text-right' : ''}`}>{t(`ui.${label}`)}</th>
              ))}
            </tr>
          </thead>
          <tbody role="rowgroup">
            {items.map((c) => (
              <tr key={c.name} role="row" className="border-b border-line/60 align-top last:border-0">
                <th role="rowheader" scope="row" className="py-2 pr-4 font-semibold">{displayName(c.name)}<InfoTip name={c.name} /></th>
                <td role="cell" className="py-2 pr-4 text-right wrap-anywhere"><ColumnCaption>{t('ui.colValue')}</ColumnCaption>{c.value ?? 'N/D'}</td>
                <td role="cell" className="py-2 pr-4 text-muted"><ColumnCaption>{t('ui.colThreshold')}</ColumnCaption>{c.threshold}</td>
                <td role="cell" className="py-2 pr-4"><StatusText status={c.status} /></td>
                <td role="cell" data-full className="py-2 text-muted">{c.note}</td>
              </tr>
            ))}
            {quality && (
              <tr role="row" className="align-top">
                <th role="rowheader" scope="row" className="py-2 pr-4 font-semibold">{displayName('Quality')}<InfoTip name="Quality" /></th>
                <td role="cell" className="py-2 pr-4 text-right wrap-anywhere"><ColumnCaption>{t('ui.colValue')}</ColumnCaption>{qualityText(quality)}</td>
                <td role="cell" className="py-2 pr-4 text-muted"><ColumnCaption>{t('ui.colThreshold')}</ColumnCaption>—</td>
                <td role="cell" className="py-2 pr-4 font-semibold text-teal-tint">{t('ui.info')}</td>
                <td role="cell" data-full className="py-2 text-muted">{t('ui.infoNote')}</td>
              </tr>
            )}
          </tbody>
        </table>
      </TableViewport>
    </div>
  )
}

export function PlanDetails({ plan }: { plan: TradePlan }) {
  const { t } = useTranslation()
  const rows: [string, string][] = [
    [t('ui.shares'), t('ui.sharesLine', { n: plan.shares, binding: plan.binding || 'N/D' })],
    [t('ui.positionValue'), fmt(plan.position_value)],
    [t('ui.maxLoss'), fmt(plan.max_loss)],
    [t('ui.effectiveRisk'), `${fmt(plan.effective_risk)} (${plan.risk_band})`],
    [t('ui.trailing10'), fmt(plan.trailing_stop_10w)],
    [t('ui.trailing8'), fmt(plan.trailing_stop_8w)],
  ]
  return (
    <div className="@container/plan min-w-0 rounded-md border border-line bg-well p-4 @min-[22rem]/workspace:p-5">
      <h3 className="mb-4 font-semibold text-muted">{t('ui.planTitle')}</h3>
      {plan.setup_date && (
        <p className="mb-4 text-sm text-muted">
          {t('ui.setupSession')} <time dateTime={plan.setup_date}>{plan.setup_date}</time>
        </p>
      )}
      <div className="mb-5 grid grid-cols-3 gap-2 @min-[22rem]/plan:gap-4">
        {(
          [
            [plan.setup_date ? t('ui.refEntry') : t('ui.entry'), plan.entry, 'text-text'],
            [t('ui.stopLevel'), plan.stop, 'text-fail'],
            [t('ui.target'), plan.target, 'text-pass'],
          ] as const
        ).map(([k, v, color]) => (
          <div key={k}>
            <p className="text-sm text-muted">{k}</p>
            <p className={`text-lg font-semibold wrap-anywhere @min-[22rem]/plan:text-2xl ${color}`}>{fmt(v)}</p>
          </div>
        ))}
      </div>
      <dl className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted">{k}</dt>
            <dd className="text-right wrap-anywhere">{v}</dd>
          </div>
        ))}
      </dl>
      <ul className="mt-6 space-y-1 border-t border-line pt-4 text-sm text-muted">
        {plan.info.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      {plan.discarded && <Message kind="error">{t('ui.discarded', { reason: plan.discarded })}</Message>}
    </div>
  )
}
