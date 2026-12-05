// What each workspace role may do — spec 005 FR-010, the interface's copy.
//
// The server holds the real table (`backend/armarius/domain/entities/membership.py`) and its
// answer is the one that counts. This copy exists so a button a role cannot use is never
// drawn in the first place, rather than drawn and then refused. The action names match the
// server's one for one, so a change to the table is a change to both files with the same words.

export type WorkspaceRole = 'owner' | 'coordinator' | 'member'

export const WORKSPACE_ROLES: readonly WorkspaceRole[] = ['owner', 'coordinator', 'member']

export type WorkspaceAction =
  | 'work'
  | 'use_own_places'
  | 'manage_workspace'
  | 'manage_people'
  | 'manage_owners'
  | 'delete_workspace'
  | 'place_on_others_places'
  | 'edit_others_agents'
  | 'take_over_agents'
  | 'manage_others_places'
  | 'receive_every_letter'

const EVERYONE: readonly WorkspaceRole[] = ['owner', 'coordinator', 'member']
const MANAGERS: readonly WorkspaceRole[] = ['owner', 'coordinator']
const OWNERS: readonly WorkspaceRole[] = ['owner']

// FR-010, row by row. A coordinator is above a member on exactly the two management rows.
const ALLOWED: Record<WorkspaceAction, readonly WorkspaceRole[]> = {
  work: EVERYONE,
  use_own_places: EVERYONE,
  manage_workspace: MANAGERS,
  manage_people: MANAGERS,
  manage_owners: OWNERS,
  delete_workspace: OWNERS,
  place_on_others_places: OWNERS,
  edit_others_agents: OWNERS,
  take_over_agents: OWNERS,
  manage_others_places: OWNERS,
  receive_every_letter: OWNERS,
}

/** Whether `role` may do `action`. No role (not loaded yet) may do nothing. */
export function can(role: WorkspaceRole | null | undefined, action: WorkspaceAction): boolean {
  return role != null && ALLOWED[action].includes(role)
}

export function isWorkspaceRole(value: unknown): value is WorkspaceRole {
  return typeof value === 'string' && (WORKSPACE_ROLES as readonly string[]).includes(value)
}
