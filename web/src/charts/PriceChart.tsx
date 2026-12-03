import { motion, useReducedMotion } from 'motion/react'

import { fmt } from '../format'
import type { PriceBar } from '../types'
import { computeSparklineDomain, computeSparklinePoints } from './bklitSparkline'

export function PriceChart({ ticker, bars, level, base }: {
  ticker: string
  bars?: PriceBar[]
  level?: { label: string; price: number }
  base?: { type: number; start: string; end: string }
}) {
  const reduceMotion = useReducedMotion()
  if (!bars || bars.length < 2) return null
  const baseStart = base?.start
  const baseEnd = base?.end
  const width = 640
  const height = 160
  const pad = 12
  const closes = bars.map(({ close }) => close)
  const domain = computeSparklineDomain(level ? [...closes, level.price] : closes)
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
          {level && (
            <line x1={pad} x2={width - pad} y1={yOf(level.price)} y2={yOf(level.price)}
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
        {level && <span>{level.label} ${fmt(level.price)} (dashed)</span>}
        {hasBase && (
          <span>Shaded type {base?.type} base from {baseStart} to {baseEnd}</span>
        )}
      </figcaption>
    </figure>
  )
}
