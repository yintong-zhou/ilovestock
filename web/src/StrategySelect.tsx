import { Field } from './components'
import { Dropdown } from './Dropdown'
import { entryModeLabels, growthBasisLabels, profileLabels } from './strategy'
import type { Profile, RunMethodOverrides, RunMethods, Strategies } from './types'

const profiles = Object.keys(profileLabels) as Profile[]
const entryOptions = (Object.keys(entryModeLabels) as RunMethods['entry_mode'][]).map(
  (value) => ({ value, label: entryModeLabels[value] }),
)
const growthOptions = (Object.keys(growthBasisLabels) as RunMethods['growth_basis'][]).map(
  (value) => ({ value, label: growthBasisLabels[value] }),
)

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
  let hint: string | undefined
  if (profile === 'improved' && settings) {
    hint = settings.plus_use_sec
      ? settings.edgar_configured
        ? 'Fundamentals from SEC EDGAR filings.'
        : 'Add a contact email in Settings to use SEC EDGAR.'
      : 'Fundamentals from Yahoo Finance.'
  }
  return (
    <Field label="Strategy" hint={hint}>
      <Dropdown
        value={profile}
        options={profiles.map((value) => ({ value, label: labels[value] }))}
        onChange={onChange}
        disabled={busy}
      />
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
        <Dropdown value={methods.entry_mode} options={entryOptions} disabled={busy}
          placeholder="Use saved default" onChange={(entry_mode) => onChange({ entry_mode })} />
      </Field>
      <Field label="Growth basis">
        <Dropdown value={methods.growth_basis} options={growthOptions} disabled={busy}
          placeholder="Use saved default" onChange={(growth_basis) => onChange({ growth_basis })} />
      </Field>
    </>
  )
}
