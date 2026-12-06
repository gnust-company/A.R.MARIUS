// What the preload and the main process agree on. No `electron` import: both sides and the
// tests read it.

/** contracts/desktop-bridge.md. Raise only for an incompatible change; functions are only added. */
export const BRIDGE_VERSION = 1

export type DaemonPhase =
  | 'not_linked'
  | 'starting'
  | 'running'
  | 'stopped'
  | 'recovering'
  | 'recovery_paused'
  | 'signed_out'
  | 'needs_developer_mode'
  | 'binary_missing'

export interface DaemonState {
  phase: DaemonPhase
  machineId: string | null
  runningRuns: number
  lastBeatOkAt: string | null
  /** A code, never a sentence (constitution VII): the page words it through its own i18n. */
  lastError: string | null
}

/** Channels the web UI's bridge uses. Each is checked for sender and origin in the main process. */
export const WEB = {
  signedIn: 'armarius:signed-in',
  signedOut: 'armarius:signed-out',
  setLanguage: 'armarius:set-language',
  openSettings: 'armarius:open-settings',
  /** main → page: the daemon's state, pushed (constitution IV); the page never asks in a loop. */
  daemonState: 'armarius:daemon-state',
  /** page → main, once when the preload loads: send the current state. */
  daemonStateHello: 'armarius:daemon-state-hello',
} as const

/** Channels of the app's own local pages (setup, unreachable, settings), never of the web UI. */
export const LOCAL = {
  context: 'armarius-local:context',
  connect: 'armarius-local:connect',
  retry: 'armarius-local:retry',
  changeServer: 'armarius-local:change-server',
  daemonState: 'armarius-local:daemon-state',
  daemonStateHello: 'armarius-local:daemon-state-hello',
} as const

/** What a local page is told about where it stands. */
export interface LocalContext {
  locale: 'vi' | 'en'
  serverUrl: string | null
  appVersion: string
}

/** The setup page's answer after checking an address (FR-004). */
export type ConnectResult =
  | { kind: 'invalid' }
  | { kind: 'unreachable' }
  | { kind: 'not_armarius' }
  | { kind: 'ok' }

/** The prefix of the argument that tells the preload which origin the bridge belongs to. */
export const SERVER_ORIGIN_ARG = '--armarius-server-origin='
/** The prefix of the argument that tells the preload where the app's own pages live. */
export const PAGES_URL_ARG = '--armarius-pages-url='
