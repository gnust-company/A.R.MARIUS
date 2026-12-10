// What a person may do to a machine on the Machines screen (spec 004 FR-006e, FR-006f; spec 005
// FR-028). The server checks every one of these again; the screen only offers what will work.
import type { MachineDTO, OwnedMachineDTO } from './api'

export interface MachineRights {
  /** Take it out of this workspace: its owner, or an owner of the workspace. */
  mayLeave: boolean
  /** Remove it outright, token and all: its owner only. */
  mayRemove: boolean
  /** Change how many runs it holds at once: its owner only (it counts across workspaces). */
  mayTune: boolean
}

export function machineRights(
  machine: Pick<MachineDTO, 'owner_user_id'>,
  me: string | null | undefined,
  myRole: string | null | undefined,
): MachineRights {
  const mine = Boolean(me && machine.owner_user_id && machine.owner_user_id === me)
  return { mayLeave: mine || myRole === 'owner', mayRemove: mine, mayTune: mine }
}

/** The person's own machines that do not serve the workspace on screen yet. */
export function machinesToBringIn(mine: OwnedMachineDTO[], listed: Pick<MachineDTO, 'id'>[]): OwnedMachineDTO[] {
  const here = new Set(listed.map((m) => m.id))
  return mine.filter((m) => !here.has(m.id))
}
