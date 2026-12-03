import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'

import { CriteriaTable } from '../components'
import i18n from '../i18n'
import type { CriterionResult } from '../types'

const item = { name: 'Sales growth QOQ', status: 'PASS', value: 12.5, threshold: '> 20%', note: '' } as CriterionResult

// Smoke test: the shared components really render in Italian, with names and popover text translated.
it('renders the criteria table in Italian and back in English', async () => {
  await i18n.changeLanguage('it')
  try {
    const html = renderToStaticMarkup(<CriteriaTable title="x" items={[item]} />)
    expect(html).toContain('Criterio')
    expect(html).toContain('Crescita delle vendite QOQ')
    expect(html).toContain('Informazioni su Crescita delle vendite QOQ')
  } finally {
    await i18n.changeLanguage('en')
  }
  const html = renderToStaticMarkup(<CriteriaTable title="x" items={[item]} />)
  expect(html).toContain('Criterion')
  expect(html).toContain('About Sales growth QOQ')
})
