import { describe, expect, it } from 'vitest'
import { machineRights, machinesToBringIn } from './machineRights'
import type { OwnedMachineDTO } from './api'

describe('what a person may do to a machine (spec 004 FR-006e, FR-006f)', () => {
  it('its owner may do everything', () => {
    expect(machineRights({ owner_user_id: 'u1' }, 'u1', 'member')).toEqual({ mayLeave: true, mayRemove: true, mayTune: true })
  })

  it('an owner of the workspace may only take someone else\'s machine out of this workspace', () => {
    expect(machineRights({ owner_user_id: 'u2' }, 'u1', 'owner')).toEqual({ mayLeave: true, mayRemove: false, mayTune: false })
  })

  it('anyone else may do nothing', () => {
    expect(machineRights({ owner_user_id: 'u2' }, 'u1', 'member')).toEqual({ mayLeave: false, mayRemove: false, mayTune: false })
    expect(machineRights({ owner_user_id: null }, 'u1', 'manager')).toEqual({ mayLeave: false, mayRemove: false, mayTune: false })
    expect(machineRights({ owner_user_id: 'u1' }, null, 'member')).toEqual({ mayLeave: false, mayRemove: false, mayTune: false })
  })
})

describe('machines to bring into this workspace (FR-006b)', () => {
  const mine = (id: string): OwnedMachineDTO => ({ id, display_name: id, platform: 'linux/amd64', linked_by: 'desktop', reachable: true })

  it('are the person\'s own that are not here yet', () => {
    expect(machinesToBringIn([mine('a'), mine('b'), mine('c')], [{ id: 'b' }, { id: 'z' }]).map((m) => m.id)).toEqual(['a', 'c'])
  })

  it('are none when all of them are here, or there are none', () => {
    expect(machinesToBringIn([mine('a')], [{ id: 'a' }])).toEqual([])
    expect(machinesToBringIn([], [{ id: 'a' }])).toEqual([])
  })
})
