// Auth token store + the auth endpoints (register/login/refresh).
//
// Kept deliberately free of any dependency on `api.ts` so the request wrapper there can
// import token access + refresh from here without an import cycle. Tokens live in
// localStorage; a `getToken()` reads the current access token for the Bearer header.

import { desktopSignedIn, desktopSignedOut } from './desktop'
import { API_BASE } from './env'
import { throwApiError } from './errors'

const ACCESS_KEY = 'armarius.access'
const REFRESH_KEY = 'armarius.refresh'

export interface UserDTO {
  id: string
  email: string
  username: string
  full_name: string
  role: string
  is_active: boolean
  is_verified: boolean
  created_at?: string | null
  last_login_at?: string | null
  /** Where this person got to in the three first steps, and whether they are through them.
   *  Defaulted on read rather than made optional at the call sites: an older server that does
   *  not send them should leave somebody alone, not push them into a flow for new accounts. */
  onboarding_step?: number
  onboarded?: boolean
}

interface TokensDTO {
  access_token: string
  refresh_token: string
  token_type?: string
}

interface AuthResultDTO {
  user: UserDTO
  tokens: TokensDTO
}

export function getToken(): string | null {
  return localStorage.getItem(ACCESS_KEY)
}

function getRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_KEY)
}

export function isAuthenticated(): boolean {
  return getToken() !== null
}

function setTokens(tokens: TokensDTO): void {
  localStorage.setItem(ACCESS_KEY, tokens.access_token)
  localStorage.setItem(REFRESH_KEY, tokens.refresh_token)
}

export function clearTokens(): void {
  localStorage.removeItem(ACCESS_KEY)
  localStorage.removeItem(REFRESH_KEY)
}

/** Low-level POST for the unauthenticated auth endpoints (no Bearer, no refresh loop). */
async function authPost<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) await throwApiError(res)
  return (await res.json()) as T
}

export async function login(email: string, password: string): Promise<UserDTO> {
  const result = await authPost<AuthResultDTO>('/auth/login', { email, password })
  setTokens(result.tokens)
  desktopSignedIn(result.user.id, result.tokens.access_token)
  return result.user
}

export async function register(
  email: string,
  fullName: string,
  password: string,
): Promise<UserDTO> {
  const result = await authPost<AuthResultDTO>('/auth/register', {
    email,
    full_name: fullName,
    password,
  })
  setTokens(result.tokens)
  desktopSignedIn(result.user.id, result.tokens.access_token)
  return result.user
}

/** The web session ended because the refresh did not come back (see `api.ts`). Deliberately
 *  not a sign-out for the desktop app: its daemon holds its own machine token, and an expired
 *  web session is no reason to stop it (spec 004 FR-007a). */
export function logout(): void {
  clearTokens()
}

/** The person signed out on purpose (or is switching account). Inside the desktop app this
 *  also stops the app's daemon and drops the machine's papers (spec 004 FR-007). */
export function signOut(): void {
  clearTokens()
  desktopSignedOut()
}

/** The user id an access token was issued for: its `sub` claim. Read without verifying, which
 *  is fine for the one use here — telling the desktop app who just renewed their token; the app
 *  only hands the token back to the server, which does verify it. */
export function userIdFromAccessToken(token: string): string | null {
  const payload = token.split('.')[1]
  if (!payload) return null
  try {
    const base64 = payload.replace(/-/g, '+').replace(/_/g, '/')
    const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4)
    const claims = JSON.parse(atob(padded)) as { sub?: unknown }
    return typeof claims.sub === 'string' && claims.sub ? claims.sub : null
  } catch {
    return null
  }
}

/** Refresh the access token once using the stored refresh token. Returns success. */
export async function refreshAccessToken(): Promise<boolean> {
  const refresh = getRefreshToken()
  if (!refresh) return false
  try {
    const tokens = await authPost<TokensDTO>('/auth/refresh', { refresh_token: refresh })
    setTokens(tokens)
    const userId = userIdFromAccessToken(tokens.access_token)
    if (userId) desktopSignedIn(userId, tokens.access_token)
    return true
  } catch {
    clearTokens()
    return false
  }
}
