// D15 (FR-019): an app installed from a deb learns there is a new version and is told how to get
// it — it downloads nothing and installs nothing. Runs the app as the deb lays it out
// (`dpkg-deb -x` of the package: /opt/Armarius with `resources/package-type` = deb).
//
//   E2E_DEB_APP   …/opt/Armarius/armarius-desktop of the extracted deb (version N)
//   E2E_FEED_DIR  a directory holding N+1's latest-linux.yml and packages, served over HTTP
import { spawn, type ChildProcess } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { _electron as electron, expect, test } from '@playwright/test'

const SERVER = process.env.E2E_SERVER ?? 'http://localhost:3000'
const OUT = resolve(process.env.E2E_OUT ?? '/tmp/armarius-e2e-d15')
const HOME = join(OUT, 'home')
const PORT = 8898

test('D15: a deb install is told about the new version, and downloads nothing', async () => {
  test.skip(!process.env.E2E_DEB_APP || !process.env.E2E_FEED_DIR || !process.env.E2E_SHELL, 'set E2E_DEB_APP, E2E_FEED_DIR, E2E_SHELL')
  mkdirSync(HOME, { recursive: true })
  writeFileSync(join(HOME, 'desktop.json'), JSON.stringify({ schemaVersion: 1, serverUrl: SERVER, autoUpdate: false }))
  const requests: string[] = []
  const feed: ChildProcess = spawn('python3', ['-m', 'http.server', String(PORT), '--bind', '127.0.0.1', '--directory', resolve(process.env.E2E_FEED_DIR!)], {
    stdio: ['ignore', 'ignore', 'pipe'],
  })
  feed.stderr?.on('data', (chunk: Buffer) => requests.push(...String(chunk).split('\n').filter((l) => l.includes('GET'))))

  const env: Record<string, string> = {
    HOME: process.env.HOME ?? '',
    USER: process.env.USER ?? '',
    LANG: 'en_US.UTF-8',
    PATH: '/usr/bin:/bin',
    SHELL: process.env.E2E_SHELL!,
    ARMARIUS_DESKTOP_HOME: HOME,
    ARMARIUS_DESKTOP_UPDATE_URL: `http://127.0.0.1:${PORT}/`,
  }
  for (const key of ['DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS']) {
    if (process.env[key]) env[key] = process.env[key]!
  }
  const app = await electron.launch({ executablePath: resolve(process.env.E2E_DEB_APP!), env })
  try {
    const page = await app.firstWindow()
    await page.waitForURL(`${SERVER}/**`, { timeout: 30_000 })
    expect(await app.evaluate(() => process.env.APPIMAGE ?? null)).toBeNull()
    const opened = app.waitForEvent('window')
    await page.evaluate(() => (window as unknown as { armariusDesktop: { openSettings(): void } }).armariusDesktop.openSettings())
    const settings = await opened
    await settings.locator('#update-check').click()
    await expect(settings.locator('#update-status')).toContainText('installed as a system package', { timeout: 30_000 })
    await expect(settings.locator('#update-download')).toBeVisible()
    await expect(settings.locator('#update-install')).toBeHidden()
    await settings.screenshot({ path: join(OUT, 'd15-settings.png') })
    // Only the feed was read: no package, no AppImage, no blockmap fetched.
    await settings.waitForTimeout(3000)
    expect(requests.some((line) => line.includes('/latest-linux.yml'))).toBe(true)
    expect(requests.filter((line) => /\.(AppImage|deb|rpm|blockmap) /.test(line))).toEqual([])
  } finally {
    await app.close()
    feed.kill()
  }
})
