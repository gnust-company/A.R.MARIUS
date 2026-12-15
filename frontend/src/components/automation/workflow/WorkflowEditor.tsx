// The Canvas tab of a Workflow (spec 006 T036, FR-030–FR-036).
//
// Save the draft at any time, right or wrong; turn it on only when the server finds nothing wrong
// with it. What it found wrong is listed above the canvas, each line naming its block or wire, and
// a click on a line brings that block or wire into view and chooses it. The draft the canvas edits
// belongs to the page, so leaving for another tab and coming back keeps what was not yet saved.

import { useMemo, useState } from 'react'
import { ReactFlowProvider, useReactFlow } from '@xyflow/react'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Check, Loader2, Lock, Power, Save } from 'lucide-react'
import { toast } from 'sonner'

import type { RuntimeOffer } from '@/hooks/use-runtime-offer'
import { enableAutomation, saveWorkflowGraph, ApiError, type AutomationDTO } from '@/lib/api'
import { errorText } from '@/lib/errors'
import {
  MAX_BLOCKS,
  asGraph,
  defaultConfig,
  freeSpot,
  freshKey,
  pruneWires,
  renameBlock,
  sameLogic,
  type BlockType,
  type WorkflowError,
  type WorkflowGraph,
} from '@/lib/workflowPorts'
import type { Skill } from '@/store/appStore'
import { cn } from '@/lib/utils'

import BlockInspector from './BlockInspector'
import BlockPalette from './BlockPalette'
import WorkflowCanvas, { type CanvasSelection } from './WorkflowCanvas'
import { useFaultText } from './useFaultText'

export default function WorkflowEditor(props: {
  automation: AutomationDTO
  graph: WorkflowGraph
  dirty: boolean
  /** How many edits the person has made; a request carries it so the page can tell, when the
   *  answer comes back, whether anything was edited since. */
  revision: number
  onGraph: (graph: WorkflowGraph) => void
  onSaved: (automation: AutomationDTO, sentRevision: number) => void
  offer: RuntimeOffer
  machines: RuntimeOffer['machines']
  skills: Skill[]
}) {
  return (
    <ReactFlowProvider>
      <Editor {...props} />
    </ReactFlowProvider>
  )
}

function Editor({
  automation,
  graph,
  dirty,
  revision,
  onGraph,
  onSaved,
  offer,
  machines,
  skills,
}: {
  automation: AutomationDTO
  graph: WorkflowGraph
  dirty: boolean
  revision: number
  onGraph: (graph: WorkflowGraph) => void
  onSaved: (automation: AutomationDTO, sentRevision: number) => void
  offer: RuntimeOffer
  machines: RuntimeOffer['machines']
  skills: Skill[]
}) {
  const { t } = useTranslation()
  const flow = useReactFlow()
  const faultText = useFaultText()
  const editable = automation.can_manage
  const [selection, setSelection] = useState<CanvasSelection>(null)
  const [focus, setFocus] = useState<{ selection: CanvasSelection; nonce: number }>()
  const [busy, setBusy] = useState<'save' | 'enable' | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  // What the last turn-on was refused for; the saved draft's own faults otherwise.
  const [refused, setRefused] = useState<WorkflowError[] | null>(null)
  // An empty saved draft is faulty only for having nothing in it; what the canvas offers to start
  // from is not saved yet, so those faults would describe a graph nobody is looking at.
  const savedEmpty = (asGraph(automation.draft_graph)?.blocks.length ?? 0) === 0
  const errors = useMemo(
    () => refused ?? (savedEmpty ? [] : automation.draft_errors ?? []),
    [refused, savedEmpty, automation.draft_errors],
  )

  const live = useMemo(() => asGraph(automation.live_graph), [automation.live_graph])
  const neverEnabled = automation.status_reason_code === 'not_enabled_yet'
  const draftNotLive = live !== null && !sameLogic(graph, live)

  const faultyBlocks = useMemo(() => new Set(errors.map((e) => e.block).filter((b): b is string => Boolean(b))), [errors])
  const faultyEdges = useMemo(
    () => new Set(errors.map((e) => e.edge).filter((i): i is number => typeof i === 'number')),
    [errors],
  )
  const warnedBlocks = useMemo(
    () => new Set(automation.config_warnings.map((w) => w.params?.block).filter((b): b is string => Boolean(b))),
    [automation.config_warnings],
  )

  const faultsOf = (s: CanvasSelection) =>
    errors
      .filter((e) => (s?.kind === 'block' ? e.block === s.key && typeof e.edge !== 'number' : s?.kind === 'edge' && e.edge === s.index))
      .map((e) => faultText(e))

  function change(next: WorkflowGraph) {
    setRefused(null)
    onGraph(next)
  }

  function add(type: string, position?: { x: number; y: number }) {
    if (!editable) return
    if (graph.blocks.length >= MAX_BLOCKS) {
      toast.error(t('automation.workflowCheck.too_many_blocks', { most: MAX_BLOCKS }))
      return
    }
    const key = freshKey(graph, type)
    // A click puts it in the free spot nearest the middle of what the canvas shows.
    const at =
      position ??
      (() => {
        const box = document.querySelector('[data-testid="workflow-canvas"]')?.getBoundingClientRect()
        const centre = box
          ? flow.screenToFlowPosition({ x: box.left + box.width / 2, y: box.top + box.height / 2 })
          : { x: 0, y: 0 }
        return freeSpot(graph, { x: centre.x - 116, y: centre.y - 60 })
      })()
    change({ ...graph, blocks: [...graph.blocks, { key, type, position: at, config: defaultConfig(type as BlockType) }] })
    setSelection({ kind: 'block', key })
    // Keep every block in sight, the new one included, once it has been drawn.
    window.setTimeout(() => void flow.fitView({ duration: 250, padding: 0.2, maxZoom: 1 }), 50)
  }

  function setConfig(key: string, config: Record<string, unknown>) {
    change(pruneWires({ ...graph, blocks: graph.blocks.map((b) => (b.key === key ? { ...b, config } : b)) }))
  }

  function rename(from: string, to: string): boolean {
    const next = renameBlock(graph, from, to)
    if (!next) return false
    change(next)
    setSelection({ kind: 'block', key: to })
    return true
  }

  function remove(s: CanvasSelection) {
    if (!s) return
    if (s.kind === 'block') {
      change({
        ...graph,
        blocks: graph.blocks.filter((b) => b.key !== s.key),
        edges: graph.edges.filter((e) => e.from.block !== s.key && e.to.block !== s.key),
      })
    } else {
      change({ ...graph, edges: graph.edges.filter((_, i) => i !== s.index) })
    }
    setSelection(null)
  }

  function point(e: WorkflowError) {
    const target: CanvasSelection =
      typeof e.edge === 'number' ? { kind: 'edge', index: e.edge } : e.block ? { kind: 'block', key: e.block } : null
    if (!target) return
    setSelection(target)
    setFocus((f) => ({ selection: target, nonce: (f?.nonce ?? 0) + 1 }))
  }

  async function save(): Promise<AutomationDTO | null> {
    const sentRevision = revision
    setBusy('save')
    setProblem(null)
    try {
      const saved = await saveWorkflowGraph(automation.id, graph)
      setRefused(null)
      onSaved(saved, sentRevision)
      return saved
    } catch (e) {
      setProblem(errorText(e, t))
      return null
    } finally {
      setBusy(null)
    }
  }

  async function enable() {
    // The edit count when Turn on was pressed. Saving first does not count as an edit, so an
    // edit made at any point while either request is out still shows as one when this returns.
    const sentRevision = revision
    if (dirty && !(await save())) return
    setBusy('enable')
    setProblem(null)
    try {
      const on = await enableAutomation(automation.id)
      setRefused(null)
      onSaved(on, sentRevision)
      toast.success(t('automation.workflow.enabled'))
    } catch (e) {
      if (e instanceof ApiError && e.code === 'workflow_invalid' && Array.isArray(e.errors)) {
        setRefused(e.errors as WorkflowError[])
        setProblem(null)
      } else {
        setProblem(errorText(e, t))
      }
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="flex flex-col gap-3" data-testid="workflow-editor">
      <div className="flex flex-wrap items-center gap-2">
        {editable ? (
          <>
            <button type="button" className="btn btn-ghost" disabled={busy !== null} onClick={() => void save()} data-testid="wf-save">
              {busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Save className="h-4 w-4" aria-hidden />}
              {busy === 'save' ? t('automation.form.saving') : t('automation.workflow.saveDraft')}
            </button>
            <button type="button" className="btn btn-primary" disabled={busy !== null} onClick={() => void enable()} data-testid="wf-enable">
              {busy === 'enable' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Power className="h-4 w-4" aria-hidden />}
              {busy === 'enable' ? t('automation.workflow.enabling') : t('automation.workflow.enable')}
            </button>
          </>
        ) : (
          <span className="flex items-center gap-1.5 font-body text-[13px] text-ink-light">
            <Lock className="h-4 w-4" aria-hidden />
            {t('automation.workflow.readOnly')}
          </span>
        )}
        <span className="ml-auto flex flex-wrap items-center gap-2">
          {dirty && editable && (
            <span className="rounded-sm border border-warning/40 px-1.5 py-0.5 font-body text-[12px] text-warning" data-testid="wf-unsaved">
              {t('automation.workflow.unsaved')}
            </span>
          )}
          {draftNotLive && (
            <span className="rounded-sm border border-line-strong px-1.5 py-0.5 font-body text-[12px] text-ink-light" data-testid="wf-draft-not-live">
              {t('automation.workflow.draftNotLive')}
            </span>
          )}
          {!dirty && !draftNotLive && live !== null && editable && (
            <span className="flex items-center gap-1 font-body text-[12px] text-success">
              <Check className="h-3.5 w-3.5" aria-hidden />
              {t('automation.workflow.liveIsDraft', { version: automation.graph_version })}
            </span>
          )}
        </span>
      </div>

      {neverEnabled && editable && (
        <p className="rounded-md border border-line bg-canvas-deep px-3 py-2 font-body text-[13px] text-ink-light">
          {t('automation.workflow.neverEnabled')}
        </p>
      )}

      {problem && (
        <p className="flex items-start gap-1.5 rounded-md border border-danger/35 bg-danger/[0.08] px-3 py-2 font-body text-[12px] text-danger" role="alert">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          {problem}
        </p>
      )}

      {editable && errors.length > 0 && (
        <section
          className="rounded-md border border-danger/35 bg-danger/[0.06] px-3 py-2"
          aria-label={t('automation.workflow.errorsTitle', { count: errors.length })}
          data-testid="wf-errors"
        >
          <p className="flex items-center gap-1.5 font-body text-[13px] font-semibold text-danger">
            <AlertTriangle className="h-4 w-4" aria-hidden />
            {refused ? t('automation.workflow.refused', { count: errors.length }) : t('automation.workflow.errorsTitle', { count: errors.length })}
            {dirty && <span className="font-normal text-ink-muted">· {t('automation.workflow.errorsStale')}</span>}
          </p>
          <ul className="mt-1 flex flex-col">
            {errors.map((e, i) => {
              const where =
                typeof e.edge === 'number' && graph.edges[e.edge]
                  ? t('automation.workflow.edgeAt', {
                      from: `${graph.edges[e.edge].from.block}.${graph.edges[e.edge].from.port}`,
                      to: `${graph.edges[e.edge].to.block}.${graph.edges[e.edge].to.port}`,
                    })
                  : e.block
                    ? t('automation.workflow.blockAt', { block: e.block })
                    : null
              const clickable = Boolean(where)
              return (
                <li key={i}>
                  <button
                    type="button"
                    disabled={!clickable}
                    onClick={() => point(e)}
                    data-testid="wf-error"
                    data-code={e.code}
                    className={cn(
                      'flex w-full flex-wrap items-baseline gap-x-2 rounded px-1 py-1 text-left font-body text-[13px] text-ink',
                      clickable && 'hover:bg-danger/[0.08]',
                    )}
                  >
                    {where && <span className="font-mono text-[12px] text-danger">{where}</span>}
                    <span>{faultText(e)}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        </section>
      )}

      {editable && <BlockPalette onAdd={(type) => add(type)} disabled={busy !== null} />}

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="surface h-[62vh] min-h-[420px] overflow-hidden lg:h-[calc(100vh-260px)] lg:min-h-[520px]">
          <WorkflowCanvas
            graph={graph}
            editable={editable}
            onChange={change}
            onDropBlock={add}
            selection={selection}
            onSelect={setSelection}
            faultyBlocks={faultyBlocks}
            faultyEdges={faultyEdges}
            warnedBlocks={warnedBlocks}
            focus={focus}
          />
        </div>
        <aside
          className="surface min-h-[200px] overflow-y-auto px-4 py-4 lg:h-[calc(100vh-260px)] lg:min-h-[520px]"
          aria-label={t('automation.workflow.inspector.title')}
        >
          <BlockInspector
            graph={graph}
            selection={selection}
            editable={editable}
            offer={offer}
            machines={machines}
            skills={skills}
            faults={faultsOf(selection)}
            onConfig={setConfig}
            onRename={rename}
            onDelete={remove}
          />
        </aside>
      </div>
    </div>
  )
}
