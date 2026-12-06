import { mkdtempSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import {
  CONFIG_FILE,
  desktopHomeOverride,
  newConfig,
  normalizeServerUrl,
  readConfig,
  writeConfig,
} from '../src/main/config'

function dir(): string {
  return mkdtempSync(join(tmpdir(), 'armarius-desktop-config-'))
}

function write(d: string, text: string): void {
  writeFileSync(join(d, CONFIG_FILE), text)
}

describe('desktop.json', () => {
  it('a missing file is not configured', () => {
    expect(readConfig(dir())).toBeNull()
  })

  it('a broken file is not configured, rather than an error', () => {
    const d = dir()
    write(d, '{"serverUrl": "https://a.example", ')
    expect(readConfig(d)).toBeNull()
    write(d, '[]')
    expect(readConfig(d)).toBeNull()
    write(d, 'null')
    expect(readConfig(d)).toBeNull()
  })

  it('without a server address it is not configured', () => {
    const d = dir()
    write(d, JSON.stringify({ schemaVersion: 1, runAtLogin: false }))
    expect(readConfig(d)).toBeNull()
  })

  it('a server address that is not http or https is not configured', () => {
    const d = dir()
    for (const serverUrl of ['file:///etc/passwd', 'javascript:alert(1)', 'ftp://a.example', '', 42]) {
      write(d, JSON.stringify({ serverUrl }))
      expect(readConfig(d), String(serverUrl)).toBeNull()
    }
  })

  it('missing optional fields take their defaults', () => {
    const d = dir()
    write(d, JSON.stringify({ serverUrl: 'http://10.0.0.5:3000/' }))
    expect(readConfig(d)).toEqual({
      schemaVersion: 1,
      serverUrl: 'http://10.0.0.5:3000',
      runAtLogin: true,
      stopDaemonOnQuit: false,
      autoUpdate: true,
      language: null,
    })
  })

  it('round-trips through a write, leaving no temporary file behind', () => {
    const d = dir()
    const config = { ...newConfig('https://a.example', 'vi'), stopDaemonOnQuit: true }
    writeConfig(d, config)
    expect(readConfig(d)).toEqual(config)
    expect(readdirSync(d)).toEqual([CONFIG_FILE])
    expect(JSON.parse(readFileSync(join(d, CONFIG_FILE), 'utf8')).language).toBe('vi')
  })
})

describe('normalizeServerUrl', () => {
  it('keeps the origin of a web address', () => {
    expect(normalizeServerUrl('  https://Armarius.Example.com/w/abc?x=1 ')).toBe('https://armarius.example.com')
    expect(normalizeServerUrl('http://localhost:3000/')).toBe('http://localhost:3000')
  })

  it('reads a bare host as https', () => {
    expect(normalizeServerUrl('armarius.lan:3000')).toBe('https://armarius.lan:3000')
  })

  it('refuses what is not a web address', () => {
    for (const text of ['', '   ', 'file:///tmp/x', 'javascript:alert(1)', 'http://', 'https://user:pw@a.example']) {
      expect(normalizeServerUrl(text), text).toBeNull()
    }
  })
})

describe('ARMARIUS_DESKTOP_HOME', () => {
  it('is unset by default', () => {
    expect(desktopHomeOverride({})).toBeNull()
    expect(desktopHomeOverride({ ARMARIUS_DESKTOP_HOME: '  ' })).toBeNull()
  })

  it('makes a relative path absolute', () => {
    expect(desktopHomeOverride({ ARMARIUS_DESKTOP_HOME: '/tmp/a' })).toBe('/tmp/a')
    expect(desktopHomeOverride({ ARMARIUS_DESKTOP_HOME: 'rel' })).toBe(join(process.cwd(), 'rel'))
  })
})
