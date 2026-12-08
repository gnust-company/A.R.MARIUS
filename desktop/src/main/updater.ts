// Keeping the app up to date (FR-018, FR-019, research R12).
//
// electron-updater reads the GitHub Releases of the repo. The app checks 10 seconds after it
// opens and every 6 hours after (the daemon's own rhythm), downloads in the background, and
// installs when the person restarts it or quits. An AppImage or an NSIS install updates itself;
// a deb or rpm is only told there is a new version and where to get it, because installing one
// needs the administrator and electron-updater does not check a package's signature.
//
// Updating the app never touches the running daemon: the new app puts the new daemon binary in
// place (install.ts) and the daemon moves onto it once idle (research R7).
import type { UpdateStatus } from '../shared/bridge'

export type InstallKind =
  /** An AppImage: replaces its own file. */
  | 'appimage'
  /** The Windows NSIS installer: runs the new installer. */
  | 'nsis'
  /** deb or rpm: told, not installed (FR-019). */
  | 'package'
  /** Not packaged (a development run): nothing to update. */
  | 'dev'

export function installKind(env: {
  platform: NodeJS.Platform
  packaged: boolean
  appImage: string | undefined
}): InstallKind {
  if (!env.packaged) return 'dev'
  if (env.platform === 'win32') return 'nsis'
  if (env.platform === 'linux') return env.appImage ? 'appimage' : 'package'
  return 'dev'
}

/** The update channel: Windows on arm64 has its own feed (as Multica does); the rest the default. */
export function updateChannel(platform: NodeJS.Platform, arch: string): string | null {
  return platform === 'win32' && arch === 'arm64' ? 'latest-arm64' : null
}

export function installsItself(kind: InstallKind): boolean {
  return kind === 'appimage' || kind === 'nsis'
}

export const RELEASES_URL = 'https://github.com/gnust-company/A.R.MARIUS/releases'

/** Where a deb or rpm of `version` is downloaded from by hand. */
export function downloadPage(version: string): string {
  return `${RELEASES_URL}/tag/v${version.replace(/^v/, '')}`
}

export const FIRST_CHECK_MS = 10_000
export const CHECK_EVERY_MS = 6 * 60 * 60 * 1000

/** The part of electron-updater's `autoUpdater` this module uses. */
export interface UpdaterEngine {
  autoDownload: boolean
  autoInstallOnAppQuit: boolean
  channel: string | null
  checkForUpdates(): Promise<unknown>
  downloadUpdate(): Promise<unknown>
  quitAndInstall(isSilent?: boolean, isForceRunAfter?: boolean): void
  on(event: 'checking-for-update', listener: () => void): unknown
  on(event: 'update-available' | 'update-not-available' | 'update-downloaded', listener: (info: { version: string }) => void): unknown
  on(event: 'download-progress', listener: (progress: { percent: number }) => void): unknown
  on(event: 'error', listener: (error: Error) => void): unknown
}

export interface UpdaterDeps {
  engine: UpdaterEngine
  kind: InstallKind
  channel: string | null
  /** desktop.json `autoUpdate`: periodic checks and background downloads. */
  autoUpdate: () => boolean
  onStatus: (status: UpdateStatus) => void
  /** Asked once a download is ready: restart now? */
  askToRestart: (version: string) => Promise<boolean>
  /** Called just before quitting to install, so quitting does not stop the daemon. */
  beforeInstall: () => void
  schedule?: (ms: number, job: () => void) => () => void
}

export class Updater {
  private status: UpdateStatus = { state: 'idle' }
  private cancelTimers: (() => void)[] = []
  private asked = new Set<string>()

  constructor(private readonly deps: UpdaterDeps) {
    const { engine } = deps
    engine.autoInstallOnAppQuit = installsItself(deps.kind)
    engine.autoDownload = false
    if (deps.channel) engine.channel = deps.channel
    engine.on('checking-for-update', () => this.set({ state: 'checking' }))
    engine.on('update-not-available', () => this.set({ state: 'up_to_date' }))
    engine.on('update-available', (info) => {
      if (!installsItself(deps.kind)) {
        this.set({ state: 'manual', version: info.version, downloadUrl: downloadPage(info.version) })
        return
      }
      this.set({ state: 'downloading', version: info.version, percent: 0 })
      void engine.downloadUpdate().catch((error: unknown) => this.failed(error))
    })
    engine.on('download-progress', (progress) => {
      if (this.status.state === 'downloading') this.set({ ...this.status, percent: Math.round(progress.percent) })
    })
    engine.on('update-downloaded', (info) => {
      this.set({ state: 'downloaded', version: info.version })
      void this.offerRestart(info.version)
    })
    engine.on('error', (error) => this.failed(error))
  }

  current(): UpdateStatus {
    return this.status
  }

  private set(status: UpdateStatus): void {
    this.status = status
    this.deps.onStatus(status)
  }

  private failed(error: unknown): void {
    this.set({ state: 'error', error: error instanceof Error ? error.message : String(error) })
  }

  private async offerRestart(version: string): Promise<void> {
    if (this.asked.has(version)) return
    this.asked.add(version)
    if (await this.deps.askToRestart(version)) this.installNow()
  }

  /** Check now. From the settings page this is the person asking, whatever `autoUpdate` says. */
  async checkNow(): Promise<void> {
    if (this.deps.kind === 'dev') {
      this.set({ state: 'unavailable' })
      return
    }
    if (this.status.state === 'checking' || this.status.state === 'downloading') return
    try {
      await this.deps.engine.checkForUpdates()
    } catch (error) {
      this.failed(error)
    }
  }

  /** Restart into the downloaded version. The daemon is left running (research R12). */
  installNow(): void {
    if (this.status.state !== 'downloaded' || !installsItself(this.deps.kind)) return
    this.deps.beforeInstall()
    this.deps.engine.quitAndInstall(false, true)
  }

  /** 10 seconds after opening, then every 6 hours — only while `autoUpdate` is on. */
  start(): void {
    if (this.deps.kind === 'dev') return
    const schedule =
      this.deps.schedule ??
      ((ms: number, job: () => void) => {
        const timer = setTimeout(job, ms)
        timer.unref()
        return () => clearTimeout(timer)
      })
    const tick = (delay: number) => {
      this.cancelTimers.push(
        schedule(delay, () => {
          if (this.deps.autoUpdate()) void this.checkNow()
          tick(CHECK_EVERY_MS)
        }),
      )
    }
    tick(FIRST_CHECK_MS)
  }

  stop(): void {
    for (const cancel of this.cancelTimers) cancel()
    this.cancelTimers = []
  }
}
