// T042 (FR-017) on Linux, as W3 does on Windows: the daemon binary in <userData>/daemon/bin goes
// missing (an antivirus quarantining it). The window says so with a band; the settings page copies
// it back from the app and starts it. Runs on a home a US1 or US2 run left linked (E2E_HOME).
import { existsSync, readFileSync, rmSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { _electron as electron, expect, test } from '@playwright/test'

const SERVER = process.env.E2E_SERVER ?? 'http://localhost:3000'
const HOME = resolve(process.env.E2E_HOME ?? '')
const OUT = resolve(process.env.E2E_OUT ?? HOME)

function env(): Record<string, string> {
  const e: Record<string, string> = {
    HOME: process.env.HOME ?? '',
    USER: process.env.USER ?? '',
    LANG: 'en_US.UTF-8',
    PATH: '/usr/bin:/bin',
    SHELL: process.env.E2E_SHELL ?? '',
    ARMARIUS_DESKTOP_HOME: HOME,
  }
  for (const key of ['DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS', 'APPIMAGE_EXTRACT_AND_RUN']) {
    if (process.env[key]) e[key] = process.env[key]!
  }
  return e
}

function running(): boolean {
  try {
    const pid = JSON.parse(readFileSync(join(HOME, 'daemon', 'state.json'), 'utf8')).pid
    return readFileSync(`/proc/${pid}/cmdline`, 'utf8').includes('armarius-daemon')
  } catch {
    return false
  }
}

test('a missing daemon binary: the band, then copied back from the app', async () => {
  test.skip(!process.env.E2E_HOME || !process.env.E2E_APP || !process.env.E2E_SHELL, 'set E2E_HOME, E2E_APP, E2E_SHELL')
  const app = await electron.launch({ executablePath: process.env.E2E_APP!, env: env() })
  try {
    await expect.poll(() => app.windows().some((w) => w.url().startsWith(SERVER)), { timeout: 30_000 }).toBe(true)
    const page = app.windows().find((w) => w.url().startsWith(SERVER))!
    await expect.poll(running, { timeout: 90_000 }).toBe(true)
    // The words below are the English ones, whatever language this home was left in.
    await page.evaluate(() => localStorage.setItem('armarius.lang', 'en'))
    await page.reload()
    const binary = join(HOME, 'daemon', 'bin', 'armarius-daemon')

    rmSync(binary)
    const band = page.getByRole('alert').filter({ hasText: 'missing' })
    await expect(band).toBeVisible({ timeout: 20_000 })
    await page.screenshot({ path: join(OUT, 'binary-missing-band.png') })

    const opened = app.waitForEvent('window')
    await band.getByRole('button', { name: 'Open app settings' }).click()
    const settings = await opened
    const restore = settings.locator('#restart')
    await expect(restore).toHaveText('Copy the daemon back from the app', { timeout: 20_000 })
    await settings.screenshot({ path: join(OUT, 'binary-missing-settings.png') })
    await restore.click()

    await expect.poll(() => existsSync(binary), { timeout: 30_000 }).toBe(true)
    await expect(settings.locator('#phase')).toHaveText(/Running/, { timeout: 90_000 })
    await expect(band).toBeHidden({ timeout: 20_000 })
  } finally {
    await app.close()
  }
})
