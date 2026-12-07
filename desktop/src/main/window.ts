// The app's windows and what they may do (FR-003, research R3).
//
// The main window runs code a remote server sends. Between that code and this machine stand the
// web preferences below, the navigation and permission rules, and a preload that exposes one
// small object (src/preload/bridge.ts).
import { join } from 'node:path'
import { BrowserWindow, shell, type WebContents } from 'electron'
import { PAGES_URL_ARG, SERVER_ORIGIN_ARG } from '../shared/bridge'
import { decideNavigation, isPermissionAllowed } from './navigation'

export interface WindowOptions {
  title: string
  serverOrigin: string | null
  pagesUrl: string
  appVersion: string
  width?: number
  height?: number
  parent?: BrowserWindow
}

/**
 * Open Windows' own Developer Mode page (FR-016): the one non-web address the app ever opens,
 * fixed here rather than taken from a page.
 */
export function openDeveloperSettings(): void {
  if (process.platform === 'win32') void shell.openExternal('ms-settings:developers')
}

/** Open a link the window refused to follow in the system browser — web pages only. */
export function openOutside(url: string): void {
  if (decideNavigation(url, null) === 'external') void shell.openExternal(url)
}

/** Apply the navigation and permission rules to a window's contents. */
export function guard(contents: WebContents, serverOrigin: () => string | null): void {
  const steer = (event: { preventDefault(): void }, url: string) => {
    const decision = decideNavigation(url, serverOrigin())
    if (decision === 'allow') return
    event.preventDefault()
    if (decision === 'external') openOutside(url)
  }
  contents.on('will-navigate', steer)
  contents.on('will-redirect', steer)
  contents.on('will-frame-navigate', (event) => {
    // Frames inside a page (an iframe) may go anywhere the page's own CSP lets them, but never
    // to a local file or a custom scheme.
    if (!event.isMainFrame && decideNavigation(event.url, serverOrigin()) === 'deny') {
      event.preventDefault()
    }
  })
  contents.setWindowOpenHandler(({ url }) => {
    openOutside(url)
    return { action: 'deny' }
  })
  contents.session.setPermissionRequestHandler((wc, permission, callback, details) => {
    callback(isPermissionAllowed(permission, details.requestingUrl || wc.getURL(), serverOrigin()))
  })
  contents.session.setPermissionCheckHandler((_wc, permission, requestingOrigin) =>
    isPermissionAllowed(permission, requestingOrigin, serverOrigin()),
  )
}

export function createWindow(options: WindowOptions): BrowserWindow {
  const win = new BrowserWindow({
    width: options.width ?? 1280,
    height: options.height ?? 820,
    minWidth: 360,
    minHeight: 480,
    title: options.title,
    show: false,
    parent: options.parent,
    backgroundColor: '#f6f0e4',
    autoHideMenuBar: true,
    webPreferences: {
      preload: join(__dirname, '../preload/bridge.js'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      webSecurity: true,
      // Read by the preload to decide which object, if any, the page gets.
      additionalArguments: [
        `${SERVER_ORIGIN_ARG}${options.serverOrigin ?? ''}`,
        `${PAGES_URL_ARG}${options.pagesUrl}`,
        `--armarius-app-version=${options.appVersion}`,
      ],
    },
  })
  win.once('ready-to-show', () => win.show())
  return win
}
