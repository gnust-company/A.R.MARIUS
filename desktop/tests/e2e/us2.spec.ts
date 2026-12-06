// US2 on a real stack (T039): quickstart D8, D9, D10, D12, D18 and the settings page (T035),
// driving the packaged app. D11 needs a reboot and is done by hand; D19 is d19.spec.ts.
//
// Environment as for us1.spec.ts (tests/e2e/README.md). This one also installs and removes a
// systemd user unit, under a test name derived from the throwaway home, never the real one.
import { execFileSync } from 'node:child_process'
import { createHash, randomBytes } from 'node:crypto'
import {
  chmodSync,
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  readlinkSync,
  writeFileSync,
} from 'node:fs'
import { homedir } from 'node:os'
import { join, resolve } from 'node:path'
import { _electron as electron, expect, test, type ElectronApplication, type Page } from '@playwright/test'

const SERVER = process.env.E2E_SERVER ?? 'http://localhost:3000'
const OUT = resolve(process.env.E2E_OUT ?? mkdtempSync('/tmp/armarius-e2e-'))
const HOME = join(OUT, 'home')
const UNIT = `armarius-desktop-daemon-test-${createHash('sha256').update(HOME).digest('hex').slice(0, 8)}`
const UNIT_FILE = join(homedir(), '.config', 'systemd', 'user', `${UNIT}.service`)

function appPath(): string {
  if (process.env.E2E_APP) return resolve(process.env.E2E_APP)
  const dist = resolve(__dirname, '..', '..', 'dist')
  const image = readdirSync(dist).find((f) => f.endsWith('.AppImage'))
  if (!image) throw new Error('no AppImage in dist/')
  return join(dist, image)
}

function appEnv(extra: Record<string, string> = {}): Record<string, string> {
  if (!process.env.E2E_SHELL) throw new Error('set E2E_SHELL (see tests/e2e/README.md)')
  const env: Record<string, string> = {
    HOME: process.env.HOME ?? '',
    USER: process.env.USER ?? '',
    LANG: 'en_US.UTF-8',
    PATH: '/usr/bin:/bin',
    SHELL: process.env.E2E_SHELL,
    ARMARIUS_DESKTOP_HOME: HOME,
    ...extra,
  }
  for (const key of ['DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS', 'XDG_SESSION_TYPE', 'APPIMAGE_EXTRACT_AND_RUN']) {
    if (process.env[key]) env[key] = process.env[key]!
  }
  return env
}

const launch = (extra?: Record<string, string>) => electron.launch({ executablePath: appPath(), env: appEnv(extra) })

function state(): Record<string, unknown> {
  try {
    return JSON.parse(readFileSync(join(HOME, 'daemon', 'state.json'), 'utf8'))
  } catch {
    return {}
  }
}

function alive(pid: unknown): boolean {
  if (typeof pid !== 'number' || pid <= 0) return false
  try {
    return readFileSync(`/proc/${pid}/cmdline`, 'utf8').includes('armarius-daemon')
  } catch {
    return false
  }
}

const systemctl = (...args: string[]): string => {
  try {
    return execFileSync('systemctl', ['--user', ...args], { encoding: 'utf8' }).trim()
  } catch (error) {
    return String((error as { stdout?: string }).stdout ?? '').trim()
  }
}

/**
 * Electron processes of the app still around (D18): processes whose executable is the app's
 * `armarius-desktop` binary. The daemon is not one of them, nor is a shell that names the app.
 */
function appProcesses(): string[] {
  const found: string[] = []
  for (const pid of readdirSync('/proc').filter((name) => /^\d+$/.test(name))) {
    try {
      const exe = readlinkSync(`/proc/${pid}/exe`)
      if (exe.endsWith('/armarius-desktop')) found.push(`${pid} ${exe}`)
    } catch {
      // gone, or not ours to read
    }
  }
  return found
}

async function api<T>(path: string, token: string | null, init: RequestInit = {}): Promise<{ status: number; body: T }> {
  const response = await fetch(`${SERVER}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(init.headers ?? {}) },
  })
  const text = await response.text()
  return { status: response.status, body: (text ? JSON.parse(text) : null) as T }
}

async function newAccount(name: string): Promise<{ email: string; password: string }> {
  const account = { email: `verify-us2-${name}-${randomBytes(3).toString('hex')}@armarius.dev`, password: randomBytes(12).toString('base64url') }
  const made = await api('/auth/register', null, { method: 'POST', body: JSON.stringify({ ...account, full_name: `Verify US2 ${name}` }) })
  expect(made.status).toBe(201)
  const file = join(OUT, `account-${name}.json`)
  writeFileSync(file, JSON.stringify(account))
  chmodSync(file, 0o600)
  return account
}

const shots: string[] = []
async function shot(page: Page, name: string): Promise<void> {
  const file = join(OUT, 'shots', `${name}.png`)
  await page.screenshot({ path: file })
  shots.push(file)
}

/** The main window, once it shows the server (a new origin opens a new window). */
async function serverPage(app: ElectronApplication): Promise<Page> {
  await expect.poll(() => app.windows().some((w) => w.url().startsWith(SERVER)), { timeout: 30_000 }).toBe(true)
  return app.windows().find((w) => w.url().startsWith(SERVER))!
}

async function signIn(page: Page, account: { email: string; password: string }): Promise<void> {
  await page.goto(`${SERVER}/login`)
  await page.fill('#email', account.email)
  await page.fill('#password', account.password)
  await page.locator('form button[type="submit"]').click()
  await page.waitForURL((url) => !url.pathname.startsWith('/login'), { timeout: 30_000 })
}

/** Through the first steps, so the workspace's host agent sits on this machine (for runs). */
async function firstSteps(page: Page): Promise<void> {
  await page.waitForURL(`${SERVER}/onboarding**`, { timeout: 30_000 })
  await page.locator('form button[type="submit"]').click()
  await page.fill('#ob-workspace', 'US2 check')
  await page.locator('form button[type="submit"]').click()
  await expect(page.locator('#ob-host-name')).toBeVisible({ timeout: 180_000 })
  await page.locator('form button[type="submit"]').last().click()
  await page.waitForURL((url) => !url.pathname.startsWith('/onboarding'), { timeout: 60_000 })
}

async function untilDaemonRuns(timeout = 90_000): Promise<number> {
  await expect
    .poll(() => {
      const s = state()
      return alive(s.pid) && !!s.last_beat_ok_at && !String(s.last_beat_ok_at).startsWith('0001') && !s.token_rejected
    }, { timeout })
    .toBe(true)
  return state().pid as number
}

/** Kill the daemon outright and time how long until a new one has beaten (SC-002). */
async function killAndTimeComeback(): Promise<number> {
  const before = state().pid as number
  process.kill(before, 'SIGKILL')
  const at = Date.now()
  await expect.poll(() => alive(state().pid) && state().pid !== before, { timeout: 60_000 }).toBe(true)
  await untilDaemonRuns(60_000)
  return Date.now() - at
}

/** A real run on this machine: the host agent wakes for a project-setup chat. */
async function wakeHost(token: string, ws: string): Promise<string> {
  const started = await api<{ id: string; transcript: unknown[] }>(`/v1/workspaces/${ws}/onboarding`, token, { method: 'POST' })
  expect([200, 201]).toContain(started.status)
  if (started.body.transcript.length > 0) {
    await api(`/v1/onboarding/${started.body.id}/answer`, token, {
      method: 'POST',
      body: JSON.stringify({ answer: 'A small tool that lists the files in a folder. Ask me one more question.' }),
    })
  }
  return started.body.id
}

const results: Record<string, unknown> = {}

test.afterAll(() => {
  writeFileSync(join(OUT, 'us2-results.json'), JSON.stringify(results, null, 2))
  writeFileSync(join(OUT, 'shots.txt'), shots.join('\n'))
  // Whatever happened above, no test unit stays behind on this machine.
  systemctl('disable', '--now', `${UNIT}.service`)
  if (existsSync(UNIT_FILE)) execFileSync('rm', ['-f', UNIT_FILE])
  systemctl('daemon-reload')
  systemctl('reset-failed', `${UNIT}.service`)
  const daemon = join(HOME, 'daemon')
  if (existsSync(join(daemon, 'bin', 'armarius-daemon')) && alive(state().pid)) {
    execFileSync(join(daemon, 'bin', 'armarius-daemon'), ['stop', '-config', join(daemon, 'daemon.json')], {
      env: { HOME: process.env.HOME ?? '', PATH: '/usr/bin:/bin', LANG: 'C' },
    })
  }
})

test('US2: the app keeps the machine alive', async () => {
  mkdirSync(join(OUT, 'shots'), { recursive: true })
  mkdirSync(HOME, { recursive: true })
  const alice = await newAccount('a')
  const bob = await newAccount('b')

  // ── Linked through the app, with the OS service on (the default) ──────────────────────
  let app = await launch()
  let page = await app.firstWindow()
  await page.fill('#server', SERVER)
  await page.click('#connect')
  page = await serverPage(app)
  await signIn(page, alice)
  await firstSteps(page)
  await untilDaemonRuns()
  expect(systemctl('is-active', `${UNIT}.service`)).toBe('active')
  const unit = readFileSync(UNIT_FILE, 'utf8')
  expect(unit).toContain('Environment="PATH=/usr/bin:/bin"')
  results.unit = unit
  const token = (await page.evaluate(() => localStorage.getItem('armarius.access')))!
  const ws = (await api<{ id: string }[]>('/v1/workspaces', token)).body[0].id

  // ── D8, app open: killed outright, back within a minute ───────────────────────────────
  results.d8AppOpenMs = await killAndTimeComeback()
  expect(results.d8AppOpenMs as number).toBeLessThan(60_000)

  // ── D10, first half: quitting with a run going leaves the daemon and the run alone ────
  const sessionId = await wakeHost(token, ws)
  await expect.poll(() => (state().running_runs as number) ?? 0, { timeout: 60_000 }).toBeGreaterThan(0)
  const daemonPid = state().pid
  await app.close()
  // D18: no Electron process left once the window is gone; the daemon still runs.
  await expect.poll(() => appProcesses(), { timeout: 15_000 }).toEqual([])
  expect(alive(daemonPid)).toBe(true)
  await expect
    .poll(async () => {
      const s = await api<{ transcript: { role: string }[] }>(`/v1/onboarding/${sessionId}`, token)
      return s.body.transcript.filter((m) => m.role !== 'patron').length
    }, { timeout: 180_000 })
    .toBeGreaterThan(0)
  // The run is finished only once the daemon has reported it; the next beat takes it off.
  await expect.poll(() => (state().running_runs as number) ?? 0, { timeout: 120_000 }).toBe(0)
  results.d10KeepRunning = { daemonPid, stillAlive: alive(daemonPid) }

  // ── D8, app closed: systemd brings it back ────────────────────────────────────────────
  results.d8AppClosedMs = await killAndTimeComeback()
  expect(results.d8AppClosedMs as number).toBeLessThan(60_000)

  // ── Settings (T035): reopen; the app takes the running daemon, not a second one ───────
  const pidBeforeReopen = state().pid
  app = await launch()
  page = await serverPage(app)
  await page.waitForLoadState('domcontentloaded')
  const settingsOpened = app.waitForEvent('window')
  await page.evaluate(() => (window as unknown as { armariusDesktop: { openSettings(): void } }).armariusDesktop.openSettings())
  const settings = await settingsOpened
  await expect(settings.locator('#phase')).toHaveText(/Running/, { timeout: 30_000 })
  expect(state().pid).toBe(pidBeforeReopen)
  await expect(settings.locator('#log')).not.toHaveText('', { timeout: 10_000 })
  await expect(settings.locator('#service')).toContainText('systemd')
  await shot(settings, 'settings-en')

  // ── D10, second half: *stop the daemon when the app quits*, with a run going ──────────
  await settings.locator('#opt-stopDaemonOnQuit').check()
  await expect.poll(() => JSON.parse(readFileSync(join(HOME, 'desktop.json'), 'utf8')).stopDaemonOnQuit).toBe(true)
  await settings.close()
  // The question is written to a file, read here: the app may be gone before it could be asked.
  const askedFile = join(OUT, 'asked.txt')
  await app.evaluate(({ dialog }, file) => {
    const fs = process.getBuiltinModule('node:fs') as typeof import('node:fs')
    dialog.showMessageBox = (async (...args: unknown[]) => {
      const options = (args.length > 1 ? args[1] : args[0]) as { message: string }
      fs.appendFileSync(file, `${options.message}\n`)
      return { response: 0, checkboxChecked: false }
    }) as typeof dialog.showMessageBox
  }, askedFile)
  await wakeHost(token, ws)
  await expect.poll(() => (state().running_runs as number) ?? 0, { timeout: 60_000 }).toBeGreaterThan(0)
  const quitting = app.waitForEvent('close', { timeout: 200_000 })
  // As the window's close button does: a close request to the window, which the app may hold.
  await app.evaluate(({ BrowserWindow }, server) => {
    BrowserWindow.getAllWindows()
      .find((w) => w.webContents.getURL().startsWith(server))
      ?.close()
  }, SERVER)
  // The app asks before stopping, saying how many runs are going (the stub answers *stop*);
  // it stays up while the daemon lets those runs finish.
  await quitting
  const asked = existsSync(askedFile) ? readFileSync(askedFile, 'utf8').split('\n').filter(Boolean) : []
  expect(asked).toHaveLength(1)
  expect(asked[0]).toMatch(/middle of \d+ run/)
  results.d10StopAsked = asked[0]
  await expect.poll(() => alive(state().pid) || systemctl('is-active', `${UNIT}.service`) === 'active', { timeout: 150_000 }).toBe(false)

  // ── D9: no OS service, a daemon that keeps failing — the ladder, then a stop with the log
  app = await launch({ ARMARIUS_DESKTOP_LADDER_SCALE: '60' })
  page = await serverPage(app)
  await untilDaemonRuns()
  const settingsAgain = app.waitForEvent('window')
  await page.evaluate(() => (window as unknown as { armariusDesktop: { openSettings(): void } }).armariusDesktop.openSettings())
  const s2 = await settingsAgain
  await s2.locator('#opt-runAtLogin').uncheck()
  await expect.poll(() => existsSync(UNIT_FILE), { timeout: 60_000 }).toBe(false)
  await untilDaemonRuns()
  const config = join(HOME, 'daemon', 'daemon.json')
  copyFileSync(config, join(OUT, 'daemon.json.good'))
  writeFileSync(config, '{ this is not json')
  process.kill(state().pid as number, 'SIGKILL')
  await expect(s2.locator('#phase')).toHaveText(/stopped restarting/, { timeout: 240_000 })
  await expect(s2.locator('#paused-log')).not.toHaveText('')
  await shot(s2, 'd9-recovery-paused')
  results.d9PausedLog = await s2.locator('#paused-log').innerText()
  copyFileSync(join(OUT, 'daemon.json.good'), config)
  await s2.locator('#restart').click()
  await untilDaemonRuns()
  await expect(s2.locator('#phase')).toHaveText(/Running/, { timeout: 30_000 })
  await s2.close()

  // ── D12: signing out stops the daemon and leaves nothing of the person ────────────────
  const aliceMachine = (await api<{ id: string }[]>('/v1/me/machines', token)).body[0].id
  await page.goto(`${SERVER}/w/${ws}/account`)
  await page.getByRole('button', { name: /sign out/i }).click()
  await expect.poll(() => alive(state().pid), { timeout: 90_000 }).toBe(false)
  const afterSignOut = JSON.parse(readFileSync(config, 'utf8'))
  expect(afterSignOut.token).toBeUndefined()
  expect(existsSync(join(HOME, 'daemon', 'owner'))).toBe(false)
  expect(await page.evaluate(() => localStorage.getItem('armarius.access'))).toBeNull()
  results.d12SignedOut = { tokenGone: true, machineIdKept: afterSignOut.machine_id === aliceMachine }

  // Another person signs in on the same app: a machine of their own; the first one gets nothing.
  await signIn(page, bob)
  await firstSteps(page)
  await untilDaemonRuns()
  const bobToken = (await page.evaluate(() => localStorage.getItem('armarius.access')))!
  const bobMachines = (await api<{ id: string }[]>('/v1/me/machines', bobToken)).body
  expect(bobMachines).toHaveLength(1)
  expect(bobMachines[0].id).not.toBe(aliceMachine)
  const daemonNow = JSON.parse(readFileSync(config, 'utf8'))
  expect(daemonNow.machine_id).toBe(bobMachines[0].id)
  results.d12SwitchedTo = bobMachines[0].id
  await app.close()
})
