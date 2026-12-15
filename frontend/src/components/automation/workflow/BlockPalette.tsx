// The nine kinds of block (contracts/workflow-blocks.md), to drag onto the canvas or add with a
// click. A click puts the block in the free spot nearest the middle of what the canvas shows, so a
// phone or a keyboard can build a workflow too. One row above the canvas, not a column beside it:
// the canvas needs the width more than the palette does.

import { useTranslation } from 'react-i18next'

import { BLOCK_TYPES } from '@/lib/workflowPorts'
import { cn } from '@/lib/utils'

import { BLOCK_ICON } from './blockMeta'
import { BLOCK_DRAG_TYPE } from './WorkflowCanvas'

export default function BlockPalette({
  onAdd,
  disabled,
}: {
  onAdd: (type: string) => void
  disabled?: boolean
}) {
  const { t } = useTranslation()
  return (
    <section aria-label={t('automation.workflow.palette')} className="flex min-w-0 items-center gap-2">
      <span className="hidden shrink-0 font-body text-[12px] text-ink-muted md:inline">{t('automation.workflow.paletteHint')}</span>
      <ul className="no-scrollbar flex min-w-0 gap-1.5 overflow-x-auto pb-1 md:flex-wrap md:overflow-visible md:pb-0">
        {BLOCK_TYPES.map((type) => {
          const Icon = BLOCK_ICON[type]
          return (
            <li key={type} className="shrink-0">
              <button
                type="button"
                draggable={!disabled}
                disabled={disabled}
                data-testid={`wf-palette-${type}`}
                title={t(`automation.workflow.blockHints.${type}`)}
                onDragStart={(e) => {
                  e.dataTransfer.setData(BLOCK_DRAG_TYPE, type)
                  e.dataTransfer.effectAllowed = 'copy'
                }}
                onClick={() => onAdd(type)}
                className={cn(
                  'flex min-h-[34px] items-center gap-1.5 rounded-md border border-line bg-surface px-2.5 py-1 text-left transition-colors',
                  disabled ? 'cursor-not-allowed opacity-60' : 'cursor-grab hover:border-sapphire hover:bg-sapphire-soft active:cursor-grabbing',
                )}
              >
                <Icon className="h-4 w-4 shrink-0 text-sapphire-strong" aria-hidden />
                <span className="whitespace-nowrap font-body text-[13px] font-medium text-ink-strong">
                  {t(`automation.workflow.blocks.${type}`)}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
