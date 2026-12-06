// Linking this machine from the signed-in window (FR-006, FR-007, FR-007a, research R6).
//
// The person's access token is used exactly once, for `POST /v1/machines/self-link`, and is
// never written anywhere. From then on the daemon holds a machine token of its own.
import { readFileSync, rmSync } from 'node:fs'
import { writeFileAtomic } from '../config'
import type { DaemonPhase } from '../../shared/bridge'
import type { DaemonCommands } from './commands'
import type { DaemonPaths } from './paths'

export interface SelfLinkBody {
  machine_id: string | null
  display_name: string
  platform: string
  linked_by: 'desktop'
}

export type SelfLinkAnswer =
  | { kind: 'linked'; machineId: string; token: string }
  | { kind: 'not_found' }
  | { kind: 'failed'; status: number | null }

/** `POST /v1/machines/self-link` with the person's access token (contracts/server-api.md). */
export async function selfLink(
  serverUrl: string,
  accessToken: string,
  body: SelfLinkBody,
  doFetch: typeof fetch = fetch,
): Promise<SelfLinkAnswer> {
  let response: Response
  try {
    response = await doFetch(`${serverUrl}/v1/machines/self-link`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${accessToken}` },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(15_000),
    })
  } catch {
    return { kind: 'failed', status: null }
  }
  if (response.status === 404) return { kind: 'not_found' }
  if (!response.ok) return { kind: 'failed', status: response.status }
  try {
    const answer = (await response.json()) as { machine_id?: unknown; token?: unknown }
    if (typeof answer.machine_id !== 'string' || typeof answer.token !== 'string') {
      return { kind: 'failed', status: response.status }
    }
    return { kind: 'linked', machineId: answer.machine_id, token: answer.token }
  } catch {
    return { kind: 'failed', status: response.status }
  }
}

export interface LinkDeps {
  paths: DaemonPaths
  serverUrl: string
  displayName: string
  /** `linux/amd64`, `windows/arm64`: the daemon's own spelling of GOOS/GOARCH. */
  platform: string
  commands: DaemonCommands
  /** The phase the app currently reads from the daemon's files. */
  phase: () => DaemonPhase
  selfLink: (body: SelfLinkBody, accessToken: string) => Promise<SelfLinkAnswer>
  /** Bring the daemon up (T027); stop it first when `restart`. */
  start: (restart: boolean) => Promise<void>
}

export type LinkOutcome =
  /** Already linked to this person and the daemon's token is good: nothing to do. */
  | 'kept'
  /** Linked (a new machine, or a new token for the same machine). */
  | 'linked'
  | 'failed'

function readJson(path: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(readFileSync(path, 'utf8'))
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : null
  } catch {
    return null
  }
}

function readOwner(paths: DaemonPaths): string | null {
  try {
    const owner = readFileSync(paths.owner, 'utf8').trim()
    return owner || null
  } catch {
    return null
  }
}

function heldLink(paths: DaemonPaths): { machineId: string | null; hasToken: boolean } {
  const config = readJson(paths.config) ?? {}
  return {
    machineId: typeof config.machine_id === 'string' && config.machine_id ? config.machine_id : null,
    hasToken: typeof config.token === 'string' && config.token !== '',
  }
}

/**
 * Take every trace of the previous person off this machine: their machine's credentials, the
 * runs' working directories and the agents' stores (FR-007). The app's own settings stay.
 */
export function forgetPreviousOwner(paths: DaemonPaths): void {
  const config = readJson(paths.config)
  if (config) {
    delete config.server
    delete config.token
    delete config.machine_id
    delete config.token_expires_at
    writeFileAtomic(paths.config, `${JSON.stringify(config, null, 2)}\n`)
  }
  rmSync(paths.owner, { force: true })
  rmSync(paths.work, { recursive: true, force: true })
  rmSync(paths.stores, { recursive: true, force: true })
  rmSync(paths.state, { force: true })
}

/**
 * The person signed out on purpose (FR-007, T038). The daemon is stopped by the caller first;
 * this takes the machine's papers and every trace of the person off this machine, so whoever
 * signs in next finds nothing of theirs.
 *
 * The machine id stays: the same person signing in again gets a new token for the same machine
 * (the server checks it is theirs); anyone else gets a 404 for it and a machine of their own.
 */
export function signOutOfMachine(paths: DaemonPaths): void {
  const config = readJson(paths.config)
  if (config) {
    delete config.token
    delete config.token_expires_at
    writeFileAtomic(paths.config, `${JSON.stringify(config, null, 2)}\n`)
  }
  rmSync(paths.owner, { force: true })
  rmSync(paths.work, { recursive: true, force: true })
  rmSync(paths.stores, { recursive: true, force: true })
  rmSync(paths.state, { force: true })
}

/**
 * Called on every `signedIn` from the window — after sign-in and after each token refresh — so it
 * has to be cheap and harmless when nothing changed.
 *
 * - Same person, a token, and the daemon not `signed_out`: nothing.
 * - Same person but `signed_out` (the server refused the daemon's token): ask for a new token
 *   **for the same machine**, then restart the daemon on it (FR-007a).
 * - Another person: stop the daemon, forget the previous one, link afresh (FR-007).
 * - Not linked yet: link, keeping a machine id the files still hold.
 * A machine the server no longer knows (removed outright) answers 404: link a new one.
 */
export async function linkOnSignIn(
  userId: string,
  accessToken: string,
  deps: LinkDeps,
): Promise<LinkOutcome> {
  if (!userId || !accessToken) return 'failed'
  const owner = readOwner(deps.paths)
  const held = heldLink(deps.paths)
  const phaseBefore = deps.phase()

  if (owner === userId && held.hasToken && held.machineId && phaseBefore !== 'signed_out') {
    return 'kept'
  }

  // A daemon process still up — on a refused token, or on nothing yet — holds the old link
  // until it starts again.
  let restart = (['running', 'signed_out', 'needs_developer_mode'] as DaemonPhase[]).includes(
    phaseBefore,
  )
  let machineId = held.machineId
  if (owner !== null && owner !== userId) {
    await deps.commands.stop()
    forgetPreviousOwner(deps.paths)
    machineId = null
    restart = false
  }

  const body = (id: string | null): SelfLinkBody => ({
    machine_id: id,
    display_name: deps.displayName,
    platform: deps.platform,
    linked_by: 'desktop',
  })
  let answer = await deps.selfLink(body(machineId), accessToken)
  if (answer.kind === 'not_found' && machineId !== null) {
    answer = await deps.selfLink(body(null), accessToken)
  }
  if (answer.kind !== 'linked') return 'failed'

  const login = await deps.commands.login(deps.serverUrl, answer.machineId, answer.token)
  if (login.code !== 0) return 'failed'
  writeFileAtomic(deps.paths.owner, `${userId}\n`)
  await deps.start(restart)
  return 'linked'
}

/** One sign-in at a time: a refresh landing while a link is in flight waits for it. */
export class LinkQueue {
  private tail: Promise<unknown> = Promise.resolve()

  run<T>(job: () => Promise<T>): Promise<T> {
    const next = this.tail.then(job, job)
    this.tail = next.catch(() => {})
    return next
  }
}
