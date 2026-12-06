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
      // `start` says why on its own stderr when it fails before the daemon has a log open (an
      // unreadable config, for one): that is the line the person needs.
      const said = `${started.stderr}`.split('\n').filter((line) => line.trim() !== '')
      return { kind: 'failed', reason: 'start_failed', logTail: [...logTail(deps.paths.log), ...said].slice(-20) }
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

// ── Keeping it alive (T034, FR-013, research R7) ─────────────────────────────────────────

/** Waits before each restart: 15 s, 30 s, 2 min, then 10 min for every one after. */
export const RESTART_DELAYS_MS = [15_000, 30_000, 120_000, 600_000]
/** At most this many restarts in `RESTART_WINDOW_MS`; one more and the app stops trying. */
export const MAX_RESTARTS = 5
export const RESTART_WINDOW_MS = 30 * 60_000
/** Running this long clears the count. */
export const STABLE_MS = 60_000
/** Checks in a row that must find it dead before it counts as dead. */
export const DEAD_CHECKS = 3

export type KeeperPhase = 'watching' | 'recovering' | 'recovery_paused'

export interface KeeperDeps {
  now: () => number
  /** Schedule `job` in `ms`; returns a cancel. Injected so the ladder runs on a fake clock. */
  schedule: (ms: number, job: () => void) => () => void
  /** Bring the daemon up once; resolves whether it came up. */
  restart: () => Promise<boolean>
  /** The last lines of the daemon's log, for the person when the app gives up. */
  logTail: () => string[]
  /** Told every time the keeper's own phase changes. */
  onChange: (phase: KeeperPhase, logTail: string[]) => void
  /**
   * How much shorter the waits between restarts are, for a test run of the packaged app. Only the
   * waits: the checks stay 5 seconds apart, so a shorter window or a shorter *stable* time would
   * change how many restarts fit in them, and the ladder would not be the one people get.
   */
  scale?: number
}

/**
 * Restarts a daemon that died while the app is open and no OS service holds it.
 *
 * Fed one observation per check (every 5 seconds, `isAlive`). Three dead checks in a row count
 * as dead — not one, which could be the instant of a restart into a new binary. A daemon that
 * cannot reach the server is alive: it retries on its own and is no reason to restart it.
 */
export class Keeper {
  private deadChecks = 0
  private aliveSince: number | null = null
  private restarts: number[] = []
  private cancel: (() => void) | null = null
  private restarting = false
  phase: KeeperPhase = 'watching'
  lastLogTail: string[] = []

  constructor(private readonly deps: KeeperDeps) {}

  private set(phase: KeeperPhase): void {
    if (this.phase === phase) return
    this.phase = phase
    this.deps.onChange(phase, this.lastLogTail)
  }

  private delay(index: number): number {
    const base = RESTART_DELAYS_MS[Math.min(index, RESTART_DELAYS_MS.length - 1)]
    return Math.max(1, Math.round(base / (this.deps.scale ?? 1)))
  }

  /** One check. `alive` is the daemon's process; `wanted` says whether it should be running at all. */
  observe(alive: boolean, wanted: boolean): void {
    const now = this.deps.now()
    if (!wanted) {
      this.reset()
      return
    }
    if (alive) {
      this.deadChecks = 0
      if (this.aliveSince === null) this.aliveSince = now
      if (now - this.aliveSince >= STABLE_MS) this.restarts = []
      if (this.phase === 'recovering' && !this.restarting) this.set('watching')
      return
    }
    this.aliveSince = null
    if (this.phase === 'recovery_paused' || this.cancel || this.restarting) return
    this.deadChecks += 1
    if (this.deadChecks < DEAD_CHECKS) return

    this.restarts = this.restarts.filter((at) => now - at < RESTART_WINDOW_MS)
    if (this.restarts.length >= MAX_RESTARTS) {
      this.lastLogTail = this.deps.logTail()
      this.set('recovery_paused')
      return
    }
    this.set('recovering')
    this.cancel = this.deps.schedule(this.delay(this.restarts.length), () => {
      this.cancel = null
      this.restarts.push(this.deps.now())
      this.restarting = true
      this.deadChecks = 0
      void this.deps.restart().finally(() => {
        this.restarting = false
      })
    })
  }

  /** The person asked for a restart (the settings page), or the daemon is no longer wanted. */
  reset(): void {
    this.cancel?.()
    this.cancel = null
    this.deadChecks = 0
    this.aliveSince = null
    this.restarts = []
    this.lastLogTail = []
    this.set('watching')
  }
}
