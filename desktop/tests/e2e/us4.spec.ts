// US4 on a real stack (T048, quickstart D14): app N updates itself to N+1 from a test release
// feed while a run is going; the run finishes, and only then does the daemon move to N+1.
//
//   E2E_APP_OLD   the AppImage of version N (copied to a writable place: it is replaced)
//   E2E_FEED_DIR  a directory holding N+1's AppImage and latest-linux.yml, served over HTTP
//   E2E_SHELL, E2E_SERVER, E2E_OUT as for us1.spec.ts
import { execFileSync, spawn, type ChildProcess } from 'node:child_process'
import { createHash, randomBytes } from 'node:crypto'
import { chmodSync, copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, readlinkSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join, resolve } from 'node:path'
import { _electron as electron, expect, test, type Page } from '@playwright/test'

const SERVER = process.env.E2E_SERVER ?? 'http://localhost:3000'
const OUT = resolve(process.env.E2E_OUT ?? '/tmp/armarius-e2e-us4')
const HOME = join(OUT, 'home')
const IMAGE = join(OUT, 'Armarius.AppImage')
const FEED_DIR = resolve(process.env.E2E_FEED_DIR ?? '')
const FEED_PORT = 8899
const UNIT = `armarius-desktop-daemon-test-${createHash('sha256').update(HOME).digest('hex').slice(0, 8)}`

function appEnv(): Record<string, string> {
  if (!process.env.E2E_SHELL) throw new Error('set E2E_SHELL')
  const env: Record<string, string> = {
    HOME: process.env.HOME ?? '',
    USER: process.env.USER ?? '',
    LANG: 'en_US.UTF-8',
    PATH: '/usr/bin:/bin',
    SHELL: process.env.E2E_SHELL,
    ARMARIUS_DESKTOP_HOME: HOME,
    ARMARIUS_DESKTOP_UPDATE_URL: `http://127.0.0.1:${FEED_PORT}/`,
  }
  for (const key of ['DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS', 'APPIMAGE_EXTRACT_AND_RUN']) {
    if (process.env[key]) env[key] = process.env[key]!
  }
  return env
}

function state(): Record<string, unknown> {
  try {
    return JSON.parse(readFileSync(join(HOME, 'daemon', 'state.json'), 'utf8'))
  } catch {
    return {}
  }
}

function alive(pid: unknown): boolean {
  try {
    return typeof pid === 'number' && readFileSync(`/proc/${pid}/cmdline`, 'utf8').includes('armarius-daemon')
  } catch {
    return false
  }
}

const sha512 = (file: string) => createHash('sha512').update(readFileSync(file)).digest('base64')

/** The version the daemon binary in the app's directory reports (`--version` touches nothing). */
function daemonOnDisk(): string {
  try {
    const out = execFileSync(join(HOME, 'daemon', 'bin', 'armarius-daemon'), ['--version'], { encoding: 'utf8', env: { PATH: '/usr/bin:/bin' } })
    return /armarius-daemon\s+(\S+)/.exec(out)?.[1] ?? ''
  } catch {
    return ''
  }
}

/** Electron processes of the app, by their executable. */
function appProcesses(): number[] {
  const found: number[] = []
  for (const pid of readdirSync('/proc').filter((n) => /^\d+$/.test(n))) {
    try {
      if (readlinkSync(`/proc/${pid}/exe`).endsWith('/armarius-desktop')) found.push(Number(pid))
    } catch {
      // gone
    }
  }
  return found
}

async function api<T>(path: string, token: string | null, init: RequestInit = {}): Promise<{ status: number; body: T }> {
  const response = await fetch(`${SERVER}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  })
  const text = await response.text()
  return { status: response.status, body: (text ? JSON.parse(text) : null) as T }
}

let feed: ChildProcess | null = null
const results: Record<string, unknown> = {}

test.afterAll(() => {
  writeFileSync(join(OUT, 'us4-results.json'), JSON.stringify(results, null, 2))
  feed?.kill()
  for (const pid of appProcesses()) {
    try {
      process.kill(pid, 'SIGTERM')
    } catch {
      // gone
    }
  }
  const systemctl = (...args: string[]) => {
    try {
      execFileSync('systemctl', ['--user', ...args])
    } catch {
      // not there
    }
  }
  systemctl('disable', '--now', `${UNIT}.service`)
  const unitFile = join(homedir(), '.config', 'systemd', 'user', `${UNIT}.service`)
  if (existsSync(unitFile)) execFileSync('rm', ['-f', unitFile])
  systemctl('daemon-reload')
  systemctl('reset-failed', `${UNIT}.service`)
  if (alive(state().pid)) {
    execFileSync(join(HOME, 'daemon', 'bin', 'armarius-daemon'), ['stop', '-config', join(HOME, 'daemon', 'daemon.json')], {
      env: { HOME: process.env.HOME ?? '', PATH: '/usr/bin:/bin' },
    })
  }
})

test('D14: N updates itself to N+1 mid-run; the daemon follows once idle', async () => {
  test.setTimeout(25 * 60_000)
  mkdirSync(HOME, { recursive: true })
  copyFileSync(resolve(process.env.E2E_APP_OLD ?? ''), IMAGE)
  chmodSync(IMAGE, 0o755)
  const feedFile = readFileSync(join(FEED_DIR, 'latest-linux.yml'), 'utf8')
  const newVersion = /^version: (\S+)/m.exec(feedFile)![1]
  const newImage = join(FEED_DIR, /^path: (\S+)/m.exec(feedFile)![1])
  feed = spawn('python3', ['-m', 'http.server', String(FEED_PORT), '--bind', '127.0.0.1', '--directory', FEED_DIR], { stdio: 'ignore' })

  // Automatic checks off, so the only check is the one asked for below, with a run going.
  writeFileSync(join(HOME, 'desktop.json'), JSON.stringify({ schemaVersion: 1, serverUrl: SERVER, autoUpdate: false }))

  const account = { email: `verify-us4-${randomBytes(3).toString('hex')}@armarius.dev`, password: randomBytes(12).toString('base64url') }
  expect((await api('/auth/register', null, { method: 'POST', body: JSON.stringify({ ...account, full_name: 'Verify US4' }) })).status).toBe(201)
  writeFileSync(join(OUT, 'account.json'), JSON.stringify(account))
  chmodSync(join(OUT, 'account.json'), 0o600)

  const app = await electron.launch({ executablePath: IMAGE, env: appEnv() })
  const page: Page = await app.firstWindow()
  await page.waitForURL(`${SERVER}/**`, { timeout: 30_000 })
  await page.goto(`${SERVER}/login`)
  await page.fill('#email', account.email)
  await page.fill('#password', account.password)
  await page.locator('form button[type="submit"]').click()
  await page.waitForURL(`${SERVER}/onboarding**`, { timeout: 30_000 })
  await page.locator('form button[type="submit"]').click()
  await page.fill('#ob-workspace', 'US4 check')
  await page.locator('form button[type="submit"]').click()
  await expect(page.locator('#ob-host-name')).toBeVisible({ timeout: 180_000 })
  await page.locator('form button[type="submit"]').last().click()
  await page.waitForURL((url) => !url.pathname.startsWith('/onboarding'), { timeout: 60_000 })
  await expect.poll(() => alive(state().pid) && !!state().last_beat_ok_at, { timeout: 90_000 }).toBe(true)
  const oldVersion = String(state().version)
  results.before = { app: await app.evaluate(({ app: a }) => a.getVersion()), daemon: oldVersion }
  expect(oldVersion).not.toBe(newVersion)

  // A run going: the host agent wakes for a project-setup chat.
  const token = (await page.evaluate(() => localStorage.getItem('armarius.access')))!
  const ws = (await api<{ id: string }[]>('/v1/workspaces', token)).body[0].id
  const session = await api<{ id: string }>(`/v1/workspaces/${ws}/onboarding`, token, { method: 'POST' })
  await expect.poll(() => Number(state().running_runs ?? 0), { timeout: 60_000 }).toBeGreaterThan(0)
  const daemonPid = state().pid

  // *Restart now* answered for the person; then the check, from the settings page.
  await app.evaluate(({ dialog }) => {
    dialog.showMessageBox = (async () => ({ response: 0, checkboxChecked: false })) as typeof dialog.showMessageBox
  })
  const opened = app.waitForEvent('window')
  await page.evaluate(() => (window as unknown as { armariusDesktop: { openSettings(): void } }).armariusDesktop.openSettings())
  const settings = await opened
  await settings.locator('#update-check').click()
  const startedUpdate = Date.now()

  // The AppImage on disk becomes N+1 and N+1 starts. Not watched through the launched process:
  // the new app inherits its pipes, so that process never reads as closed.
  await expect.poll(() => sha512(IMAGE), { timeout: 240_000, intervals: [2000] }).toBe(sha512(newImage))
  await expect.poll(() => appProcesses().length, { timeout: 90_000 }).toBeGreaterThan(0)
  // The new app put the new daemon binary in place, without stopping the daemon (research R12).
  await expect.poll(daemonOnDisk, { timeout: 90_000 }).toBe(newVersion)
  results.appUpdatedAfterMs = Date.now() - startedUpdate
  results.daemonStillTheSameProcess = state().pid === daemonPid && alive(daemonPid)

  // The run finishes on the old daemon …
  await expect
    .poll(async () => {
      const s = await api<{ transcript: { role: string }[] }>(`/v1/onboarding/${session.body.id}`, token)
      return s.body.transcript.filter((m) => m.role !== 'patron').length
    }, { timeout: 180_000 })
    .toBeGreaterThan(0)
  results.runFinishedAtMs = Date.now() - startedUpdate
  // … and only then does the daemon restart into N+1 (it looks at its file every 10 minutes).
  await expect.poll(() => String(state().version), { timeout: 15 * 60_000, intervals: [10_000] }).toBe(newVersion)
  results.daemonMovedAtMs = Date.now() - startedUpdate
  results.after = { daemon: state().version }
  const log = readFileSync(join(HOME, 'daemon', 'daemon.log'), 'utf8')
  results.reloadLines = log.split('\n').filter((line) => line.startsWith('Auto-reload')).slice(-4)
})
