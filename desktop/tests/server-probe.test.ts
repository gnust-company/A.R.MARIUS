import { createServer, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { afterEach, describe, expect, it } from 'vitest'
import { probeServer } from '../src/main/server-probe'

let server: Server | null = null

afterEach(async () => {
  if (server) await new Promise((r) => server!.close(r))
  server = null
})

/** A real HTTP server on a free port, answering every request with `handler`. */
async function serve(handler: Parameters<typeof createServer>[1]): Promise<string> {
  server = createServer(handler)
  await new Promise<void>((r) => server!.listen(0, '127.0.0.1', r))
  return `http://127.0.0.1:${(server!.address() as AddressInfo).port}`
}

describe('probeServer', () => {
  it('nobody listening is unreachable', async () => {
    const url = await serve(() => {})
    await new Promise((r) => server!.close(r))
    server = null
    expect(await probeServer(url, { timeoutMs: 2000 })).toEqual({ kind: 'unreachable' })
  })

  it('a server that never answers is unreachable once the time is up', async () => {
    const url = await serve(() => {
      // never responds
    })
    expect(await probeServer(url, { timeoutMs: 300 })).toEqual({ kind: 'unreachable' })
  })

  it('an HTML page with 200 (nginx handing back index.html) is not Armarius', async () => {
    const url = await serve((_req, res) => {
      res.writeHead(200, { 'Content-Type': 'text/html' })
      res.end('<!doctype html><html><body>app</body></html>')
    })
    expect(await probeServer(url)).toEqual({ kind: 'not_armarius' })
  })

  it('JSON from something else is not Armarius', async () => {
    const url = await serve((_req, res) => {
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ service: 'gitea', version: '1.0' }))
    })
    expect(await probeServer(url)).toEqual({ kind: 'not_armarius' })
  })

  it('an error status is not Armarius', async () => {
    const url = await serve((_req, res) => {
      res.writeHead(404)
      res.end()
    })
    expect(await probeServer(url)).toEqual({ kind: 'not_armarius' })
  })

  it('Armarius answers on /v1/meta with its name and version', async () => {
    let asked = ''
    const url = await serve((req, res) => {
      asked = req.url ?? ''
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ service: 'armarius', version: '0.3.0', adapters: ['daemon'] }))
    })
    expect(await probeServer(url)).toEqual({ kind: 'ok', version: '0.3.0' })
    expect(asked).toBe('/v1/meta')
  })
})
