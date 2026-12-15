// The ten kinds of block (contracts/workflow-blocks.md), as a dock floating on the left of the
// canvas: drag one out, or click to put it in the free spot nearest the middle of the view, so a
// phone or a keyboard can build a workflow too. Icons only, to leave the canvas its room; the name
// and what the block does slide out beside the icon on hover or focus.

import { useTranslation } from 'react-i18next'

import { BLOCK_TYPES } from '@/lib/workflowPorts'
import { cn } from '@/lib/utils'

import { BLOCK_ICON } from './blockMeta'
import { BLOCK_DRAG_TYPE } from './WorkflowCanvas'

// Where the dock breaks into groups: what starts a run, what thinks, what shapes text, what ends it.
const GROUP_ENDS = new Set(['agent', 'join', 'datetime'])

export default function BlockPalette({
  onAdd,
  disabled,
}: {
  onAdd: (type: string) => void
  disabled?: boolean
}) {
  const { t } = useTranslation()
  return (
    <nav
      aria-label={t('automation.workflow.palette')}
      className="flex flex-col gap-0.5 rounded-lg border border-line bg-surface/95 p-1 shadow-lg backdrop-blur"
      data-testid="wf-dock"
    >
      {[...BLOCK_TYPES, 'structured'].map((type) => {
        const Icon = BLOCK_ICON[type]
        const name = t(`automation.workflow.blocks.${type}`)
        return (
          <div key={type} className={cn('group relative', GROUP_ENDS.has(type) && 'mb-1 border-b border-line-soft pb-1')}>
            <button
              type="button"
              draggable={!disabled}
              disabled={disabled}
              aria-label={name}
              data-testid={`wf-palette-${type}`}
              onDragStart={(e) => {
                e.dataTransfer.setData(BLOCK_DRAG_TYPE, type)
                e.dataTransfer.effectAllowed = 'copy'
              }}
              onClick={() => onAdd(type)}
              className={cn(
                'grid h-8 w-10 lg:h-10 place-items-center rounded-md text-sapphire-strong transition-colors',
                disabled ? 'cursor-not-allowed opacity-50' : 'cursor-grab hover:bg-sapphire-soft active:cursor-grabbing',
              )}
            >
              <Icon className="h-[18px] w-[18px]" aria-hidden />
            </button>
            {/* The label: beside the icon, never in the way of a drag. */}
            <span
              className="pointer-events-none absolute left-full top-1/2 z-20 ml-2 w-max max-w-[240px] -translate-y-1/2 rounded-md border border-line bg-surface-raised px-2.5 py-1.5 opacity-0 shadow-md transition-opacity group-hover:opacity-100 group-focus-within:opacity-100"
              role="tooltip"
            >
              <span className="block font-body text-[13px] font-semibold text-ink-strong">{name}</span>
              <span className="block font-body text-[11px] leading-snug text-ink-muted">
                {t(`automation.workflow.blockHints.${type}`)}
              </span>
            </span>
          </div>
        )
      })}
    </nav>
  )
}
