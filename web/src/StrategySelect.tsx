import { Field, inputClass } from './components'
import { entryModeLabels, growthBasisLabels, profileLabels } from './strategy'
import type { Profile, RunMethodOverrides, RunMethods, Strategies } from './types'

const selectClass = `${inputClass} focus-visible:ring-2 focus-visible:ring-teal-tint disabled:opacity-60`

export function StrategySelect({
  profile,
  onChange,
  settings,
  busy,
}: {
  profile: Profile
  onChange: (profile: Profile) => void
  settings: Strategies | null
  busy: boolean
}) {
  const labels = settings?.profiles ?? profileLabels
  const hint = profile === 'improved' && settings?.edgar_configured === false
    ? 'Add your SEC EDGAR contact email to strategies.toml to use iGrowth+.'
    : undefined
  return (
    <Field label="Strategy" hint={hint}>
      <select
        className={selectClass}
        value={profile}
        onChange={(event) => onChange(event.target.value as Profile)}
        disabled={busy}
      >
        {(Object.keys(profileLabels) as Profile[]).map((id) => (
          <option key={id} value={id}>{labels[id]}</option>
        ))}
      </select>
    </Field>
  )
}

export function MethodSelects({ methods, onChange, busy, screening = false }: {
  methods: RunMethodOverrides
  onChange: (selection: RunMethodOverrides) => void
  busy: boolean
  screening?: boolean
}) {
  return (
    <>
      <Field label="Entry point" hint={screening ? 'Used when you open these tickers in Analysis' : undefined}>
        <select className={selectClass} value={methods.entry_mode ?? ''} disabled={busy}
          onChange={(e) => onChange({ entry_mode: e.target.value as RunMethods['entry_mode'] })}>
          {!methods.entry_mode && <option value="" disabled>Use saved default</option>}
          {Object.entries(entryModeLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
      <Field label="Growth basis">
        <select className={selectClass} value={methods.growth_basis ?? ''} disabled={busy}
          onChange={(e) => onChange({ growth_basis: e.target.value as RunMethods['growth_basis'] })}>
          {!methods.growth_basis && <option value="" disabled>Use saved default</option>}
          {Object.entries(growthBasisLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
    </>
  )
}
