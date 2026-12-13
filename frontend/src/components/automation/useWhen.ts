import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'

/** A moment in the automation's own zone, short form, in the reader's language. */
export function useWhen(timeZone?: string) {
  const { i18n } = useTranslation()
  return useCallback(
    (iso?: string | null, style: 'short' | 'medium' = 'short') => {
      if (!iso) return ''
      const locale = i18n.language.startsWith('vi') ? 'vi-VN' : 'en-GB'
      const options: Intl.DateTimeFormatOptions = { dateStyle: 'short', timeStyle: style, timeZone }
      try {
        return new Date(iso).toLocaleString(locale, options)
      } catch {
        return new Date(iso).toLocaleString(locale, { dateStyle: 'short', timeStyle: style })
      }
    },
    [i18n.language, timeZone],
  )
}
