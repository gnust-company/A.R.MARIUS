// The runs of one automation, newest first (spec 006 T019, FR-070).
//
// A row says what a person scans for: how it ended, what started it, when, and the opening of its
// result. Choosing a row opens it beside the list on a wide screen and in place of it on a phone.

import { useTranslation } from 'react-i18next'
import { CalendarClock, Hand, Loader2, RotateCcw, Webhook, Plug } from 'lucide-react'

import StatusChip from '@/components/StatusChip'
import type { AutomationRunDTO, AutomationRunSource } from '@/lib/api'
import { cn } from '@/lib/utils'

import { useWhen } from './useWhen'

const SOURCE_ICON: Record<AutomationRunSource, typeof CalendarClock> = {
  schedule: CalendarClock,
  webhook: Webhook,
  manual: Hand,
  replay: RotateCcw,
  api: Plug,
}

export default function RunList({
  runs,
  chosen,
  onChoose,
  timeZone,
  loading,
  hasMore,
  onMore,
}: {
  runs: AutomationRunDTO[]
  chosen: string | null
  onChoose: (runId: string) => void
  timeZone?: string
  loading: boolean
  hasMore: boolean
  onMore: () => void
}) {
  const { t } = useTranslation()
  const when = useWhen(timeZone)

  if (loading && runs.length === 0) {
    return (
      <p className="flex items-center gap-2 px-4 py-6 font-body text-body-sm text-ink-muted">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t('automation.runs.loading')}
      </p>
    )
  }
  if (runs.length === 0) {
    return <p className="px-4 py-6 font-body text-body-sm text-ink-muted">{t('automation.runs.empty')}</p>
  }

  return (
    <div className="flex flex-col">
      <ul className="divide-y divide-line" aria-label={t('automation.tabs.runs')}>
        {runs.map((run) => {
          const Icon = SOURCE_ICON[run.source] ?? Hand
          const on = run.id === chosen
          const reason = run.reason_code
            ? t(`automation.runReason.${run.reason_code}`, {
                defaultValue: run.reason_code,
                ...(run.reason_params ?? {}),
              })
            : null
          return (
            <li key={run.id}>
              <button
                type="button"
                data-testid="automation-run-row"
                data-status={run.status}
                aria-current={on ? 'true' : undefined}
                onClick={() => onChoose(run.id)}
                className={cn(
                  'flex w-full flex-col gap-1.5 px-4 py-3 text-left transition-colors',
                  on ? 'bg-sapphire-soft' : 'hover:bg-canvas-deep',
                )}
              >
                <span className="flex flex-wrap items-center gap-2">
                  <StatusChip status={run.status} label={t(`automation.runStatus.${run.status}`)} />
                  <span className="inline-flex items-center gap-1 font-body text-[12px] text-ink-light">
                    <Icon className="h-3.5 w-3.5" aria-hidden />
                    {t(`automation.source.${run.source}`)}
                  </span>
                  <span className="ml-auto font-body text-[12px] tabular-nums text-ink-muted">
                    {when(run.trigger_at ?? run.created_at)}
                  </span>
                </span>
                {(run.excerpt || reason) && (
                  <span className="line-clamp-2 break-words font-body text-[13px] text-ink">
                    {run.excerpt || reason}
                  </span>
                )}
              </button>
            </li>
          )
        })}
      </ul>
      {hasMore && (
        <button type="button" className="btn-text self-center py-3" disabled={loading} onClick={onMore}>
          {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />}
          {t('automation.runs.loadMore')}
        </button>
      )}
    </div>
  )
}
