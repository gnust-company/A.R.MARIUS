// US1 on a real stack (T032): quickstart D1, D2, D3, D4 and D20, driving the packaged app.
import { randomBytes } from 'node:crypto'
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readdirSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { _electron as electron, expect, test, type ElectronApplication, type Page } from '@playwright/test'

const SERVER = process.env.E2E_SERVER ?? 'http://localhost:3000'
const OUT = resolve(process.env.E2E_OUT ?? mkdtempSync('/tmp/armarius-e2e-'))
const SHELL = process.env.E2E_SHELL
const LANG = process.env.E2E_LANG ?? 'en_US.UTF-8'

function appPath(): string {
  if (process.env.E2E_APP) return resolve(process.env.E2E_APP)
  const dist = resolve(__dirname, '..', '..', 'dist')
  const image = readdirSync(dist).find((f) => f.endsWith('.AppImage'))
  if (!image) throw new Error('no AppImage in dist/: run `npm run package -- --linux` first')
  return join(dist, image)
}

/**
 * Only what a desktop session gives an app opened from the menu — and a PATH without the
 * directories agent CLIs live in, so they are found through the login shell (D3).
 */
function appEnv(home: string): Record<string, string> {
  if (!SHELL) throw new Error('set E2E_SHELL (see tests/e2e/README.md)')
  const env: Record<string, string> = {
    HOME: process.env.HOME ?? '',
    USER: process.env.USER ?? '',
    LANG,
    LANGUAGE: LANG.split('.')[0],
    PATH: '/usr/bin:/bin',
    SHELL,
    ARMARIUS_DESKTOP_HOME: home,
  }
  // APPIMAGE_EXTRACT_AND_RUN: an AppImage on a machine without libfuse2 runs extracted to /tmp.
  for (const key of ['DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS', 'XDG_SESSION_TYPE', 'APPIMAGE_EXTRACT_AND_RUN']) {
    if (process.env[key]) env[key] = process.env[key]!
  }
  return env
}

async function api<T>(path: string, token: string, init: RequestInit = {}): Promise<{ status: number; body: T }> {
  const response = await fetch(`${SERVER}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, ...(init.headers ?? {}) },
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

/** Every screen the person saw, checked for a command they would have had to type (FR-005a). */
const seenText: { where: string; text: string }[] = []
async function remember(page: Page, where: string): Promise<void> {
  seenText.push({ where, text: await page.locator('body').innerText() })
}

test('US1: install, sign up in the app, the machine links itself and runs an agent', async () => {
  mkdirSync(join(OUT, 'shots'), { recursive: true })
  const home = join(OUT, 'home')
  mkdirSync(home, { recursive: true })
  const startedAt = Date.now()
  const app: ElectronApplication = await electron.launch({ executablePath: appPath(), env: appEnv(home) })
  try {
    const setup = await app.firstWindow()
    await setup.waitForLoadState('domcontentloaded')
    let page = setup

    // ── D1: the first page asks for the address and tells the two failures apart ──────────
    await expect(page.locator('#server')).toBeVisible()
    await shot(page, 'd1-setup')
    await page.fill('#server', 'http://127.0.0.1:9')
    await page.click('#connect')
    await expect(page.locator('#notice.error')).toContainText('Nothing answered', { timeout: 15_000 })
    const unreachable = await page.locator('#notice').innerText()
    await shot(page, 'd1-unreachable')
    await page.fill('#server', 'https://example.com')
    await page.click('#connect')
    await expect(page.locator('#notice.error')).toContainText('not an Armarius server', { timeout: 15_000 })
    const notArmarius = await page.locator('#notice').innerText()
    expect(notArmarius).not.toBe(unreachable)
    await shot(page, 'd1-not-armarius')
    // A new origin needs a new window: its preload is told the origin when the window is made.
    const next = app.waitForEvent('window')
    await page.fill('#server', SERVER)
    await page.click('#connect')
    page = await next
    await page.waitForURL(`${SERVER}/**`, { timeout: 30_000 })

    // The bridge is there on the server, and nowhere else (T024): a page of another origin
    // loaded into the same window (as from devtools) does not get it.
    const bridgeType = () => page.evaluate(() => typeof (window as { armariusDesktop?: unknown }).armariusDesktop)
    expect(await bridgeType()).toBe('object')
    await page.goto('https://example.com/')
    expect(await bridgeType()).toBe('undefined')
    await page.goto(`${SERVER}/`)
    expect(await bridgeType()).toBe('object')

    // A link off the server opens in the system browser and the window stays put (T023). The
    // system browser is stubbed here so the check does not open one on the test machine.
    await app.evaluate(({ shell }) => {
      const opened: string[] = []
      ;(globalThis as { opened?: string[] }).opened = opened
      shell.openExternal = async (url: string) => {
        opened.push(url)
      }
    })
    const windowsBefore = app.windows().length
    await page.evaluate(() => {
      const link = document.createElement('a')
      link.href = 'https://github.com/gnust-company'
      link.textContent = 'external'
      document.body.append(link)
      link.click()
      window.open('https://example.org/popup', '_blank')
    })
    await expect
      .poll(async () => (await app.evaluate(() => (globalThis as { opened?: string[] }).opened ?? [])).sort())
      .toEqual(['https://example.org/popup', 'https://github.com/gnust-company'])
    expect(page.url()).toBe(`${SERVER}/`)
    expect(app.windows().length).toBe(windowsBefore)

    // ── D20: a new account, signed up inside the app ──────────────────────────────────────
    const email = `verify-us1-${randomBytes(3).toString('hex')}@armarius.dev`
    const password = randomBytes(12).toString('base64url')
    writeFileSync(join(OUT, 'account.json'), JSON.stringify({ email, password }))
    chmodSync(join(OUT, 'account.json'), 0o600)
    await page.goto(`${SERVER}/login`)
    await page.getByRole('button', { name: 'Create one' }).click()
    await page.fill('#fullName', 'Verify US1')
    await page.fill('#email', email)
    await page.fill('#password', password)
    await page.fill('#confirmPassword', password)
    await page.locator('form button[type="submit"]').click()
    await page.waitForURL(`${SERVER}/onboarding**`, { timeout: 30_000 })
    await remember(page, 'onboarding-name')
    await shot(page, 'd20-name')
    await page.locator('form button[type="submit"]').click()
    await page.fill('#ob-workspace', 'US1 check')
    await remember(page, 'onboarding-workspace')
    await page.locator('form button[type="submit"]').click()

    // The connect step: progress of the app linking this machine, no command to type.
    await expect(page.getByRole('heading', { name: 'Connect a machine' })).toBeVisible({ timeout: 30_000 })
    await remember(page, 'onboarding-connect')
    await shot(page, 'd20-connect')
    // It moves on by itself once the machine has reported its runtimes (FR-005a, FR-121).
    await expect(page.locator('#ob-host-name')).toBeVisible({ timeout: 180_000 })
    const onlineAfter = Date.now() - startedAt
    await remember(page, 'onboarding-first-agent')
    await shot(page, 'd20-first-agent')
    await page.locator('form button[type="submit"]').last().click()
    await page.waitForURL((url) => !url.pathname.startsWith('/onboarding'), { timeout: 60_000 })
    await remember(page, 'after-onboarding')
    await shot(page, 'd20-done')

    for (const { where, text } of seenText) {
      expect(text, `${where} shows a command`).not.toContain('armarius-daemon')
    }

    // ── D2, D3: the machine on the Machines screen, online, linked by the app, with claude_code
    const token = await page.evaluate(() => localStorage.getItem('armarius.access'))
    expect(token).toBeTruthy()
    const mine = await api<{ id: string; linked_by: string }[]>('/v1/me/machines', token!)
    expect(mine.status).toBe(200)
    expect(mine.body).toHaveLength(1)
    expect(mine.body[0].linked_by).toBe('desktop')
    const machineId = mine.body[0].id
    const workspaces = await api<{ id: string; workspace_agent_id: string | null }[]>('/v1/workspaces', token!)
    const ws = workspaces.body[0]
    const machines = await api<Record<string, unknown>[]>(`/v1/workspaces/${ws.id}/machines`, token!)
    const listed = machines.body.find((m) => m.id === machineId)
    expect(listed, 'the machine is on the Machines screen of the new workspace').toBeTruthy()
    await page.goto(`${SERVER}/w/${ws.id}/machines`)
    await expect(page.getByText('claude_code').first()).toBeVisible({ timeout: 30_000 })
    await shot(page, 'd2-machines')
    writeFileSync(
      join(OUT, 'result.json'),
      JSON.stringify({ machineId, workspaceId: ws.id, listed, onlineAfterMs: onlineAfter }, null, 2),
    )

    // ── D4: one real run on this machine — the workspace's host agent, placed on it above,
    // wakes for a project-setup chat.
    const started = await api<{ id: string }>(`/v1/workspaces/${ws.id}/onboarding`, token!, { method: 'POST' })
    expect([200, 201]).toContain(started.status)
    let replied: unknown = null
    const until = Date.now() + 8 * 60_000
    while (Date.now() < until) {
      const session = await api<{ transcript?: { role: string; text?: string }[] }>(
        `/v1/onboarding/${started.body.id}`,
        token!,
      )
      const fromAgent = (session.body.transcript ?? []).filter((m) => m.role !== 'patron' && m.text?.trim())
      if (fromAgent.length) {
        replied = fromAgent.at(-1)
        break
      }
      await new Promise((r) => setTimeout(r, 5000))
    }
    expect(replied, 'the host agent answered from this machine').toBeTruthy()
    writeFileSync(join(OUT, 'd4.json'), JSON.stringify({ session: started.body.id, replied }, null, 2))
  } finally {
    writeFileSync(join(OUT, 'shots.txt'), shots.join('\n'))
    await app.close()
  }
  expect(existsSync(join(home, 'daemon', 'bin', 'armarius-daemon'))).toBe(true)
})

test('D1 in Vietnamese, and at 375px wide nothing runs off the side (T025)', async () => {
  mkdirSync(join(OUT, 'shots'), { recursive: true })
  const home = mkdtempSync(join(OUT, 'home-vi-'))
  const env = { ...appEnv(home), LANG: 'vi_VN.UTF-8', LANGUAGE: 'vi_VN' }
  const app = await electron.launch({ executablePath: appPath(), env })
  try {
    const page = await app.firstWindow()
    await expect(page.locator('h1')).toHaveText('Kết nối tới server Armarius của bạn')
    await shot(page, 'd1-vi-setup')
    await page.fill('#server', 'http://127.0.0.1:9')
    await page.click('#connect')
    await expect(page.locator('#notice.error')).toContainText('Không có gì trả lời', { timeout: 15_000 })
    await shot(page, 'd1-vi-unreachable')
    await page.fill('#server', 'https://example.com')
    await page.click('#connect')
    await expect(page.locator('#notice.error')).toContainText('không phải server Armarius', { timeout: 15_000 })
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].setSize(375, 760))
    await page.waitForTimeout(500)
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(overflow).toBeLessThanOrEqual(0)
    await shot(page, 'd1-vi-375')
  } finally {
    await app.close()
  }
})
