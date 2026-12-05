import { describe, expect, it } from 'vitest'
import { can, mayChangeRole, rolesOffered, type WorkspaceAction } from './permissions'

// Copied by hand from FR-010 of specs/005-thanh-vien-workspace/spec.md, on purpose: a test that
// imported the table it checks would stay green when a cell was wrong.
const FR_010: [WorkspaceAction, boolean, boolean, boolean][] = [
  ['work', true, true, true],
  ['use_own_places', true, true, true],
  ['manage_workspace', true, true, false],
  ['manage_people', true, true, false],
  ['manage_owners', true, false, false],
  ['delete_workspace', true, false, false],
  ['place_on_others_places', true, false, false],
  ['edit_others_agents', true, false, false],
  ['take_over_agents', true, false, false],
  ['manage_others_places', true, false, false],
  ['receive_every_letter', true, false, false],
]

describe('FR-010 on the interface side', () => {
  it.each(FR_010)('%s → owner %s, coordinator %s, member %s', (action, owner, coordinator, member) => {
    expect(can('owner', action)).toBe(owner)
    expect(can('coordinator', action)).toBe(coordinator)
    expect(can('member', action)).toBe(member)
  })

  it('lets nobody do anything before the role has loaded', () => {
    expect(can(undefined, 'work')).toBe(false)
    expect(can(null, 'work')).toBe(false)
  })
})

describe('who may move whom', () => {
  it('lets a coordinator move people between coordinator and member only', () => {
    expect(rolesOffered('coordinator', 'member')).toEqual(['coordinator', 'member'])
    expect(mayChangeRole('coordinator', 'owner')).toBe(false)
    expect(mayChangeRole('coordinator', 'member', 'owner')).toBe(false)
  })

  it('lets an owner give and take the owner role', () => {
    expect(rolesOffered('owner', 'member')).toEqual(['owner', 'coordinator', 'member'])
    expect(mayChangeRole('owner', 'owner', 'member')).toBe(true)
  })

  it('lets a member move nobody', () => {
    expect(rolesOffered('member', 'member')).toEqual([])
  })
})
