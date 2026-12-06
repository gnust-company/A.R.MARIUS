// Small i18n for the app's own local pages (research R10, constitution VI).
// Deliberately free of any `electron` import so it runs under plain Node in vitest:
// the caller passes in the saved setting (desktop.json `language`) and `app.getLocale()`.
import { en, type Messages } from './en'
import { vi } from './vi'

export type Locale = 'vi' | 'en'

export const dictionaries: Record<Locale, Messages> = { vi, en }

type Leaves<T, Prefix extends string = ''> = {
  [K in keyof T & string]: T[K] extends string ? `${Prefix}${K}` : Leaves<T[K], `${Prefix}${K}.`>
}[keyof T & string]

/** Every dotted key that resolves to a string, e.g. `setup.title`. */
export type MessageKey = Leaves<Messages>

export type Params = Record<string, string | number>

/**
 * The language to show. A saved choice (`vi` or `en` in desktop.json) wins; otherwise the
 * system locale decides: any `vi*` locale gives Vietnamese, everything else English.
 */
export function resolveLocale(saved: string | null | undefined, systemLocale: string): Locale {
  if (saved === 'vi' || saved === 'en') return saved
  return systemLocale.toLowerCase().startsWith('vi') ? 'vi' : 'en'
}

function lookup(dict: Messages, key: string): string | undefined {
  let node: unknown = dict
  for (const part of key.split('.')) {
    if (node === null || typeof node !== 'object') return undefined
    node = (node as Record<string, unknown>)[part]
  }
  return typeof node === 'string' ? node : undefined
}

function interpolate(template: string, params?: Params): string {
  if (!params) return template
  return template.replace(/\{\{\s*(\w+)\s*\}\}/g, (match, name: string) =>
    name in params ? String(params[name]) : match,
  )
}

/** Translate in an explicit locale. Falls back to English, then to the key itself. */
export function translate(locale: Locale, key: MessageKey, params?: Params): string {
  const text = lookup(dictionaries[locale], key) ?? lookup(en, key) ?? key
  return interpolate(text, params)
}

let current: Locale = 'en'

export function setLocale(locale: Locale): void {
  current = locale
}

export function getLocale(): Locale {
  return current
}

/** Translate in the current locale (see `setLocale`). */
export function t(key: MessageKey, params?: Params): string {
  return translate(current, key, params)
}
