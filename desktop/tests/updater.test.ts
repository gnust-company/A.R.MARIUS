import { describe, expect, it } from 'vitest'
import type { UpdateStatus } from '../src/shared/bridge'
import {
  CHECK_EVERY_MS,
  downloadPage,
  FIRST_CHECK_MS,
  installKind,
  installsItself,
  updateChannel,
  Updater,
  type InstallKind,
  type UpdaterEngine,
} from '../src/main/updater'

describe('how this copy of the app is updated (T047)', () => {
  it('an AppImage and the Windows installer install themselves; deb and rpm are only told', () => {
    expect(installKind({ platform: 'linux', packaged: true, appImage: '/home/u/Armarius.AppImage' })).toBe('appimage')
    expect(installKind({ platform: 'linux', packaged: true, appImage: undefined })).toBe('package')
    expect(installKind({ platform: 'win32', packaged: true, appImage: undefined })).toBe('nsis')
    expect(installKind({ platform: 'linux', packaged: false, appImage: undefined })).toBe('dev')
    expect(installsItself('appimage')).toBe(true)
    expect(installsItself('nsis')).toBe(true)
    expect(installsItself('package')).toBe(false)
  })

  it('Windows on arm64 has its own channel; everything else the default', () => {
    expect(updateChannel('win32', 'arm64')).toBe('latest-arm64')
    expect(updateChannel('win32', 'x64')).toBeNull()
    expect(updateChannel('linux', 'arm64')).toBeNull()
  })

  it('a deb or rpm is sent to the release page of that version', () => {
    expect(downloadPage('0.3.0')).toBe('https://github.com/gnust-company/A.R.MARIUS/releases/tag/v0.3.0')
    expect(downloadPage('v0.3.0')).toBe('https://github.com/gnust-company/A.R.MARIUS/releases/tag/v0.3.0')
  })
})

/** A stand-in for electron-updater: `respond` decides what a check finds. */
function fakeEngine(respond: (engine: FakeEngine) => void) {
  const listeners = new Map<string, ((arg?: unknown) => void)[]>()
  const engine = {
    autoDownload: true,
    autoInstallOnAppQuit: false,
    channel: null as string | null,
    checks: 0,
    downloads: 0,
    installs: [] as [boolean | undefined, boolean | undefined][],
    on(event: string, listener: (arg?: unknown) => void) {
      listeners.set(event, [...(listeners.get(event) ?? []), listener])
      return engine
    },
    emit(event: string, arg?: unknown) {
      for (const listener of listeners.get(event) ?? []) listener(arg)
    },
    async checkForUpdates() {
      engine.checks++
      engine.emit('checking-for-update')
      respond(engine)
    },
    async downloadUpdate() {
      engine.downloads++
      engine.emit('download-progress', { percent: 50.4 })
      engine.emit('update-downloaded', { version: '0.3.0' })
    },
    quitAndInstall(silent?: boolean, runAfter?: boolean) {
      engine.installs.push([silent, runAfter])
    },
  }
  return engine
}
type FakeEngine = ReturnType<typeof fakeEngine>

function updater(kind: InstallKind, options: { autoUpdate?: boolean; restart?: boolean; found?: boolean } = {}) {
  const engine = fakeEngine((e) => e.emit(options.found === false ? 'update-not-available' : 'update-available', { version: '0.3.0' }))
  const statuses: UpdateStatus[] = []
  const asked: string[] = []
  const timers: { ms: number; job: () => void }[] = []
  let beforeInstall = 0
  const u = new Updater({
    engine: engine as unknown as UpdaterEngine,
    kind,
    channel: null,
    autoUpdate: () => options.autoUpdate ?? true,
    onStatus: (s) => statuses.push(s),
    askToRestart: async (version) => {
      asked.push(version)
      return options.restart ?? false
    },
    beforeInstall: () => {
      beforeInstall++
    },
    schedule: (ms, job) => {
      timers.push({ ms, job })
      return () => {}
    },
  })
  return { u, engine, statuses, asked, timers, beforeInstalls: () => beforeInstall }
}

const flush = () => new Promise((r) => setTimeout(r, 0))

describe('the updater', () => {
  it('an AppImage downloads a new version and asks to restart into it', async () => {
    const t = updater('appimage')
    expect(t.engine.autoInstallOnAppQuit).toBe(true)
    await t.u.checkNow()
    await flush()
    expect(t.engine.downloads).toBe(1)
    expect(t.statuses.map((s) => s.state)).toEqual(['checking', 'downloading', 'downloading', 'downloaded'])
    expect(t.statuses[2].percent).toBe(50)
    expect(t.asked).toEqual(['0.3.0'])
    expect(t.engine.installs).toEqual([])
  })

  it('restarting installs it, and marks the quit as an update so the daemon is left running', async () => {
    const t = updater('appimage', { restart: true })
    await t.u.checkNow()
    await flush()
    expect(t.beforeInstalls()).toBe(1)
    expect(t.engine.installs).toEqual([[false, true]])
  })

  it('a deb or rpm is told about the new version and where to get it, and nothing downloads (FR-019)', async () => {
    const t = updater('package')
    expect(t.engine.autoInstallOnAppQuit).toBe(false)
    await t.u.checkNow()
    expect(t.engine.downloads).toBe(0)
    expect(t.statuses.at(-1)).toEqual({
      state: 'manual',
      version: '0.3.0',
      downloadUrl: 'https://github.com/gnust-company/A.R.MARIUS/releases/tag/v0.3.0',
    })
    t.u.installNow()
    expect(t.engine.installs).toEqual([])
  })

  it('checks 10 seconds after opening, then every 6 hours, while automatic updates are on', async () => {
    const t = updater('appimage', { found: false })
    t.u.start()
    expect(t.timers.map((x) => x.ms)).toEqual([FIRST_CHECK_MS])
    t.timers[0].job()
    await flush()
    expect(t.engine.checks).toBe(1)
    expect(t.timers.map((x) => x.ms)).toEqual([FIRST_CHECK_MS, CHECK_EVERY_MS])
    expect(t.statuses.at(-1)?.state).toBe('up_to_date')
  })

  it('with automatic updates off, only the person\'s own check checks', async () => {
    const t = updater('appimage', { autoUpdate: false, found: false })
    t.u.start()
    t.timers[0].job()
    await flush()
    expect(t.engine.checks).toBe(0)
    await t.u.checkNow()
    expect(t.engine.checks).toBe(1)
  })

  it('a development run has nothing to update', async () => {
    const t = updater('dev')
    t.u.start()
    await t.u.checkNow()
    expect(t.timers).toEqual([])
    expect(t.engine.checks).toBe(0)
    expect(t.statuses.at(-1)?.state).toBe('unavailable')
  })
})
