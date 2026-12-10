// D19 (FR-007a, T030): the server refuses the daemon's token; reopening the app on a web session
// that is still good gets a new token — for the same machine when it only expired, for a new one
// when the machine was removed outright. Runs on the home a US1 run left behind (E2E_HOME): an
// app already linked and signed in.
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, readFileSync, rmSync } from 'node:fs'
import { homedir } from 'node:os'
import { join, resolve } from 'node:path'
import { _electron as electron, expect, test } from '@playwright/test'

const SERVER = process.env.E2E_SERVER ?? 'http://localhost:3000'
const HOME = resolve(process.env.E2E_HOME ?? '')
const DB = process.env.E2E_DB_CONTAINER ?? 'armarius-preview-db-1'

function appEnv(): Record<string, string> {
  const env: Record<string, string> = {
    HOME: process.env.HOME ?? '',
    USER: process.env.USER ?? '',
    LANG: 'en_US.UTF-8',
    PATH: '/usr/bin:/bin',
    SHELL: process.env.E2E_SHELL ?? '',
    ARMARIUS_DESKTOP_HOME: HOME,
  }
  for (const key of ['DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS', 'XDG_SESSION_TYPE', 'APPIMAGE_EXTRACT_AND_RUN']) {
    if (process.env[key]) env[key] = process.env[key]!
  }
  return env
}

/** The daemon's state file; empty while a restart has it out of the way. */
function state(): Record<string, unknown> {
  try {
    return JSON.parse(readFileSync(join(HOME, 'daemon', 'state.json'), 'utf8'))
  } catch {
    return {}
  }
}
const machineId = () => JSON.parse(readFileSync(join(HOME, 'daemon', 'daemon.json'), 'utf8')).machine_id as string
const sql = (query: string) =>
  execFileSync('docker', ['exec', DB, 'psql', '-U', 'armarius', '-d', 'armarius', '-Atc', query], { encoding: 'utf8' }).trim()

async function reopenAndWaitForRelink(token: { value: string | null }): Promise<void> {
  const app = await electron.launch({ executablePath: process.env.E2E_APP!, env: appEnv() })
  try {
    const page = await app.firstWindow()
    await page.waitForURL(`${SERVER}/**`, { timeout: 30_000 })
    await expect
      .poll(() => {
        const s = state()
        return s.token_rejected === false && !!s.last_beat_ok_at && !s.last_beat_error
      }, { timeout: 120_000 })
      .toBe(true)
    token.value = await page.evaluate(() => localStorage.getItem('armarius.access'))
  } finally {
    await app.close()
  }
}

async function myMachines(token: string): Promise<{ id: string }[]> {
  const response = await fetch(`${SERVER}/v1/me/machines`, { headers: { Authorization: `Bearer ${token}` } })
  return (await response.json()) as { id: string }[]
}

// The last test on this home (us1.spec.ts leaves it linked for this one): nothing of it stays on
// the machine — not its OS service, not its daemon.
test.afterAll(() => {
  if (!process.env.E2E_HOME) return
  const unit = `armarius-desktop-daemon-test-${createHash('sha256').update(HOME).digest('hex').slice(0, 8)}.service`
  const systemctl = (...args: string[]) => {
    try {
      execFileSync('systemctl', ['--user', ...args], { stdio: 'ignore' })
    } catch {
      // not there
    }
  }
  systemctl('disable', '--now', unit)
  rmSync(join(homedir(), '.config', 'systemd', 'user', unit), { force: true })
  systemctl('daemon-reload')
  systemctl('reset-failed', unit)
  const binary = join(HOME, 'daemon', 'bin', 'armarius-daemon')
  if (existsSync(binary)) {
    try {
      execFileSync(binary, ['stop', '-config', join(HOME, 'daemon', 'daemon.json')], { env: { HOME: homedir(), PATH: '/usr/bin:/bin' }, stdio: 'ignore' })
    } catch {
      // already stopped
    }
  }
})

test('D19: an expired token comes back for the same machine; a removed machine comes back as a new one', async () => {
  test.skip(!process.env.E2E_HOME || !process.env.E2E_APP || !process.env.E2E_SHELL, 'set E2E_HOME, E2E_APP, E2E_SHELL')
  const token = { value: null as string | null }

  // Expired: the server stops taking the daemon's token.
  const before = machineId()
  sql(`update machines set token_expires_at = now() - interval '1 hour' where id = '${before}'`)
  await expect.poll(() => state().token_rejected, { timeout: 90_000 }).toBe(true)
  await reopenAndWaitForRelink(token)
  expect(machineId()).toBe(before)
  expect((await myMachines(token.value!)).map((m) => m.id)).toEqual([before])

  // Removed outright by its owner.
  const ws = sql(`select workspace_id from machine_workspaces where machine_id = '${before}' limit 1`)
  const removed = await fetch(`${SERVER}/v1/workspaces/${ws}/machines/${before}`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${token.value}` },
  })
  expect(removed.status).toBe(204)
  await expect.poll(() => state().token_rejected, { timeout: 90_000 }).toBe(true)
  await reopenAndWaitForRelink(token)
  const after = machineId()
  expect(after).not.toBe(before)
  // Still held by the OS service after the relink, when the app installed one (FR-011).
  const unit = execFileSync('bash', ['-c', `ls ~/.config/systemd/user/ | grep -c '^armarius-desktop-daemon-test-' || true`], {
    encoding: 'utf8',
  }).trim()
  expect(Number(unit)).toBeGreaterThan(0)
  expect((await myMachines(token.value!)).map((m) => m.id)).toEqual([after])
})
