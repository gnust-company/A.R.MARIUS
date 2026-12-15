// The one thin bar a Workflow wears on every tab (spec 006 T036).
//
// A Workflow is built on its canvas, and the canvas wants the height: so instead of a back link,
// an eyebrow, a title, a byline and a row of tabs stacked above it, there is one row — back, the
// name (edited where it stands), how it is doing, the tabs, and whatever the tab puts on the right.

import { useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import { ArrowLeft, History, Inbox, Loader2, Settings2, Workflow, type LucideIcon } from 'lucide-react'

import StatusChip from '@/components/StatusChip'
import type { AutomationDTO } from '@/lib/api'
import { cn, wsHref } from '@/lib/utils'

export type WorkflowTab = 'canvas' | 'runs' | 'deliveries' | 'settings'

const TAB_ICON: Record<WorkflowTab, LucideIcon> = {
  canvas: Workflow,
  runs: History,
  deliveries: Inbox,
  settings: Settings2,
}

export default function WorkflowBar({
  automation,
  workspaceId,
  tab,
  onTab,
  onRename,
  actions,
}: {
  automation: AutomationDTO
  workspaceId?: string
  tab: WorkflowTab
  onTab: (tab: WorkflowTab) => void
  /** Resolves once the new name is saved; rejects with something to say when it is not. */
  onRename: (name: string) => Promise<void>
  actions?: ReactNode
}) {
  const { t } = useTranslation()
  // What is being typed, while it is; otherwise the saved name, so a rename somebody else makes
  // (the page re-reads on the push) shows up on its own.
  const [typed, setTyped] = useState<string | null>(null)
  const [renaming, setRenaming] = useState(false)
  const name = typed ?? automation.name
  // Escape blurs the field, and the blur would save what Escape meant to throw away.
  const dropped = useRef(false)

  async function commit() {
    if (dropped.current) {
      dropped.current = false
      return setTyped(null)
    }
    const next = name.trim()
    if (!next || next === automation.name) return setTyped(null)
    setRenaming(true)
    try {
      await onRename(next)
    } catch {
      // The page has said why; the field goes back to the saved name.
    } finally {
      setTyped(null)
      setRenaming(false)
    }
  }

  const tabs: WorkflowTab[] = ['canvas', 'runs', ...(automation.trigger_mode === 'webhook' ? (['deliveries'] as const) : []), 'settings']
  const reason = automation.status_reason_code
    ? t(`automation.reason.${automation.status_reason_code}`, { defaultValue: '' })
    : ''

  return (
    <div
      className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-surface px-3 py-2 sm:px-4 lg:flex-nowrap"
      data-testid="workflow-bar"
    >
      <Link
        to={wsHref(workspaceId, '/automation')}
        className="grid h-9 w-9 shrink-0 place-items-center rounded-md text-ink-light hover:bg-surface-hover hover:text-ink-strong"
        aria-label={t('automation.detail.back')}
        title={t('automation.detail.back')}
      >
        <ArrowLeft className="h-4 w-4" aria-hidden />
      </Link>

      {/* On a phone the name gets the first row to itself; tabs and buttons take the second. */}
      <div className="flex min-w-0 items-center gap-2 max-sm:w-[calc(100%-48px)]">
        <input
          aria-label={t('automation.form.name')}
          className={cn(
            // As wide as the name, no wider: the bar stays one row and the canvas keeps the height.
            'min-w-[6ch] max-w-[min(360px,40vw)] truncate rounded-md border border-transparent bg-transparent px-2 py-1 font-display text-[18px] text-ink-strong [field-sizing:content] max-sm:flex-1',
            automation.can_manage && 'hover:border-line focus:border-sapphire focus:bg-field focus:outline-none',
          )}
          value={name}
          maxLength={120}
          readOnly={!automation.can_manage || automation.status === 'archived'}
          onChange={(e) => setTyped(e.target.value)}
          onBlur={() => void commit()}
          onKeyDown={(e) => {
            if (e.key === 'Enter') (e.target as HTMLInputElement).blur()
            if (e.key === 'Escape') {
              dropped.current = true
              ;(e.target as HTMLInputElement).blur()
            }
          }}
          data-testid="workflow-name"
        />
        {renaming && <Loader2 className="h-4 w-4 shrink-0 animate-spin text-ink-muted" aria-hidden />}
        <span className="flex shrink-0 items-center gap-1.5" title={reason || undefined}>
          <StatusChip status={automation.status} label={t(`automation.status.${automation.status}`)} />
          {reason && <span className="hidden font-body text-[12px] text-ink-muted xl:inline">{reason}</span>}
        </span>
      </div>

      <div role="tablist" aria-label={t('automation.tabs.label')} className="flex shrink-0 items-center gap-0.5 rounded-md bg-canvas-deep p-0.5">
        {tabs.map((id) => {
          const Icon = TAB_ICON[id]
          const on = tab === id
          return (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={on}
              data-tab={id}
              onClick={() => onTab(id)}
              title={t(`automation.tabs.${id}`)}
              className={cn(
                'inline-flex h-8 items-center gap-1.5 rounded px-2.5 font-body text-[13px] transition-colors',
                on ? 'bg-surface text-ink-strong shadow-sm' : 'text-ink-light hover:text-ink-strong',
              )}
            >
              <Icon className="h-4 w-4" aria-hidden />
              <span className="hidden md:inline">{t(`automation.tabs.${id}`)}</span>
            </button>
          )
        })}
      </div>

      {actions && <div className="ml-auto flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}
