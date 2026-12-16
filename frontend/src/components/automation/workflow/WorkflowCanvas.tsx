// The Workflow canvas (spec 006 T036, T037), on `@xyflow/react`.
//
// The graph is the one thing held: blocks with their keys, positions and settings, and wires
// between named ports. The canvas is drawn from it every time and sends every change back as a
// new graph, so what is saved is exactly what is on screen. A wire that would join two ports of
// kinds that do not go together is refused while it is being dragged (`isValidWire`), the same
// rule the server applies when the draft is turned on.
//
// Must sit inside a `ReactFlowProvider`: the palette beside it needs the same viewport to drop
// blocks where they were let go.

import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from 'react'
import { useTranslation } from 'react-i18next'
import {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  ReactFlow,
  useNodesInitialized,
  useReactFlow,
  type AriaLabelConfig,
  type Connection,
  type Edge,
  type EdgeChange,
  type NodeChange,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'

import { useTheme } from '@/hooks/use-theme'
import type { AutomationBlockStatus } from '@/lib/api'
import { isValidWire, type WorkflowGraph } from '@/lib/workflowPorts'

import BlockNode, { type BlockNodeType } from './BlockNode'

export type CanvasSelection = { kind: 'block'; key: string } | { kind: 'edge'; index: number } | null

/** Dragged from the palette: the block type rides in the drag under this name. */
export const BLOCK_DRAG_TYPE = 'application/x-armarius-block'

const NODE_TYPES = { block: BlockNode }

const portOf = (handle?: string | null) => (handle ? handle.replace(/^(in|out):/, '') : null)

export default function WorkflowCanvas({
  graph,
  editable,
  onChange,
  onDropBlock,
  selection,
  onSelect,
  faultyBlocks,
  faultyEdges,
  warnedBlocks,
  statuses,
  focus,
  miniMap = false,
}: {
  graph: WorkflowGraph
  editable: boolean
  onChange?: (graph: WorkflowGraph) => void
  onDropBlock?: (type: string, position: { x: number; y: number }) => void
  selection: CanvasSelection
  onSelect: (selection: CanvasSelection) => void
  faultyBlocks?: Set<string>
  faultyEdges?: Set<number>
  warnedBlocks?: Set<string>
  statuses?: Map<string, { status?: AutomationBlockStatus; iterations: number; selectedPort?: string }>
  /** Bring this block or wire into view; a new nonce asks again for the same one. */
  focus?: { selection: CanvasSelection; nonce: number }
  /** A small map of the whole graph in the corner, for a graph larger than the view. */
  miniMap?: boolean
}) {
  const [theme] = useTheme()
  const { t } = useTranslation()
  const labels = useMemo<Partial<AriaLabelConfig>>(() => {
    const node = t(editable ? 'automation.workflow.canvas.editBlock' : 'automation.workflow.canvas.viewBlock')
    return {
      'controls.ariaLabel': t('automation.workflow.canvas.controls'),
      'controls.zoomIn.ariaLabel': t('automation.workflow.canvas.zoomIn'),
      'controls.zoomOut.ariaLabel': t('automation.workflow.canvas.zoomOut'),
      'controls.fitView.ariaLabel': t('automation.workflow.canvas.fit'),
      'minimap.ariaLabel': t('automation.workflow.canvas.map'),
      'handle.ariaLabel': t('automation.workflow.canvas.port'),
      'node.a11yDescription.default': node,
      'node.a11yDescription.keyboardDisabled': node,
      'node.a11yDescription.ariaLiveMessage': ({ x, y }) => t('automation.workflow.canvas.moved', { x, y }),
      'edge.a11yDescription.default': t(editable ? 'automation.workflow.canvas.editWire' : 'automation.workflow.canvas.viewWire'),
    }
  }, [editable, t])
  const flow = useReactFlow()
  // The canvas measures each block once it is drawn; a node handed over without its size is
  // drawn as not-yet-measured, so the sizes are kept here and handed back with every rebuild.
  const [measured, setMeasured] = useState<Record<string, { width: number; height: number }>>({})

  const nodes = useMemo<BlockNodeType[]>(
    () =>
      graph.blocks.map((block) => {
        const shown = statuses?.get(block.key)
        return {
          id: block.key,
          type: 'block',
          position: block.position ?? { x: 0, y: 0 },
          measured: measured[block.key],
          selected: selection?.kind === 'block' && selection.key === block.key,
          draggable: editable,
          connectable: editable,
          deletable: editable,
          data: {
            block,
            status: shown?.status,
            selectedPort: shown?.selectedPort,
            iterations: shown?.iterations,
            faulty: faultyBlocks?.has(block.key),
            warned: warnedBlocks?.has(block.key),
            editing: editable,
          },
        }
      }),
    [graph.blocks, statuses, measured, selection, editable, faultyBlocks, warnedBlocks],
  )

  const edges = useMemo<Edge[]>(
    () =>
      graph.edges.map((e, index) => {
        const faulty = faultyEdges?.has(index)
        const live = statuses?.get(e.to.block)?.status === 'running'
        return {
          id: `e${index}`,
          ariaLabel: t('automation.workflow.edgeAt', {
            from: `${e.from.block}.${e.from.port}`,
            to: `${e.to.block}.${e.to.port}`,
          }),
          source: e.from.block,
          sourceHandle: `out:${e.from.port}`,
          target: e.to.block,
          targetHandle: `in:${e.to.port}`,
          selected: selection?.kind === 'edge' && selection.index === index,
          deletable: editable,
          animated: live,
          className: faulty ? 'wf-edge-faulty' : undefined,
          data: { index },
        }
      }),
    [graph.edges, faultyEdges, statuses, selection, editable, t],
  )

  const onNodesChange = useCallback(
    (changes: NodeChange<BlockNodeType>[]) => {
      let next = graph
      let sizes: typeof measured | null = null
      const gone = new Set<string>()
      for (const change of changes) {
        if (change.type === 'dimensions' && change.dimensions) {
          sizes = { ...(sizes ?? measured), [change.id]: change.dimensions }
        } else if (change.type === 'position' && change.position && editable) {
          const { x, y } = change.position
          next = {
            ...next,
            blocks: next.blocks.map((b) => (b.key === change.id ? { ...b, position: { x: Math.round(x), y: Math.round(y) } } : b)),
          }
        } else if (change.type === 'remove' && editable) {
          gone.add(change.id)
        }
      }
      if (gone.size > 0) {
        next = {
          ...next,
          blocks: next.blocks.filter((b) => !gone.has(b.key)),
          edges: next.edges.filter((e) => !gone.has(e.from.block) && !gone.has(e.to.block)),
        }
        if (selection?.kind === 'block' && gone.has(selection.key)) onSelect(null)
      }
      if (sizes) setMeasured(sizes)
      if (next !== graph) onChange?.(next)
    },
    [graph, measured, editable, onChange, selection, onSelect],
  )

  const onEdgesChange = useCallback(
    (changes: EdgeChange[]) => {
      if (!editable) return
      const gone = new Set(
        changes.filter((c) => c.type === 'remove').map((c) => Number(c.id.slice(1))),
      )
      if (gone.size === 0) return
      onChange?.({ ...graph, edges: graph.edges.filter((_, i) => !gone.has(i)) })
      if (selection?.kind === 'edge') onSelect(null)
    },
    [graph, editable, onChange, selection, onSelect],
  )

  const wireOf = (c: Connection | Edge) => ({
    source: c.source,
    sourcePort: portOf(c.sourceHandle),
    target: c.target,
    targetPort: portOf(c.targetHandle),
  })

  const isValidConnection = useCallback((c: Connection | Edge) => isValidWire(graph, wireOf(c)), [graph])

  const onConnect = useCallback(
    (c: Connection) => {
      const wire = wireOf(c)
      if (!editable || !isValidWire(graph, wire)) return
      onChange?.({
        ...graph,
        edges: [
          ...graph.edges,
          { from: { block: wire.source!, port: wire.sourcePort! }, to: { block: wire.target!, port: wire.targetPort! } },
        ],
      })
    },
    [graph, editable, onChange],
  )

  const onDragOver = useCallback((e: DragEvent) => {
    if (!e.dataTransfer.types.includes(BLOCK_DRAG_TYPE)) return
    e.preventDefault()
    e.dataTransfer.dropEffect = 'copy'
  }, [])

  const onDrop = useCallback(
    (e: DragEvent) => {
      const type = e.dataTransfer.getData(BLOCK_DRAG_TYPE)
      if (!type || !editable) return
      e.preventDefault()
      const at = flow.screenToFlowPosition({ x: e.clientX, y: e.clientY })
      onDropBlock?.(type, { x: Math.round(at.x - 116), y: Math.round(at.y - 30) })
    },
    [flow, editable, onDropBlock],
  )

  // Fit every block in once all of them have been measured. The canvas's own `fitView` runs on
  // its first draw, before blocks handed over without a size have one, and then fits nothing.
  const initialized = useNodesInitialized()
  const fitted = useRef(false)
  useEffect(() => {
    if (!initialized || fitted.current) return
    fitted.current = true
    void flow.fitView({ padding: 0.2, maxZoom: 1 })
  }, [initialized, flow])

  // Bring what was asked for into view: a block, or both ends of a wire.
  useEffect(() => {
    const target = focus?.selection
    if (!target) return
    const ids =
      target.kind === 'block'
        ? [target.key]
        : [graph.edges[target.index]?.from.block, graph.edges[target.index]?.to.block].filter(Boolean)
    if (ids.length === 0) return
    void flow.fitView({ nodes: ids.map((id) => ({ id: id as string })), duration: 300, maxZoom: 1.1, padding: 0.4 })
    // Only a new request moves the view; editing the graph afterwards must not.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.nonce])

  return (
    <div className="wf-canvas h-full w-full" data-testid="workflow-canvas" onDragOver={onDragOver} onDrop={onDrop}>
      <ReactFlow<BlockNodeType>
        ariaLabelConfig={labels}
        nodes={nodes}
        edges={edges}
        nodeTypes={NODE_TYPES}
        colorMode={theme}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={onConnect}
        isValidConnection={isValidConnection}
        onNodeClick={(_, node) => onSelect({ kind: 'block', key: node.id })}
        onEdgeClick={(_, edge) => onSelect({ kind: 'edge', index: Number(edge.id.slice(1)) })}
        onPaneClick={() => onSelect(null)}
        nodesDraggable={editable}
        nodesConnectable={editable}
        elementsSelectable
        deleteKeyCode={editable ? ['Backspace', 'Delete'] : null}
        fitView
        fitViewOptions={{ padding: 0.25, maxZoom: 1 }}
        minZoom={0.25}
        maxZoom={1.75}
        // A canvas only to look at sits inside a page that scrolls: the wheel scrolls the page, and
        // the buttons in the corner (or a pinch) zoom.
        zoomOnScroll={editable}
        preventScrolling={editable}
      >
        <Background variant={BackgroundVariant.Dots} gap={18} size={1} />
        <Controls showInteractive={false} />
        {miniMap && <MiniMap pannable zoomable className="max-md:!hidden" nodeBorderRadius={6} />}
      </ReactFlow>
    </div>
  )
}
