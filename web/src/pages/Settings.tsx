import { type FormEvent, useEffect, useState } from 'react'

import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'

import { ApiError, api } from '../api'
import { Button, Field, inputClass, Message, PageHeader, Panel } from '../components'
import { Dropdown } from '../Dropdown'
import { LANGUAGES, setLanguage } from '../i18n'
import type { AppConfig } from '../types'

type NumKey = { [K in keyof AppConfig]: AppConfig[K] extends number ? K : never }[keyof AppConfig]

const groups = (t: TFunction): { title: string; fields: [NumKey, string, string?][] }[] => [
  {
    title: t('form.portfolioRisk'),
    fields: [
      ['capital', t('form.capital')],
      ['risk_pct', t('form.riskPct'), t('form.riskHint')],
      ['max_position_pct', t('form.maxPosition'), t('form.maxPositionHint')],
      ['r_multiple', t('form.rMultiple'), t('form.rMultipleHint')],
    ],
  },
  {
    title: t('form.thresholds'),
    fields: [
      ['sales_growth_min', t('form.salesGrowth')],
      ['eps_growth_min', t('form.epsGrowth')],
      ['roe_min', t('form.roe')],
      ['institutional_own_max', t('form.institutional')],
    ],
  },
  {
    title: t('form.bands'),
    fields: [
      ['nano_max', t('form.nano')],
      ['micro_max', t('form.micro')],
      ['small_max', t('form.small')],
      ['mid_max', t('form.mid')],
      ['large_max', t('form.large')],
    ],
  },
  {
    title: t('form.screener'),
    fields: [
      ['max_candidates', t('form.maxCandidates'), t('form.maxCandidatesHint')],
      ['max_candidates_large', t('form.maxCandidatesLarge'), t('form.maxCandidatesLargeHint')],
    ],
  },
]

// Whole numbers from 1 to 500 (config.py MAX_SCREEN_CANDIDATES); every other field takes decimals.
const WHOLE: NumKey[] = ['max_candidates', 'max_candidates_large']

// One grid for every settings panel, so fields line up from panel to panel.
const GRID = 'form-grid gap-x-6 @min-[26rem]/panel:grid-cols-2 @min-[44rem]/panel:grid-cols-3'

function PinForm({ onApiError }: { onApiError: (e: unknown) => void }) {
  const { t } = useTranslation()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [msg, setMsg] = useState<{ kind: 'error' | 'info'; text: string } | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    try {
      await api.changePin(current, next)
      setMsg({ kind: 'info', text: t('pin.changed') })
      setCurrent('')
      setNext('')
    } catch (err) {
      // 422 = a PIN that is not 4-8 digits (Pydantic's detail is not readable); 401 and 429 keep their text
      const short = err instanceof ApiError && err.status === 422
      setMsg({ kind: 'error', text: short ? t('pin.short') : (err as Error).message })
      onApiError(err)
    }
  }

  const pinInput = (value: string, set: (v: string) => void) => (
    <input className={inputClass} type="password" inputMode="numeric" autoComplete="off" maxLength={8}
      value={value} onChange={(e) => set(e.target.value.replace(/\D/g, ''))} />
  )
  return (
    <Panel title={t('pin.title')}>
      <form onSubmit={submit} className={GRID}>
        <Field label={t('pin.current')}>{pinInput(current, setCurrent)}</Field>
        <Field label={t('pin.next')} hint={t('pin.hint')}>{pinInput(next, setNext)}</Field>
        <div className="form-action @min-[26rem]/panel:col-span-2 @min-[44rem]/panel:col-span-1">
          <Button type="submit" disabled={!current || !next}>
            {t('pin.change')}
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
              <Field label={t('form.source')} hint={t('form.sourceHint')}>
                <Dropdown
                  value={cfg.plus_source}
                  options={[
                    { value: 'auto', label: t('form.sourceAuto') },
                    { value: 'yahoo', label: 'Yahoo Finance' },
                    { value: 'sec', label: 'SEC EDGAR' },
                  ]}
                  onChange={(source) => setCfg({ ...cfg, plus_source: source })}
                />
              </Field>
              <Field label={t('form.secEmail')}
                hint={cfg.plus_source !== 'yahoo'
                  ? t('form.secEmailOn')
                  : t('form.secEmailOff')}>
                <input className={inputClass} type="email" autoComplete="email" spellCheck={false}
                  placeholder="you@example.com" value={cfg.sec_contact_email}
                  onChange={(e) => setCfg({ ...cfg, sec_contact_email: e.target.value })} />
              </Field>
            </div>
          </Panel>
          {groups(t).map((g) => (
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
          <Panel title={t('form.network')}>
            <Field label={t('form.proxies')} hint={t('form.proxiesHint')}>
              <textarea className={inputClass} rows={4} spellCheck={false}
                placeholder="http://user:pass@host:8080" value={cfg.proxies.join('\n')}
                onChange={(e) => setCfg({ ...cfg, proxies: e.target.value.split('\n') })} />
            </Field>
          </Panel>
          <div className="flex flex-wrap items-center gap-4">
            <Button type="submit" className="touch-action">{t('form.save')}</Button>
          </div>
          {msg && <Message kind={msg.kind}>{msg.text}</Message>}
        </form>
      )}
      {!cfg && msg && <Message kind={msg.kind}>{msg.text}</Message>}
    </>
  )
}
