// T051, the code half (FR-010, SC-003): nothing in the app points at the daemon a person
// installed by hand — not its directory, not its service name.
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { serviceName, SERVICE_NAME } from '../src/main/daemon/os-service'

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    return statSync(path).isDirectory() ? sources(path) : /\.(ts|html)$/.test(name) ? [path] : []
  })
}

/** The string literals of a file, comments left out: a comment may name `~/.armarius` to say it is avoided. */
function literals(text: string): string[] {
  const code = text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:])\/\/.*$/gm, '$1')
  return [...code.matchAll(/(['"`])((?:\\.|(?!\1)[^\\])*)\1/g)].map((m) => m[2])
}

const files = sources(join(__dirname, '..', 'src'))

describe('the app never reaches the hand-installed daemon (T051)', () => {
  it('no string in the app names its directory', () => {
    const hits = files.flatMap((file) =>
      literals(readFileSync(file, 'utf8'))
        .filter((s) => /(^|[/\\])\.armarius([/\\]|$)/.test(s))
        .map((s) => `${file}: ${s}`),
    )
    expect(hits).toEqual([])
  })

  it('the code that names OS services never names its service', () => {
    // `armarius-daemon` is also the binary's file name (paths.ts); only os-service.ts names
    // services, so that is where the bare name must never appear.
    const file = files.find((f) => f.endsWith(join('daemon', 'os-service.ts')))!
    const hits = literals(readFileSync(file, 'utf8')).filter((s) => /^armarius-daemon(\.service)?$/.test(s))
    expect(hits).toEqual([])
  })

  it('the app\'s own service has a name of its own', () => {
    expect(SERVICE_NAME).toBe('armarius-desktop-daemon')
    expect(serviceName(null)).not.toBe('armarius-daemon')
    expect(serviceName('/tmp/a')).toMatch(/^armarius-desktop-daemon-test-/)
  })
})
