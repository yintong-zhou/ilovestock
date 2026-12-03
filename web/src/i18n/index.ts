import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'

import { en } from './en'
import { it } from './it'

export const LANGUAGES = [
  { value: 'en', label: 'English' },
  { value: 'it', label: 'Italiano' },
]

const KEY = 'ilovestock.lang'

function saved(): string {
  try {
    const lang = localStorage.getItem(KEY)
    return LANGUAGES.some((l) => l.value === lang) ? lang! : 'en'
  } catch {
    return 'en'
  }
}

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, it: { translation: it } },
  lng: saved(),
  fallbackLng: 'en',
  interpolation: { escapeValue: false }, // React already escapes
})

export function setLanguage(lang: string) {
  void i18n.changeLanguage(lang)
  if (typeof document !== 'undefined') document.documentElement.lang = lang
  try {
    localStorage.setItem(KEY, lang)
  } catch { /* private mode: the choice lasts until reload */ }
}

if (typeof document !== 'undefined') document.documentElement.lang = i18n.language
export default i18n
