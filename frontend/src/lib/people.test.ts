import { describe, expect, it } from 'vitest'
import { nameOf, peopleIndex, whoDid } from './people'

describe('people index', () => {
  const index = peopleIndex([
    { user_id: 'a', name: 'An Chủ', email: 'an@x.dev' },
    { user_id: 'b', name: '', email: 'binh@x.dev' },
  ])

  it('names a member by name, falling back to their address', () => {
    expect(nameOf(index, 'a', 'Người đã rời')).toBe('An Chủ')
    expect(nameOf(index, 'b', 'Người đã rời')).toBe('binh@x.dev')
  })

  it('says the person left rather than showing an id', () => {
    expect(nameOf(index, 'gone', 'Người đã rời')).toBe('Người đã rời')
    expect(nameOf(index, null, 'Người đã rời')).toBe('Người đã rời')
  })

  it('calls the reader "you" and anyone else by name', () => {
    const labels = { you: 'Bạn', departed: 'Người đã rời' }
    expect(whoDid(index, 'a', 'a', labels)).toBe('Bạn')
    expect(whoDid(index, 'a', 'b', labels)).toBe('An Chủ')
    expect(whoDid(index, 'gone', 'a', labels)).toBe('Người đã rời')
  })
})
