// One place that decides how the app's daemon is started, stopped and kept alive.
//
// - With a systemd user service (FR-011): systemd runs the daemon and restarts it; the app starts
//   and stops it through `systemctl --user`, so there are never two holders of one daemon (R8).
// - Without one (switched off, or no systemd): the app starts it detached and, while open, runs
//   the restart ladder (FR-013).
import type { DaemonPhase } from '../../shared/bridge'
import type { DaemonCommands } from './commands'
import type { OsService } from './os-service'
import type { DaemonPaths } from './paths'
import { isDaemonAlive, readLink, type DaemonStateWatcher } from './state'
import { ensureStarted, Keeper, logTail, type StartOutcome } from './supervise'

export interface ControlDeps {
  paths: DaemonPaths
  commands: DaemonCommands
  watcher: DaemonStateWatcher
  /** Null where the platform has no service manager the app can use yet. */
  service: OsService | null
  /** Whether the person wants the daemon to run at login (desktop.json `runAtLogin`). */
  runAtLogin: () => boolean
  /** Speed-up for the ladder in a test run of the packaged app; 1 otherwise. */
  ladderScale?: number
  log?: (message: string) => void
}

/** Phases in which the daemon is supposed to be running. */
const WANTED: DaemonPhase[] = ['running', 'stopped', 'recovering', 'recovery_paused', 'needs_developer_mode', 'starting']

export class DaemonControl {
  readonly keeper: Keeper
  /** The person stopped it (quit with *stop the daemon*, or signed out): do not bring it back. */
  private held = false
  private serviceDeadChecks = 0
  /** What the last start that failed said, kept for the moment the ladder gives up. */
  private lastFailure: string[] = []

  constructor(private readonly deps: ControlDeps) {
    this.keeper = new Keeper({
      now: Date.now,
      schedule: (ms, job) => {
        const timer = setTimeout(job, ms)
        timer.unref()
        return () => clearTimeout(timer)
      },
      restart: async () => (await this.start(false)).kind === 'running',
      logTail: () => (this.lastFailure.length ? this.lastFailure : logTail(deps.paths.log)),
      onChange: (phase) => {
        deps.watcher.setOverlay(phase === 'watching' ? null : phase)
      },
      scale: deps.ladderScale,
    })
  }

  /**
   * Whether an OS service runs the daemon (systemd, or the Windows scheduled task), so the app
   * starts and stops it through that service rather than holding a second one of its own.
   */
  serviceHolds(): boolean {
    const service = this.deps.service
    return !!service && service.kind !== 'autostart' && service.installed()
  }

  /** systemd restarts the daemon by itself; a scheduled task does not reliably, so the app does. */
  private systemdHolds(): boolean {
    return this.serviceHolds() && this.deps.service!.kind === 'systemd'
  }

  /** Make the OS service match what the person wants: installed when linked and `runAtLogin`. */
  async syncService(): Promise<void> {
    const service = this.deps.service
    if (!service) return
    // Linked is what the config file says, not the phase: right after a relink the state file
    // still reads *signed out* until the daemon restarts on its new token, and reading that as
    // *not linked* took the service away at the very moment it was wanted.
    const linked = readLink(this.deps.paths.config).linked && this.deps.watcher.look().phase !== 'binary_missing'
    const wanted = this.deps.runAtLogin() && linked
    if (wanted) {
      if (service.kind !== 'autostart' && !service.installed()) {
        // A daemon the app started detached gives way to the service, so one holds it.
        const raw = this.deps.watcher.raw()
        if (raw && isDaemonAlive(raw.pid)) await this.deps.commands.stop()
      }
      await service.install()
      this.held = false
    } else if (service.installed()) {
      await service.remove()
      // The service stopped the daemon on its way out; the app keeps it running while open.
      if (linked && !this.held) await this.start(false)
    }
    this.deps.watcher.refresh()
  }

  async start(restart: boolean): Promise<StartOutcome> {
    this.held = false
    const { watcher } = this.deps
    watcher.setOverlay('starting')
    try {
      if (this.serviceHolds()) {
        if (restart) await this.deps.service!.stop()
        await this.deps.service!.start()
        return await ensureStarted({ paths: this.deps.paths, commands: noStart(this.deps.commands) })
      }
      if (restart) await this.deps.commands.stop()
      const outcome = await ensureStarted({ paths: this.deps.paths, commands: this.deps.commands })
      if (outcome.kind === 'failed') {
        this.lastFailure = outcome.logTail
        this.deps.log?.(`daemon did not start (${outcome.reason}):\n${outcome.logTail.join('\n')}`)
      } else {
        this.lastFailure = []
      }
      return outcome
    } finally {
      // Back to whatever the ladder says: a restart that did not take is still *recovering*.
      watcher.setOverlay(this.keeper.phase === 'watching' ? null : this.keeper.phase)
      watcher.refresh()
    }
  }

  /** Stop the daemon and keep it stopped until `start` (quit with *stop*, sign-out). */
  async stop(): Promise<void> {
    this.held = true
    this.keeper.reset()
    if (this.serviceHolds()) await this.deps.service!.stop()
    else await this.deps.commands.stop()
    this.deps.watcher.refresh()
  }

  /** The settings page's *restart the daemon*: always there, `recovery_paused` included. */
  async restartNow(): Promise<StartOutcome> {
    this.keeper.reset()
    return this.start(true)
  }

  /** One periodic check (every 5 s): feed the ladder, or read systemd's own verdict. */
  async check(): Promise<void> {
    const { watcher } = this.deps
    const phase = watcher.look().phase
    const raw = watcher.raw()
    const alive = !!raw && isDaemonAlive(raw.pid)
    const wanted = !this.held && WANTED.includes(phase)
    if (this.systemdHolds()) {
      this.keeper.reset()
      if (!wanted || alive) {
        this.serviceDeadChecks = 0
        watcher.setOverlay(null)
        return
      }
      this.serviceDeadChecks += 1
      if (this.serviceDeadChecks < 3) return
      // systemd restarts it; once it gives up, say so the same way the ladder does.
      const failed = await this.deps.service!.failed()
      this.keeper.lastLogTail = failed ? logTail(this.deps.paths.log) : []
      watcher.setOverlay(failed ? 'recovery_paused' : 'recovering')
      return
    }
    this.keeper.observe(alive, wanted)
  }
}

/** `ensureStarted` waits for the state file; with systemd starting it, it must not start another. */
function noStart(commands: DaemonCommands): DaemonCommands {
  return { ...commands, start: async () => ({ code: 0, stdout: '', stderr: '' }) }
}
