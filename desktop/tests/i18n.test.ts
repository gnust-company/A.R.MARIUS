import { describe, expect, it } from 'vitest'
import { resolveLocale, translate } from '../src/main/i18n'

describe('resolveLocale', () => {
  it('prefers the language saved in desktop.json', () => {
    expect(resolveLocale('vi', 'en-US')).toBe('vi')
    expect(resolveLocale('en', 'vi-VN')).toBe('en')
  })

  it('falls back to the system locale when nothing valid is saved', () => {
    expect(resolveLocale(undefined, 'vi-VN')).toBe('vi')
    expect(resolveLocale(null, 'vi')).toBe('vi')
    expect(resolveLocale('fr', 'en-GB')).toBe('en')
    expect(resolveLocale(undefined, 'de-DE')).toBe('en')
  })
})

describe('translate', () => {
  it('fills {{params}} in the chosen language', () => {
    expect(translate('vi', 'unreachable.lead', { url: 'https://a.test' })).toBe(
      'Ứng dụng không tới được https://a.test.',
    )
    expect(translate('en', 'unreachable.lead', { url: 'https://a.test' })).toBe(
      'The app could not reach https://a.test.',
    )
  })

  it('leaves a placeholder alone when its param is missing', () => {
    expect(translate('en', 'setup.checking')).toBe('Checking {{url}}…')
  })
})
