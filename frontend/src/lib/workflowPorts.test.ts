import { describe, expect, it } from 'vitest'

import {
  afterSave,
  asGraph,
  canFlow,
  freeSpot,
  freshKey,
  inPorts,
  outPorts,
  pruneWires,
  renameBlock,
  sameLogic,
  startingGraph,
  variablesIn,
  wireProblem,
  type PortType,
  type WorkflowBlock,
  type WorkflowGraph,
} from './workflowPorts'
import cases from './workflowPortCases.json'

const block = (key: string, type: string, config: Record<string, unknown> = {}): WorkflowBlock => ({
  key,
  type,
  config,
  position: { x: 0, y: 0 },
})

// The graph of quickstart Q14: Input → Extract(split) → Loop(Agent) → Join → Output.
function linesGraph(): WorkflowGraph {
  return {
    schema: 1,
    blocks: [
      block('input', 'input'),
      block('lines', 'extract', { mode: 'split', separator: '\\n' }),
      block('each', 'loop'),
      block('sum', 'agent', { prompt: 'Summarise: {{line}}' }),
      block('join', 'join'),
      block('output', 'output'),
    ],
    edges: [
      { from: { block: 'input', port: 'text' }, to: { block: 'lines', port: 'value' } },
      { from: { block: 'lines', port: 'result' }, to: { block: 'each', port: 'list' } },
      { from: { block: 'each', port: 'item' }, to: { block: 'sum', port: 'line' } },
      { from: { block: 'sum', port: 'result' }, to: { block: 'each', port: 'collect' } },
      { from: { block: 'each', port: 'done' }, to: { block: 'join', port: 'values' } },
    ],
  }
}

describe('ports', () => {
  it('gives each block type the ports the server gives it', () => {
    expect(outPorts(block('i', 'input'))).toEqual([
      { name: 'text', type: 'text' },
      { name: 'payload', type: 'json' },
      { name: 'time', type: 'text' },
    ])
    expect(inPorts(block('l', 'loop')).map((p) => p.name)).toEqual(['list', 'collect'])
    expect(outPorts(block('l', 'loop'))).toEqual([
      { name: 'item', type: 'text' },
      { name: 'done', type: 'list' },
    ])
    expect(outPorts(block('c', 'condition')).map((p) => p.name)).toEqual(['true', 'false'])
    expect(inPorts(block('o', 'output'))).toEqual([{ name: 'text', accepts: ['text'] }])
    expect(inPorts(block('d', 'datetime'))).toEqual([])
  })

  it('makes one text port per variable of a prompt or a template', () => {
    expect(inPorts(block('a', 'agent', { prompt: 'Read {{ text }} then {{item}} and {{text}} again' }))).toEqual([
      { name: 'text', accepts: ['text'] },
      { name: 'item', accepts: ['text'] },
    ])
    expect(inPorts(block('t', 'template', { template: 'Hi {{name}}' })).map((p) => p.name)).toEqual(['name'])
    expect(variablesIn('{{1bad}} {{ok_1}} {{ spaced }}')).toEqual(['ok_1', 'spaced'])
  })

  it('types the Extract output by its mode', () => {
    expect(outPorts(block('e', 'extract', { mode: 'split' }))[0].type).toBe('list')
    expect(outPorts(block('e', 'extract', { mode: 'json_path' }))[0].type).toBe('json')
    expect(outPorts(block('e', 'extract', { mode: 'regex' }))[0].type).toBe('text')
  })

  it('gives Join one list port, or two to ten text ports', () => {
    expect(inPorts(block('j', 'join'))).toEqual([{ name: 'values', accepts: ['list'] }])
    expect(inPorts(block('j', 'join', { inputs: 3 })).map((p) => p.name)).toEqual(['t1', 't2', 't3'])
  })
})

describe('canFlow', () => {
  it('changes list and json into text by itself, and nothing else', () => {
    expect(canFlow('text', ['text'])).toBe(true)
    expect(canFlow('list', ['text'])).toBe(true)
    expect(canFlow('json', ['text'])).toBe(true)
    expect(canFlow('text', ['list'])).toBe(false)
    expect(canFlow('json', ['list'])).toBe(false)
    expect(canFlow('text', ['text', 'list', 'json'])).toBe(true)
  })
})

describe('wireProblem', () => {
  it('lets the Q14 wires through', () => {
    const g = linesGraph()
    const fresh: WorkflowGraph = { ...g, edges: [] }
    for (const e of g.edges) {
      expect(
        wireProblem(fresh, { source: e.from.block, sourcePort: e.from.port, target: e.to.block, targetPort: e.to.port }),
      ).toBeNull()
    }
  })

  it('refuses text into the list port of a Loop (Q14)', () => {
    const g = linesGraph()
    const without = { ...g, edges: g.edges.filter((e) => e.to.port !== 'list') }
    expect(wireProblem(without, { source: 'input', sourcePort: 'text', target: 'each', targetPort: 'list' })).toBe(
      'edge_type_mismatch',
    )
  })

  it('refuses a second wire into a port that has one', () => {
    expect(wireProblem(linesGraph(), { source: 'input', sourcePort: 'time', target: 'lines', targetPort: 'value' })).toBe(
      'port_overbound',
    )
  })

  it('refuses a wire to a port the block does not have, and a wire to itself', () => {
    const g = linesGraph()
    expect(wireProblem(g, { source: 'input', sourcePort: 'text', target: 'sum', targetPort: 'nope' })).toBe('unknown_port')
    expect(wireProblem(g, { source: 'sum', sourcePort: 'result', target: 'sum', targetPort: 'line' })).toBe('self')
    expect(wireProblem(g, { source: null, sourcePort: 'text', target: 'sum', targetPort: 'line' })).toBe('unknown_port')
  })
})

describe('editing', () => {
  it('finds the first free key', () => {
    const g = startingGraph()
    expect(freshKey(g, 'agent')).toBe('agent_1')
    expect(freshKey(g, 'input')).toBe('input_1')
    expect(freshKey({ ...g, blocks: [] }, 'output')).toBe('output')
  })

  it('puts a new block where it covers no other', () => {
    const g = startingGraph()
    const at = freeSpot(g, { x: 0, y: 80 })
    expect(at).not.toEqual({ x: 0, y: 80 })
    const crowded = { ...g, blocks: [...g.blocks, { key: 'a', type: 'agent', config: {}, position: at }] }
    const next = freeSpot(crowded, { x: 0, y: 80 })
    expect(next).not.toEqual(at)
    expect(freeSpot(g, { x: 280, y: 80 })).toEqual({ x: 280, y: 80 })
  })

  it('carries the wires along when a block is renamed, and refuses a bad or taken key', () => {
    const renamed = renameBlock(linesGraph(), 'sum', 'summary')!
    expect(renamed.edges.filter((e) => e.from.block === 'summary' || e.to.block === 'summary')).toHaveLength(2)
    expect(renameBlock(linesGraph(), 'sum', 'Bad Key')).toBeNull()
    expect(renameBlock(linesGraph(), 'sum', 'join')).toBeNull()
  })

  it('drops the wire into a variable the prompt no longer has', () => {
    const g = linesGraph()
    const edited = {
      ...g,
      blocks: g.blocks.map((b) => (b.key === 'sum' ? { ...b, config: { prompt: 'No variable now' } } : b)),
    }
    expect(pruneWires(edited).edges).toHaveLength(g.edges.length - 1)
  })

  it('keeps what was edited while a save was out, still unsaved (review PR #331)', () => {
    const sent = linesGraph()
    const saved = asGraph(JSON.parse(JSON.stringify(sent)))!
    // No edit meanwhile: the saved copy takes over and the draft is clean.
    expect(afterSave({ graph: sent, revision: 3, dirty: true }, 3, saved)).toEqual({ graph: saved, revision: 3, dirty: false })
    // A prompt typed while the request was out: it stays, and stays marked unsaved.
    const edited = { ...sent, blocks: sent.blocks.map((b) => (b.key === 'sum' ? { ...b, config: { prompt: 'new {{line}}' } } : b)) }
    const kept = afterSave({ graph: edited, revision: 4, dirty: true }, 3, saved)
    expect(kept.graph).toBe(edited)
    expect(kept.dirty).toBe(true)
  })

  it('leaves a clean draft after Turn on saves first and comes back twice (review PR #331)', () => {
    // Turn on pressed at revision 5 with unsaved edits: save comes back, then turn-on comes back.
    const sent = linesGraph()
    const copy = () => asGraph(JSON.parse(JSON.stringify(sent)))!
    let state = { graph: sent, revision: 5, dirty: true }
    state = afterSave(state, 5, copy()) // the save — a fresh object for the same graph
    state = afterSave(state, 5, copy()) // the turn-on, with the count taken when it was pressed
    expect(state.dirty).toBe(false)
    // The same two answers with one edit made in between: the edit survives both.
    const edited = { ...sent, blocks: sent.blocks.slice(0, -1) }
    let busy = afterSave({ graph: sent, revision: 5, dirty: true }, 5, copy())
    busy = { graph: edited, revision: 6, dirty: true }
    busy = afterSave(busy, 5, copy())
    expect(busy.graph).toBe(edited)
    expect(busy.dirty).toBe(true)
  })

  it('does not count where blocks sit as a change', () => {
    const a = linesGraph()
    const moved = { ...a, blocks: a.blocks.map((b) => ({ ...b, position: { x: 99, y: 99 } })) }
    expect(sameLogic(a, moved)).toBe(true)
    const changed = { ...a, blocks: a.blocks.map((b) => (b.key === 'sum' ? { ...b, config: { prompt: 'x {{line}}' } } : b)) }
    expect(sameLogic(a, changed)).toBe(false)
  })

  it('reads a stored graph, and nothing that is not one', () => {
    expect(asGraph(null)).toBeNull()
    expect(asGraph({ schema: 2, blocks: [], edges: [] })).toBeNull()
    const read = asGraph({ schema: 1, blocks: [{ key: 'a', type: 'input' }], edges: [{ from: {}, to: {} }] })!
    expect(read.blocks[0].position).toEqual({ x: 0, y: 0 })
    expect(read.edges).toEqual([])
  })
})

// The same cases the backend's test_workflow_port_cases.py reads: the two copies of the rules
// cannot drift apart without one side going red.
describe('shared port cases', () => {
  it.each(cases.ports.map((c) => [c.block.type, c] as const))('%s gives the ports both sides agree on', (_, c) => {
    const b = block('b', c.block.type, c.block.config as Record<string, unknown>)
    expect(Object.fromEntries(inPorts(b).map((p) => [p.name, [...p.accepts].sort()]))).toEqual(c.in)
    expect(Object.fromEntries(outPorts(b).map((p) => [p.name, p.type]))).toEqual(c.out)
  })

  it('agrees on which changes of type a wire makes', () => {
    for (const c of cases.flow) {
      expect(canFlow(c.source as PortType, c.accepts as PortType[]), JSON.stringify(c)).toBe(c.ok)
    }
  })
})

it('prunes renamed routes and incompatible result wires, preserving JSON to text', () => {
  const graph: WorkflowGraph = {
    schema: 1,
    blocks: [block('r','router',{routes:[{name:'new'}]}),block('a','agent',{output_mode:'json'}),block('l','loop'),block('o','output')],
    edges: [
      {from:{block:'r',port:'old'},to:{block:'o',port:'text'}},
      {from:{block:'a',port:'result'},to:{block:'l',port:'list'}},
      {from:{block:'a',port:'result'},to:{block:'o',port:'text'}},
    ],
  }
  expect(pruneWires(graph).edges).toEqual(graph.edges.slice(2))
})
