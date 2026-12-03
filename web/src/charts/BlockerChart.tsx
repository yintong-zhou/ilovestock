import { motion, useReducedMotion } from 'motion/react'

import { InfoTip } from '../components'
import { buildSparklineBarSegment } from './bklitSparkline'

export default function BlockerChart({ ranked, total }: { ranked: [string, number][]; total: number }) {
  const reduceMotion = useReducedMotion()

  return (
    <figure className="criteria-chart" aria-label="Share of analyzed tickers blocked by each criterion">
      <div className="criteria-chart-row pb-2 text-xs text-muted" aria-hidden="true">
        <div className="criteria-chart-axis flex justify-between">
          <span>0%</span><span>25%</span><span>50%</span><span>75%</span><span>100%</span>
        </div>
      </div>
      <ol className="divide-y divide-line border-y border-line">
        {ranked.map(([name, count]) => {
          const percent = 100 * count / total
          const path = buildSparklineBarSegment(8, 10, 100 - percent, 100, 1)
          return (
            <li key={name} className="criteria-chart-row min-h-11 gap-y-1 py-2">
              <span className="col-start-1 row-start-1 min-w-0 text-sm wrap-break-word text-secondary">{name}<InfoTip name={name} /></span>
              <div className="criteria-chart-plot h-5" aria-hidden="true">
                <motion.div className="h-full origin-left" initial={reduceMotion ? false : { scaleX: 0 }}
                  animate={{ scaleX: 1 }} transition={reduceMotion ? { duration: 0 } : { duration: 0.36 }}>
                  <svg viewBox="0 0 100 16" preserveAspectRatio="none" className="block size-full">
                    <path d={path} transform="matrix(0 1 -1 0 100 0)"
                      className={count === ranked[0][1] ? 'fill-teal-tint' : 'fill-teal-tint/55'} />
                  </svg>
                </motion.div>
              </div>
              <span className="col-start-[-2] row-start-1 text-right text-sm font-semibold text-text">
                {count.toLocaleString('en-US')}<span className="sr-only"> of {total.toLocaleString('en-US')} tickers</span>
              </span>
            </li>
          )
        })}
      </ol>
      <figcaption className="mt-3 text-sm text-muted">Share of all analyzed tickers. A ticker can fail several criteria.</figcaption>
    </figure>
  )
}
