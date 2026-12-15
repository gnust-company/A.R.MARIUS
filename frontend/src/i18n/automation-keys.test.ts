import { expect, it } from 'vitest'
import { en } from './en'
import { vi } from './vi'

function keys(tree: object, prefix = ''): string[] {
  return Object.entries(tree).flatMap(([key, value]) => {
    const path = prefix + key
    if (value && typeof value === 'object') return keys(value, path + '.')
    expect(typeof value).toBe('string')
    expect(value.trim(), path).not.toBe('')
    return [path]
  }).sort()
}

it('provides the same automation labels in Vietnamese and English', () => {
  expect(keys(vi.automation)).toEqual(keys(en.automation))
})
