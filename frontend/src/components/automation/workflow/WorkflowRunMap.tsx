// A Workflow run drawn on its own graph (spec 006 T037, FR-071, FR-072).
//
// The graph is the one the run walked, kept with the run, not the one turned on since. Each block
// wears the colour of what happened to it; a click on a block shows what went in, what came out,
// why it failed, and for an Agent block the log of the agent run it sent. A block inside a loop ran
// once per item: a row of iteration buttons picks which one to look at. The page re-reads the run
// whenever a block changes, so a block at work turns green on its own.

import { useMemo, useState } from 'react'
import { ReactFlowProvider } from '@xyflow/react'
import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, ExternalLink } from 'lucide-react'

import StatusChip from '@/components/StatusChip'
import type { AutomationBlockResultDTO, AutomationBlockStatus, AutomationRunDTO } from '@/lib/api'
import { asGraph } from '@/lib/workflowPorts'
import { cn, wsHref } from '@/lib/utils'

import { blockStatus } from './blockMeta'
import { useRunReason } from './useFaultText'
import WorkflowCanvas, { type CanvasSelection } from './WorkflowCanvas'

const LABEL = 'font-body text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-muted'

const CHIP: Record<AutomationBlockStatus, string> = {
  running: 'running',
  completed: 'completed',
  failed: 'failed',
  not_reached: 'skipped',
}

export default function WorkflowRunMap({
  run,
  workspaceId,
  renderLog,
}: {
  run: AutomationRunDTO
  workspaceId?: string
  /** The log of one agent run, drawn the way the Basic run view draws it. */
  renderLog: (runId: string) => React.ReactNode
}) {
  const { t } = useTranslation()
  const reasonText = useRunReason()
  const graph = useMemo(() => asGraph(run.graph), [run.graph])
  const byBlock = useMemo(() => {
    const out = new Map<string, AutomationBlockResultDTO[]>()
    for (const r of run.blocks) {
      const list = out.get(r.block_key)
      if (list) list.push(r)
      else out.set(r.block_key, [r])
    }
    for (const list of out.values()) list.sort((a, b) => a.iteration - b.iteration)
    return out
  }, [run.blocks])
  // Open the block that failed, so the reason is one look away; else nothing until a click.
  const failedKey = run.blocks.find((b) => b.status === 'failed')?.block_key ?? null
  const [selection, setSelection] = useState<CanvasSelection>(failedKey ? { kind: 'block', key: failedKey } : null)
  const chosenKey = selection?.kind === 'block' ? selection.key : null
  const results = chosenKey ? byBlock.get(chosenKey) ?? [] : []
  // An iteration picked belongs to the block it was picked on; choosing another block forgets it.
  const [picked, setPicked] = useState<{ key: string; iteration: number } | null>(null)
  const iteration = picked && picked.key === chosenKey ? picked.iteration : null
  // The iteration to show: the one picked, else the one at work or failed, else the last.
  const shown =
    results.find((r) => r.iteration === iteration) ??
    results.find((r) => r.status === 'running' || r.status === 'failed') ??
    results[results.length - 1]

  const shownPort = Object.keys(shown?.output ?? {})[0]
  const statuses = useMemo(() => {
    const out = new Map<string, { status?: AutomationBlockStatus; iterations: number; selectedPort?: string }>()
    for (const [key, list] of byBlock) {
      out.set(key, {
        status: blockStatus(list),
        iterations: list.length,
        selectedPort: key === chosenKey ? shownPort : Object.keys(list[list.length - 1]?.output ?? {})[0],
      })
    }
    return out
  }, [byBlock, chosenKey, shownPort])

  if (!graph) return null

  return (
    <section className="flex flex-col gap-3" aria-label={t('automation.workflow.run.title')} data-testid="workflow-run-map">
      <h3 className="font-display text-[17px] font-normal text-ink-strong">{t('automation.workflow.run.title')}</h3>
      <div className="surface h-[380px] overflow-hidden">
        <ReactFlowProvider>
          <WorkflowCanvas graph={graph} editable={false} selection={selection} onSelect={setSelection} statuses={statuses} />
        </ReactFlowProvider>
      </div>

      {!chosenKey ? (
        <p className="font-body text-body-sm text-ink-muted">{t('automation.workflow.run.choose')}</p>
      ) : (
        <div className="flex flex-col gap-3 rounded-md border border-line px-3 py-3" data-testid="wf-run-block" data-block={chosenKey}>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-[13px] text-ink-strong">{chosenKey}</span>
            {shown && <StatusChip status={CHIP[shown.status]} label={t(`automation.workflow.run.status.${shown.status}`)} />}
          </div>

          {results.length > 1 && (
            <div className="flex flex-wrap items-center gap-1" role="radiogroup" aria-label={t('automation.workflow.run.iteration')}>
              <span className="mr-1 font-body text-[12px] text-ink-muted">{t('automation.workflow.run.iteration')}</span>
              {results.map((r) => (
                <button
                  key={r.iteration}
                  type="button"
                  role="radio"
                  aria-checked={shown?.iteration === r.iteration}
                  data-testid="wf-iteration"
                  onClick={() => chosenKey && setPicked({ key: chosenKey, iteration: r.iteration })}
                  className={cn(
                    'min-h-[28px] min-w-[32px] rounded-md border px-2 font-mono text-[12px] transition-colors',
                    shown?.iteration === r.iteration ? 'border-sapphire bg-sapphire-soft text-ink-strong' : 'border-line text-ink-light hover:border-sapphire',
                    r.status === 'failed' && 'border-danger text-danger',
                  )}
                >
                  {r.iteration + 1}
                </button>
              ))}
            </div>
          )}

          {!shown ? (
            <p className="font-body text-body-sm text-ink-muted">{t('automation.workflow.run.notYet')}</p>
          ) : (
            <>
              {shown.reason_code && (
                <p className={cn('flex items-start gap-1.5 font-body text-body-sm', shown.status === 'failed' ? 'text-danger' : 'text-ink-light')}>
                  {shown.status === 'failed' && <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />}
                  {reasonText(shown.reason_code, shown.reason_params)}
                </p>
              )}
              {graph.blocks.some(b => b.key === chosenKey && b.type === 'router') && shown.output && (
                <p>{t('automation.workflow.inspector.llm.selected')} · <strong>{Object.keys(shown.output)[0]}</strong></p>
              )}
              <Values label={t('automation.workflow.run.input')} values={shown.input} />
              <Values label={t('automation.workflow.run.output')} values={shown.output} />
              {shown.run_id && (
                <div className="flex flex-col gap-2">
                  <div className="flex items-center gap-2">
                    <span className={LABEL}>{t('automation.workflow.run.log')}</span>
                    {workspaceId && (
                      <Link to={wsHref(workspaceId, `/runs/${shown.run_id}`)} className="btn-text ml-auto">
                        <ExternalLink className="h-3.5 w-3.5" aria-hidden />
                        {t('automation.runs.openFullLog')}
                      </Link>
                    )}
                  </div>
                  {renderLog(shown.run_id)}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </section>
  )
}

/** The values on a block's ports, one per port: text as it is, anything else as JSON. */
function Values({ label, values }: { label: string; values?: Record<string, unknown> | null }) {
  const { t } = useTranslation()
  if (!values) return null
  const cut = Array.isArray(values._truncated) ? (values._truncated as string[]) : []
  const ports = Object.entries(values).filter(([k]) => k !== '_truncated')
  if (ports.length === 0) return null
  return (
    <div className="flex flex-col gap-1.5">
      <span className={LABEL}>{label}</span>
      {ports.map(([port, value]) => (
        <div key={port} className="flex flex-col gap-0.5">
          <span className="font-mono text-[11px] text-ink-muted">
            {port}
            {cut.includes(port) && <span className="ml-2 font-body text-warning">{t('automation.workflow.run.truncated')}</span>}
          </span>
          <pre className="max-h-60 overflow-auto whitespace-pre-wrap break-words rounded-md border border-line bg-canvas-deep px-3 py-2 font-mono text-[12px] leading-relaxed text-ink">
            {typeof value === 'string' ? value || '""' : JSON.stringify(value, null, 2)}
          </pre>
        </div>
      ))}
    </div>
  )
}
