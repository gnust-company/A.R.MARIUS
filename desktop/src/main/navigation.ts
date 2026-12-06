// Where the main window may go (research R3). Kept apart from window.ts so it runs under plain
// Node in vitest: no `electron` import here.

export type NavigationDecision =
  /** Same origin as the server: the window follows it. */
  | 'allow'
  /** A web page elsewhere: the window stays put and the system browser opens it. */
  | 'external'
  /** Anything else (`file:`, `javascript:`, `data:`, a custom scheme, garbage): nothing happens. */
  | 'deny'

export function decideNavigation(target: string, serverOrigin: string | null): NavigationDecision {
  let url: URL
  try {
    url = new URL(target)
  } catch {
    return 'deny'
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return 'deny'
  if (serverOrigin !== null && url.origin === serverOrigin) return 'allow'
  return 'external'
}

/** The only permissions a page in the window is ever granted. */
export const ALLOWED_PERMISSIONS: ReadonlySet<string> = new Set([
  'notifications',
  'clipboard-sanitized-write',
])

export function isPermissionAllowed(
  permission: string,
  requestingUrl: string,
  serverOrigin: string | null,
): boolean {
  if (!ALLOWED_PERMISSIONS.has(permission)) return false
  return decideNavigation(requestingUrl, serverOrigin) === 'allow'
}
