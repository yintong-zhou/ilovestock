import { Field, inputClass } from './components'
import { profileLabels } from './strategy'
import type { Profile, Strategies } from './types'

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
    ? 'Set sec_user_agent in strategies.toml to enable EDGAR filings.'
    : undefined
  return (
    <Field label="Strategy" hint={hint}>
      <select
        className={`${inputClass} focus-visible:ring-2 focus-visible:ring-teal-tint disabled:opacity-60`}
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
