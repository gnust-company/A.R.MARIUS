// The web side of the desktop bridge (spec 004 T028, contracts/desktop-bridge.md *Luật*):
// without the app, or with a bridge newer than this frontend knows, every function does nothing.

import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  desktopAppVersion,
  desktopConnectProgress,
  desktopKnownWorkspaces,
  desktopNotice,
  foldDaemonState,
  STOPPED_GRACE_MS,
  desktopSetLanguage,
  desktopSignedIn,
  desktopSignedOut,
  hasDesktop,
  onDesktopDaemonState,
  openDesktopSettings,
  type DaemonState,
} from './desktop'

type Holder = { armariusDesktop?: unknown }
/** The bit of Node's `process` used here; the app's tsconfig carries no Node types. */
type NodeEvents = {
  on(event: 'unhandledRejection', listener: (reason: unknown) => void): void
  off(event: 'unhandledRejection', listener: (reason: unknown) => void): void
}

function install(overrides: Record<string, unknown> = {}) {
  const fake = {
    bridgeVersion: 1,
    appVersion: '0.3.0',
    signedIn: vi.fn(() => Promise.resolve()),
    signedOut: vi.fn(() => Promise.resolve()),
    setLanguage: vi.fn(),
    openSettings: vi.fn(),
    onDaemonState: vi.fn(() => vi.fn()),
  }
  Object.assign(fake, overrides)
  ;(globalThis as Holder).armariusDesktop = fake
  return fake
}

function callEverything() {
  desktopSignedIn('u1', 'tok')
  desktopSignedOut()
  desktopSetLanguage('vi')
  openDesktopSettings()
  const stop = onDesktopDaemonState(() => {})
  stop()
}

afterEach(() => {
  delete (globalThis as Holder).armariusDesktop
})

describe('without the desktop app', () => {
  it('reports no bridge and returns at once from every function', () => {
    expect(hasDesktop()).toBe(false)
    expect(desktopAppVersion()).toBeNull()
    expect(desktopSignedIn('u1', 'tok')).toBeUndefined()
    expect(desktopSignedOut()).toBeUndefined()
    expect(desktopSetLanguage('en')).toBeUndefined()
    expect(openDesktopSettings()).toBeUndefined()
    const stop = onDesktopDaemonState(() => {})
    expect(typeof stop).toBe('function')
    expect(() => stop()).not.toThrow()
  })
})

describe('with a bridge newer than this frontend knows', () => {
  it('calls nothing on it', () => {
    const fake = install({ bridgeVersion: 99 })
    expect(hasDesktop()).toBe(false)
    expect(desktopAppVersion()).toBeNull()
    callEverything()
    expect(fake.signedIn).not.toHaveBeenCalled()
    expect(fake.signedOut).not.toHaveBeenCalled()
    expect(fake.setLanguage).not.toHaveBeenCalled()
    expect(fake.openSettings).not.toHaveBeenCalled()
    expect(fake.onDaemonState).not.toHaveBeenCalled()
  })
})

describe('with the desktop app', () => {
  it('forwards every call', () => {
    const unsubscribe = vi.fn()
    const fake = install({ onDaemonState: vi.fn(() => unsubscribe) })
    expect(hasDesktop()).toBe(true)
    expect(desktopAppVersion()).toBe('0.3.0')

    desktopSignedIn('u1', 'tok')
    expect(fake.signedIn).toHaveBeenCalledWith({ userId: 'u1', accessToken: 'tok' })
    desktopSignedOut()
    expect(fake.signedOut).toHaveBeenCalledTimes(1)
    openDesktopSettings()
    expect(fake.openSettings).toHaveBeenCalledTimes(1)

    const seen: DaemonState[] = []
    const stop = onDesktopDaemonState((s) => seen.push(s))
    const pushed: DaemonState = {
      phase: 'running',
      machineId: 'm1',
      runningRuns: 0,
      lastBeatOkAt: null,
      lastError: null,
    }
    const listener = (fake.onDaemonState.mock.calls[0] as unknown as [(s: DaemonState) => void])[0]
    listener(pushed)
    expect(seen).toEqual([pushed])
    stop()
    expect(unsubscribe).toHaveBeenCalledTimes(1)
  })

  it('tells the app only the two languages it knows', () => {
    const fake = install()
    desktopSetLanguage('vi')
    desktopSetLanguage('en-US')
    desktopSetLanguage('fr')
    expect(fake.setLanguage.mock.calls).toEqual([['vi'], ['en'], ['en']])
  })

  it('does not call signedIn without a user or a token', () => {
    const fake = install()
    desktopSignedIn('', 'tok')
    desktopSignedIn('u1', '')
    expect(fake.signedIn).not.toHaveBeenCalled()
  })

  it('never lets a failing bridge call reach the caller', async () => {
    // Plain functions for the rejecting calls, not `vi.fn`: a spy attaches its own handler to
    // the promise it returns, which would hide a rejection this module forgot to catch.
    const node = (globalThis as unknown as { process: NodeEvents }).process
    const unhandled = vi.fn()
    node.on('unhandledRejection', unhandled)
    install({
      signedIn: () => Promise.reject(new Error('main process gone')),
      signedOut: () => Promise.reject(new Error('main process gone')),
      setLanguage: vi.fn(() => {
        throw new Error('ipc closed')
      }),
      openSettings: vi.fn(() => {
        throw new Error('ipc closed')
      }),
      onDaemonState: vi.fn(() => {
        throw new Error('ipc closed')
      }),
    })
    try {
      expect(() => callEverything()).not.toThrow()
      await new Promise((resolve) => setTimeout(resolve, 10))
      expect(unhandled).not.toHaveBeenCalled()
    } finally {
      node.off('unhandledRejection', unhandled)
    }
  })

  it('keeps a throwing listener from breaking the app’s push', () => {
    const fake = install()
    onDesktopDaemonState(() => {
      throw new Error('listener bug')
    })
    const listener = (fake.onDaemonState.mock.calls[0] as unknown as [(s: DaemonState) => void])[0]
    expect(() =>
      listener({ phase: 'starting', machineId: null, runningRuns: 0, lastBeatOkAt: null, lastError: null }),
    ).not.toThrow()
  })
})

describe('desktopConnectProgress', () => {
  const state = (phase: DaemonState['phase'], machineId: string | null): DaemonState => ({
    phase,
    machineId,
    runningRuns: 0,
    lastBeatOkAt: null,
    lastError: null,
  })

  it('has nothing done before the app has pushed anything', () => {
    expect(desktopConnectProgress(null, false)).toEqual({
      linked: false,
      running: false,
      reported: false,
      trouble: null,
    })
  })

  it('counts this computer as linked once it has a machine id', () => {
    expect(desktopConnectProgress(state('not_linked', null), false).linked).toBe(false)
    expect(desktopConnectProgress(state('starting', 'm1'), false)).toMatchObject({
      linked: true,
      running: false,
    })
  })

  it('counts the daemon as running only in the running phase', () => {
    expect(desktopConnectProgress(state('recovering', 'm1'), false).running).toBe(false)
    expect(desktopConnectProgress(state('running', 'm1'), false)).toMatchObject({
      linked: true,
      running: true,
      reported: false,
    })
  })

  it('takes "runtimes reported" from the server, not from the app', () => {
    expect(desktopConnectProgress(state('running', 'm1'), true)).toMatchObject({ reported: true })
    // Reported means the earlier marks happened, even if the app has not said so yet.
    expect(desktopConnectProgress(null, true)).toMatchObject({ linked: true, running: true, reported: true })
  })

  it('names the phases the person has to hear about', () => {
    for (const phase of [
      'signed_out',
      'binary_missing',
      'needs_developer_mode',
      'recovery_paused',
      'stopped',
    ] as const) {
      expect(desktopConnectProgress(state(phase, 'm1'), false).trouble).toBe(phase)
    }
    for (const phase of ['not_linked', 'starting', 'running', 'recovering'] as const) {
      expect(desktopConnectProgress(state(phase, 'm1'), false).trouble).toBeNull()
    }
  })
})

describe('desktopNotice (T057)', () => {
  const at = (phase: DaemonState['phase']): DaemonState => ({
    phase,
    machineId: 'm-1',
    runningRuns: 0,
    lastBeatOkAt: null,
    lastError: null,
  })

  it('says nothing before the first push or while things are fine', () => {
    expect(desktopNotice(null, 0)).toBeNull()
    for (const phase of ['running', 'starting', 'recovering', 'not_linked'] as const) {
      expect(desktopNotice(at(phase), 0)).toBeNull()
    }
  })

  it('offers to link again when the server turned the daemon away', () => {
    expect(desktopNotice(at('signed_out'), 0)).toEqual({ phase: 'signed_out', action: 'relink' })
  })

  it('points to the app settings when the app gave up restarting', () => {
    expect(desktopNotice(at('recovery_paused'), 0)).toEqual({ phase: 'recovery_paused', action: 'settings' })
  })

  it('has no button for a missing daemon: only reinstalling helps', () => {
    expect(desktopNotice(at('binary_missing'), 0)).toEqual({ phase: 'binary_missing', action: null })
  })

  it('waits out a short stop, which the app or the OS service restarts on its own', () => {
    expect(desktopNotice(at('stopped'), STOPPED_GRACE_MS - 1)).toBeNull()
    expect(desktopNotice(at('stopped'), STOPPED_GRACE_MS)).toEqual({ phase: 'stopped', action: 'settings' })
  })

  it('keeps the moment a run of stopped began, and forgets it once the daemon is back', () => {
    const first = foldDaemonState(null, at('stopped'), 1_000)
    expect(first.stoppedSince).toBe(1_000)
    const again = foldDaemonState(first, at('stopped'), 9_000)
    expect(again.stoppedSince).toBe(1_000)
    const back = foldDaemonState(again, at('running'), 10_000)
    expect(back.stoppedSince).toBeNull()
    expect(foldDaemonState(back, at('stopped'), 20_000).stoppedSince).toBe(20_000)
  })
})

describe('desktopKnownWorkspaces (T058)', () => {
  afterEach(() => {
    delete (globalThis as Holder).armariusDesktop
  })

  it('hands the app only id and name', () => {
    const knownWorkspaces = vi.fn()
    ;(globalThis as Holder).armariusDesktop = { bridgeVersion: 1, appVersion: '0.3.0', knownWorkspaces }
    desktopKnownWorkspaces([{ id: 'a', name: 'Nhà', ownerNames: ['x'] } as { id: string; name: string }])
    expect(knownWorkspaces).toHaveBeenCalledWith([{ id: 'a', name: 'Nhà' }])
  })

  it('leaves an app too old to take the list alone', () => {
    ;(globalThis as Holder).armariusDesktop = { bridgeVersion: 1, appVersion: '0.2.0' }
    expect(() => desktopKnownWorkspaces([{ id: 'a', name: 'Nhà' }])).not.toThrow()
  })

  it('does nothing outside the app', () => {
    expect(() => desktopKnownWorkspaces([{ id: 'a', name: 'Nhà' }])).not.toThrow()
  })
})
