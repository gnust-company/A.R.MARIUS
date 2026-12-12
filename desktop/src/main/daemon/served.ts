// Which workspaces this machine serves, for the settings page (spec 004 FR-014, T058).
//
// The daemon keeps the server's last answer about its workplaces in `state.json`, one workplace
// per agent CLI per workspace, each with the workspace it is in. That gives the workspaces by id
// only. Their names come from the web UI of the person signed in to the app (the bridge's
// `knownWorkspaces`): this is the machine owner looking at their own machine, so nothing here
// reaches the web UI of any workspace (FR-006d). The names live in memory only and are dropped
// on sign-out (FR-007).
import type { ServedWorkspace } from '../../shared/bridge'

/** More than anyone belongs to; a bigger list is not from the web UI and is ignored. */
const MAX_WORKSPACES = 500
const MAX_NAME = 200

/** The `{ id, name }` list the web UI sent, as a map, or null when it is not such a list. */
export function knownWorkspaceNames(input: unknown): Map<string, string> | null {
  if (!Array.isArray(input) || input.length > MAX_WORKSPACES) return null
  const names = new Map<string, string>()
  for (const item of input) {
    if (!item || typeof item !== 'object') return null
    const { id, name } = item as { id?: unknown; name?: unknown }
    if (typeof id !== 'string' || id === '' || id.length > 64 || typeof name !== 'string') return null
    names.set(id, name.slice(0, MAX_NAME))
  }
  return names
}

/** The workspaces in `state.json`'s workplaces, in the order the server listed them, each with
 *  how many of its runtimes are on this machine and how many are ready. */
export function servedWorkspaces(workplaces: unknown, names: ReadonlyMap<string, string>): ServedWorkspace[] {
  if (!Array.isArray(workplaces)) return []
  const served = new Map<string, ServedWorkspace>()
  for (const item of workplaces) {
    if (!item || typeof item !== 'object') continue
    const { workspace_id: id, ready } = item as { workspace_id?: unknown; ready?: unknown }
    // A server older than spec 004 sends no workspace: nothing to say which one it is.
    if (typeof id !== 'string' || id === '') continue
    let entry = served.get(id)
    if (!entry) {
      entry = { id, name: names.get(id) ?? null, runtimes: 0, ready: 0 }
      served.set(id, entry)
    }
    entry.runtimes += 1
    if (ready === true) entry.ready += 1
  }
  return [...served.values()]
}
