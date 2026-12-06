import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import type { DaemonPhase } from '../src/shared/bridge'
import type { DaemonCommands } from '../src/main/daemon/commands'
import { linkOnSignIn, LinkQueue, selfLink, type SelfLinkAnswer, type SelfLinkBody } from '../src/main/daemon/link'
import { daemonPaths, type DaemonPaths } from '../src/main/daemon/paths'

const SERVER = 'https://armarius.example.com'

/** A fake server keeping machines per person, and a fake daemon whose `login` writes the config. */
function world(start: { owner?: string; machineId?: string; phase?: DaemonPhase } = {}) {
  const paths: DaemonPaths = daemonPaths(mkdtempSync(join(tmpdir(), 'armarius-desktop-link-')))
  mkdirSync(paths.dir, { recursive: true })
  writeFileSync(paths.config, JSON.stringify({ auto_update: false, auto_reload: true }))
  const machines = new Map<string, string>() // machine id → owner
  let next = 1
  const calls: { selfLink: (SelfLinkBody & { as: string })[]; log: string[]; tokens: string[] } = {
    selfLink: [],
    log: [],
    tokens: [],
  }
  let phase: DaemonPhase = start.phase ?? 'not_linked'
  if (start.owner && start.machineId) {
    machines.set(start.machineId, start.owner)
    writeFileSync(paths.owner, `${start.owner}\n`)
    writeFileSync(
      paths.config,
      JSON.stringify({ auto_update: false, auto_reload: true, server: SERVER, token: 'old', machine_id: start.machineId }),
    )
    mkdirSync(paths.work, { recursive: true })
    writeFileSync(join(paths.work, 'left-behind'), 'x')
  }
  const tokenToUser = (token: string) => token.replace(/^jwt-/, '')

  const commands: DaemonCommands = {
    async login(server, machineId, token) {
      calls.log.push(`login ${machineId}`)
      calls.tokens.push(token)
      const config = JSON.parse(readFileSync(paths.config, 'utf8'))
      writeFileSync(paths.config, JSON.stringify({ ...config, server, token, machine_id: machineId }))
      return { code: 0, stdout: '', stderr: '' }
    },
    async start() {
      calls.log.push('start')
      phase = 'running'
      return { code: 0, stdout: '', stderr: '' }
    },
    async stop() {
      calls.log.push('stop')
      phase = 'stopped'
      return { code: 0, stdout: '', stderr: '' }
    },
  }
  const fakeSelfLink = async (body: SelfLinkBody, accessToken: string): Promise<SelfLinkAnswer> => {
    const as = tokenToUser(accessToken)
    calls.selfLink.push({ ...body, as })
    if (body.machine_id) {
      if (machines.get(body.machine_id) !== as) return { kind: 'not_found' }
      return { kind: 'linked', machineId: body.machine_id, token: `machine-token-${next++}` }
    }
    const id = `m${next++}`
    machines.set(id, as)
    return { kind: 'linked', machineId: id, token: `machine-token-${next++}` }
  }
  const deps = {
    paths,
    serverUrl: SERVER,
    displayName: 'box',
    platform: 'linux/amd64',
    commands,
    phase: () => phase,
    selfLink: fakeSelfLink,
    start: async (restart: boolean) => {
      if (restart) await commands.stop()
      await commands.start()
    },
  }
  const config = () => JSON.parse(readFileSync(paths.config, 'utf8'))
  const owner = () => (existsSync(paths.owner) ? readFileSync(paths.owner, 'utf8').trim() : null)
  return { paths, deps, calls, machines, config, owner, setPhase: (p: DaemonPhase) => (phase = p) }
}

describe('linking this machine when somebody signs in', () => {
  it('not linked yet: a new machine for this person, then the daemon starts', async () => {
    const w = world()
    expect(await linkOnSignIn('alice', 'jwt-alice', w.deps)).toBe('linked')
    expect(w.calls.selfLink).toEqual([
      { machine_id: null, display_name: 'box', platform: 'linux/amd64', linked_by: 'desktop', as: 'alice' },
    ])
    expect(w.config()).toMatchObject({ server: SERVER, machine_id: 'm1', auto_update: false, auto_reload: true })
    expect(w.owner()).toBe('alice')
    expect(w.calls.log).toEqual(['login m1', 'start'])
    // The person's access token went to the server only, never to the daemon or the disk.
    expect(w.calls.tokens.some((t) => t.includes('jwt'))).toBe(false)
    expect(JSON.stringify(w.config())).not.toContain('jwt-alice')
  })

  it('same person, daemon fine: nothing happens, however often the window says so', async () => {
    const w = world({ owner: 'alice', machineId: 'm7', phase: 'running' })
    expect(await linkOnSignIn('alice', 'jwt-alice', w.deps)).toBe('kept')
    expect(await linkOnSignIn('alice', 'jwt-alice', w.deps)).toBe('kept')
    expect(w.calls.selfLink).toEqual([])
    expect(w.calls.log).toEqual([])
  })

  it('another person: the daemon stops, the previous person is forgotten, a new machine is linked', async () => {
    const w = world({ owner: 'alice', machineId: 'm7', phase: 'running' })
    expect(await linkOnSignIn('bob', 'jwt-bob', w.deps)).toBe('linked')
    expect(w.calls.log[0]).toBe('stop')
    // Bob does not ask for Alice's machine.
    expect(w.calls.selfLink.map((c) => [c.machine_id, c.as])).toEqual([[null, 'bob']])
    expect(w.owner()).toBe('bob')
    expect(w.machines.get(w.config().machine_id)).toBe('bob')
    expect(existsSync(join(w.paths.work, 'left-behind'))).toBe(false)
  })

  it('same person, token refused (signed_out): the same machine gets a new token, no new machine', async () => {
    const w = world({ owner: 'alice', machineId: 'm7', phase: 'signed_out' })
    expect(await linkOnSignIn('alice', 'jwt-alice', w.deps)).toBe('linked')
    expect(w.calls.selfLink.map((c) => c.machine_id)).toEqual(['m7'])
    expect(w.machines.size).toBe(1)
    expect(w.config().machine_id).toBe('m7')
    expect(w.config().token).not.toBe('old')
    // The daemon still holding the refused token starts again on the new one.
    expect(w.calls.log).toEqual(['login m7', 'stop', 'start'])
  })

  it('a machine removed outright on the server (404): linked again as a new one', async () => {
    const w = world({ owner: 'alice', machineId: 'm7', phase: 'signed_out' })
    w.machines.delete('m7')
    expect(await linkOnSignIn('alice', 'jwt-alice', w.deps)).toBe('linked')
    expect(w.calls.selfLink.map((c) => c.machine_id)).toEqual(['m7', null])
    expect(w.config().machine_id).not.toBe('m7')
  })

  it('a failed link leaves the files alone and says so', async () => {
    const w = world()
    w.deps.selfLink = async () => ({ kind: 'failed', status: 429 })
    expect(await linkOnSignIn('alice', 'jwt-alice', w.deps)).toBe('failed')
    expect(w.owner()).toBeNull()
    expect(w.calls.log).toEqual([])
  })

  it('needs a person and a token', async () => {
    const w = world()
    expect(await linkOnSignIn('', 'jwt-alice', w.deps)).toBe('failed')
    expect(await linkOnSignIn('alice', '', w.deps)).toBe('failed')
  })
})

describe('selfLink', () => {
  const answer = (status: number, body: unknown) =>
    (async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch

  it('sends the access token as a bearer and reads the machine token back', async () => {
    let seen: RequestInit | undefined
    const doFetch = (async (_url: string, init: RequestInit) => {
      seen = init
      return new Response(JSON.stringify({ machine_id: 'm1', token: 'armd_x', token_expires_at: 'z' }), { status: 201 })
    }) as unknown as typeof fetch
    const body: SelfLinkBody = { machine_id: null, display_name: 'b', platform: 'linux/amd64', linked_by: 'desktop' }
    expect(await selfLink(SERVER, 'jwt', body, doFetch)).toEqual({ kind: 'linked', machineId: 'm1', token: 'armd_x' })
    expect((seen?.headers as Record<string, string>).Authorization).toBe('Bearer jwt')
  })

  it('tells 404 apart from other failures', async () => {
    const body: SelfLinkBody = { machine_id: 'm', display_name: 'b', platform: 'p', linked_by: 'desktop' }
    expect(await selfLink(SERVER, 'jwt', body, answer(404, { code: 'machine_not_found' }))).toEqual({ kind: 'not_found' })
    expect(await selfLink(SERVER, 'jwt', body, answer(429, {}))).toEqual({ kind: 'failed', status: 429 })
  })
})

describe('LinkQueue', () => {
  it('runs one job at a time, in order, and carries on after a failure', async () => {
    const queue = new LinkQueue()
    const order: string[] = []
    const slow = queue.run(async () => {
      await new Promise((r) => setTimeout(r, 30))
      order.push('first')
      throw new Error('boom')
    })
    const fast = queue.run(async () => {
      order.push('second')
      return 2
    })
    await expect(slow).rejects.toThrow('boom')
    expect(await fast).toBe(2)
    expect(order).toEqual(['first', 'second'])
  })
})

import { signOutOfMachine } from '../src/main/daemon/link'

describe('signing out (T038)', () => {
  it('takes the papers and the traces off, keeps the machine id', () => {
    const w = world({ owner: 'alice', machineId: 'm7', phase: 'running' })
    signOutOfMachine(w.paths)
    expect(w.owner()).toBeNull()
    expect(w.config().token).toBeUndefined()
    expect(w.config().machine_id).toBe('m7')
    expect(w.config().auto_reload).toBe(true)
    expect(existsSync(join(w.paths.work, 'left-behind'))).toBe(false)
  })

  it('the same person signing in again gets the same machine back', async () => {
    const w = world({ owner: 'alice', machineId: 'm7', phase: 'running' })
    signOutOfMachine(w.paths)
    w.setPhase('not_linked')
    expect(await linkOnSignIn('alice', 'jwt-alice', w.deps)).toBe('linked')
    expect(w.calls.selfLink.map((c) => c.machine_id)).toEqual(['m7'])
    expect(w.config().machine_id).toBe('m7')
    expect(w.machines.size).toBe(1)
  })

  it('someone else signing in after gets a machine of their own, not the previous one', async () => {
    const w = world({ owner: 'alice', machineId: 'm7', phase: 'running' })
    signOutOfMachine(w.paths)
    w.setPhase('not_linked')
    expect(await linkOnSignIn('bob', 'jwt-bob', w.deps)).toBe('linked')
    expect(w.calls.selfLink.map((c) => [c.machine_id, c.as])).toEqual([
      ['m7', 'bob'],
      [null, 'bob'],
    ])
    expect(w.machines.get(w.config().machine_id)).toBe('bob')
    expect(w.machines.get('m7')).toBe('alice')
  })
})
