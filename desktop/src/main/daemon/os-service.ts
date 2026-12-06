// The OS service that keeps the app's daemon running when the app is not (FR-011, research R8).
//
// Linux with systemd: a user unit, `Restart=on-failure`, enabled for the person's login — the
// daemon comes back after a reboot and after a crash without the app being open. Linux without
// systemd: an XDG autostart entry, which starts it at login but does not restart it; the app does
// that while it is open (T034). Windows (Task Scheduler) comes with US3 (T045).
import { execFile } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, rmSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { promisify } from 'node:util'
import { writeFileAtomic } from '../config'
import type { DaemonPaths } from './paths'

const run = promisify(execFile)

export const SERVICE_NAME = 'armarius-desktop-daemon'

/**
 * The service's name. With `ARMARIUS_DESKTOP_HOME` set (a throwaway directory, for trying the app
 * out) it gets a suffix from that directory, so it never touches the real one (quickstart).
 */
export function serviceName(desktopHome: string | null): string {
  if (!desktopHome) return SERVICE_NAME
  const hash = createHash('sha256').update(desktopHome).digest('hex').slice(0, 8)
  return `${SERVICE_NAME}-test-${hash}`
}

/** What the daemon carries from the app into the service: where to look for agent CLIs. */
export interface ServiceEnv {
  PATH?: string
  SHELL?: string
  LANG?: string
}

/** A value for a systemd unit line, quoted so spaces and `%`, `\` and `"` survive. */
function systemdQuote(value: string): string {
  return `"${value.replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/%/g, '%%')}"`
}

/**
 * The user unit. The daemon gets the PATH and SHELL the app had, so the service finds the same
 * agent CLIs the app's own daemon finds (FR-015) rather than whatever the user manager's default
 * search path happens to be.
 */
export function systemdUnit(paths: DaemonPaths, env: ServiceEnv): string {
  const lines = [
    '[Unit]',
    'Description=Armarius daemon (desktop app)',
    'After=network-online.target',
    'Wants=network-online.target',
    '',
    '[Service]',
    'Type=simple',
    `ExecStart=${systemdQuote(paths.daemonBinary)} start -foreground -config ${systemdQuote(paths.config)}`,
    'Restart=on-failure',
    'RestartSec=5',
    // Into the same log the daemon writes when started detached: the settings page and the
    // restart ladder read it there, not in the journal.
    `StandardOutput=append:${paths.log.replace(/%/g, '%%')}`,
    `StandardError=append:${paths.log.replace(/%/g, '%%')}`,
    // The daemon lets the runs it holds finish when told to stop (FR-034); give it the time.
    'KillMode=mixed',
    'TimeoutStopSec=120',
  ]
  for (const key of ['PATH', 'SHELL', 'LANG'] as const) {
    const value = env[key]
    if (value) lines.push(`Environment=${systemdQuote(`${key}=${value}`)}`)
  }
  lines.push('', '[Install]', 'WantedBy=default.target', '')
  return lines.join('\n')
}

/** A value for a desktop entry's `Exec`, quoted as the spec asks. */
function execQuote(value: string): string {
  return `"${value.replace(/(["`$\\])/g, '\\$1')}"`
}

/** The XDG autostart entry: starts the daemon at login, nothing more. */
export function autostartEntry(paths: DaemonPaths, name: string): string {
  return [
    '[Desktop Entry]',
    'Type=Application',
    'Name=Armarius daemon',
    'Comment=Lets agents run on this machine (Armarius desktop app)',
    `Exec=${execQuote(paths.daemonBinary)} start -config ${execQuote(paths.config)}`,
    'Terminal=false',
    'NoDisplay=true',
    'X-GNOME-Autostart-enabled=true',
    `X-Armarius-Service=${name}`,
    '',
  ].join('\n')
}

export type ServiceKind = 'systemd' | 'autostart'

export interface OsService {
  kind: ServiceKind
  name: string
  /** The unit or entry file is in place. */
  installed(): boolean
  /** Write (or rewrite) the file and register it to run at login; with systemd, start it now. */
  install(): Promise<void>
  /** Stop it (systemd) and take the file away. */
  remove(): Promise<void>
  /** Whether the service manager is the one running the daemon right now (systemd only). */
  active(): Promise<boolean>
  /** systemd gave up restarting it. */
  failed(): Promise<boolean>
  /** Start or stop the daemon through the service manager (systemd only). */
  start(): Promise<void>
  stop(): Promise<void>
}

type Runner = (command: string, args: string[]) => Promise<{ code: number; stdout: string }>

const defaultRunner: Runner = async (command, args) => {
  try {
    const { stdout } = await run(command, args, { timeout: 150_000 })
    return { code: 0, stdout }
  } catch (error) {
    const failed = error as { code?: number | string; stdout?: string }
    return { code: typeof failed.code === 'number' ? failed.code : 1, stdout: failed.stdout ?? '' }
  }
}

/** Is there a systemd user manager to talk to? */
export async function hasSystemdUser(runner: Runner = defaultRunner): Promise<boolean> {
  if (process.platform !== 'linux') return false
  const answer = await runner('systemctl', ['--user', 'is-system-running'])
  // `degraded` and friends still have a manager that runs units; only "cannot connect" does not.
  return ['running', 'degraded', 'starting', 'initializing'].includes(answer.stdout.trim())
}

export interface ServiceOptions {
  paths: DaemonPaths
  name: string
  env: () => ServiceEnv
  kind: ServiceKind
  runner?: Runner
  /** `~/.config`; a test points it elsewhere. */
  configHome?: string
}

export function osService(options: ServiceOptions): OsService {
  const runner = options.runner ?? defaultRunner
  const configHome = options.configHome ?? process.env.XDG_CONFIG_HOME ?? join(homedir(), '.config')
  const unit = `${options.name}.service`
  const systemctl = (...args: string[]) => runner('systemctl', ['--user', ...args])

  if (options.kind === 'systemd') {
    const file = join(configHome, 'systemd', 'user', unit)
    return {
      kind: 'systemd',
      name: options.name,
      installed: () => existsSync(file),
      async install() {
        mkdirSync(join(configHome, 'systemd', 'user'), { recursive: true })
        const content = systemdUnit(options.paths, options.env())
        const current = existsSync(file) ? readFileSync(file, 'utf8') : null
        if (current !== content) {
          writeFileAtomic(file, content, 0o644)
          await systemctl('daemon-reload')
        }
        const enabled = await systemctl('enable', '--now', unit)
        if (enabled.code !== 0) throw new Error(`systemctl --user enable --now ${unit} failed`)
      },
      async remove() {
        await systemctl('disable', '--now', unit)
        rmSync(file, { force: true })
        await systemctl('daemon-reload')
        await systemctl('reset-failed', unit)
      },
      active: async () => (await systemctl('is-active', unit)).stdout.trim() === 'active',
      failed: async () => (await systemctl('is-failed', unit)).stdout.trim() === 'failed',
      async start() {
        await systemctl('reset-failed', unit)
        await systemctl('start', unit)
      },
      async stop() {
        await systemctl('stop', unit)
      },
    }
  }

  const file = join(configHome, 'autostart', `${options.name}.desktop`)
  return {
    kind: 'autostart',
    name: options.name,
    installed: () => existsSync(file),
    async install() {
      mkdirSync(join(configHome, 'autostart'), { recursive: true })
      writeFileAtomic(file, autostartEntry(options.paths, options.name), 0o644)
    },
    async remove() {
      rmSync(file, { force: true })
    },
    // An autostart entry only starts the daemon at login; it never holds it.
    active: async () => false,
    failed: async () => false,
    start: async () => {},
    stop: async () => {},
  }
}
