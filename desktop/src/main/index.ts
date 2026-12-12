// The app's main process: one window on the person's Armarius server, the app's own local pages,
// and the daemon this app carries for this machine.
import { hostname, userInfo } from 'node:os'
import { join, sep } from 'node:path'
import { pathToFileURL } from 'node:url'
import {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  Menu,
  session,
  shell,
  type IpcMainEvent,
  type IpcMainInvokeEvent,
} from 'electron'
import {
  LOCAL,
  WEB,
  type AppOption,
  type ConnectResult,
  type DaemonDetails,
  type DaemonState,
  type LocalContext,
} from '../shared/bridge'
import { isLocalSender, isWebSender, type Sender } from './bridge-guard'
import {
  applyDesktopHome,
  desktopHomeOverride,
  newConfig,
  normalizeServerUrl,
  readConfig,
  writeConfig,
  type DesktopConfig,
} from './config'
import { daemonCommands } from './daemon/commands'
import { DaemonControl } from './daemon/control'
import { daemonEnv } from './daemon/env'
import { ensureDaemonConfig, installDaemon } from './daemon/install'
import { linkOnSignIn, LinkQueue, selfLink, signOutOfMachine } from './daemon/link'
import { hasSystemdUser, osService, serviceName, type OsService } from './daemon/os-service'
import { daemonPaths, type DaemonPaths } from './daemon/paths'
import { knownWorkspaceNames, servedWorkspaces } from './daemon/served'
import { DaemonStateWatcher, isDaemonAlive, readRawState } from './daemon/state'
import { logTail } from './daemon/supervise'
import { resolveLocale, setLocale, t } from './i18n'
import { decideNavigation } from './navigation'
import { probeServer } from './server-probe'
import { installKind, updateChannel, Updater, type UpdaterEngine } from './updater'
import { createWindow, guard, openOutside } from './window'

// Research R14: no menu to build, and the name the desktop entry's StartupWMClass matches.
Menu.setApplicationMenu(null)
app.setName('Armarius')
applyDesktopHome(app)

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  main()
}

/** Go's spelling of this platform, as the daemon reports its own (`linux/amd64`). */
function goPlatform(): string {
  const os = process.platform === 'win32' ? 'windows' : process.platform
  const arch = process.arch === 'x64' ? 'amd64' : process.arch
  return `${os}/${arch}`
}

/** Where the app carries its daemon: unpacked beside the asar when packaged (asarUnpack). */
function bundledDaemonDir(): string {
  const root = app.getAppPath().replace(/app\.asar$/, 'app.asar.unpacked')
  return join(root, 'resources', 'bin')
}

function senderOf(event: IpcMainEvent | IpcMainInvokeEvent): Sender {
  const frame = event.senderFrame
  return {
    webContentsId: event.sender.id,
    frameUrl: frame ? frame.url : null,
    isMainFrame: frame ? frame.parent === null : false,
  }
}

function main(): void {
  let config: DesktopConfig | null = null
  let mainWindow: BrowserWindow | null = null
  let settingsWindow: BrowserWindow | null = null
  /** Names of the workspaces the signed-in person can see, from the web UI; memory only (T058). */
  let workspaceNames: ReadonlyMap<string, string> = new Map()
  let replacingMainWindow = false
  let paths: DaemonPaths
  let watcher: DaemonStateWatcher
  let control: DaemonControl
  let service: OsService | null = null
  /** Set once the person has answered how to quit (or there was nothing to ask). */
  let quitDecided = false
  let updater: Updater | null = null
  const links = new LinkQueue()
  const pagesDir = join(__dirname, '..', 'pages')
  const pagesUrl = pathToFileURL(pagesDir + sep).href
  const env = () => daemonEnv(process.env, safeShell())

  function safeShell(): string | null {
    try {
      return userInfo().shell
    } catch {
      return null
    }
  }

  function serverOrigin(): string | null {
    return config?.serverUrl ?? null
  }

  function appWindowIds(): Set<number> {
    const ids = new Set<number>()
    for (const win of [mainWindow, settingsWindow]) {
      if (win && !win.isDestroyed()) ids.add(win.webContents.id)
    }
    return ids
  }

  function pushState(state: DaemonState): void {
    const main = mainWindow
    if (main && !main.isDestroyed()) {
      const url = main.webContents.getURL()
      if (url && decideNavigation(url, serverOrigin()) === 'allow') {
        main.webContents.send(WEB.daemonState, state)
      }
    }
    if (settingsWindow && !settingsWindow.isDestroyed()) {
      settingsWindow.webContents.send(LOCAL.daemonState, state)
    }
  }

  function openMainWindow(): BrowserWindow {
    const win = createWindow({
      title: t('app.name'),
      serverOrigin: serverOrigin(),
      pagesUrl,
      appVersion: app.getVersion(),
    })
    guard(win.webContents, serverOrigin)
    win.webContents.on('did-fail-load', (_event, code, _description, url, isMainFrame) => {
      // -3 is a navigation the page itself cancelled, not a failure.
      if (!isMainFrame || code === -3) return
      if (decideNavigation(url, serverOrigin()) === 'allow') showUnreachable('unreachable')
    })
    win.on('close', (event) => {
      if (quitDecided || replacingMainWindow) return
      event.preventDefault()
      void decideQuit(win).then((quit) => {
        if (!quit) return
        quitDecided = true
        win.destroy()
      })
    })
    win.on('closed', () => {
      if (mainWindow === win) mainWindow = null
      // Closing the window quits the app (research R8); the daemon keeps running.
      if (!replacingMainWindow) app.quit()
    })
    return win
  }

  /** The window's preload is told the server origin when the window is made; a new origin needs a new window. */
  function ensureMainWindow(): BrowserWindow {
    if (mainWindow && !mainWindow.isDestroyed()) return mainWindow
    mainWindow = openMainWindow()
    return mainWindow
  }

  function replaceMainWindow(): BrowserWindow {
    const old = mainWindow
    mainWindow = openMainWindow()
    if (old && !old.isDestroyed()) {
      replacingMainWindow = true
      old.destroy()
      replacingMainWindow = false
    }
    return mainWindow
  }

  function loadPage(win: BrowserWindow, page: 'setup' | 'unreachable' | 'settings', query?: Record<string, string>): void {
    void win.loadFile(join(pagesDir, `${page}.html`), query ? { query } : undefined)
  }

  function showSetup(): void {
    loadPage(ensureMainWindow(), 'setup')
  }

  function showUnreachable(reason: 'unreachable' | 'not_armarius'): void {
    loadPage(ensureMainWindow(), 'unreachable', { reason })
  }

  async function showServer(): Promise<void> {
    if (!config) return showSetup()
    const probe = await probeServer(config.serverUrl)
    if (probe.kind !== 'ok') return showUnreachable(probe.kind)
    void ensureMainWindow().loadURL(`${config.serverUrl}/`)
  }

  function openSettings(): void {
    if (settingsWindow && !settingsWindow.isDestroyed()) {
      settingsWindow.focus()
      return
    }
    const parent = mainWindow && !mainWindow.isDestroyed() ? mainWindow : undefined
    const win = createWindow({
      title: t('settings.title'),
      serverOrigin: null,
      pagesUrl,
      appVersion: app.getVersion(),
      width: 560,
      height: 640,
      parent,
    })
    guard(win.webContents, () => null)
    win.on('closed', () => {
      if (settingsWindow === win) settingsWindow = null
    })
    settingsWindow = win
    loadPage(win, 'settings')
  }

  /**
   * The app's own updates (T047). electron-updater is loaded only here, after the window is up
   * (research R14). `ARMARIUS_DESKTOP_UPDATE_URL` points a throwaway home at a test feed.
   */
  function startUpdater(): void {
    const kind = installKind({ platform: process.platform, packaged: app.isPackaged, appImage: process.env.APPIMAGE })
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { autoUpdater } = require('electron-updater') as typeof import('electron-updater')
    const testFeed = desktopHomeOverride() ? process.env.ARMARIUS_DESKTOP_UPDATE_URL : undefined
    if (testFeed) autoUpdater.setFeedURL({ provider: 'generic', url: testFeed })
    updater = new Updater({
      engine: autoUpdater as unknown as UpdaterEngine,
      kind,
      channel: updateChannel(process.platform, process.arch),
      autoUpdate: () => config?.autoUpdate ?? true,
      onStatus: (status) => {
        if (settingsWindow && !settingsWindow.isDestroyed()) settingsWindow.webContents.send(LOCAL.updateStatus, status)
      },
      askToRestart: async (version) => {
        const parent = mainWindow && !mainWindow.isDestroyed() ? mainWindow : null
        const options = {
          type: 'info' as const,
          buttons: [t('update.restartNow'), t('update.later')],
          defaultId: 0,
          cancelId: 1,
          title: t('app.name'),
          message: t('update.ready', { version }),
          detail: t('update.readyDetail'),
        }
        const { response } = parent ? await dialog.showMessageBox(parent, options) : await dialog.showMessageBox(options)
        return response === 0
      },
      // Installing an update quits the app but leaves the daemon alone (research R12), whatever
      // *stop the daemon when the app quits* says: the daemon moves to the new binary when idle.
      beforeInstall: () => {
        quitDecided = true
      },
    })
    updater.start()
  }

  /** After linking: the OS service first (it may be the one to run the daemon), then the daemon. */
  async function startDaemon(restart: boolean): Promise<void> {
    await control.syncService().catch((error: unknown) => console.error('OS service', error))
    await control.start(restart)
  }

  function writeOptions(next: DesktopConfig): void {
    config = next
    writeConfig(app.getPath('userData'), next)
  }

  function details(): DaemonDetails {
    const raw = (readRawState(paths.state) ?? {}) as Record<string, unknown>
    const text = (key: string) => (typeof raw[key] === 'string' && raw[key] ? (raw[key] as string) : null)
    return {
      version: text('version'),
      tokenExpiresAt: text('token_expires_at'),
      tokenRenewError: text('token_renew_error'),
      log: logTail(paths.log, 200),
      pausedLog: control.keeper.lastLogTail,
      options: {
        runAtLogin: config?.runAtLogin ?? true,
        stopDaemonOnQuit: config?.stopDaemonOnQuit ?? false,
        autoUpdate: config?.autoUpdate ?? true,
      },
      service: service?.installed() ? service.kind : null,
      workspaces: servedWorkspaces(raw.workplaces, workspaceNames),
    }
  }

  /**
   * Quitting (FR-012). By default the daemon keeps running. With *stop the daemon when the app
   * quits*, the daemon stops too — after asking, when it is in the middle of runs. Returns false
   * when the person chose to stay.
   */
  async function decideQuit(parent: BrowserWindow | null): Promise<boolean> {
    if (!config?.stopDaemonOnQuit) return true
    const raw = readRawState(paths.state)
    if (!raw || !isDaemonAlive(raw.pid)) return true
    const runs = raw.running_runs ?? 0
    if (runs > 0) {
      const options = {
        type: 'question' as const,
        buttons: [t('quit.stopAndQuit'), t('quit.keepAndQuit'), t('quit.cancel')],
        defaultId: 0,
        cancelId: 2,
        title: t('app.name'),
        message: t('quit.message', { count: runs }),
        detail: t('quit.detail'),
      }
      const { response } = parent
        ? await dialog.showMessageBox(parent, options)
        : await dialog.showMessageBox(options)
      if (response === 2) return false
      if (response === 1) return true
    }
    await control.stop()
    return true
  }

  // ── The web UI's bridge (contracts/desktop-bridge.md) ─────────────────────────────────
  const fromWeb = (event: IpcMainEvent | IpcMainInvokeEvent): boolean =>
    isWebSender(senderOf(event), mainWindow?.webContents.id ?? null, serverOrigin())

  ipcMain.handle(WEB.signedIn, async (event, session: { userId?: unknown; accessToken?: unknown }) => {
    if (!fromWeb(event) || !config) return
    const userId = typeof session?.userId === 'string' ? session.userId : ''
    const accessToken = typeof session?.accessToken === 'string' ? session.accessToken : ''
    const serverUrl = config.serverUrl
    await links.run(() =>
      linkOnSignIn(userId, accessToken, {
        paths,
        serverUrl,
        displayName: hostname(),
        platform: goPlatform(),
        commands: daemonCommands(paths, env),
        phase: () => watcher.look().phase,
        selfLink: (body, token) => selfLink(serverUrl, token, body),
        start: startDaemon,
      }).catch((error: unknown) => {
        console.error('linking this machine failed', error)
        return 'failed' as const
      }),
    )
    watcher.refresh()
  })
  // Signing out on purpose (FR-007, T038): the daemon stops, the machine's papers and the
  // person's traces go, and so does everything the window kept for the server's origin. A web
  // session that merely expired never comes here: the daemon has its own token (FR-007a).
  ipcMain.handle(WEB.signedOut, async (event) => {
    if (!fromWeb(event)) return
    const origin = serverOrigin()
    await links.run(async () => {
      await control.stop()
      if (service?.installed()) await service.remove()
      signOutOfMachine(paths)
      watcher.refresh()
    })
    workspaceNames = new Map()
    if (origin) await session.defaultSession.clearStorageData({ origin })
  })
  ipcMain.on(WEB.setLanguage, (event, lang: unknown) => {
    if (!fromWeb(event) || !config || (lang !== 'vi' && lang !== 'en')) return
    if (config.language === lang) return
    config = { ...config, language: lang }
    writeConfig(app.getPath('userData'), config)
    setLocale(lang)
  })
  ipcMain.on(WEB.openSettings, (event) => {
    if (fromWeb(event)) openSettings()
  })
  ipcMain.on(WEB.workspaces, (event, list: unknown) => {
    if (!fromWeb(event)) return
    const names = knownWorkspaceNames(list)
    if (!names) return
    workspaceNames = names
    // The settings page reads its details again on every pushed state.
    if (settingsWindow && !settingsWindow.isDestroyed()) {
      settingsWindow.webContents.send(LOCAL.daemonState, watcher.current())
    }
  })
  ipcMain.on(WEB.daemonStateHello, (event) => {
    if (fromWeb(event)) event.sender.send(WEB.daemonState, watcher.current())
  })

  // ── The app's own pages ───────────────────────────────────────────────────────────────
  const fromLocal = (event: IpcMainEvent | IpcMainInvokeEvent): boolean =>
    isLocalSender(senderOf(event), appWindowIds(), pagesUrl)

  ipcMain.handle(LOCAL.context, (event): LocalContext | undefined => {
    if (!fromLocal(event)) return
    return {
      locale: resolveLocale(config?.language, app.getLocale()),
      serverUrl: serverOrigin(),
      appVersion: app.getVersion(),
    }
  })
  ipcMain.handle(LOCAL.connect, async (event, input: unknown): Promise<ConnectResult | undefined> => {
    if (!fromLocal(event)) return
    const serverUrl = typeof input === 'string' ? normalizeServerUrl(input) : null
    if (!serverUrl) return { kind: 'invalid' }
    const probe = await probeServer(serverUrl)
    if (probe.kind !== 'ok') return { kind: probe.kind }
    const changed = config?.serverUrl !== serverUrl
    config = config ? { ...config, serverUrl } : newConfig(serverUrl, null)
    writeConfig(app.getPath('userData'), config)
    const win = changed ? replaceMainWindow() : ensureMainWindow()
    if (settingsWindow && !settingsWindow.isDestroyed()) settingsWindow.close()
    void win.loadURL(`${serverUrl}/`)
    return { kind: 'ok' }
  })
  ipcMain.handle(LOCAL.retry, async (event) => {
    if (fromLocal(event)) await showServer()
  })
  ipcMain.handle(LOCAL.changeServer, (event) => {
    if (!fromLocal(event)) return
    if (settingsWindow && !settingsWindow.isDestroyed() && event.sender === settingsWindow.webContents) {
      settingsWindow.close()
    }
    showSetup()
  })
  ipcMain.on(LOCAL.daemonStateHello, (event) => {
    if (fromLocal(event)) event.sender.send(LOCAL.daemonState, watcher.current())
  })
  ipcMain.handle(LOCAL.details, (event): DaemonDetails | undefined => {
    if (fromLocal(event)) return details()
  })
  ipcMain.handle(LOCAL.setOption, async (event, option: unknown, value: unknown) => {
    if (!fromLocal(event) || !config || typeof value !== 'boolean') return
    const known: AppOption[] = ['runAtLogin', 'stopDaemonOnQuit', 'autoUpdate']
    if (!known.includes(option as AppOption)) return
    writeOptions({ ...config, [option as AppOption]: value })
    if (option === 'runAtLogin') await control.syncService()
  })
  ipcMain.handle(LOCAL.restartDaemon, async (event) => {
    if (fromLocal(event)) await control.restartNow()
  })
  ipcMain.on(LOCAL.updateStatusHello, (event) => {
    if (fromLocal(event) && updater) event.sender.send(LOCAL.updateStatus, updater.current())
  })
  ipcMain.handle(LOCAL.checkUpdate, async (event) => {
    if (fromLocal(event)) await updater?.checkNow()
  })
  ipcMain.on(LOCAL.installUpdate, (event) => {
    if (fromLocal(event)) updater?.installNow()
  })
  ipcMain.on(LOCAL.openDownloadPage, (event) => {
    const url = updater?.current().downloadUrl
    if (fromLocal(event) && url) openOutside(url)
  })
  ipcMain.on(LOCAL.openLogFolder, (event) => {
    if (fromLocal(event)) void shell.openPath(paths.dir)
  })

  app.on('second-instance', () => {
    const win = mainWindow
    if (!win || win.isDestroyed()) return
    if (win.isMinimized()) win.restore()
    win.show()
    win.focus()
  })

  app.on('window-all-closed', () => app.quit())

  // A quit that did not come through the window (the session ending, a signal): no one to ask,
  // so *stop the daemon when the app quits* stops it without a question.
  app.on('before-quit', (event) => {
    if (quitDecided || !config?.stopDaemonOnQuit || !control) return
    event.preventDefault()
    quitDecided = true
    void control.stop().finally(() => app.quit())
  })

  void app.whenReady().then(async () => {
    const userData = app.getPath('userData')
    paths = daemonPaths(userData)
    config = readConfig(userData)
    setLocale(resolveLocale(config?.language, app.getLocale()))
    if (process.platform === 'linux') {
      service = osService({
        paths,
        name: serviceName(desktopHomeOverride()),
        kind: (await hasSystemdUser()) ? 'systemd' : 'autostart',
        env: () => {
          const daemon = env()
          return { PATH: daemon.PATH, SHELL: daemon.SHELL, LANG: daemon.LANG }
        },
      })
    }
    // The ladder runs faster only in a throwaway home (a test of the packaged app).
    const scale = desktopHomeOverride() ? Number(process.env.ARMARIUS_DESKTOP_LADDER_SCALE) || 1 : 1
    watcher = new DaemonStateWatcher(paths, pushState, process.platform, () => void control.check())
    control = new DaemonControl({
      paths,
      commands: daemonCommands(paths, env),
      watcher,
      service,
      runAtLogin: () => config?.runAtLogin ?? true,
      ladderScale: scale,
      log: (message) => console.error(message),
    })

    if (config) void showServer()
    else showSetup()

    const installed = await installDaemon(bundledDaemonDir(), paths).catch((error: unknown) => {
      console.error('installing the bundled daemon failed', error)
      return { kind: 'missing' as const }
    })
    if (installed.kind !== 'missing') ensureDaemonConfig(paths)
    watcher.start()
    startUpdater()
    // Linked before: the OS service as the person wants it, then the daemon up if nothing holds it.
    await control.syncService().catch((error: unknown) => console.error('OS service', error))
    if (watcher.look().phase === 'stopped') void control.start(false)
  })
}
