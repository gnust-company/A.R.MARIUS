// What the app knows about its daemon, read from the files the daemon writes (research R7).
//
// No port, no asking the daemon: `state.json` (written by the daemon in one rename), the config
// file (`token`, `machine_id`), and whether the process in `state.json` is still alive. The
// window is told on every change (constitution IV); it never asks.
import { existsSync, readFileSync, watch, type FSWatcher } from 'node:fs'
import type { DaemonPhase, DaemonState } from '../../shared/bridge'
import type { DaemonPaths } from './paths'

/** The fields of `state.json` the app reads (contracts/daemon-cli.md). */
export interface RawState {
  pid?: number
  machine_id?: string
  running_runs?: number
  symlink_capable?: boolean
  token_rejected?: boolean
  last_beat_ok_at?: string
  last_beat_error?: string
  token_renew_error?: string
  /** The server's last answer about this machine's workplaces, one per CLI per workspace. */
  workplaces?: unknown
}

export interface Observation {
  binaryPresent: boolean
  /** The config file holds a token and a machine id. */
  linked: boolean
  machineId: string | null
  /** Null when `state.json` is missing. */
  raw: RawState | null
  pidAlive: boolean
  platform: NodeJS.Platform
}

function beatTime(value: string | undefined): string | null {
  if (!value || value.startsWith('0001-01-01')) return null
  return value
}

/** The state of the contract from one look at the files. */
export function stateOf(seen: Observation): DaemonState {
  const raw = seen.raw
  const base = {
    machineId: seen.machineId,
    runningRuns: raw?.running_runs ?? 0,
    lastBeatOkAt: beatTime(raw?.last_beat_ok_at),
    lastError: raw?.last_beat_error ? 'beat_failed' : null,
  }
  let phase: DaemonPhase
  if (!seen.binaryPresent) phase = 'binary_missing'
  else if (!seen.linked) phase = 'not_linked'
  else if (raw?.token_rejected) phase = 'signed_out'
  else if (!raw || !seen.pidAlive) phase = 'stopped'
  else if (seen.platform === 'win32' && raw.symlink_capable === false) phase = 'needs_developer_mode'
  else phase = 'running'
  return { phase, ...base, runningRuns: phase === 'running' ? base.runningRuns : 0 }
}

/** Is `pid` a live daemon? On Linux the command line is checked too, against a reused pid. */
export function isDaemonAlive(pid: number | undefined): boolean {
  if (!pid || pid <= 0) return false
  try {
    process.kill(pid, 0)
  } catch {
    // ESRCH: gone. EPERM: alive but another user's, so not this app's daemon either.
    return false
  }
  if (process.platform === 'linux') {
    try {
      const cmdline = readFileSync(`/proc/${pid}/cmdline`, 'utf8')
      return cmdline.includes('armarius-daemon')
    } catch {
      return false
    }
  }
  return true
}

/**
 * The credentials half of the daemon's config file, without the token.
 *
 * A file that is there but cannot be read as JSON counts as linked: something broke the
 * daemon's config, which is a daemon that cannot start (FR-013, quickstart D9) — not a machine
 * nobody linked. Reading it as *not linked* would hide the failure and stop the app from trying.
 */
export function readLink(configPath: string): { linked: boolean; machineId: string | null } {
  let text: string
  try {
    text = readFileSync(configPath, 'utf8')
  } catch {
    return { linked: false, machineId: null }
  }
  try {
    const parsed = JSON.parse(text) as Record<string, unknown>
    const token = typeof parsed.token === 'string' && parsed.token !== ''
    const machineId =
      typeof parsed.machine_id === 'string' && parsed.machine_id !== '' ? parsed.machine_id : null
    return { linked: token && machineId !== null, machineId }
  } catch {
    return { linked: true, machineId: null }
  }
}

/** `state.json`, or `undefined` when it is there but not readable as JSON (written half way). */
export function readRawState(statePath: string): RawState | null | undefined {
  let text: string
  try {
    text = readFileSync(statePath, 'utf8')
  } catch {
    return null
  }
  try {
    const parsed: unknown = JSON.parse(text)
    return parsed && typeof parsed === 'object' ? (parsed as RawState) : undefined
  } catch {
    return undefined
  }
}

export const PID_CHECK_MS = 5000

/**
 * Watches the daemon's directory and reports every change of state.
 *
 * A `state.json` that cannot be parsed keeps the state before it rather than flipping the window
 * to *stopped* for the instant a write is in flight. The supervisor can lay a phase of its own
 * over the files (`starting`, later `recovering`, `recovery_paused`).
 */
export class DaemonStateWatcher {
  private last: DaemonState | null = null
  private lastRaw: RawState | null = null
  private overlay: DaemonPhase | null = null
  private watcher: FSWatcher | null = null
  private timer: NodeJS.Timeout | null = null

  constructor(
    private readonly paths: DaemonPaths,
    private readonly emit: (state: DaemonState) => void,
    private readonly platform: NodeJS.Platform = process.platform,
    /** Called after every periodic check, changed or not: the restart ladder counts checks. */
    private readonly onCheck: () => void = () => {},
  ) {}

  current(): DaemonState {
    return this.last ?? this.look()
  }

  /** The raw state behind `current()`, for the parts only the main process uses (the pid). */
  raw(): RawState | null {
    return this.lastRaw
  }

  setOverlay(phase: DaemonPhase | null): void {
    this.overlay = phase
    this.refresh()
  }

  look(): DaemonState {
    const link = readLink(this.paths.config)
    const raw = readRawState(this.paths.state)
    if (raw !== undefined) this.lastRaw = raw
    const fromFiles = stateOf({
      binaryPresent: existsSync(this.paths.daemonBinary),
      linked: link.linked,
      machineId: link.machineId,
      raw: this.lastRaw,
      pidAlive: isDaemonAlive(this.lastRaw?.pid),
      platform: this.platform,
    })
    // An overlay only says more than the files do while the files have nothing better to say.
    if (this.overlay && (fromFiles.phase === 'stopped' || fromFiles.phase === 'not_linked')) {
      return { ...fromFiles, phase: this.overlay }
    }
    return fromFiles
  }

  refresh(): void {
    const next = this.look()
    if (this.last && JSON.stringify(this.last) === JSON.stringify(next)) return
    this.last = next
    this.emit(next)
  }

  start(): void {
    this.refresh()
    try {
      // The directory, not the file: the daemon replaces state.json by renaming over it.
      this.watcher = watch(this.paths.dir, () => this.refresh())
      this.watcher.on('error', () => {})
    } catch {
      // The directory does not exist yet; the pid check below still runs.
    }
    this.timer = setInterval(() => {
      if (!this.watcher) {
        try {
          this.watcher = watch(this.paths.dir, () => this.refresh())
          this.watcher.on('error', () => {})
        } catch {
          // still not there
        }
      }
      this.refresh()
      this.onCheck()
    }, PID_CHECK_MS)
    this.timer.unref()
  }

  stop(): void {
    this.watcher?.close()
    this.watcher = null
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }
}
