import { existsSync, mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { daemonPaths } from '../src/main/daemon/paths'
import { autostartEntry, osService, serviceName, systemdUnit, SERVICE_NAME } from '../src/main/daemon/os-service'

const paths = daemonPaths('/home/u/.config/Armarius')

// systemd and XDG autostart are Linux's; their paths are written the Linux way.
describe.runIf(process.platform !== 'win32')('the systemd user unit (T036)', () => {
  const unit = systemdUnit(paths, { PATH: '/home/u/.local/bin:/usr/bin', SHELL: '/bin/zsh', LANG: 'vi_VN.UTF-8' })

  it('runs the app\'s own daemon in the foreground on the app\'s config', () => {
    expect(unit).toContain(
      'ExecStart="/home/u/.config/Armarius/daemon/bin/armarius-daemon" start -foreground -config "/home/u/.config/Armarius/daemon/daemon.json"',
    )
  })

  it('writes to the same log the app reads, not only the journal', () => {
    expect(unit).toContain('StandardOutput=append:/home/u/.config/Armarius/daemon/daemon.log')
    expect(unit).toContain('StandardError=append:/home/u/.config/Armarius/daemon/daemon.log')
  })

  it('restarts it when it dies, and starts it at login', () => {
    expect(unit).toContain('Restart=on-failure')
    expect(unit).toContain('WantedBy=default.target')
  })

  it('gives the runs it holds time to finish when stopped', () => {
    expect(unit).toContain('KillMode=mixed')
    expect(unit).toMatch(/TimeoutStopSec=\d+/)
  })

  it('carries the app\'s PATH and SHELL, so it finds the same agent CLIs (FR-015)', () => {
    expect(unit).toContain('Environment="PATH=/home/u/.local/bin:/usr/bin"')
    expect(unit).toContain('Environment="SHELL=/bin/zsh"')
    expect(unit).toContain('Environment="LANG=vi_VN.UTF-8"')
  })

  it('quotes paths with spaces, quotes and percent signs', () => {
    const odd = systemdUnit(daemonPaths('/home/u/My "Apps" 100%'), {})
    expect(odd).toContain('ExecStart="/home/u/My \\"Apps\\" 100%%/daemon/bin/armarius-daemon"')
    expect(odd).not.toContain('Environment=')
  })
})

describe.runIf(process.platform !== 'win32')('the XDG autostart entry, without systemd', () => {
  it('starts the daemon at login, detached', () => {
    const entry = autostartEntry(paths, SERVICE_NAME)
    expect(entry).toContain('Exec="/home/u/.config/Armarius/daemon/bin/armarius-daemon" start -config "/home/u/.config/Armarius/daemon/daemon.json"')
    expect(entry).toContain('NoDisplay=true')
  })
})

describe('the service name', () => {
  it('is the real one normally, and a test one per throwaway home', () => {
    expect(serviceName(null)).toBe('armarius-desktop-daemon')
    const a = serviceName('/tmp/a')
    expect(a).toMatch(/^armarius-desktop-daemon-test-[0-9a-f]{8}$/)
    expect(serviceName('/tmp/a')).toBe(a)
    expect(serviceName('/tmp/b')).not.toBe(a)
  })
})

describe('installing and removing', () => {
  function fake() {
    const calls: string[] = []
    const configHome = mkdtempSync(join(tmpdir(), 'armarius-desktop-svc-'))
    const runner = async (command: string, args: string[]) => {
      calls.push([command, ...args].join(' '))
      return { code: 0, stdout: '' }
    }
    return { calls, configHome, runner }
  }

  it('systemd: writes the unit, reloads once, enables and starts it; removal undoes all of it', async () => {
    const f = fake()
    const service = osService({ paths, name: 'svc', kind: 'systemd', env: () => ({ PATH: '/usr/bin' }), runner: f.runner, configHome: f.configHome })
    const file = join(f.configHome, 'systemd', 'user', 'svc.service')
    await service.install()
    await service.install()
    expect(readFileSync(file, 'utf8')).toContain('Environment="PATH=/usr/bin"')
    expect(f.calls).toEqual([
      'systemctl --user daemon-reload',
      'systemctl --user enable --now svc.service',
      'systemctl --user enable --now svc.service',
    ])
    expect(service.installed()).toBe(true)
    await service.remove()
    expect(existsSync(file)).toBe(false)
    expect(f.calls.slice(3)).toEqual([
      'systemctl --user disable --now svc.service',
      'systemctl --user daemon-reload',
      'systemctl --user reset-failed svc.service',
    ])
  })

  it('autostart: only the entry file, no service manager', async () => {
    const f = fake()
    const service = osService({ paths, name: 'svc', kind: 'autostart', env: () => ({}), runner: f.runner, configHome: f.configHome })
    await service.install()
    expect(existsSync(join(f.configHome, 'autostart', 'svc.desktop'))).toBe(true)
    await service.remove()
    expect(existsSync(join(f.configHome, 'autostart', 'svc.desktop'))).toBe(false)
    expect(f.calls).toEqual([])
  })
})

import { scheduledTaskName, scheduledTaskXml } from '../src/main/daemon/os-service'

describe('the Windows scheduled task (T045)', () => {
  const win = daemonPaths('C:\\Users\\An & Co\\AppData\\Roaming\\Armarius')
  const task = scheduledTaskXml(win, 'DESKTOP-1\\an')

  it('runs the app\'s own daemon in the foreground at this person\'s log on, as them, unelevated', () => {
    expect(task).toContain('<LogonTrigger>')
    expect(task).toContain('<UserId>DESKTOP-1\\an</UserId>')
    expect(task).toContain('<LogonType>InteractiveToken</LogonType>')
    expect(task).toContain('<RunLevel>LeastPrivilege</RunLevel>')
    const escaped = (path: string) => path.replace(/&/g, '&amp;')
    expect(task).toContain(`<Command>${escaped(win.daemonBinary)}</Command>`)
    expect(task).toContain(`<Arguments>start -foreground -config "${escaped(win.config)}"</Arguments>`)
    expect(task).not.toContain('An & Co')
  })

  it('restarts on failure three times a minute apart, and is never cut short', () => {
    expect(task).toMatch(/<RestartOnFailure>\s*<Interval>PT1M<\/Interval>\s*<Count>3<\/Count>/)
    expect(task).toContain('<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>')
    expect(task).toContain('<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>')
    expect(task).toContain('<Hidden>true</Hidden>')
  })

  it('is named for people, with the test suffix in a throwaway home', () => {
    expect(scheduledTaskName(SERVICE_NAME)).toBe('Armarius Desktop Daemon')
    expect(scheduledTaskName(serviceName('/tmp/a'))).toMatch(/^Armarius Desktop Daemon test-[0-9a-f]{8}$/)
  })

  it('creates the task from a UTF-16 file, starts it; removal stops the daemon and deletes it', async () => {
    const calls: string[] = []
    let xmlSeen = ''
    const runner = async (command: string, args: string[]) => {
      calls.push([command, ...args.map((a) => (a.endsWith('.xml') ? '<file>' : a))].join(' '))
      const file = args.find((a) => a.endsWith('.xml'))
      if (file) {
        const raw = readFileSync(file)
        expect([raw[0], raw[1]]).toEqual([0xff, 0xfe])
        xmlSeen = raw.subarray(2).toString('utf16le')
      }
      return { code: 0, stdout: '' }
    }
    const home = mkdtempSync(join(tmpdir(), 'armarius-desktop-task-'))
    const stopped: string[] = []
    const service = osService({
      paths: daemonPaths(home),
      name: SERVICE_NAME,
      kind: 'scheduler',
      env: () => ({}),
      runner,
      windowsUser: 'PC\\u',
      stopDaemon: async () => {
        stopped.push('stop')
      },
    })
    expect(service.installed()).toBe(false)
    await service.install()
    expect(service.installed()).toBe(true)
    expect(xmlSeen).toContain('<UserId>PC\\u</UserId>')
    await service.remove()
    expect(service.installed()).toBe(false)
    expect(calls).toEqual([
      'schtasks /Create /TN Armarius Desktop Daemon /XML <file> /F',
      'schtasks /Run /TN Armarius Desktop Daemon',
      'schtasks /Delete /TN Armarius Desktop Daemon /F',
    ])
    expect(stopped).toEqual(['stop'])
  })
})
