import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './i18n/en'
import vi from './i18n/vi'
import { desktopSetLanguage } from './lib/desktop'

// Persist the chosen language so a hard refresh (or a return visit) keeps it. No extra
// dependency: read the stored value up front, and re-save on every `languageChanged`.
const LANG_KEY = 'armarius.lang'
const initialLang =
  (typeof localStorage !== 'undefined' && localStorage.getItem(LANG_KEY)) || 'en'

i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    vi: { translation: vi },
  },
  lng: initialLang,
  fallbackLng: 'en',
  interpolation: { escapeValue: false },
})

// <html lang> follows the language, so screen readers and hyphenation read Vietnamese as such.
if (typeof document !== 'undefined') document.documentElement.lang = initialLang
// Inside the desktop app its own pages (settings, setup) speak the same language as this one
// (spec 004 R10). Outside the app this does nothing.
desktopSetLanguage(initialLang)
i18n.on('languageChanged', (lng) => {
  document.documentElement.lang = lng
  desktopSetLanguage(lng)
  try {
    localStorage.setItem(LANG_KEY, lng)
  } catch {
    // storage unavailable (private mode / disabled) — non-fatal, keep this session's choice in memory
  }
})

export default i18n
