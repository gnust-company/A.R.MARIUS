// The Workflow graph as the canvas edits it (spec 006, contracts/workflow-blocks.md, R9).
//
// The ports of each block, their types, and which wires may join them. This is a copy of the
// server's `workflow_graph.in_ports` / `out_ports` / `can_flow`, kept in step by the tests on
// both sides: the canvas refuses a wrong wire while it is being dragged, and the server refuses
// the same wire when the draft is turned on. Neither side trusts the other to have checked.

export type PortType = 'text' | 'list' | 'json'

export const BLOCK_TYPES = [
  'input',
  'agent',
  'template',
  'condition',
  'router',
  'extract',
  'loop',
  'join',
  'datetime',
  'output',
] as const

export type BlockType = (typeof BLOCK_TYPES)[number]

export interface WorkflowBlock {
  key: string
  type: string
  position?: { x: number; y: number }
  config: Record<string, unknown>
}

export interface WorkflowEnd {
  block: string
  port: string
}

export interface WorkflowEdge {
  from: WorkflowEnd
  to: WorkflowEnd
}

export interface WorkflowGraph {
  schema: 1
  blocks: WorkflowBlock[]
  edges: WorkflowEdge[]
}

/** One thing wrong with a draft, as the server says it (FR-036). `edge` is the wire's index. */
export interface WorkflowError {
  code: string
  block?: string | null
  edge?: number | null
  params?: Record<string, string>
}

export const MAX_BLOCKS = 40
export const MAX_JOIN_INPUTS = 10
export function isReservedRoute(name: unknown): boolean {
  return name === 'else' || name === 'none'
}

export const KEY_PATTERN = /^[a-z0-9_]{1,32}$/
const VARIABLE = /\{\{\s*([A-Za-z_][A-Za-z0-9_]{0,31})\s*\}\}/g

export interface InPort {
  name: string
  accepts: PortType[]
}

export interface OutPort {
  name: string
  type: PortType
}

/** The `{{names}}` a prompt or template uses, each once, in the order they first appear. */
export function variablesIn(text: unknown): string[] {
  if (typeof text !== 'string') return []
  const seen: string[] = []
  for (const match of text.matchAll(VARIABLE)) {
    if (!seen.includes(match[1])) seen.push(match[1])
  }
  return seen
}

export function joinInputs(block: WorkflowBlock): number {
  const raw = block.config.inputs
  return typeof raw === 'number' && Number.isInteger(raw) ? raw : 0
}

/** Each input port and the types it takes before any change of type. */
export function inPorts(block: WorkflowBlock): InPort[] {
  const text: PortType[] = ['text']
  switch (block.type) {
    case 'agent':
      return variablesIn(block.config.prompt).map((name) => ({ name, accepts: text }))
    case 'template':
      return variablesIn(block.config.template).map((name) => ({ name, accepts: text }))
    case 'router':
    case 'condition':
      return [{ name: 'value', accepts: text }]
    case 'extract':
      return [{ name: 'value', accepts: ['text', 'list', 'json'] }]
    case 'loop':
      return [
        { name: 'list', accepts: ['list'] },
        { name: 'collect', accepts: text },
      ]
    case 'join': {
      const n = joinInputs(block)
      if (n === 0) return [{ name: 'values', accepts: ['list'] }]
      return Array.from({ length: n }, (_, i) => ({ name: `t${i + 1}`, accepts: text }))
    }
    case 'output':
      return [{ name: 'text', accepts: text }]
    default:
      return []
  }
}

export function outPorts(block: WorkflowBlock): OutPort[] {
  switch (block.type) {
    case 'input':
      return [
        { name: 'text', type: 'text' },
        { name: 'payload', type: 'json' },
        { name: 'time', type: 'text' },
      ]
    case 'agent':
      return [{ name: 'result', type: block.config.output_mode === 'json' ? 'json' : 'text' }]
    case 'router': {
      const routes = Array.isArray(block.config.routes) ? block.config.routes : []
      const names = new Set<string>(routes.map(r => r?.name).filter(n => typeof n === 'string' && n && !isReservedRoute(n)))
      return [...names, 'else'].map(name => ({ name, type: 'text' }))
    }
    case 'template':
    case 'join':
    case 'datetime':
      return [{ name: 'text', type: 'text' }]
    case 'condition':
      return [
        { name: 'true', type: 'text' },
        { name: 'false', type: 'text' },
      ]
    case 'extract': {
      const mode = block.config.mode
      const type: PortType = mode === 'json_path' ? 'json' : mode === 'split' ? 'list' : 'text'
      return [{ name: 'result', type }]
    }
    case 'loop':
      return [
        { name: 'item', type: 'text' },
        { name: 'done', type: 'list' },
      ]
    default:
      return []
  }
}

/** The three changes of type a wire makes by itself: none, `list → text`, `json → text`. */
export function canFlow(source: PortType, accepts: PortType[]): boolean {
  return accepts.includes(source) || (accepts.includes('text') && (source === 'list' || source === 'json'))
}

/** A wire being drawn, in the canvas's terms: blocks by key, ports by name. */
export interface Wire {
  source: string | null
  sourcePort: string | null
  target: string | null
  targetPort: string | null
}

export type WireProblem = 'self' | 'unknown_port' | 'edge_type_mismatch' | 'port_overbound'

/** Why this wire may not be drawn, or null when it may. A port that already has its wire takes no
 *  second one (contract: one wire per input port); the server says `port_overbound` for that. */
export function wireProblem(graph: WorkflowGraph, wire: Wire): WireProblem | null {
  const { source, sourcePort, target, targetPort } = wire
  if (!source || !sourcePort || !target || !targetPort) return 'unknown_port'
  if (source === target) return 'self'
  const from = graph.blocks.find((b) => b.key === source)
  const to = graph.blocks.find((b) => b.key === target)
  if (!from || !to) return 'unknown_port'
  const out = outPorts(from).find((p) => p.name === sourcePort)
  const inp = inPorts(to).find((p) => p.name === targetPort)
  if (!out || !inp) return 'unknown_port'
  if (!canFlow(out.type, inp.accepts)) return 'edge_type_mismatch'
  if (graph.edges.some((e) => e.to.block === target && e.to.port === targetPort)) return 'port_overbound'
  return null
}

export function isValidWire(graph: WorkflowGraph, wire: Wire): boolean {
  return wireProblem(graph, wire) === null
}

/** A new block's first configuration: what the server would assume, written out. */
export function defaultConfig(type: BlockType): Record<string, unknown> {
  switch (type) {
    case 'agent':
      return { place_id: null, skill_ids: [], options: {}, prompt: '' }
    case 'router':
      return { place_id: null, options: {}, routes: [{ name: 'a' }, { name: 'b' }] }
    case 'template':
      return { template: '' }
    case 'condition':
      return { operator: 'contains', operand: '', case_sensitive: false }
    case 'extract':
      return { mode: 'split', separator: '\\n' }
    case 'join':
      return { inputs: 0, separator: '\\n\\n' }
    case 'datetime':
      return { format: 'date' }
    default:
      return {}
  }
}

/** The first free key for a block of this type: `agent_1`, `agent_2`, … */
export function freshKey(graph: WorkflowGraph, type: string): string {
  const taken = new Set(graph.blocks.map((b) => b.key))
  if (type === 'input' && !taken.has('input')) return 'input'
  if (type === 'output' && !taken.has('output')) return 'output'
  for (let i = 1; ; i++) {
    const key = `${type}_${i}`
    if (!taken.has(key)) return key
  }
}

const SLOT_W = 264
const SLOT_H = 190

/** The nearest place to `near` where a new block does not cover another one: rings of slots the
 *  size of a block, searched outwards, right before left and down before up. */
export function freeSpot(graph: WorkflowGraph, near: { x: number; y: number }): { x: number; y: number } {
  const clear = (x: number, y: number) =>
    graph.blocks.every((b) => {
      const p = b.position ?? { x: 0, y: 0 }
      return Math.abs(p.x - x) >= SLOT_W || Math.abs(p.y - y) >= SLOT_H
    })
  for (let ring = 0; ring < 12; ring++) {
    for (let dy = -ring; dy <= ring; dy++) {
      for (let dx = -ring; dx <= ring; dx++) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) !== ring) continue
        const order = [
          [dx, dy],
          [-dx, dy],
          [dx, -dy],
          [-dx, -dy],
        ]
        for (const [ox, oy] of order) {
          const x = Math.round(near.x + ox * SLOT_W)
          const y = Math.round(near.y + oy * SLOT_H)
          if (clear(x, y)) return { x, y }
        }
      }
    }
  }
  return { x: Math.round(near.x), y: Math.round(near.y) }
}

/** A draft that has never been saved: an Input on the left and an Output on the right. */
export function startingGraph(): WorkflowGraph {
  return {
    schema: 1,
    blocks: [
      { key: 'input', type: 'input', position: { x: 0, y: 80 }, config: {} },
      { key: 'output', type: 'output', position: { x: 560, y: 80 }, config: {} },
    ],
    edges: [],
  }
}

/** Read whatever the server holds as a graph, keeping what can be kept. */
export function asGraph(raw: unknown): WorkflowGraph | null {
  if (!raw || typeof raw !== 'object') return null
  const g = raw as { schema?: unknown; blocks?: unknown; edges?: unknown }
  if (g.schema !== 1 || !Array.isArray(g.blocks) || !Array.isArray(g.edges)) return null
  const blocks: WorkflowBlock[] = []
  g.blocks.forEach((item, i) => {
    if (!item || typeof item !== 'object') return
    const b = item as Partial<WorkflowBlock>
    if (typeof b.key !== 'string') return
    const pos = b.position
    blocks.push({
      key: b.key,
      type: String(b.type),
      position:
        pos && typeof pos.x === 'number' && typeof pos.y === 'number'
          ? { x: pos.x, y: pos.y }
          : { x: (i % 4) * 280, y: Math.floor(i / 4) * 200 },
      config: b.config && typeof b.config === 'object' ? { ...b.config } : {},
    })
  })
  const edges: WorkflowEdge[] = []
  for (const item of g.edges) {
    const e = item as Partial<WorkflowEdge>
    if (e?.from?.block && e.from.port && e?.to?.block && e.to.port) {
      edges.push({ from: { ...e.from }, to: { ...e.to } })
    }
  }
  return { schema: 1, blocks, edges }
}

/** Whether two graphs do the same thing: where the blocks sit on the canvas does not count. */
export function sameLogic(a: WorkflowGraph | null, b: WorkflowGraph | null): boolean {
  const strip = (g: WorkflowGraph | null) =>
    g ? JSON.stringify({ blocks: g.blocks.map(({ key, type, config }) => ({ key, type, config })), edges: g.edges }) : ''
  return strip(a) === strip(b)
}

/** The draft on the canvas: the graph, how many edits the person has made to it, and whether
 *  any of them is not saved yet. */
export interface DraftState {
  graph: WorkflowGraph
  revision: number
  dirty: boolean
}

/** What the canvas holds once a save (or a turn-on) comes back. The canvas stays usable while the
 *  request is out, so the person may have edited since it was sent: then their graph stays on
 *  screen, still marked unsaved, and the server's copy of the older one is not let in over it.
 *  Only when no edit was made meanwhile does the saved copy replace it.
 *
 *  Edits are counted, not compared by object: a save puts a fresh copy of the same graph on the
 *  canvas, and "Turn on" saves first and then comes back a second time (review of PR #331). */
export function afterSave(state: DraftState, sentRevision: number, saved: WorkflowGraph): DraftState {
  return state.revision === sentRevision ? { ...state, graph: saved, dirty: false } : { ...state, dirty: true }
}

/** Change a block's key, carrying its wires along. Null when the new key is not allowed. */
export function renameBlock(graph: WorkflowGraph, from: string, to: string): WorkflowGraph | null {
  if (from === to) return graph
  if (!KEY_PATTERN.test(to) || graph.blocks.some((b) => b.key === to)) return null
  const move = (end: WorkflowEnd) => (end.block === from ? { ...end, block: to } : end)
  return {
    ...graph,
    blocks: graph.blocks.map((b) => (b.key === from ? { ...b, key: to } : b)),
    edges: graph.edges.map((e) => ({ from: move(e.from), to: move(e.to) })),
  }
}

/** Drop the wires whose ports a block no longer has, after its configuration changed. A prompt
 *  that loses `{{text}}` loses the wire into `text`, rather than leaving one into nothing. */
export function pruneWires(graph: WorkflowGraph): WorkflowGraph {
  const ins = new Map(graph.blocks.map((b) => [b.key, new Map(inPorts(b).map((p) => [p.name, p.accepts]))]))
  const outs = new Map(graph.blocks.map((b) => [b.key, new Map(outPorts(b).map((p) => [p.name, p.type]))]))
  const edges = graph.edges.filter((e) => {
    const source = outs.get(e.from.block)?.get(e.from.port)
    const accepts = ins.get(e.to.block)?.get(e.to.port)
    return source && accepts && canFlow(source, accepts)
  })
  return edges.length === graph.edges.length ? graph : { ...graph, edges }
}
