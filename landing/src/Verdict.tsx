import { motion, useReducedMotion } from 'motion/react'
import { useState } from 'react'

import { PLAN, SAMPLES, SCORECARD, STRATEGIES, type Status } from './data'

const STEP = 0.26 // seconds between two criteria resolving
const TONE: Record<Status, string> = {
  PASS: 'bg-pass/15 text-pass',
  FAIL: 'bg-fail/15 text-fail',
  'N/D': 'bg-nd/15 text-nd',
}

export default function Verdict() {
  const [i, setI] = useState(SAMPLES.length)
  const reduce = useReducedMotion()
  const s = SAMPLES[i]
  const t = (delay: number) => (reduce ? { duration: 0 } : { delay, duration: 0.3, ease: 'easeOut' as const })
  const end = s ? s.rows.length * STEP + 0.25 : 0
  const reasons = s?.rows.filter((r) => r.status !== 'PASS') ?? []

  return (
    <section aria-label="Strategy examples" className="overflow-hidden rounded-md border border-edge bg-ink text-mist">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-edge p-4">
        <div>
          <p className="font-heading text-lg font-bold">{s?.ticker ?? 'SMPL'}</p>
          <p className="text-sm text-soft">Illustrative example</p>
        </div>
        <div role="group" aria-label="Choose a strategy example" className="flex flex-wrap gap-1 rounded-md bg-well p-1">
          {STRATEGIES.map((strategy, n) => (
            <button
              key={strategy.name}
              type="button"
              aria-pressed={n === i}
              onClick={() => setI(n)}
              className="relative min-h-11 cursor-pointer rounded-sm px-2.5 text-sm font-semibold whitespace-nowrap text-mist transition-colors hover:text-white sm:px-3"
            >
              {n === i && (
                <motion.span
                  layoutId="sample-pill"
                  className="absolute inset-0 rounded-sm bg-teal"
                  transition={{ type: 'spring', bounce: 0.15, duration: 0.4 }}
                />
              )}
              <span className="relative">{strategy.name}</span>
            </button>
          ))}
        </div>
      </header>

      {s ? (
        <>
          {/* key remounts the list, so the sequence plays again for each sample */}
          <ul key={s.ticker} className="divide-y divide-edge px-4">
            {s.rows.map((r, n) => (
              <motion.li
                key={r.name}
                initial={{ opacity: 0, x: -8 }}
                animate={{ opacity: 1, x: 0 }}
                transition={t(n * STEP)}
                className="grid grid-cols-[1fr_auto_3.5rem] items-center gap-x-3 py-2 sm:grid-cols-[1fr_5rem_3.5rem] sm:gap-x-4"
              >
                <span>
                  {r.name}
                </span>
                <span className="text-right sm:order-none">{r.value}</span>
                <span className="relative h-6">
                  <motion.span
                    aria-hidden
                    initial={{ opacity: 1 }}
                    animate={{ opacity: 0 }}
                    transition={t(n * STEP + 0.15)}
                    className="absolute inset-y-0 right-0 grid w-12 place-items-center"
                  >
                    <span className="size-1.5 rounded-full bg-soft" />
                  </motion.span>
                  <motion.span
                    initial={{ opacity: 0, scale: 0.5 }}
                    animate={{ opacity: 1, scale: 1 }}
                    transition={reduce ? { duration: 0 } : { delay: n * STEP + 0.18, type: 'spring', stiffness: 500, damping: 24 }}
                    className={`absolute inset-y-0 right-0 grid place-items-center rounded-sm px-2 text-sm font-semibold ${TONE[r.status]}`}
                  >
                    {r.status}
                  </motion.span>
                </span>
              </motion.li>
            ))}
          </ul>

          <motion.footer
            key={`${s.ticker}-verdict`}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={t(end)}
            className="min-h-36 border-t border-edge bg-panel p-4"
          >
            <p className="flex items-baseline gap-3">
              <motion.span
                initial={{ scale: 0.8 }}
                animate={{ scale: 1 }}
                transition={reduce ? { duration: 0 } : { delay: end, type: 'spring', stiffness: 400, damping: 18 }}
                className={`font-heading text-3xl font-bold ${s.buy ? 'text-pass' : 'text-fail'}`}
              >
                {s.buy ? 'BUY' : 'NO-BUY'}
              </motion.span>
              <span className="text-soft">
                {s.buy ? 'Every criterion passed.' : `${reasons.length} criteria did not pass:`}
              </span>
            </p>
            {s.buy ? (
              <dl className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
                {[
                  ['Entry', PLAN.entry.toFixed(2)],
                  ['Stop', PLAN.stop.toFixed(2)],
                  ['Target', PLAN.target.toFixed(2)],
                  ['Shares', String(PLAN.shares)],
                ].map(([k, v]) => (
                  <div key={k}>
                    <dt className="text-sm text-soft">{k}</dt>
                    <dd className="font-semibold">{v}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <ul className="mt-3 space-y-1 text-sm">
                {reasons.map((r) => (
                  <li key={r.name}>
                    {r.name}: <span className={r.status === 'FAIL' ? 'text-fail' : 'text-nd'}>{r.status}</span>
                  </li>
                ))}
              </ul>
            )}
          </motion.footer>
        </>
      ) : (
        <motion.div
          initial={reduce ? false : { opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={t(0)}
        >
          <div className="flex items-start justify-between gap-4 px-4 py-6 sm:px-6">
            <div>
              <p className="text-sm text-soft">iGrowth+ score</p>
              <p className="mt-1 font-heading text-4xl font-bold text-white">
                {SCORECARD.reduce((total, [, points]) => total + points, 0)}
                <span className="ml-1 text-base font-semibold text-soft">/100</span>
              </p>
            </div>
            <span className="rounded-sm bg-pass/15 px-2 py-1 text-sm font-semibold text-pass">Primary tier</span>
          </div>
          <dl className="divide-y divide-edge border-t border-edge px-4 sm:px-6">
            {SCORECARD.map(([name, points]) => (
              <div key={name} className="flex items-center justify-between gap-3 py-3">
                <dt>{name}</dt>
                <dd className="tabular-nums">{points} pts</dd>
              </div>
            ))}
          </dl>
          <dl className="grid gap-3 border-t border-edge bg-panel p-4 sm:grid-cols-3 sm:px-6">
            <div><dt className="text-sm text-soft">Market regime</dt><dd className="font-semibold">Full</dd></div>
            <div><dt className="text-sm text-soft">Entry signal</dt><dd className="font-semibold">Breakout</dd></div>
            <div><dt className="text-sm text-soft">Entry status</dt><dd className="font-semibold">Opening price pending</dd></div>
          </dl>
        </motion.div>
      )}
    </section>
  )
}
