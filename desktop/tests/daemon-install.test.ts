import { spawn } from 'node:child_process'
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { binaryVersion, ensureDaemonConfig, installDaemon, parseVersion } from '../src/main/daemon/install'
import { daemonPaths } from '../src/main/daemon/paths'

/** A stand-in daemon: answers `--version` like the real one, otherwise just stays alive a while. */
function fakeDaemon(dir: string, version: string): void {
  mkdirSync(dir, { recursive: true })
  const script = `#!/bin/sh\nif [ "$1" = "--version" ]; then echo "armarius-daemon ${version} (commit abc, built now)"; exit 0; fi\nexec /bin/sleep 5\n`
  writeFileSync(join(dir, 'armarius-daemon'), script)
  chmodSync(join(dir, 'armarius-daemon'), 0o755)
  writeFileSync(join(dir, 'armarius'), `#!/bin/sh\necho companion ${version}\n`)
  chmodSync(join(dir, 'armarius'), 0o755)
}

function setup() {
  const root = mkdtempSync(join(tmpdir(), 'armarius-desktop-install-'))
  return { bundled: join(root, 'app', 'bin'), paths: daemonPaths(join(root, 'userData')) }
}

describe.runIf(process.platform !== 'win32')('copying the bundled daemon out of the app', () => {
  it('reads the version the daemon prints', () => {
    expect(parseVersion('armarius-daemon 0.3.0 (commit abc, built x)\n')).toBe('0.3.0')
    expect(parseVersion('something else')).toBeNull()
  })

  it('copies both binaries on the first run', async () => {
    const { bundled, paths } = setup()
    fakeDaemon(bundled, '1.0.0')
    expect(await installDaemon(bundled, paths)).toEqual({ kind: 'installed', version: '1.0.0', previous: null })
    expect(await binaryVersion(paths.daemonBinary)).toBe('1.0.0')
    expect(readFileSync(paths.companionBinary, 'utf8')).toContain('companion 1.0.0')
    expect(readdirSync(paths.binDir).sort()).toEqual(['armarius', 'armarius-daemon'])
  })

  it('leaves the same version alone', async () => {
    const { bundled, paths } = setup()
    fakeDaemon(bundled, '1.0.0')
    await installDaemon(bundled, paths)
    expect(await installDaemon(bundled, paths)).toEqual({ kind: 'unchanged', version: '1.0.0' })
  })

  it('replaces another version, even while the old one is running', async () => {
    const { bundled, paths } = setup()
    fakeDaemon(bundled, '1.0.0')
    await installDaemon(bundled, paths)
    const running = spawn(paths.daemonBinary, [], { stdio: 'ignore' })
    try {
      await new Promise((r) => setTimeout(r, 100))
      fakeDaemon(bundled, '2.0.0')
      expect(await installDaemon(bundled, paths)).toEqual({ kind: 'installed', version: '2.0.0', previous: '1.0.0' })
      expect(await binaryVersion(paths.daemonBinary)).toBe('2.0.0')
      expect(running.exitCode).toBeNull()
      expect(readdirSync(paths.binDir).sort()).toEqual(['armarius', 'armarius-daemon'])
    } finally {
      running.kill()
    }
  })

  it('says so when the app carries no usable daemon', async () => {
    const { bundled, paths } = setup()
    expect(await installDaemon(bundled, paths)).toEqual({ kind: 'missing' })
  })
})

describe('the daemon config file the app writes', () => {
  it('starts with auto_update off and auto_reload on', () => {
    const { paths } = setup()
    ensureDaemonConfig(paths)
    expect(JSON.parse(readFileSync(paths.config, 'utf8'))).toEqual({ auto_update: false, auto_reload: true })
  })

  it('leaves a file it cannot read alone, token and all', () => {
    const { paths } = setup()
    mkdirSync(paths.dir, { recursive: true })
    writeFileSync(paths.config, '{ "token": "t", broken')
    ensureDaemonConfig(paths)
    expect(readFileSync(paths.config, 'utf8')).toBe('{ "token": "t", broken')
  })

  it('keeps what login wrote and puts the two switches back', () => {
    const { paths } = setup()
    mkdirSync(paths.dir, { recursive: true })
    writeFileSync(paths.config, JSON.stringify({ server: 'https://s', token: 't', machine_id: 'm', auto_update: true }))
    ensureDaemonConfig(paths)
    expect(JSON.parse(readFileSync(paths.config, 'utf8'))).toEqual({
      server: 'https://s',
      token: 't',
      machine_id: 'm',
      auto_update: false,
      auto_reload: true,
    })
  })
})
