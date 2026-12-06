import { describe, expect, it } from 'vitest'
import { en } from '../src/main/i18n/en'
import { vi } from '../src/main/i18n/vi'

// Strings that are rightly the same in both languages: proper names only.
const SAME_IN_BOTH = new Set(['Armarius'])

function flatten(node: unknown, prefix = ''): Map<string, string> {
  const out = new Map<string, string>()
  for (const [key, value] of Object.entries(node as Record<string, unknown>)) {
    const path = prefix ? `${prefix}.${key}` : key
    if (typeof value === 'string') out.set(path, value)
    else for (const [k, v] of flatten(value, path)) out.set(k, v)
  }
  return out
}

function placeholders(text: string): string[] {
  return [...text.matchAll(/\{\{\s*(\w+)\s*\}\}/g)].map((m) => m[1]).sort()
}

const flatEn = flatten(en)
const flatVi = flatten(vi)

describe('desktop i18n parity', () => {
  it('vi and en have exactly the same keys', () => {
    const missingInVi = [...flatEn.keys()].filter((k) => !flatVi.has(k))
    const missingInEn = [...flatVi.keys()].filter((k) => !flatEn.has(k))
    expect({ missingInVi, missingInEn }).toEqual({ missingInVi: [], missingInEn: [] })
  })

  it('no Vietnamese string is a copy of the English one, except proper names', () => {
    const untranslated = [...flatEn]
      .filter(([key, text]) => flatVi.get(key) === text && !SAME_IN_BOTH.has(text))
      .map(([key]) => key)
    expect(untranslated).toEqual([])
  })

  it('both languages use the same {{placeholders}} for each key', () => {
    const mismatched = [...flatEn]
      .filter(([key]) => flatVi.has(key))
      .filter(([key, text]) => placeholders(text).join() !== placeholders(flatVi.get(key)!).join())
      .map(([key]) => key)
    expect(mismatched).toEqual([])
  })
})
