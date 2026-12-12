// T058: the settings page names the workspaces this machine serves (FR-014).
import { describe, expect, it } from 'vitest'

import { knownWorkspaceNames, servedWorkspaces } from '../src/main/daemon/served'

const A = '11111111-1111-1111-1111-111111111111'
const B = '22222222-2222-2222-2222-222222222222'

describe('servedWorkspaces', () => {
  it('groups the workplaces by workspace, in the order the server listed them', () => {
    const workplaces = [
      { id: 'w1', workspace_id: B, cli_kind: 'claude_code', ready: true },
      { id: 'w2', workspace_id: A, cli_kind: 'claude_code', ready: true },
      { id: 'w3', workspace_id: B, cli_kind: 'kimi_code', ready: false },
    ]
    expect(servedWorkspaces(workplaces, new Map([[A, 'Nhà'], [B, 'Công ty']]))).toEqual([
      { id: B, name: 'Công ty', runtimes: 2, ready: 1 },
      { id: A, name: 'Nhà', runtimes: 1, ready: 1 },
    ])
  })

  it('leaves the name empty until the web UI has said it', () => {
    expect(servedWorkspaces([{ workspace_id: A, ready: true }], new Map())).toEqual([
      { id: A, name: null, runtimes: 1, ready: 1 },
    ])
  })

  it('skips what an older server or a broken file left', () => {
    expect(servedWorkspaces(undefined, new Map())).toEqual([])
    expect(servedWorkspaces([null, 'x', { workspace_id: '' }, { ready: true }], new Map())).toEqual([])
  })

  it('shrinks when the machine leaves a workspace', () => {
    const before = [{ workspace_id: A }, { workspace_id: B }]
    const after = [{ workspace_id: A }]
    expect(servedWorkspaces(before, new Map())).toHaveLength(2)
    expect(servedWorkspaces(after, new Map()).map((w) => w.id)).toEqual([A])
  })
})

describe('knownWorkspaceNames', () => {
  it('takes the { id, name } list the web UI sends', () => {
    expect(knownWorkspaceNames([{ id: A, name: 'Nhà' }])).toEqual(new Map([[A, 'Nhà']]))
    expect(knownWorkspaceNames([])).toEqual(new Map())
  })

  it('refuses anything else whole, rather than keep part of it', () => {
    expect(knownWorkspaceNames(null)).toBeNull()
    expect(knownWorkspaceNames({ id: A, name: 'x' })).toBeNull()
    expect(knownWorkspaceNames([{ id: A, name: 'ok' }, { id: 5, name: 'x' }])).toBeNull()
    expect(knownWorkspaceNames([{ id: '', name: 'x' }])).toBeNull()
    expect(knownWorkspaceNames(Array.from({ length: 501 }, (_, i) => ({ id: `w${i}`, name: 'x' })))).toBeNull()
  })

  it('cuts a very long name', () => {
    expect(knownWorkspaceNames([{ id: A, name: 'x'.repeat(1000) }])?.get(A)).toHaveLength(200)
  })
})
