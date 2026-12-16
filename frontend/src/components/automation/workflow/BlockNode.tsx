// One block on the Workflow canvas: its name and key, what it is set to do, and its ports.
//
// Input ports sit on the left edge and output ports on the right, each labelled with its name and
// the kind of value it carries, so a person can see before dragging why a wire will not join. A
// block wears the colour of what happened to it in the run being looked at; a block the server
// found fault with wears a red ring, whatever else it shows.

import { memo, useEffect } from 'react'
import { Handle, Position, useUpdateNodeInternals, type Node, type NodeProps } from '@xyflow/react'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Loader2 } from 'lucide-react'

import type { AutomationBlockStatus } from '@/lib/api'
import { inPorts, outPorts, type PortType, type WorkflowBlock } from '@/lib/workflowPorts'
import { cn } from '@/lib/utils'

import { BLOCK_ICON, blockSummary, needsPlace } from './blockMeta'

export interface BlockNodeData extends Record<string, unknown> {
  block: WorkflowBlock
  status?: AutomationBlockStatus
  selectedPort?: string
  /** How many loop iterations this block ran in, when more than one. */
  iterations?: number
  /** The server found something wrong with this block (or one of its wires). */
  faulty?: boolean
  /** A config warning hangs on it, e.g. a skill removed from the workspace. */
  warned?: boolean
  /** The canvas is being edited, so a missing place is worth flagging. */
  editing?: boolean
}

export type BlockNodeType = Node<BlockNodeData, 'block'>

const TYPE_TONE: Record<PortType, string> = {
  text: 'text-ink-muted',
  list: 'text-sapphire-strong',
  json: 'text-gold',
}

const STATUS_RING: Record<AutomationBlockStatus, string> = {
  running: 'border-gold shadow-[0_0_0_3px_oklch(var(--gold)/0.25)]',
  completed: 'border-success',
  failed: 'border-danger shadow-[0_0_0_3px_oklch(var(--danger)/0.2)]',
  not_reached: 'border-dashed border-line opacity-60',
}

function BlockNode({ id, data, selected }: NodeProps<BlockNodeType>) {
  const { t } = useTranslation()
  const { block, status, iterations, faulty, warned, editing } = data
  const Icon = BLOCK_ICON[block.type] ?? AlertTriangle
  const ins = inPorts(block)
  const outs = outPorts(block)
  // The canvas learns where each port sits only when a block changes size. A prompt that gains
  // `{{a}}` can add a port without the block growing, and a wire into that port would then not be
  // drawn at all: so say "measure again" whenever the ports themselves change.
  const updateInternals = useUpdateNodeInternals()
  const portSignature = `${ins.map((p) => p.name).join(',')}|${outs.map((p) => `${p.name}:${p.type}`).join(',')}`
  useEffect(() => {
    updateInternals(id)
  }, [id, portSignature, updateInternals])
  const summary = blockSummary(block, t)
  const unplaced = editing && needsPlace(block)
  const rows = Math.max(ins.length, outs.length)

  return (
    <div
      data-testid={`wf-block-${block.key}`}
      data-status={status ?? ''}
      data-faulty={faulty ? 'true' : undefined}
      className={cn(
        'w-[232px] rounded-lg border-2 bg-surface text-left shadow-sm transition-[border-color,box-shadow]',
        status ? STATUS_RING[status] : 'border-line',
        faulty && 'border-danger',
        selected && !faulty && 'border-sapphire shadow-[0_0_0_3px_oklch(var(--sapphire)/0.25)]',
        selected && faulty && 'shadow-[0_0_0_3px_oklch(var(--danger)/0.3)]',
      )}
    >
      <div className="flex items-center gap-2 border-b border-line-soft px-3 py-2">
        <Icon className="h-4 w-4 shrink-0 text-sapphire-strong" aria-hidden />
        <span className="min-w-0 flex-1">
          <span className="block truncate font-body text-[13px] font-semibold text-ink-strong">
            {t(`automation.workflow.blocks.${block.type}`, { defaultValue: block.type })}
          </span>
          <span className="block truncate font-mono text-[11px] text-ink-muted">{block.key}</span>
        </span>
        {status === 'running' && <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-gold" aria-hidden />}
        {(faulty || warned || unplaced) && (
          <AlertTriangle
            className={cn('h-3.5 w-3.5 shrink-0', faulty ? 'text-danger' : 'text-warning')}
            aria-label={t('automation.workflow.needsAttention')}
          />
        )}
        {iterations !== undefined && iterations > 1 && (
          <span className="shrink-0 rounded-sm border border-line px-1 font-mono text-[10px] text-ink-muted">
            ×{iterations}
          </span>
        )}
      </div>

      {summary && (
        <p className="line-clamp-2 break-words px-3 pt-1.5 font-body text-[12px] leading-snug text-ink-light">{summary}</p>
      )}
      {unplaced && (
        <p className="px-3 pt-1 font-body text-[11px] text-warning">{t('automation.workflow.summary.noPlace')}</p>
      )}

      <div className="flex flex-col gap-0.5 py-2">
        {Array.from({ length: rows }, (_, i) => {
          const inp = ins[i]
          const out = outs[i]
          return (
            <div key={i} className="relative flex h-6 items-center justify-between gap-2 px-3">
              {inp ? (
                <>
                  <Handle
                    type="target"
                    position={Position.Left}
                    id={`in:${inp.name}`}
                    className="wf-handle"
                    data-port-type={inp.accepts.join(' ')}
                  />
                  <span className="min-w-0 truncate font-mono text-[11px] text-ink">
                    {inp.name}
                    <span className={cn('ml-1', TYPE_TONE[inp.accepts[0]])}>
                      {inp.accepts.length === 3 ? '*' : t(`automation.workflow.portType.${inp.accepts[0]}`)}
                    </span>
                  </span>
                </>
              ) : (
                <span />
              )}
              {out && (
                <>
                  <span className={cn("min-w-0 truncate text-right font-mono text-[11px] text-ink", block.type === "router" && data.selectedPort === out.name && "rounded bg-sapphire-soft px-1 font-bold text-sapphire-strong")}>
                    <span className={cn('mr-1', TYPE_TONE[out.type])}>{t(`automation.workflow.portType.${out.type}`)}</span>
                    {out.name}
                  </span>
                  <Handle
                    type="source"
                    position={Position.Right}
                    id={`out:${out.name}`}
                    className="wf-handle"
                    data-port-type={out.type}
                  />
                </>
              )}
            </div>
          )
        })}
        {rows === 0 && <span className="px-3 font-body text-[11px] text-ink-muted">—</span>}
      </div>
    </div>
  )
}

export default memo(BlockNode)
