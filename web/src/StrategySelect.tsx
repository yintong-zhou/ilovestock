import { useTranslation } from 'react-i18next'

import { Field } from './components'
import { Dropdown } from './Dropdown'
import { entryModeLabels, growthBasisLabels, profileLabels } from './strategy'
import type { Profile, RunMethodOverrides, RunMethods, Strategies } from './types'

const profiles = Object.keys(profileLabels) as Profile[]
const entryKeys = Object.keys(entryModeLabels) as RunMethods['entry_mode'][]
const growthKeys = Object.keys(growthBasisLabels) as RunMethods['growth_basis'][]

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
  const { t } = useTranslation()
  const labels = settings?.profiles ?? profileLabels
  let hint: string | undefined
  if (profile === 'improved' && settings) {
    hint = settings.plus_source === 'yahoo'
      ? t('strategy.yahoo')
      : !settings.edgar_configured
        ? t('strategy.secMissing')
        : settings.plus_source === 'sec' ? t('strategy.secOk') : t('strategy.auto')
  }
  return (
    <Field label={t('strategy.label')} hint={hint}>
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
  const { t } = useTranslation()
  const entryOptions = entryKeys.map((value) => ({ value, label: entryModeLabels[value] }))
  const growthOptions = growthKeys.map((value) => ({ value, label: growthBasisLabels[value] }))
  return (
    <>
      <Field label={t('strategy.entryPoint')} info="Entry point" hint={screening ? t('strategy.entryHint') : undefined}>
        <Dropdown value={methods.entry_mode} options={entryOptions} disabled={busy}
          placeholder={t('strategy.useDefault')} onChange={(entry_mode) => onChange({ entry_mode })} />
      </Field>
      <Field label={t('strategy.growthBasis')} info="Growth basis">
        <Dropdown value={methods.growth_basis} options={growthOptions} disabled={busy}
          placeholder={t('strategy.useDefault')} onChange={(growth_basis) => onChange({ growth_basis })} />
      </Field>
    </>
  )
}
