// The app's own settings file, `<userData>/desktop.json` (data-model §2).
//
// Free of any `electron` import except through the small `applyDesktopHome` hook, so the
// reading and writing rules run under plain Node in vitest.
import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { isAbsolute, join, resolve } from 'node:path'

export const CONFIG_FILE = 'desktop.json'

export interface DesktopConfig {
  schemaVersion: 1
  /** Origin of the Armarius server, e.g. `https://armarius.example.com` (no trailing slash). */
  serverUrl: string
  runAtLogin: boolean
  stopDaemonOnQuit: boolean
  autoUpdate: boolean
  language: 'vi' | 'en' | null
}

export const DEFAULTS: Omit<DesktopConfig, 'serverUrl'> = {
  schemaVersion: 1,
  runAtLogin: true,
  stopDaemonOnQuit: false,
  autoUpdate: true,
  language: null,
}

/**
 * The server address as the app keeps it: the origin of an `http`/`https` URL, or null when
 * the text is not one. A bare host (`armarius.lan:3000`) is read as `https://`.
 *
 * Only the origin is kept: the web UI is served from the root of the server, and the bridge
 * and navigation checks compare origins (research R3).
 */
export function normalizeServerUrl(input: string): string | null {
  const text = input.trim()
  if (!text) return null
  const withScheme = /^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : `https://${text}`
  let url: URL
  try {
    url = new URL(withScheme)
  } catch {
    return null
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return null
  if (!url.hostname || url.username || url.password) return null
  return url.origin
}

function bool(value: unknown, fallback: boolean): boolean {
  return typeof value === 'boolean' ? value : fallback
}

/**
 * Read `desktop.json` from `dir`. Null means *not configured*: the file is missing, is not
 * JSON, or has no usable `serverUrl`. Every other field falls back to its default, so a file an
 * older app wrote (or one with a field missing) still opens without asking again.
 */
export function readConfig(dir: string): DesktopConfig | null {
  let raw: unknown
  try {
    raw = JSON.parse(readFileSync(join(dir, CONFIG_FILE), 'utf8'))
  } catch {
    return null
  }
  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) return null
  const file = raw as Record<string, unknown>
  const serverUrl =
    typeof file.serverUrl === 'string' ? normalizeServerUrl(file.serverUrl) : null
  if (!serverUrl) return null
  return {
    schemaVersion: 1,
    serverUrl,
    runAtLogin: bool(file.runAtLogin, DEFAULTS.runAtLogin),
    stopDaemonOnQuit: bool(file.stopDaemonOnQuit, DEFAULTS.stopDaemonOnQuit),
    autoUpdate: bool(file.autoUpdate, DEFAULTS.autoUpdate),
    language: file.language === 'vi' || file.language === 'en' ? file.language : null,
  }
}

/**
 * Write a file in one step: beside it under a temporary name, then renamed over it, so a power
 * cut leaves the old file or the new one and never half of either.
 */
export function writeFileAtomic(path: string, data: string, mode = 0o600): void {
  const temp = `${path}.${process.pid}.${Date.now()}.tmp`
  try {
    writeFileSync(temp, data, { mode })
    renameSync(temp, path)
  } finally {
    rmSync(temp, { force: true })
  }
}

export function writeConfig(dir: string, config: DesktopConfig): void {
  mkdirSync(dir, { recursive: true })
  writeFileAtomic(join(dir, CONFIG_FILE), `${JSON.stringify(config, null, 2)}\n`)
}

/** A fresh config for a server just checked on the first page. */
export function newConfig(serverUrl: string, language: 'vi' | 'en' | null): DesktopConfig {
  return { ...DEFAULTS, serverUrl, language }
}

/**
 * Where `ARMARIUS_DESKTOP_HOME` puts `<userData>`, or null when it is not set. A relative path is
 * taken from the current directory. Used to run the app against a throwaway directory without
 * touching the person's real one (quickstart *Chuẩn bị*).
 */
export function desktopHomeOverride(env: NodeJS.ProcessEnv = process.env): string | null {
  const value = env.ARMARIUS_DESKTOP_HOME?.trim()
  if (!value) return null
  return isAbsolute(value) ? value : resolve(value)
}

/** Point `userData` at `ARMARIUS_DESKTOP_HOME`. Must run before the app is `ready`. */
export function applyDesktopHome(app: { setPath(name: 'userData', path: string): void }): void {
  const home = desktopHomeOverride()
  if (home) {
    mkdirSync(home, { recursive: true })
    app.setPath('userData', home)
  }
}
