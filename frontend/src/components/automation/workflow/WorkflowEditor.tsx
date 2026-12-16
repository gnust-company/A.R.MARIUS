// The Canvas tab of a Workflow (spec 006 T036, FR-030–FR-036).
//
// Save the draft at any time, right or wrong; turn it on only when the server finds nothing wrong
// with it. What it found wrong is listed above the canvas, each line naming its block or wire, and
// a click on a line brings that block or wire into view and chooses it. The draft the canvas edits
// belongs to the page, so leaving for another tab and coming back keeps what was not yet saved.

import { useMemo, useState, type ReactNode } from 'react'
import { ReactFlowProvider, useReactFlow } from '@xyflow/react'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Check, ChevronDown, Loader2, Lock, Power, Save, X } from 'lucide-react'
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
  isReservedRoute,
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
  /** The page's thin bar, with this tab's buttons put on its right. */
  renderBar: (actions: ReactNode) => ReactNode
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
  renderBar,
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
  renderBar: (actions: ReactNode) => ReactNode
  onGraph: (graph: WorkflowGraph) => void
  onSaved: (automation: AutomationDTO, sentRevision: number) => void
  offer: RuntimeOffer
  machines: RuntimeOffer['machines']
  skills: Skill[]
}) {
  const { t } = useTranslation()
  const flow = useReactFlow()
  const faultText = useFaultText()
  const editable = automation.can_manage && automation.status !== 'archived'
  const [selection, setSelection] = useState<CanvasSelection>(null)
  const [focus, setFocus] = useState<{ selection: CanvasSelection; nonce: number }>()
  const [busy, setBusy] = useState<'save' | 'enable' | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  // What the last turn-on was refused for; the saved draft's own faults otherwise.
  const [refused, setRefused] = useState<WorkflowError[] | null>(null)
  const [errorsOpen, setErrorsOpen] = useState(false)
  // An empty saved draft is faulty only for having nothing in it; what the canvas offers to start
  // from is not saved yet, so those faults would describe a graph nobody is looking at.
  const savedEmpty = (asGraph(automation.draft_graph)?.blocks.length ?? 0) === 0
  const errors = useMemo(
    () => refused ?? (savedEmpty ? [] : automation.draft_errors ?? []),
    [refused, savedEmpty, automation.draft_errors],
  )

  const live = useMemo(() => asGraph(automation.live_graph), [automation.live_graph])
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

  function add(choice: string, position?: { x: number; y: number }) {
    if (!editable) return
    if (graph.blocks.length >= MAX_BLOCKS) {
      toast.error(t('automation.workflowCheck.too_many_blocks', { most: MAX_BLOCKS }))
      return
    }
    const type = choice === 'structured' ? 'agent' : choice
    const config = defaultConfig(type as BlockType)
    if (choice === 'structured') Object.assign(config, { output_mode: 'json', fields: [{ name: 'title', type: 'text' }] })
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
    change({ ...graph, blocks: [...graph.blocks, { key, type, position: at, config }] })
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

  const reservedRoute = graph.blocks.some(b =>
    b.type === 'router' && Array.isArray(b.config.routes) && b.config.routes.some(r => isReservedRoute(r?.name)),
  )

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
        setErrorsOpen(true)
        setProblem(null)
      } else {
        setProblem(errorText(e, t))
      }
    } finally {
      setBusy(null)
    }
  }

  const actions = editable ? (
    <>
      {dirty && (
        <span className="rounded-sm border border-warning/40 px-1.5 py-0.5 font-body text-[12px] text-warning" data-testid="wf-unsaved">
          {t('automation.workflow.unsaved')}
        </span>
      )}
      {draftNotLive && (
        <span className="rounded-sm border border-line-strong px-1.5 py-0.5 font-body text-[12px] text-ink-light" data-testid="wf-draft-not-live">
          {t('automation.workflow.draftNotLive')}
        </span>
      )}
      {!dirty && !draftNotLive && live !== null && (
        <span className="hidden items-center gap-1 font-body text-[12px] text-success lg:flex">
          <Check className="h-3.5 w-3.5" aria-hidden />
          {t('automation.workflow.liveIsDraft', { version: automation.graph_version })}
        </span>
      )}
      <button type="button" className="btn btn-ghost h-9 min-h-0 px-3" disabled={busy !== null} onClick={() => void save()} data-testid="wf-save">
        {busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Save className="h-4 w-4" aria-hidden />}
        <span className="hidden sm:inline">{busy === 'save' ? t('automation.form.saving') : t('automation.workflow.saveDraft')}</span>
      </button>
      <button type="button" className="btn btn-primary h-9 min-h-0 px-3"
        disabled={busy !== null || automation.status_reason_code === 'creator_left' || reservedRoute}
        title={reservedRoute ? t('automation.workflow.inspector.llm.reservedRoute') : undefined}
        onClick={() => void enable()} data-testid="wf-enable">
        {busy === 'enable' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Power className="h-4 w-4" aria-hidden />}
        {busy === 'enable' ? t('automation.workflow.enabling') : t('automation.workflow.enable')}
      </button>
    </>
  ) : (
    <span className="flex items-center gap-1.5 font-body text-[13px] text-ink-light">
      <Lock className="h-4 w-4" aria-hidden />
      {t('automation.workflow.readOnly')}
    </span>
  )

  const where = (e: WorkflowError) => {
    const edge = typeof e.edge === 'number' ? graph.edges[e.edge] : undefined
    if (edge) return t('automation.workflow.edgeAt', { from: `${edge.from.block}.${edge.from.port}`, to: `${edge.to.block}.${edge.to.port}` })
    return e.block ? t('automation.workflow.blockAt', { block: e.block }) : null
  }

  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="workflow-editor">
      {renderBar(actions)}

      <div className="relative min-h-0 flex-1 overflow-hidden">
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
          miniMap={!selection}
        />

        {editable && (
          <div className="absolute left-3 top-3 z-10">
            <BlockPalette onAdd={(type) => add(type)} disabled={busy !== null} />
          </div>
        )}

        {/* What blocks turning on, as one button over the canvas; open, a list that points. */}
        {(editable && errors.length > 0) || problem ? (
          <div className="absolute left-1/2 top-3 z-10 w-[min(560px,calc(100%-140px))] -translate-x-1/2 max-md:left-auto max-md:right-3 max-md:w-[calc(100%-80px)] max-md:translate-x-0">
            {problem && (
              <p className="mb-2 flex items-start gap-1.5 rounded-md border border-danger/35 bg-surface px-3 py-2 font-body text-[12px] text-danger shadow-md" role="alert">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
                {problem}
              </p>
            )}
            {editable && errors.length > 0 && (
              <section
                className="overflow-hidden rounded-lg border border-danger/40 bg-surface shadow-lg"
                aria-label={t('automation.workflow.errorsTitle', { count: errors.length })}
                data-testid="wf-errors"
              >
                <button
                  type="button"
                  className="flex w-full items-center gap-2 px-3 py-2 text-left font-body text-[13px] font-semibold text-danger"
                  aria-expanded={errorsOpen}
                  onClick={() => setErrorsOpen((v) => !v)}
                >
                  <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden />
                  <span className="min-w-0 flex-1 truncate">
                    {refused ? t('automation.workflow.refused', { count: errors.length }) : t('automation.workflow.errorsTitle', { count: errors.length })}
                    {dirty && <span className="font-normal text-ink-muted"> · {t('automation.workflow.errorsStale')}</span>}
                  </span>
                  <ChevronDown className={cn('h-4 w-4 shrink-0 transition-transform', errorsOpen && 'rotate-180')} aria-hidden />
                </button>
                {errorsOpen && (
                  <ul className="max-h-[40vh] overflow-y-auto border-t border-line-soft py-1">
                    {errors.map((e, i) => {
                      const at = where(e)
                      return (
                        <li key={i}>
                          <button
                            type="button"
                            disabled={!at}
                            onClick={() => point(e)}
                            data-testid="wf-error"
                            data-code={e.code}
                            className={cn(
                              'flex w-full flex-wrap items-baseline gap-x-2 px-3 py-1.5 text-left font-body text-[13px] text-ink',
                              at && 'hover:bg-danger/[0.08]',
                            )}
                          >
                            {at && <span className="font-mono text-[12px] text-danger">{at}</span>}
                            <span>{faultText(e)}</span>
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                )}
              </section>
            )}
          </div>
        ) : null}

        {/* A first look at an almost empty canvas: say how it works, once, out of the way. */}
        {editable && !selection && graph.blocks.length <= 2 && graph.edges.length === 0 && (
          <p className="pointer-events-none absolute bottom-4 left-1/2 z-10 w-max max-w-[calc(100%-32px)] -translate-x-1/2 rounded-full border border-line bg-surface/95 px-4 py-2 text-center font-body text-[13px] text-ink-light shadow-md">
            {t('automation.workflow.startHint')}
          </p>
        )}

        {selection && (
          <aside
            className="absolute bottom-3 right-3 top-3 z-20 flex w-[360px] flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-xl max-md:inset-x-2 max-md:top-auto max-md:h-[60%] max-md:w-auto"
            aria-label={t('automation.workflow.inspector.title')}
            data-testid="wf-panel"
          >
            <div className="flex items-center justify-end border-b border-line-soft px-2 py-1">
              <button
                type="button"
                className="grid h-8 w-8 place-items-center rounded-md text-ink-light hover:bg-surface-hover hover:text-ink-strong"
                aria-label={t('automation.workflow.inspector.close')}
                onClick={() => setSelection(null)}
              >
                <X className="h-4 w-4" aria-hidden />
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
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
            </div>
          </aside>
        )}
      </div>
    </div>
  )
}
