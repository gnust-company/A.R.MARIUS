import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import type { DaemonCommands } from '../src/main/daemon/commands'
import { daemonPaths } from '../src/main/daemon/paths'
import { ensureStarted, hasComeUp } from '../src/main/daemon/supervise'

function setup() {
  const paths = daemonPaths(mkdtempSync(join(tmpdir(), 'armarius-desktop-start-')))
  mkdirSync(paths.dir, { recursive: true })
  let clock = 0
  const started: string[] = []
  const commands = (onStart: () => void, code = 0): DaemonCommands => ({
    login: async () => ({ code: 0, stdout: '', stderr: '' }),
    start: async () => {
      started.push('start')
      onStart()
      return { code, stdout: '', stderr: '' }
    },
    stop: async () => ({ code: 0, stdout: '', stderr: '' }),
  })
  const timing = {
    now: () => clock,
    sleep: async (ms: number) => {
      clock += ms
    },
    alive: (pid?: number) => pid === 4242,
  }
  return { paths, commands, timing, started }
}

describe('starting the daemon (T027)', () => {
  it('has come up once it is alive and has beaten, well or not', () => {
    const alive = (pid?: number) => pid === 1
    expect(hasComeUp({ pid: 1, last_beat_ok_at: '2026-12-06T10:00:00Z' }, alive)).toBe(true)
    expect(hasComeUp({ pid: 1, last_beat_error: 'refused' }, alive)).toBe(true)
    expect(hasComeUp({ pid: 1, last_beat_ok_at: '0001-01-01T00:00:00Z' }, alive)).toBe(false)
    expect(hasComeUp({ pid: 2, last_beat_ok_at: '2026-12-06T10:00:00Z' }, alive)).toBe(false)
  })

  it('runs start, then waits for the first beat', async () => {
    const s = setup()
    const commands = s.commands(() => writeFileSync(s.paths.state, JSON.stringify({ pid: 4242 })))
    let beats = 0
    const sleep = async (ms: number) => {
      await s.timing.sleep(ms)
      if (++beats === 3) {
        writeFileSync(s.paths.state, JSON.stringify({ pid: 4242, last_beat_ok_at: '2026-12-06T10:00:00Z' }))
      }
    }
    const outcome = await ensureStarted({ paths: s.paths, commands, ...s.timing, sleep })
    expect(outcome.kind).toBe('running')
    expect(s.started).toEqual(['start'])
  })

  it('does not start a second daemon over a live one', async () => {
    const s = setup()
    writeFileSync(s.paths.state, JSON.stringify({ pid: 4242, last_beat_ok_at: '2026-12-06T10:00:00Z' }))
    const outcome = await ensureStarted({ paths: s.paths, commands: s.commands(() => {}), ...s.timing })
    expect(outcome.kind).toBe('running')
    expect(s.started).toEqual([])
  })

  it('gives up after 45 seconds with the end of the log', async () => {
    const s = setup()
    writeFileSync(s.paths.log, 'line 1\nline 2\ncannot reach server\n')
    const outcome = await ensureStarted({ paths: s.paths, commands: s.commands(() => {}), ...s.timing })
    expect(outcome).toEqual({ kind: 'failed', reason: 'start_timeout', logTail: ['line 1', 'line 2', 'cannot reach server'] })
  })

  it('a start that fails at once says so, with what start said', async () => {
    const s = setup()
    const commands = s.commands(() => {}, 1)
    commands.start = async () => ({ code: 1, stdout: '', stderr: 'daemon.json is not readable as JSON; move it aside\n' })
    const outcome = await ensureStarted({ paths: s.paths, commands, ...s.timing })
    expect(outcome.kind === 'failed' && outcome.reason).toBe('start_failed')
    expect(outcome.kind === 'failed' && outcome.logTail).toEqual(['daemon.json is not readable as JSON; move it aside'])
  })
})

import { Keeper, type KeeperPhase } from '../src/main/daemon/supervise'

/** A fake clock: `advance` runs whatever was scheduled, in time order. */
function ladder(restartWorks = false, scale = 1) {
  let now = 0
  let jobs: { at: number; job: () => void; id: number }[] = []
  let nextId = 0
  const phases: KeeperPhase[] = []
  const restartsAt: number[] = []
  let alive = false
  const keeper = new Keeper({
    now: () => now,
    schedule: (ms, job) => {
      const id = nextId++
      jobs.push({ at: now + ms, job, id })
      return () => {
        jobs = jobs.filter((j) => j.id !== id)
      }
    },
    restart: async () => {
      restartsAt.push(now)
      alive = restartWorks
      return restartWorks
    },
    logTail: () => ['line a', 'panic: config unreadable'],
    onChange: (phase) => phases.push(phase),
    scale,
  })
  /** Let time pass in 5-second checks, as the watcher does. */
  const advance = async (ms: number) => {
    const end = now + ms
    while (now < end) {
      now += 5000
      for (const due of jobs.filter((j) => j.at <= now)) {
        jobs = jobs.filter((j) => j.id !== due.id)
        due.job()
        await Promise.resolve()
      }
      keeper.observe(alive, true)
    }
  }
  return { keeper, phases, restartsAt, advance, setAlive: (v: boolean) => (alive = v) }
}

describe('the restart ladder (T034)', () => {
  it('two dead checks are not death; the third is', async () => {
    const l = ladder()
    l.keeper.observe(false, true)
    l.keeper.observe(false, true)
    expect(l.phases).toEqual([])
    l.keeper.observe(false, true)
    expect(l.phases).toEqual(['recovering'])
  })

  it('restarts after 15 s, 30 s, 2 min, 10 min, 10 min — then stops and shows the log', async () => {
    const l = ladder(false)
    await l.advance(31 * 60_000)
    // Dead for three checks, then the wait: 15 s + 15 s first. After a restart that fails, the
    // check in the same tick is the first of the three, so 10 s + the next wait.
    const gaps = l.restartsAt.map((at, i) => at - (i === 0 ? 0 : l.restartsAt[i - 1]))
    expect(gaps).toEqual([30_000, 40_000, 130_000, 610_000, 610_000])
    expect(l.restartsAt).toHaveLength(5)
    expect(l.phases.at(-1)).toBe('recovery_paused')
    expect(l.keeper.lastLogTail).toEqual(['line a', 'panic: config unreadable'])
    await l.advance(60 * 60_000)
    expect(l.restartsAt).toHaveLength(5)
  })

  it('sped up for a test run, only the waits shrink: it still stops after five', async () => {
    const l = ladder(false, 60)
    await l.advance(5 * 60_000)
    expect(l.restartsAt).toHaveLength(5)
    expect(l.keeper.phase).toBe('recovery_paused')
  })

  it('a restart that works goes back to watching, and a minute of running clears the count', async () => {
    const l = ladder(true)
    await l.advance(30_000)
    expect(l.restartsAt).toHaveLength(1)
    expect(l.phases).toEqual(['recovering', 'watching'])
    await l.advance(65_000)
    // Dies four more times, each after running a while: never paused.
    for (let i = 0; i < 6; i++) {
      l.setAlive(false)
      await l.advance(30_000)
      await l.advance(65_000)
    }
    expect(l.restartsAt).toHaveLength(7)
    expect(l.phases).not.toContain('recovery_paused')
  })

  it('not wanted (signed out, an OS service holds it) means no restarts', () => {
    const l = ladder()
    for (let i = 0; i < 10; i++) l.keeper.observe(false, false)
    expect(l.phases).toEqual([])
  })

  it('the person restarting it from the settings page starts the ladder over', async () => {
    const l = ladder(false)
    await l.advance(31 * 60_000)
    expect(l.keeper.phase).toBe('recovery_paused')
    l.keeper.reset()
    expect(l.keeper.phase).toBe('watching')
    expect(l.keeper.lastLogTail).toEqual([])
  })
})
