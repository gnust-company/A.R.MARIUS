// T057 and T058 on a real stack, driving the packaged app:
// - T057 (FR-007a, FR-013): when the server turns the daemon away, or the app gives up restarting
//   it, the **main window** says so on every in-workspace screen, with a way on, and stops saying
//   it once the daemon runs again;
// - T058 (FR-014): the settings page names the workspaces this machine serves, and the list
//   follows the machine into a new workspace and out of one.
//
// Environment as for us1.spec.ts (tests/e2e/README.md), plus E2E_DB_CONTAINER (default
// `armarius-preview-db-1`) to expire the machine's token. A throwaway home and account; a systemd
// user unit under a test name, removed afterwards.
import { execFileSync } from 'node:child_process'
import { createHash, randomBytes } from 'node:crypto'
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join, resolve } from 'node:path'
import { _electron as electron, expect, test, type ElectronApplication, type Page } from '@playwright/test'

const SERVER = process.env.E2E_SERVER ?? 'http://localhost:3000'
const DB = process.env.E2E_DB_CONTAINER ?? 'armarius-preview-db-1'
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

const sql = (query: string) =>
  execFileSync('docker', ['exec', DB, 'psql', '-U', 'armarius', '-d', 'armarius', '-Atc', query], { encoding: 'utf8' }).trim()

const machineId = () => JSON.parse(readFileSync(join(HOME, 'daemon', 'daemon.json'), 'utf8')).machine_id as string

async function api<T>(path: string, token: string | null, init: RequestInit = {}): Promise<{ status: number; body: T }> {
  const response = await fetch(`${SERVER}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(init.headers ?? {}) },
  })
  const text = await response.text()
  return { status: response.status, body: (text ? JSON.parse(text) : null) as T }
}

const shots: string[] = []
async function shot(page: Page, name: string): Promise<void> {
  const file = join(OUT, 'shots', `${name}.png`)
  await page.screenshot({ path: file })
  shots.push(file)
}

async function serverPage(app: ElectronApplication): Promise<Page> {
  await expect.poll(() => app.windows().some((w) => w.url().startsWith(SERVER)), { timeout: 30_000 }).toBe(true)
  return app.windows().find((w) => w.url().startsWith(SERVER))!
}

async function untilDaemonRuns(timeout = 90_000): Promise<void> {
  await expect
    .poll(() => {
      const s = state()
      return alive(s.pid) && !!s.last_beat_ok_at && !String(s.last_beat_ok_at).startsWith('0001') && !s.token_rejected
    }, { timeout })
    .toBe(true)
}

async function openSettings(app: ElectronApplication, page: Page): Promise<Page> {
  const opened = app.waitForEvent('window')
  await page.evaluate(() => (window as unknown as { armariusDesktop: { openSettings(): void } }).armariusDesktop.openSettings())
  return opened
}

/** The main window narrowed to a phone's width and laid out again from the start, as a narrow
 *  window someone opens is (a reload while the daemon is fine; reloading while it is turned
 *  away would have the app link it again at once). Returns the size to go back to. */
async function narrow(app: ElectronApplication, page: Page): Promise<number[]> {
  const size = await app.evaluate(({ BrowserWindow }, server) => {
    const win = BrowserWindow.getAllWindows().find((w) => w.webContents.getURL().startsWith(server))!
    const before = win.getSize()
    win.setMinimumSize(320, 400)
    win.setSize(375, 812)
    return before
  }, SERVER)
  await expect.poll(() => page.evaluate(() => window.innerWidth), { timeout: 10_000 }).toBeLessThan(400)
  await page.reload()
  await page.waitForLoadState('domcontentloaded')
  return size
}

async function widen(app: ElectronApplication, size: number[]): Promise<void> {
  await app.evaluate(({ BrowserWindow }, args) => {
    const win = BrowserWindow.getAllWindows().find((w) => w.webContents.getURL().startsWith(args.server))!
    win.setSize(args.size[0], args.size[1])
  }, { server: SERVER, size })
}

/** Nothing pushes the narrow page sideways; what sticks out, if anything, is written down. */
async function noSidewaysOverflow(page: Page, name: string): Promise<void> {
  const offenders = await page.evaluate(() => {
    const width = document.documentElement.clientWidth
    return [...document.querySelectorAll<HTMLElement>('body *')]
      .filter((el) => el.getBoundingClientRect().right > width + 1)
      .slice(0, 12)
      .map((el) => `${el.tagName.toLowerCase()}.${String(el.className).slice(0, 60)} right=${Math.round(el.getBoundingClientRect().right)}`)
  })
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  results[`${name}-overflow`] = { overflow, offenders }
  await shot(page, name)
  expect(overflow).toBeLessThanOrEqual(0)
}

const results: Record<string, unknown> = {}

test.afterAll(() => {
  writeFileSync(join(OUT, 'notice-results.json'), JSON.stringify(results, null, 2))
  writeFileSync(join(OUT, 'shots.txt'), shots.join('\n'))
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

test('T057, T058: the main window tells of daemon trouble; settings name the workspaces served', async () => {
  test.setTimeout(900_000)
  mkdirSync(join(OUT, 'shots'), { recursive: true })
  mkdirSync(HOME, { recursive: true })
  const account = { email: `verify-notice-${randomBytes(3).toString('hex')}@armarius.dev`, password: randomBytes(12).toString('base64url') }
  expect((await api('/auth/register', null, { method: 'POST', body: JSON.stringify({ ...account, full_name: 'Verify Notice' }) })).status).toBe(201)
  writeFileSync(join(OUT, 'account.json'), JSON.stringify(account))
  chmodSync(join(OUT, 'account.json'), 0o600)

  // Linked through the app; the ladder runs sixty times faster so D9 fits in a test.
  const app = await electron.launch({ executablePath: appPath(), env: appEnv({ ARMARIUS_DESKTOP_LADDER_SCALE: '60' }) })
  let page = await app.firstWindow()
  await page.fill('#server', SERVER)
  await page.click('#connect')
  page = await serverPage(app)
  await page.goto(`${SERVER}/login`)
  await page.fill('#email', account.email)
  await page.fill('#password', account.password)
  await page.locator('form button[type="submit"]').click()
  await page.waitForURL((url) => !url.pathname.startsWith('/login'), { timeout: 30_000 })
  await untilDaemonRuns()
  const token = (await page.evaluate(() => localStorage.getItem('armarius.access')))!
  const first = (await api<{ id: string; name: string }[]>('/v1/workspaces', token)).body[0]
  await page.goto(`${SERVER}/w/${first.id}/machines`)
  await expect(page.getByTestId('desktop-notice')).toHaveCount(0)

  // ── T058: the settings page names the workspace this machine serves ───────────────────
  const settings = await openSettings(app, page)
  await expect(settings.locator('#workspaces li')).toHaveCount(1, { timeout: 30_000 })
  await expect(settings.locator('#workspaces .served-name')).toHaveText(first.name)
  await expect(settings.locator('#workspaces .served-count')).toContainText('Runtimes: ')

  // A new workspace of this person's own: the machine comes with it, and the list grows.
  const made = await api<{ id: string; name: string }>('/v1/workspaces', token, { method: 'POST', body: JSON.stringify({ name: 'T058 second' }) })
  expect(made.status).toBe(201)
  await page.reload() // the web UI reads its workspace list again and tells the app the names
  // In the order the server lists them, which is not the order they were made in.
  await expect
    .poll(async () => (await settings.locator('#workspaces .served-name').allInnerTexts()).sort(), { timeout: 60_000 })
    .toEqual([first.name, 'T058 second'].sort())
  await shot(settings, 't058-settings-two-workspaces-en')
  results.t058Two = await settings.locator('#workspaces').innerText()

  // Taken out of the second one: the list shrinks once the daemon has heard.
  const out = await api(`/v1/workspaces/${made.body.id}/machines/${machineId()}/membership`, token, { method: 'DELETE' })
  expect(out.status).toBe(204)
  await expect(settings.locator('#workspaces .served-name')).toHaveText([first.name], { timeout: 60_000 })
  results.t058AfterLeave = await settings.locator('#workspaces').innerText()
  await settings.close()

  // ── T057, D19: the server turns the daemon away; the main window says so ───────────────
  const before = machineId()
  sql(`update machines set token_expires_at = now() - interval '1 hour' where id = '${before}'`)
  await expect.poll(() => state().token_rejected, { timeout: 90_000 }).toBe(true)
  const notice = page.getByTestId('desktop-notice')
  await expect(notice).toHaveAttribute('data-phase', 'signed_out', { timeout: 30_000 })
  await shot(page, 't057-signed-out-en')
  results.t057SignedOut = await notice.innerText()
  await notice.getByRole('button', { name: /link this computer again/i }).click()
  await expect(notice).toHaveCount(0, { timeout: 90_000 })
  await untilDaemonRuns()
  expect(machineId()).toBe(before)

  // ── T057, D9: the app gives up restarting a daemon that keeps failing ─────────────────
  // No OS service, so the app's own ladder is what restarts it (as in us2.spec.ts).
  const s2 = await openSettings(app, page)
  await s2.locator('#opt-runAtLogin').uncheck()
  await expect.poll(() => existsSync(UNIT_FILE), { timeout: 60_000 }).toBe(false)
  await untilDaemonRuns()
  await s2.close()
  const config = join(HOME, 'daemon', 'daemon.json')
  copyFileSync(config, join(OUT, 'daemon.json.good'))
  writeFileSync(config, '{ this is not json')
  process.kill(state().pid as number, 'SIGKILL')
  await expect(notice).toHaveAttribute('data-phase', 'recovery_paused', { timeout: 240_000 })
  await shot(page, 't057-recovery-paused-en')
  results.t057Paused = await notice.innerText()
  // Its button opens the app's settings, where the log and *restart* are.
  const s3Opened = app.waitForEvent('window')
  await notice.getByRole('button', { name: /open app settings/i }).click()
  const s3 = await s3Opened
  await expect(s3.locator('#paused-log')).not.toHaveText('')
  copyFileSync(join(OUT, 'daemon.json.good'), config)
  await s3.locator('#restart').click()
  await untilDaemonRuns()
  await expect(notice).toHaveCount(0, { timeout: 30_000 })
  await s3.close()

  // ── The same band in Vietnamese, and at a phone's width ───────────────────────────────
  const expireAndWait = async () => {
    sql(`update machines set token_expires_at = now() - interval '1 hour' where id = '${before}'`)
    await expect.poll(() => state().token_rejected, { timeout: 90_000 }).toBe(true)
    await expect(notice).toHaveAttribute('data-phase', 'signed_out', { timeout: 30_000 })
  }
  const relinkAndWait = async () => {
    await notice.getByRole('button', { name: 'Nối lại máy này' }).click()
    await expect(notice).toHaveCount(0, { timeout: 90_000 })
    await untilDaemonRuns()
    expect(machineId()).toBe(before)
  }
  await page.evaluate(() => localStorage.setItem('armarius.lang', 'vi'))
  await page.reload()
  await expireAndWait()
  await expect(notice).toContainText('Máy này đã ngừng nhận việc')
  await shot(page, 't057-signed-out-vi')
  const settingsVi = await openSettings(app, page)
  await expect(settingsVi.locator('h3')).toHaveText('Máy này đang phục vụ')
  await shot(settingsVi, 't058-settings-vi')
  await settingsVi.close()
  await relinkAndWait()

  const size = await narrow(app, page)
  await expireAndWait()
  await noSidewaysOverflow(page, 't057-signed-out-vi-375')
  await relinkAndWait()
  await widen(app, size)

  await app.close()
})
