// The app's main process: one window on the person's Armarius server, the app's own local pages,
// and the daemon this app carries for this machine.
import { hostname, userInfo } from 'node:os'
import { join, sep } from 'node:path'
import { pathToFileURL } from 'node:url'
import { app, BrowserWindow, ipcMain, Menu, type IpcMainEvent, type IpcMainInvokeEvent } from 'electron'
import { LOCAL, WEB, type ConnectResult, type DaemonState, type LocalContext } from '../shared/bridge'
import { isLocalSender, isWebSender, type Sender } from './bridge-guard'
import { applyDesktopHome, newConfig, normalizeServerUrl, readConfig, writeConfig, type DesktopConfig } from './config'
import { daemonCommands } from './daemon/commands'
import { daemonEnv } from './daemon/env'
import { ensureDaemonConfig, installDaemon } from './daemon/install'
import { linkOnSignIn, LinkQueue, selfLink } from './daemon/link'
import { daemonPaths, type DaemonPaths } from './daemon/paths'
import { DaemonStateWatcher } from './daemon/state'
import { ensureStarted } from './daemon/supervise'
import { resolveLocale, setLocale, t } from './i18n'
import { decideNavigation } from './navigation'
import { probeServer } from './server-probe'
import { createWindow, guard } from './window'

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
  let replacingMainWindow = false
  let paths: DaemonPaths
  let watcher: DaemonStateWatcher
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

  async function startDaemon(restart: boolean): Promise<void> {
    const commands = daemonCommands(paths, env)
    watcher.setOverlay('starting')
    try {
      if (restart) await commands.stop()
      const outcome = await ensureStarted({ paths, commands })
      if (outcome.kind === 'failed') {
        console.error(`daemon did not start (${outcome.reason}):\n${outcome.logTail.join('\n')}`)
      }
    } finally {
      watcher.setOverlay(null)
    }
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
  // Signing out stops the daemon and clears the machine's papers in US2 (T038). Until then a
  // different person signing in is what takes the previous one's papers off (link.ts).
  ipcMain.handle(WEB.signedOut, (event) => {
    if (!fromWeb(event)) return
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

  app.on('second-instance', () => {
    const win = mainWindow
    if (!win || win.isDestroyed()) return
    if (win.isMinimized()) win.restore()
    win.show()
    win.focus()
  })

  app.on('window-all-closed', () => app.quit())

  void app.whenReady().then(async () => {
    const userData = app.getPath('userData')
    paths = daemonPaths(userData)
    config = readConfig(userData)
    setLocale(resolveLocale(config?.language, app.getLocale()))
    watcher = new DaemonStateWatcher(paths, pushState)

    if (config) void showServer()
    else showSetup()

    const installed = await installDaemon(bundledDaemonDir(), paths).catch((error: unknown) => {
      console.error('installing the bundled daemon failed', error)
      return { kind: 'missing' as const }
    })
    if (installed.kind !== 'missing') ensureDaemonConfig(paths)
    watcher.start()
    // Linked before: bring the daemon up if nothing else has (the OS service comes with US2).
    const now = watcher.current()
    if (now.phase === 'stopped') void startDaemon(false)
  })
}
