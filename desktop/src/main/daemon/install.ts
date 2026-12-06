// Copy the bundled daemon out of the app to a fixed place, `<userData>/daemon/bin/`, and run it
// from there (research R7).
//
// - An AppImage mounts the app in a temporary directory and unmounts it when the app quits; a
//   daemon started from inside would lose its own binary the moment it needs to restart.
// - On Windows a running `.exe` is locked; the installer of a newer app could not replace it.
// - The daemon's own *follow the binary on disk* path (FR-008n, `auto_reload`) already restarts
//   into a new binary once idle, so putting the new one here is the whole of an upgrade.
import { execFile } from 'node:child_process'
import {
  chmodSync,
  copyFileSync,
  existsSync,
  mkdirSync,
  readFileSync,
  renameSync,
  rmSync,
} from 'node:fs'
import { join } from 'node:path'
import { promisify } from 'node:util'
import { writeFileAtomic } from '../config'
import { COMPANION_BINARY, DAEMON_BINARY, type DaemonPaths } from './paths'

const run = promisify(execFile)

/** `armarius-daemon --version` prints `armarius-daemon 0.3.0 (commit …, built …)`. */
export function parseVersion(output: string): string | null {
  const match = /armarius-daemon\s+(\S+)/.exec(output)
  return match ? match[1] : null
}

/** The version a daemon binary reports, or null when it does not run or says nothing usable. */
export async function binaryVersion(binary: string): Promise<string | null> {
  if (!existsSync(binary)) return null
  try {
    // `--version` answers before the daemon looks at anything else, the search path included.
    const { stdout } = await run(binary, ['--version'], {
      timeout: 10_000,
      windowsHide: true,
      env: { LANG: process.env.LANG ?? 'C' },
    })
    return parseVersion(stdout)
  } catch {
    return null
  }
}

/** Replace `target` with `source` in one step, even while `target` is running (Linux). */
function replaceFile(source: string, target: string): void {
  const temp = `${target}.${process.pid}.new`
  try {
    copyFileSync(source, temp)
    chmodSync(temp, 0o755)
    renameSync(temp, target)
  } finally {
    rmSync(temp, { force: true })
  }
}

export type InstallOutcome =
  | { kind: 'unchanged'; version: string }
  | { kind: 'installed'; version: string; previous: string | null }
  | { kind: 'missing' }

/**
 * Make `<userData>/daemon/bin` hold the daemon this app carries in `bundledDir`.
 *
 * Copies both binaries when the target is missing or reports a different version; leaves them
 * alone otherwise. `missing` means the app itself carries no usable daemon — the state the
 * window reports as `binary_missing`.
 */
export async function installDaemon(
  bundledDir: string,
  paths: DaemonPaths,
  versionOf: (binary: string) => Promise<string | null> = binaryVersion,
): Promise<InstallOutcome> {
  const bundledDaemon = join(bundledDir, DAEMON_BINARY)
  const bundledCompanion = join(bundledDir, COMPANION_BINARY)
  const wanted = await versionOf(bundledDaemon)
  if (!wanted) return { kind: 'missing' }

  const have = await versionOf(paths.daemonBinary)
  if (have === wanted && existsSync(paths.companionBinary)) return { kind: 'unchanged', version: have }

  mkdirSync(paths.binDir, { recursive: true })
  // The companion first: a daemon that restarts into the new binary finds the matching
  // companion already in place.
  if (existsSync(bundledCompanion)) replaceFile(bundledCompanion, paths.companionBinary)
  replaceFile(bundledDaemon, paths.daemonBinary)
  return { kind: 'installed', version: wanted, previous: have }
}

/**
 * The daemon's config file as the app first writes it: the version follows the app, so the
 * daemon never pulls a release itself (`auto_update: false`, FR-009) but does restart into the
 * binary the app puts in place (`auto_reload: true`). Kept on later runs, whatever else
 * `login -token-stdin` or the person added to the file.
 */
export function ensureDaemonConfig(paths: DaemonPaths): void {
  mkdirSync(paths.dir, { recursive: true })
  let current: Record<string, unknown> = {}
  let text: string | null = null
  try {
    text = readFileSync(paths.config, 'utf8')
  } catch {
    // Missing: start from nothing.
  }
  if (text !== null) {
    let parsed: unknown
    try {
      parsed = JSON.parse(text)
    } catch {
      // Unreadable: leave it as it is. Writing over it would throw away the machine's token
      // without a word, and the next sign-in would link this computer as a new machine; left
      // alone, the daemon says what is wrong and the settings page shows it (FR-013).
      return
    }
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      current = parsed as Record<string, unknown>
    }
  }
  if (current.auto_update === false && current.auto_reload === true) return
  writeFileAtomic(
    paths.config,
    `${JSON.stringify({ ...current, auto_update: false, auto_reload: true }, null, 2)}\n`,
  )
}
