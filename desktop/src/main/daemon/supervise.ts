// Starting the app's daemon when no OS service holds it (T027). The ladder that restarts a daemon
// that died (FR-013) and the hand-over to the OS service manager (FR-011) build on this.
import { readFileSync } from 'node:fs'
import type { DaemonCommands } from './commands'
import { isDaemonAlive, readRawState, type RawState } from './state'
import type { DaemonPaths } from './paths'

export const START_PATIENCE_MS = 45_000

export type StartOutcome =
  | { kind: 'running'; state: RawState }
  | { kind: 'failed'; reason: 'start_failed' | 'start_timeout'; logTail: string[] }

/** The last `lines` lines of the daemon's log, for a failure the person can act on. */
export function logTail(logPath: string, lines = 20): string[] {
  try {
    const text = readFileSync(logPath, 'utf8')
    return text.split('\n').filter((line) => line.trim() !== '').slice(-lines)
  } catch {
    return []
  }
}

/** A daemon has *come up* once its process is alive and it has beaten once, well or not. */
export function hasComeUp(state: RawState | null | undefined, alive: (pid?: number) => boolean): boolean {
  if (!state || !alive(state.pid)) return false
  const beatOk = !!state.last_beat_ok_at && !state.last_beat_ok_at.startsWith('0001-01-01')
  return beatOk || !!state.last_beat_error || !!state.token_rejected
}

export interface StartDeps {
  paths: DaemonPaths
  commands: DaemonCommands
  now?: () => number
  sleep?: (ms: number) => Promise<void>
  alive?: (pid?: number) => boolean
  patienceMs?: number
}

/**
 * Bring the daemon up unless it already is. Runs `start -config …` (which detaches), then waits
 * for the state file to show a live process that has beaten once — at most 45 seconds.
 */
export async function ensureStarted(deps: StartDeps): Promise<StartOutcome> {
  const now = deps.now ?? Date.now
  const sleep = deps.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)))
  const alive = deps.alive ?? isDaemonAlive
  const deadline = now() + (deps.patienceMs ?? START_PATIENCE_MS)

  const before = readRawState(deps.paths.state)
  if (!before || !alive(before.pid)) {
    const started = await deps.commands.start()
    if (started.code !== 0) {
      return { kind: 'failed', reason: 'start_failed', logTail: logTail(deps.paths.log) }
    }
  }
  for (;;) {
    const state = readRawState(deps.paths.state)
    if (state && hasComeUp(state, alive)) return { kind: 'running', state }
    if (now() >= deadline) {
      return { kind: 'failed', reason: 'start_timeout', logTail: logTail(deps.paths.log) }
    }
    await sleep(500)
  }
}
