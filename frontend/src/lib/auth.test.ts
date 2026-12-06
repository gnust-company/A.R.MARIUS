// Who tells the desktop app about sign-in and sign-out (spec 004 T028, FR-007, FR-007a).

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { login, logout, refreshAccessToken, register, signOut, userIdFromAccessToken } from './auth'

type Holder = { armariusDesktop?: unknown }

/** A JWT-shaped token whose payload carries `sub`. The signature is never checked here. */
function tokenFor(sub: string): string {
  const encode = (value: object) =>
    btoa(JSON.stringify(value)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
  return `${encode({ alg: 'HS256', typ: 'JWT' })}.${encode({ sub, type: 'access' })}.sig`
}

const user = {
  id: 'user-1',
  email: 'a@example.test',
  username: 'a',
  full_name: 'A',
  role: 'patron',
  is_active: true,
  is_verified: true,
}

function respond(body: unknown, status = 200) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify(body), { status })),
  )
}

let fake: { bridgeVersion: number; appVersion: string; signedIn: ReturnType<typeof vi.fn>; signedOut: ReturnType<typeof vi.fn> }

beforeEach(() => {
  fake = {
    bridgeVersion: 1,
    appVersion: '0.3.0',
    signedIn: vi.fn(() => Promise.resolve()),
    signedOut: vi.fn(() => Promise.resolve()),
  }
  ;(globalThis as Holder).armariusDesktop = fake
  localStorage.clear()
})

afterEach(() => {
  delete (globalThis as Holder).armariusDesktop
  vi.unstubAllGlobals()
})

describe('telling the desktop app who signed in', () => {
  it('passes the user from login', async () => {
    respond({ user, tokens: { access_token: 'acc', refresh_token: 'ref' } })
    await login('a@example.test', 'pw')
    expect(fake.signedIn).toHaveBeenCalledWith({ userId: 'user-1', accessToken: 'acc' })
  })

  it('passes the user from register', async () => {
    respond({ user, tokens: { access_token: 'acc', refresh_token: 'ref' } })
    await register('a@example.test', 'A', 'pw')
    expect(fake.signedIn).toHaveBeenCalledWith({ userId: 'user-1', accessToken: 'acc' })
  })

  it('reads the user from the new access token after a refresh', async () => {
    localStorage.setItem('armarius.refresh', 'old-ref')
    const access = tokenFor('user-1')
    respond({ access_token: access, refresh_token: 'new-ref' })
    expect(await refreshAccessToken()).toBe(true)
    expect(fake.signedIn).toHaveBeenCalledWith({ userId: 'user-1', accessToken: access })
  })

  it('says nothing when the refresh fails', async () => {
    localStorage.setItem('armarius.refresh', 'old-ref')
    respond({ detail: 'expired' }, 401)
    expect(await refreshAccessToken()).toBe(false)
    expect(fake.signedIn).not.toHaveBeenCalled()
    expect(fake.signedOut).not.toHaveBeenCalled()
  })
})

describe('telling the desktop app who signed out', () => {
  it('signs the app out when the person signs out', () => {
    signOut()
    expect(fake.signedOut).toHaveBeenCalledTimes(1)
  })

  it('leaves the daemon alone when only the web session ended', () => {
    // An expired web session is no reason to stop the daemon: it has its own token (FR-007a).
    logout()
    expect(fake.signedOut).not.toHaveBeenCalled()
  })
})

describe('userIdFromAccessToken', () => {
  it('reads the sub claim', () => {
    expect(userIdFromAccessToken(tokenFor('8f0c2a52-1d1e-4b8e-9a8e-2f3c4d5e6f70'))).toBe(
      '8f0c2a52-1d1e-4b8e-9a8e-2f3c4d5e6f70',
    )
  })

  it('gives null for something that is not a token', () => {
    expect(userIdFromAccessToken('')).toBeNull()
    expect(userIdFromAccessToken('abc')).toBeNull()
    expect(userIdFromAccessToken('a.!!!.c')).toBeNull()
  })
})
