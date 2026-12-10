// T051 (FR-010, SC-003, quickstart D13): the daemon a person installed by hand, in ~/.armarius,
// is untouched while the app runs every scenario from D2 to D12, and stays online throughout.
//
//   E2E_DEV_DAEMON   the hand-installed armarius-daemon binary (its `status -json` is read)
//   E2E_SHELL, E2E_SERVER, E2E_APP, APPIMAGE_EXTRACT_AND_RUN as for us1.spec.ts
//   E2E_REQUIRE_DEV_DAEMON=1  fail unless that daemon is running the whole time
//
// The scenarios themselves are us1.spec.ts (D1–D4, D20), d19.spec.ts and us2.spec.ts (D8–D12,
// D18), run here one after another; this file only watches the hand-installed daemon around them.
import { execFileSync, spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync, mkdirSync } from 'node:fs'
import { homedir } from 'node:os'
import { join, relative, resolve } from 'node:path'
import { expect, test } from '@playwright/test'

const HAND = join(homedir(), '.armarius')
const HAND_CONFIG = join(HAND, 'daemon.json')
const OUT = resolve(process.env.E2E_OUT ?? '/tmp/armarius-e2e-isolation')
/** Written by the daemon itself as it runs: not the app's doing, and not compared. */
const DAEMON_WRITES = new Set(['daemon.log', 'state.json'])

function checksums(dir: string): Record<string, string> {
  const out: Record<string, string> = {}
  const walk = (at: string) => {
    for (const name of readdirSync(at)) {
      const path = join(at, name)
      const info = statSync(path)
      if (info.isDirectory()) walk(path)
      else if (!(at === dir && (DAEMON_WRITES.has(name) || /^daemon\.log\.\d+$/.test(name)))) {
        out[relative(dir, path)] = createHash('sha256').update(readFileSync(path)).digest('hex')
      }
    }
  }
  if (existsSync(dir)) walk(dir)
  return out
}

/** The hand-installed daemon's own word on itself. Run with no search path to speak of, so its
 *  look for agent CLIs finds none (research R15). */
function handStatus(): { running: boolean; pid?: number } {
  const binary = process.env.E2E_DEV_DAEMON
  if (!binary) return { running: false }
  try {
    const out = execFileSync(binary, ['status', '-json', '-config', HAND_CONFIG], {
      encoding: 'utf8',
      env: { HOME: homedir(), PATH: '/usr/bin:/bin', LANG: 'C' },
      timeout: 60_000,
    })
    // `running` from spec 004 on; an older hand-installed daemon says `daemon_running`.
    const parsed = JSON.parse(out) as { running?: boolean; daemon_running?: boolean; pid?: number; daemon_pid?: number }
    return { running: !!(parsed.running ?? parsed.daemon_running), pid: parsed.pid ?? parsed.daemon_pid }
  } catch {
    return { running: false }
  }
}

function runSpec(spec: string, out: string, extra: Record<string, string> = {}): Promise<number> {
  return new Promise((done) => {
    const child = spawn('npx', ['playwright', 'test', spec], {
      cwd: resolve(__dirname, '..', '..'),
      env: { ...process.env, E2E_OUT: out, ...extra },
      stdio: ['ignore', 'inherit', 'inherit'],
    })
    child.on('close', (code) => done(code ?? 1))
  })
}

test('D13: the hand-installed daemon is untouched while the app runs D2–D12', async () => {
  test.setTimeout(60 * 60_000)
  mkdirSync(OUT, { recursive: true })
  const before = checksums(HAND)
  const samples: { at: string; step: string; running: boolean; pid?: number }[] = []
  let step = 'before'
  const sample = () => samples.push({ at: new Date().toISOString(), step, ...handStatus() })
  sample()
  const timer = setInterval(sample, 10_000)

  const outcomes: Record<string, number> = {}
  try {
    step = 'us1'
    outcomes.us1 = await runSpec('tests/e2e/us1.spec.ts', join(OUT, 'us1'))
    step = 'd19'
    outcomes.d19 = await runSpec('tests/e2e/d19.spec.ts', join(OUT, 'us1'), { E2E_HOME: join(OUT, 'us1', 'home') })
    step = 'us2'
    outcomes.us2 = await runSpec('tests/e2e/us2.spec.ts', join(OUT, 'us2'))
  } finally {
    clearInterval(timer)
    step = 'after'
    sample()
  }

  const after = checksums(HAND)
  const changed = Object.keys({ ...before, ...after }).filter((file) => before[file] !== after[file])
  writeFileSync(join(OUT, 'isolation.json'), JSON.stringify({ outcomes, files: Object.keys(before).length, changed, samples }, null, 2))

  expect(outcomes).toEqual({ us1: 0, d19: 0, us2: 0 })
  expect(Object.keys(before).length).toBeGreaterThan(0)
  expect(changed).toEqual([])
  if (process.env.E2E_REQUIRE_DEV_DAEMON === '1') {
    expect(samples.filter((s) => !s.running)).toEqual([])
    expect(new Set(samples.map((s) => s.pid)).size).toBe(1)
  }
})
