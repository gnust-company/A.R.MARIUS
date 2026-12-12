// Preload for every window of the app (research R3, contracts/desktop-bridge.md).
//
// It exposes at most one object, and which one depends on the page it finds itself in:
// - on the saved server's origin, `window.armariusDesktop` — the bridge of the contract, and
//   nothing more (no `ipcRenderer`, no general channel);
// - on one of the app's own local pages (`file:` under the app's pages directory),
//   `window.armariusLocal` for that page's few buttons;
// - anywhere else, nothing at all.
// The main process checks the sender of every call again; this check only keeps the object
// out of pages that have no business seeing it.
import { contextBridge, ipcRenderer } from 'electron'
import {
  BRIDGE_VERSION,
  LOCAL,
  PAGES_URL_ARG,
  SERVER_ORIGIN_ARG,
  WEB,
  type AppOption,
  type ConnectResult,
  type DaemonDetails,
  type DaemonState,
  type LocalContext,
  type UpdateStatus,
} from '../shared/bridge'

function argument(prefix: string): string | null {
  const found = process.argv.find((arg) => arg.startsWith(prefix))
  return found ? found.slice(prefix.length) : null
}

const serverOrigin = argument(SERVER_ORIGIN_ARG)
const pagesUrl = argument(PAGES_URL_ARG)
const appVersion = argument('--armarius-app-version=') ?? ''

/** Last pushed state, replayed to a listener that subscribes after it arrived. */
function stateFeed(channel: string, hello: string) {
  let last: DaemonState | null = null
  const listeners = new Set<(state: DaemonState) => void>()
  ipcRenderer.on(channel, (_event, state: DaemonState) => {
    last = state
    for (const listener of listeners) listener(state)
  })
  ipcRenderer.send(hello)
  return (listener: (state: DaemonState) => void): (() => void) => {
    listeners.add(listener)
    if (last) listener(last)
    return () => {
      listeners.delete(listener)
    }
  }
}

const here = `${location.protocol}//${location.host}${location.pathname}`

if (serverOrigin && location.origin === serverOrigin) {
  const onDaemonState = stateFeed(WEB.daemonState, WEB.daemonStateHello)
  contextBridge.exposeInMainWorld('armariusDesktop', {
    bridgeVersion: BRIDGE_VERSION,
    appVersion,
    signedIn: (session: { userId: string; accessToken: string }): Promise<void> =>
      ipcRenderer.invoke(WEB.signedIn, {
        userId: String(session?.userId ?? ''),
        accessToken: String(session?.accessToken ?? ''),
      }),
    signedOut: (): Promise<void> => ipcRenderer.invoke(WEB.signedOut),
    setLanguage: (lang: 'vi' | 'en'): void => {
      if (lang === 'vi' || lang === 'en') ipcRenderer.send(WEB.setLanguage, lang)
    },
    openSettings: (): void => ipcRenderer.send(WEB.openSettings),
    knownWorkspaces: (list: { id: string; name: string }[]): void => {
      if (!Array.isArray(list)) return
      ipcRenderer.send(
        WEB.workspaces,
        list.map((item) => ({ id: String(item?.id ?? ''), name: String(item?.name ?? '') })),
      )
    },
    onDaemonState,
  })
} else if (pagesUrl && location.protocol === 'file:' && here.startsWith(pagesUrl)) {
  const onDaemonState = stateFeed(LOCAL.daemonState, LOCAL.daemonStateHello)
  contextBridge.exposeInMainWorld('armariusLocal', {
    context: (): Promise<LocalContext> => ipcRenderer.invoke(LOCAL.context),
    connect: (url: string): Promise<ConnectResult> => ipcRenderer.invoke(LOCAL.connect, String(url)),
    retry: (): Promise<void> => ipcRenderer.invoke(LOCAL.retry),
    changeServer: (): Promise<void> => ipcRenderer.invoke(LOCAL.changeServer),
    details: (): Promise<DaemonDetails> => ipcRenderer.invoke(LOCAL.details),
    setOption: (option: AppOption, value: boolean): Promise<void> =>
      ipcRenderer.invoke(LOCAL.setOption, String(option), value === true),
    restartDaemon: (): Promise<void> => ipcRenderer.invoke(LOCAL.restartDaemon),
    openLogFolder: (): void => ipcRenderer.send(LOCAL.openLogFolder),
    onUpdateStatus: (listener: (status: UpdateStatus) => void): (() => void) => {
      const handler = (_event: unknown, status: UpdateStatus) => listener(status)
      ipcRenderer.on(LOCAL.updateStatus, handler)
      ipcRenderer.send(LOCAL.updateStatusHello)
      return () => {
        ipcRenderer.removeListener(LOCAL.updateStatus, handler)
      }
    },
    checkUpdate: (): Promise<void> => ipcRenderer.invoke(LOCAL.checkUpdate),
    installUpdate: (): void => ipcRenderer.send(LOCAL.installUpdate),
    openDownloadPage: (): void => ipcRenderer.send(LOCAL.openDownloadPage),
    onDaemonState,
  })
}
