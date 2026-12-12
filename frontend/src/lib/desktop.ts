// The web side of the bridge to the desktop app (spec 004 FR-005, contracts/desktop-bridge.md).
//
// Inside the app, its preload puts one object on the page: `window.armariusDesktop`. In a
// normal browser that object does not exist, and the web UI must never need it to work. So
// every call to it goes through this module, and every function here does nothing and returns
// at once when the bridge is missing, or when it is a newer bridge than this frontend knows
// (the server can be upgraded before the app, and the app before the server).
//
// A bridge call never throws into the caller: signing in, changing language or rendering a page
// must not fail because the app behind the page did.

/** The bridge shape this frontend was written against. A bridge with a higher version changed
 *  the meaning of something, so it is treated as absent rather than guessed at. */
export const KNOWN_BRIDGE_VERSION = 1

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

/** What the app's main process pushes about its daemon. `phase` and `lastError` are codes;
 *  the sentences shown for them are built here through i18n (Constitution VII). */
export interface DaemonState {
  phase: DaemonPhase
  machineId: string | null
  runningRuns: number
  lastBeatOkAt: string | null
  lastError: string | null
}

export interface ArmariusDesktop {
  readonly bridgeVersion: number
  readonly appVersion: string
  signedIn(session: { userId: string; accessToken: string }): Promise<void>
  signedOut(): Promise<void>
  setLanguage(lang: 'vi' | 'en'): void
  openSettings(): void
  onDaemonState(listener: (state: DaemonState) => void): () => void
  /** Added after bridge version 1 shipped: an older app does not have it (T058). */
  knownWorkspaces?(list: { id: string; name: string }[]): void
}

declare global {
  interface Window {
    armariusDesktop?: ArmariusDesktop
  }
}

/** The bridge, if there is one this frontend understands. Read on every call rather than once:
 *  it is a property lookup, and it keeps tests and late preloads honest. */
function bridge(): ArmariusDesktop | null {
  const found = (globalThis as { armariusDesktop?: ArmariusDesktop }).armariusDesktop
  if (!found || typeof found !== 'object') return null
  const version = found.bridgeVersion
  if (typeof version !== 'number' || version < 1 || version > KNOWN_BRIDGE_VERSION) return null
  return found
}

/** Run a bridge call and swallow whatever goes wrong, a rejected promise included. */
function quietly(call: () => unknown): void {
  try {
    const result = call()
    if (result && typeof (result as Promise<unknown>).then === 'function') {
      ;(result as Promise<unknown>).then(undefined, () => {})
    }
  } catch {
    // The app behind the page failed; the page carries on.
  }
}

/** True when this page runs inside the desktop app with a bridge this frontend understands. */
export function hasDesktop(): boolean {
  return bridge() !== null
}

/** The desktop app's version, or null outside the app. */
export function desktopAppVersion(): string | null {
  const found = bridge()
  if (!found) return null
  try {
    return typeof found.appVersion === 'string' && found.appVersion ? found.appVersion : null
  } catch {
    return null
  }
}

/** A person signed in, or the access token was just renewed. The app uses the token once to
 *  link this machine when needed; calling it again for the same person is harmless. */
export function desktopSignedIn(userId: string, accessToken: string): void {
  const found = bridge()
  if (!found || !userId || !accessToken) return
  quietly(() => found.signedIn({ userId, accessToken }))
}

/** The person signed out on purpose. Not called when the web session merely expired: the
 *  daemon holds its own machine token and keeps working (FR-007a). */
export function desktopSignedOut(): void {
  const found = bridge()
  if (!found) return
  quietly(() => found.signedOut())
}

/** Tell the app which language the UI speaks, so its own pages speak it too. */
export function desktopSetLanguage(lang: string): void {
  const found = bridge()
  if (!found) return
  const known: 'vi' | 'en' = lang.toLowerCase().startsWith('vi') ? 'vi' : 'en'
  quietly(() => found.setLanguage(known))
}

/** Open the app's own settings window (daemon status, log, options, updates, server). */
export function openDesktopSettings(): void {
  const found = bridge()
  if (!found) return
  quietly(() => found.openSettings())
}

/** Tell the app the workspaces this person can see, so its settings page can name the ones this
 *  computer serves (FR-014). Only names this person already sees; an app too old to take them
 *  is left alone. */
export function desktopKnownWorkspaces(list: readonly { id: string; name: string }[]): void {
  const found = bridge()
  if (!found || typeof found.knownWorkspaces !== 'function') return
  const plain = list.map(({ id, name }) => ({ id, name }))
  quietly(() => found.knownWorkspaces?.(plain))
}

/** Listen to the daemon state the app pushes (Constitution IV: pushed, never polled).
 *  Returns the function that stops listening; outside the app both do nothing. */
export function onDesktopDaemonState(listener: (state: DaemonState) => void): () => void {
  const found = bridge()
  if (!found) return () => {}
  let unsubscribe: unknown
  try {
    unsubscribe = found.onDaemonState((state) => {
      try {
        listener(state)
      } catch {
        // A listener that throws must not break the app's push channel.
      }
    })
  } catch {
    return () => {}
  }
  return () => {
    if (typeof unsubscribe === 'function') quietly(unsubscribe as () => unknown)
  }
}

/** Phases where the daemon is not going to get there on its own, each with a sentence and,
 *  where it helps, a way out (`firstSteps.desktopTrouble.<phase>`). */
export const DAEMON_TROUBLE_PHASES = [
  'signed_out',
  'binary_missing',
  'needs_developer_mode',
  'recovery_paused',
  'stopped',
] as const satisfies readonly DaemonPhase[]

export type DaemonTroublePhase = (typeof DAEMON_TROUBLE_PHASES)[number]

export interface DesktopConnectProgress {
  /** The app has linked this computer to the account. */
  linked: boolean
  /** The app's daemon is up. */
  running: boolean
  /** A machine has reported its runtimes to the server: what the step is waiting for. */
  reported: boolean
  /** A phase the person has to hear about, or null. */
  trouble: DaemonTroublePhase | null
}

/** Where connecting this computer has got to inside the app (FR-005a). The first two marks come
 *  from the app's daemon state; the last one from the server, as in a browser, because moving on
 *  is driven by the same `machine.workplaces_reported` push either way. */
export function desktopConnectProgress(
  state: DaemonState | null,
  reported: boolean,
): DesktopConnectProgress {
  const running = state?.phase === 'running'
  const linked = running || (state?.machineId ?? null) !== null
  const phase = state?.phase
  const trouble =
    phase && (DAEMON_TROUBLE_PHASES as readonly string[]).includes(phase)
      ? (phase as DaemonTroublePhase)
      : null
  return { linked: linked || reported, running: running || reported, reported, trouble }
}

/** What a button on the main window's daemon notice does (spec 004 T057):
 *  `relink` asks the app to link this same computer again from the session already open
 *  (FR-007a); `settings` opens the app's settings window, where the log and *restart* are;
 *  null when only the person can fix it outside the app (reinstall). */
export type DesktopNoticeAction = 'relink' | 'settings' | null

export interface DesktopNotice {
  phase: DaemonTroublePhase
  action: DesktopNoticeAction
}

/** How long a plain `stopped` must last before the main window calls it trouble. A daemon that
 *  died is restarted by the OS service or the app well within a minute (SC-002); saying so in
 *  the meantime would only alarm. The other trouble phases are news at once. */
export const STOPPED_GRACE_MS = 60_000

const NOTICE_ACTION: Record<DaemonTroublePhase, DesktopNoticeAction> = {
  signed_out: 'relink',
  recovery_paused: 'settings',
  stopped: 'settings',
  needs_developer_mode: 'settings',
  binary_missing: null,
}

/** The notice the main window shows for the app's daemon, or null when there is nothing to say
 *  (FR-007a, FR-013). `stoppedForMs` is how long the daemon has been `stopped` without a break. */
export function desktopNotice(state: DaemonState | null, stoppedForMs: number): DesktopNotice | null {
  const phase = state?.phase
  if (!phase || !(DAEMON_TROUBLE_PHASES as readonly string[]).includes(phase)) return null
  if (phase === 'stopped' && stoppedForMs < STOPPED_GRACE_MS) return null
  const trouble = phase as DaemonTroublePhase
  return { phase: trouble, action: NOTICE_ACTION[trouble] }
}

/** The latest pushed state, and since when the daemon has been `stopped` without a break. */
export interface SeenDaemonState {
  state: DaemonState
  stoppedSince: number | null
}

/** Fold one push into what has been seen: a run of `stopped` keeps the moment it began. */
export function foldDaemonState(prev: SeenDaemonState | null, state: DaemonState, now: number): SeenDaemonState {
  if (state.phase !== 'stopped') return { state, stoppedSince: null }
  const since = prev?.state.phase === 'stopped' && prev.stoppedSince !== null ? prev.stoppedSince : now
  return { state, stoppedSince: since }
}
