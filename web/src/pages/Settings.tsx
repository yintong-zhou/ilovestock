import { type FormEvent, useEffect, useState } from 'react'

import { useTranslation } from 'react-i18next'

import { ApiError, api } from '../api'
import { Button, Field, inputClass, Message, PageHeader, Panel } from '../components'
import { Dropdown } from '../Dropdown'
import { LANGUAGES, setLanguage } from '../i18n'
import type { AppConfig } from '../types'

type NumKey = { [K in keyof AppConfig]: AppConfig[K] extends number ? K : never }[keyof AppConfig]

const GROUPS: { title: string; fields: [NumKey, string, string?][] }[] = [
  {
    title: 'Portfolio and risk',
    fields: [
      ['capital', 'Capital'],
      ['risk_pct', 'Max loss per trade (%)', 'Below 0.5 very conservative, 0.5–1 moderate, 1–2 aggressive. Above 2 is rejected.'],
      ['max_position_pct', 'Max weight per stock (%)', 'Method limit: above 10 is rejected.'],
      ['r_multiple', 'Take profit (multiple of R)', 'Below 2 every trade is discarded.'],
    ],
  },
  {
    title: 'Fundamental thresholds',
    fields: [
      ['sales_growth_min', 'Min sales growth (%)'],
      ['eps_growth_min', 'Min EPS growth (%)'],
      ['roe_min', 'Min ROE (%)'],
      ['institutional_own_max', 'Max institutional ownership (%)'],
    ],
  },
  {
    title: 'Market cap bands (upper bound, millions USD)',
    fields: [
      ['nano_max', 'Nano'],
      ['micro_max', 'Micro'],
      ['small_max', 'Small'],
      ['mid_max', 'Mid'],
      ['large_max', 'Large'],
    ],
  },
  {
    title: 'Screener',
    fields: [
      ['max_candidates', 'Max candidates', 'Each takes a few seconds: 100 is about 5 minutes. 1 to 500.'],
      ['max_candidates_large', 'Max candidates with large and giant caps', 'Used when the Screener includes large and giant caps. 1 to 500.'],
    ],
  },
]

// Whole numbers from 1 to 500 (config.py MAX_SCREEN_CANDIDATES); every other field takes decimals.
const WHOLE: NumKey[] = ['max_candidates', 'max_candidates_large']

// One grid for every settings panel, so fields line up from panel to panel.
const GRID = 'form-grid gap-x-6 @min-[26rem]/panel:grid-cols-2 @min-[44rem]/panel:grid-cols-3'

function PinForm({ onApiError }: { onApiError: (e: unknown) => void }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [msg, setMsg] = useState<{ kind: 'error' | 'info'; text: string } | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    try {
      await api.changePin(current, next)
      setMsg({ kind: 'info', text: 'PIN changed. Other open tabs need the new PIN.' })
      setCurrent('')
      setNext('')
    } catch (err) {
      // 422 = a PIN that is not 4-8 digits (Pydantic's detail is not readable); 401 and 429 keep their text
      const short = err instanceof ApiError && err.status === 422
      setMsg({ kind: 'error', text: short ? 'PINs are 4 to 8 digits.' : (err as Error).message })
      onApiError(err)
    }
  }

  const pinInput = (value: string, set: (v: string) => void) => (
    <input className={inputClass} type="password" inputMode="numeric" autoComplete="off" maxLength={8}
      value={value} onChange={(e) => set(e.target.value.replace(/\D/g, ''))} />
  )
  return (
    <Panel title="PIN">
      <form onSubmit={submit} className={GRID}>
        <Field label="Current PIN">{pinInput(current, setCurrent)}</Field>
        <Field label="New PIN" hint="4 to 8 digits">{pinInput(next, setNext)}</Field>
        <div className="form-action @min-[26rem]/panel:col-span-2 @min-[44rem]/panel:col-span-1">
          <Button type="submit" disabled={!current || !next}>
            Change PIN
          </Button>
        </div>
      </form>
      {msg && <Message kind={msg.kind}>{msg.text}</Message>}
    </Panel>
  )
}

export default function Settings({ onApiError, onSaved }: {
  onApiError: (e: unknown) => void
  onSaved: () => void
}) {
  const { t, i18n } = useTranslation()
  const [cfg, setCfg] = useState<AppConfig | null>(null)
  const [msg, setMsg] = useState<{ kind: 'error' | 'info'; text: string } | null>(null)

  useEffect(() => {
    api.getConfig().then(setCfg, (err) => {
      setMsg({ kind: 'error', text: err.message })
      onApiError(err)
    })
  }, [onApiError])

  async function save(e: FormEvent) {
    e.preventDefault()
    if (!cfg) return
    try {
      setCfg(await api.putConfig(cfg))
      setMsg({ kind: 'info', text: 'Settings saved.' })
      onSaved()
    } catch (err) {
      setMsg({ kind: 'error', text: (err as Error).message })
      onApiError(err)
    }
  }

  return (
    <>
      <PageHeader title={t('nav.settings')}>
        {t('settings.subtitle')}
      </PageHeader>
      <Panel title={t('settings.language')}>
        <Field label={t('settings.language')} hint={t('settings.languageHint')}>
          <Dropdown value={i18n.language} options={LANGUAGES} onChange={setLanguage} />
        </Field>
      </Panel>
      <PinForm onApiError={onApiError} />
      {cfg && (
        <form onSubmit={save}>
          <Panel title="iGrowth+">
            <div className={GRID}>
              <Field label="Fundamentals source" hint="SEC EDGAR adds multi-quarter filing checks.">
                <Dropdown
                  value={cfg.plus_use_sec ? 'sec' : 'yahoo'}
                  options={[{ value: 'yahoo', label: 'Yahoo Finance' }, { value: 'sec', label: 'SEC EDGAR' }]}
                  onChange={(source) => setCfg({ ...cfg, plus_use_sec: source === 'sec' })}
                />
              </Field>
              <Field label="SEC EDGAR contact email"
                hint={cfg.plus_use_sec
                  ? 'iGrowth+ includes this email with requests to SEC EDGAR.'
                  : 'Optional. Enables SEC EDGAR as a fallback for missing dilution data and shares this email with the SEC.'}>
                <input className={inputClass} type="email" autoComplete="email" spellCheck={false}
                  placeholder="you@example.com" value={cfg.sec_contact_email}
                  onChange={(e) => setCfg({ ...cfg, sec_contact_email: e.target.value })} />
              </Field>
            </div>
          </Panel>
          {GROUPS.map((g) => (
            <Panel key={g.title} title={g.title}>
              <div className={GRID}>
                {g.fields.map(([key, label, hint]) => (
                  <Field key={key} label={label} hint={hint}>
                    <input className={inputClass} type="number" required value={Number.isNaN(cfg[key]) ? '' : cfg[key]}
                      {...(WHOLE.includes(key) ? { step: 1, min: 1, max: 500 } : { step: 'any' })}
                      onChange={(e) => setCfg({ ...cfg, [key]: e.target.valueAsNumber })} />
                  </Field>
                ))}
              </div>
            </Panel>
          ))}
          <Panel title="Network">
            <Field label="Proxies (one URL per line)"
              hint="Finviz and Yahoo use these in order; on errors the next one. If every proxy fails, the request goes direct and those sites see your IP (each switch is in the error log). SEC EDGAR always connects directly.">
              <textarea className={inputClass} rows={4} spellCheck={false}
                placeholder="http://user:pass@host:8080" value={cfg.proxies.join('\n')}
                onChange={(e) => setCfg({ ...cfg, proxies: e.target.value.split('\n') })} />
            </Field>
          </Panel>
          <div className="flex flex-wrap items-center gap-4">
            <Button type="submit" className="touch-action">Save settings</Button>
          </div>
          {msg && <Message kind={msg.kind}>{msg.text}</Message>}
        </form>
      )}
      {!cfg && msg && <Message kind={msg.kind}>{msg.text}</Message>}
    </>
  )
}
