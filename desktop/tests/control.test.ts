import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it, vi } from 'vitest'
import type { DaemonCommands } from '../src/main/daemon/commands'
import { DaemonControl } from '../src/main/daemon/control'
import type { OsService } from '../src/main/daemon/os-service'
import { daemonPaths } from '../src/main/daemon/paths'
import { DaemonStateWatcher } from '../src/main/daemon/state'

function setup(files: { token: boolean; rejected: boolean }, runAtLogin = true) {
  const paths = daemonPaths(mkdtempSync(join(tmpdir(), 'armarius-desktop-control-')))
  mkdirSync(paths.binDir, { recursive: true })
  writeFileSync(paths.daemonBinary, '')
  writeFileSync(paths.config, JSON.stringify(files.token ? { token: 't', machine_id: 'm' } : {}))
  writeFileSync(paths.state, JSON.stringify({ pid: 0, token_rejected: files.rejected }))
  const calls: string[] = []
  let installed = false
  const service: OsService = {
    kind: 'systemd',
    name: 'svc',
    installed: () => installed,
    install: async () => {
      calls.push('install')
      installed = true
    },
    remove: async () => {
      calls.push('remove')
      installed = false
    },
    active: async () => installed,
    failed: async () => false,
    start: async () => {
      calls.push('service start')
    },
    stop: async () => {
      calls.push('service stop')
    },
  }
  const commands: DaemonCommands = {
    login: async () => ({ code: 0, stdout: '', stderr: '' }),
    start: async () => {
      calls.push('start')
      return { code: 0, stdout: '', stderr: '' }
    },
    stop: async () => {
      calls.push('stop')
      return { code: 0, stdout: '', stderr: '' }
    },
  }
  const watcher = new DaemonStateWatcher(paths, () => {}, 'linux')
  const control = new DaemonControl({ paths, commands, watcher, service, runAtLogin: () => runAtLogin })
  return { control, calls, setInstalled: (v: boolean) => (installed = v) }
}

describe('keeping the OS service in line with what the person wants', () => {
  it('linked and run-at-login: the service is installed', async () => {
    const s = setup({ token: true, rejected: false })
    await s.control.syncService()
    expect(s.calls).toEqual(['install'])
  })

  it('right after a relink, while the state file still says the old token was refused, the service stays', async () => {
    const s = setup({ token: true, rejected: true })
    s.setInstalled(true)
    await s.control.syncService()
    expect(s.calls).toEqual(['install'])
    expect(s.calls).not.toContain('remove')
  })

  it('not linked: no service', async () => {
    const s = setup({ token: false, rejected: false })
    s.setInstalled(true)
    await s.control.syncService()
    expect(s.calls).toEqual(['remove'])
  })

  it('run-at-login off: the service goes and the app runs the daemon itself', async () => {
    const s = setup({ token: true, rejected: false }, false)
    s.setInstalled(true)
    // Not awaited: bringing the daemon up waits for its first beat, which no fake gives.
    void s.control.syncService()
    await vi.waitFor(() => expect(s.calls).toEqual(['remove', 'start']))
  })
})
