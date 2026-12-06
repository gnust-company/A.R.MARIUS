// Is this address an Armarius server? (FR-004, research R4)
//
// `GET {url}/v1/meta` goes through the same nginx as the web UI. Three outcomes the first page
// must tell apart: nothing answered, something answered that is not Armarius (a router page, or
// nginx handing back `index.html` with 200 for a path it does not know), or Armarius.

export type ProbeResult =
  | { kind: 'unreachable' }
  | { kind: 'not_armarius' }
  | { kind: 'ok'; version: string }

export const PROBE_TIMEOUT_MS = 5000

export async function probeServer(
  serverUrl: string,
  options: { timeoutMs?: number; fetch?: typeof fetch } = {},
): Promise<ProbeResult> {
  const doFetch = options.fetch ?? fetch
  const timeoutMs = options.timeoutMs ?? PROBE_TIMEOUT_MS
  let response: Response
  try {
    response = await doFetch(`${serverUrl}/v1/meta`, {
      headers: { Accept: 'application/json' },
      redirect: 'follow',
      signal: AbortSignal.timeout(timeoutMs),
    })
  } catch {
    return { kind: 'unreachable' }
  }
  if (!response.ok) return { kind: 'not_armarius' }
  let body: unknown
  try {
    // Read the body under the same deadline: a server that sends headers and then stalls is
    // as unreachable as one that never answered.
    body = await response.json()
  } catch (error) {
    if (error instanceof Error && (error.name === 'TimeoutError' || error.name === 'AbortError')) {
      return { kind: 'unreachable' }
    }
    return { kind: 'not_armarius' }
  }
  if (body === null || typeof body !== 'object') return { kind: 'not_armarius' }
  const meta = body as Record<string, unknown>
  if (meta.service !== 'armarius') return { kind: 'not_armarius' }
  return { kind: 'ok', version: typeof meta.version === 'string' ? meta.version : '' }
}
