import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import type { DaemonState } from '../src/shared/bridge'
import { daemonPaths } from '../src/main/daemon/paths'
import { spawn } from 'node:child_process'
import { DaemonStateWatcher, isDaemonAlive, stateOf, type Observation } from '../src/main/daemon/state'

const seen = (over: Partial<Observation>): Observation => ({
  binaryPresent: true,
  linked: true,
  machineId: 'm1',
  raw: { pid: 10, running_runs: 2, last_beat_ok_at: '2026-12-06T10:00:00Z', symlink_capable: true },
  pidAlive: true,
  platform: 'linux',
  ...over,
})

describe('the daemon state the window is told', () => {
  it('a live, linked daemon is running, with its runs and last beat', () => {
    expect(stateOf(seen({}))).toEqual({
      phase: 'running',
      machineId: 'm1',
      runningRuns: 2,
      lastBeatOkAt: '2026-12-06T10:00:00Z',
      lastError: null,
    })
  })

  it('no state file is not_linked when there is no token, stopped when there is one', () => {
    expect(stateOf(seen({ linked: false, machineId: null, raw: null, pidAlive: false })).phase).toBe('not_linked')
    expect(stateOf(seen({ raw: null, pidAlive: false })).phase).toBe('stopped')
  })

  it('a dead pid is stopped', () => {
    const state = stateOf(seen({ pidAlive: false }))
    expect(state.phase).toBe('stopped')
    expect(state.runningRuns).toBe(0)
  })

  it('a token the server refused is signed_out, alive or not (FR-007a)', () => {
    const raw = { pid: 10, token_rejected: true, last_beat_error: 'unauthorized' }
    expect(stateOf(seen({ raw })).phase).toBe('signed_out')
    expect(stateOf(seen({ raw, pidAlive: false })).phase).toBe('signed_out')
  })

  it('no symlinks on Windows is needs_developer_mode', () => {
    const raw = { pid: 10, symlink_capable: false }
    expect(stateOf(seen({ raw, platform: 'win32' })).phase).toBe('needs_developer_mode')
    expect(stateOf(seen({ raw, platform: 'linux' })).phase).toBe('running')
  })

  it('a missing binary wins over everything', () => {
    expect(stateOf(seen({ binaryPresent: false })).phase).toBe('binary_missing')
  })

  it('a zero beat time is no beat at all, and a failed beat is a code', () => {
    const raw = { pid: 10, last_beat_ok_at: '0001-01-01T00:00:00Z', last_beat_error: 'dial tcp: refused' }
    const state = stateOf(seen({ raw }))
    expect(state.lastBeatOkAt).toBeNull()
    expect(state.lastError).toBe('beat_failed')
  })
})

describe('a broken config file', () => {
  it('reads as a linked daemon that cannot start, not as a machine nobody linked (D9)', async () => {
    const { readLink } = await import('../src/main/daemon/state')
    const dir = mkdtempSync(join(tmpdir(), 'armarius-desktop-link-'))
    const file = join(dir, 'daemon.json')
    expect(readLink(file)).toEqual({ linked: false, machineId: null })
    writeFileSync(file, '{ this is not json')
    expect(readLink(file)).toEqual({ linked: true, machineId: null })
    writeFileSync(file, JSON.stringify({ auto_update: false }))
    expect(readLink(file)).toEqual({ linked: false, machineId: null })
  })
})

describe('DaemonStateWatcher', () => {
  function files() {
    const paths = daemonPaths(mkdtempSync(join(tmpdir(), 'armarius-desktop-state-')))
    mkdirSync(paths.binDir, { recursive: true })
    writeFileSync(paths.daemonBinary, '')
    writeFileSync(paths.config, JSON.stringify({ token: 't', machine_id: 'm1' }))
    return paths
  }

  it('a state file written half way keeps the state before it', () => {
    const paths = files()
    const told: DaemonState[] = []
    const watcher = new DaemonStateWatcher(paths, (s) => told.push(s), 'linux')
    // This test process stands in for a live daemon pid; on Linux the command line check fails
    // for it, so the state reads stopped — what matters is that it does not change on a bad file.
    writeFileSync(paths.state, JSON.stringify({ pid: process.pid, token_rejected: true }))
    watcher.refresh()
    expect(told.at(-1)?.phase).toBe('signed_out')
    writeFileSync(paths.state, '{"pid": 1')
    watcher.refresh()
    expect(watcher.current().phase).toBe('signed_out')
    expect(told).toHaveLength(1)
  })

  it('tells the window once per change, not once per look', () => {
    const paths = files()
    const told: DaemonState[] = []
    const watcher = new DaemonStateWatcher(paths, (s) => told.push(s), 'linux')
    watcher.refresh()
    watcher.refresh()
    expect(told.map((s) => s.phase)).toEqual(['stopped'])
    watcher.setOverlay('starting')
    expect(told.map((s) => s.phase)).toEqual(['stopped', 'starting'])
    watcher.setOverlay(null)
    expect(told.map((s) => s.phase)).toEqual(['stopped', 'starting', 'stopped'])
  })
})

describe.runIf(process.platform === 'linux')('a pid in the state file', () => {
  it('is the daemon only when that process is an armarius-daemon (a reused pid is not)', async () => {
    const other = spawn('/bin/sleep', ['5'])
    // `exec -a` names the process the way the daemon's own command line reads.
    const daemon = spawn('/bin/bash', ['-c', 'exec -a armarius-daemon /bin/sleep 5'])
    try {
      await new Promise((r) => setTimeout(r, 150))
      expect(isDaemonAlive(other.pid)).toBe(false)
      expect(isDaemonAlive(daemon.pid)).toBe(true)
      expect(isDaemonAlive(process.pid)).toBe(false)
      expect(isDaemonAlive(undefined)).toBe(false)
      expect(isDaemonAlive(2 ** 22 + 12345)).toBe(false)
    } finally {
      other.kill()
      daemon.kill()
    }
  })
})
