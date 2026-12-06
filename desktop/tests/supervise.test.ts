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

  it('a start that fails at once says so', async () => {
    const s = setup()
    const outcome = await ensureStarted({ paths: s.paths, commands: s.commands(() => {}, 1), ...s.timing })
    expect(outcome.kind === 'failed' && outcome.reason).toBe('start_failed')
  })
})
