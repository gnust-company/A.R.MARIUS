// The automations of a workspace (spec 006 FR-001): small jobs that run by themselves, outside
// any project. The list is what the server says this person may see (FR-060a) — a private
// automation of somebody else is not filtered out here, it never arrives.
//
// Re-read on `automation.changed` from the workspace channel (Constitution IV): the event says
// *something changed*, never what, so a private automation's name never rides on it.

import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Archive, Bot, CalendarClock, Loader2, Plus, Workflow } from 'lucide-react'

import EmptyState from '@/components/EmptyState'
import Modal from '@/components/Modal'
import PageTitle from '@/components/PageTitle'
import StatusChip from '@/components/StatusChip'
import { onWorkspaceEvent } from '@/hooks/use-workspace-events'
import { listAutomations, listMembers, type AutomationListItemDTO } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { notifyLoadFailed } from '@/lib/notify'
import { peopleIndex, whoDid, type PeopleIndex } from '@/lib/people'
import { cn, wsHref } from '@/lib/utils'
import { useAppStore } from '@/store/appStore'
import { AUTOMATION_CHANGED, useScheduleSummary } from '@/components/automation/scheduleText'

const GRID = 'md:grid-cols-[1.6fr_0.7fr_1.3fr_0.8fr_1.2fr_0.9fr]'

export default function Automations() {
  const { t, i18n } = useTranslation()
  const { workspaceId } = useParams()
  const navigate = useNavigate()
  const me = useAppStore((s) => s.currentUser?.id)
  const [archived, setArchived] = useState(false)
  const [rows, setRows] = useState<AutomationListItemDTO[] | null>(null)
  const [people, setPeople] = useState<PeopleIndex>(() => new Map())
  const [error, setError] = useState<string | null>(null)
  const [choosing, setChoosing] = useState(false)

  const load = useCallback(() => {
    if (!workspaceId) return
    Promise.all([listAutomations(workspaceId, { archived }), listMembers(workspaceId)])
      .then(([found, members]) => {
        setRows(found)
        setPeople(peopleIndex(members))
        setError(null)
      })
      .catch((e) => {
        notifyLoadFailed(e)
        setError(errorText(e, t))
      })
  }, [workspaceId, archived, t])

  useEffect(() => {
    load()
  }, [load])

  useEffect(
    () =>
      onWorkspaceEvent((event) => {
        if (event.type === AUTOMATION_CHANGED || event.type === 'member.changed') load()
      }),
    [load],
  )

  // A time is read in the zone it was set in: "07:30 on weekdays" beside a next run shown in the
  // browser's zone would be two different clocks on one row.
  const when = useCallback(
    (iso?: string | null, timeZone?: string) => {
      if (!iso) return ''
      const options: Intl.DateTimeFormatOptions = { dateStyle: 'short', timeStyle: 'short', timeZone }
      const locale = i18n.language.startsWith('vi') ? 'vi-VN' : 'en-GB'
      try {
        return new Date(iso).toLocaleString(locale, options)
      } catch {
        return new Date(iso).toLocaleString(locale, { dateStyle: 'short', timeStyle: 'short' })
      }
    },
    [i18n.language],
  )

  const createButton = (
    <button type="button" className="btn btn-primary" onClick={() => setChoosing(true)}>
      <Plus className="h-4 w-4" aria-hidden />
      {t('automation.create')}
    </button>
  )

  return (
    <div className="mx-auto flex w-full max-w-[1240px] flex-col gap-6 pb-10">
      <PageTitle
        eyebrow={t('automation.eyebrow')}
        title={archived ? t('automation.archivedTitle') : t('automation.title')}
        subtitle={t('automation.subtitle')}
        actions={
          <>
            <button type="button" className="btn-text shrink-0" onClick={() => {
              setRows(null)
              setArchived((v) => !v)
            }}>
              <Archive className="h-3.5 w-3.5" aria-hidden />
              {archived ? t('automation.showActive') : t('automation.showArchived')}
            </button>
            {!archived && createButton}
          </>
        }
      />

      {error && (
        <div
          className="flex items-start gap-2 rounded-md border border-danger/30 bg-danger-soft px-4 py-3 font-body text-body-sm text-danger"
          role="alert"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <span className="min-w-0">{error}</span>
        </div>
      )}

      {rows === null ? (
        <div className="flex items-center justify-center gap-2 py-12 font-body text-body-md text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t('automation.loading')}
        </div>
      ) : rows.length === 0 ? (
        archived ? (
          <p className="surface px-6 py-8 text-center font-body text-body-md text-ink-muted">
            {t('automation.archivedEmpty')}
          </p>
        ) : (
          <EmptyState
            icon={CalendarClock}
            title={t('automation.empty.title')}
            description={t('automation.empty.description')}
            action={createButton}
          />
        )
      ) : (
        <section className="surface overflow-hidden" aria-labelledby="automations-heading">
          <div className="flex items-center justify-between gap-3 px-4 py-4 sm:px-6">
            <h2 id="automations-heading" className="font-display text-[19px] font-normal text-ink-strong">
              {archived ? t('automation.archivedTitle') : t('automation.title')}
            </h2>
            <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-ink-muted">
              {t('automation.count', { count: rows.length })}
            </span>
          </div>
          <div className={cn('hidden border-t border-line px-6 py-2.5 md:grid md:gap-5', GRID)}>
            {(['name', 'kind', 'trigger', 'status', 'lastRun', 'creator'] as const).map((col) => (
              <span key={col} className="font-mono text-[10px] uppercase tracking-[0.14em] text-ink-muted">
                {t(`automation.cols.${col}`)}
              </span>
            ))}
          </div>
          <ul>
            {rows.map((row) => (
              <AutomationRow
                key={row.id}
                row={row}
                href={wsHref(workspaceId, `/automation/${row.id}`)}
                creator={whoDid(people, row.created_by, me, {
                  you: t('automation.you'),
                  departed: t('people.departed'),
                })}
                when={when}
              />
            ))}
          </ul>
        </section>
      )}

      <Modal
        isOpen={choosing}
        onClose={() => setChoosing(false)}
        eyebrow={t('automation.chooseKind.eyebrow')}
        title={t('automation.chooseKind.title')}
        maxWidth="max-w-xl"
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <KindCard
            icon={Bot}
            title={t('automation.kind.basic')}
            hint={t('automation.kind.basicHint')}
            onClick={() => {
              setChoosing(false)
              navigate(wsHref(workspaceId, '/automation/new'))
            }}
          />
          {/* Built in a later release (spec 006 US3). Shown, not hidden, so the person knows the
              second kind exists and is not left wondering why it is missing. */}
          <KindCard
            icon={Workflow}
            title={t('automation.kind.workflow')}
            hint={t('automation.kind.workflowHint')}
            badge={t('automation.kind.comingSoon')}
          />
        </div>
      </Modal>
    </div>
  )
}

function AutomationRow({
  row,
  href,
  creator,
  when,
}: {
  row: AutomationListItemDTO
  href: string
  creator: string
  when: (iso?: string | null, timeZone?: string) => string
}) {
  const { t } = useTranslation()
  const schedule = useScheduleSummary()
  const last = row.last_run
  return (
    <li className="border-t border-line">
      <Link
        to={href}
        className={cn(
          'grid grid-cols-1 gap-1.5 px-4 py-3.5 transition-colors hover:bg-surface-hover sm:px-6 md:items-center md:gap-5',
          GRID,
        )}
      >
        <span className="flex min-w-0 items-center gap-2.5">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-canvas-deep text-ink-muted">
            {row.kind === 'workflow' ? <Workflow className="h-4 w-4" aria-hidden /> : <Bot className="h-4 w-4" aria-hidden />}
          </span>
          <span className="line-clamp-2 break-words font-body text-body-md text-ink-strong">{row.name}</span>
        </span>
        <span className="font-body text-body-sm text-ink">{t(`automation.kind.${row.kind}`)}</span>
        <span className="min-w-0 font-body text-body-sm text-ink">
          {row.trigger_mode === 'schedule' ? (
            <>
              <span className="block break-words">{schedule(row.cron)}</span>
              {row.next_run_at && (
                <span className="block truncate text-[12px] text-ink-muted">
                  {t('automation.nextRun', { when: when(row.next_run_at, row.timezone) })}
                </span>
              )}
            </>
          ) : (
            t('automation.trigger.webhook')
          )}
        </span>
        <span className="flex flex-col items-start gap-0.5">
          <StatusChip status={row.status} label={t(`automation.status.${row.status}`)} />
          {row.status_reason_code && (
            <span className="text-[12px] text-ink-muted">
              {t(`automation.reason.${row.status_reason_code}`, { defaultValue: '' })}
            </span>
          )}
        </span>
        <span className="min-w-0 font-body text-body-sm text-ink-muted">
          {last ? (
            <>
              <span className="block truncate text-ink">{last.excerpt || when(last.finished_at || last.created_at)}</span>
            </>
          ) : (
            t('automation.lastRun.never')
          )}
        </span>
        <span className="truncate font-body text-body-sm text-ink-light">{creator}</span>
      </Link>
    </li>
  )
}

function KindCard({
  icon: Icon,
  title,
  hint,
  badge,
  onClick,
}: {
  icon: typeof Bot
  title: string
  hint: string
  badge?: string
  onClick?: () => void
}) {
  const disabled = !onClick
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={cn(
        'flex min-h-[150px] flex-col items-start gap-2 rounded-lg border p-4 text-left transition-colors',
        disabled
          ? 'cursor-not-allowed border-dashed border-line-strong bg-canvas-deep opacity-70'
          : 'border-line bg-surface hover:border-sapphire hover:bg-sapphire-soft',
      )}
    >
      <span className="flex w-full items-center justify-between gap-2">
        <Icon className="h-5 w-5 text-sapphire-strong" aria-hidden />
        {badge && (
          <span className="rounded-sm border border-line px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.1em] text-ink-muted">
            {badge}
          </span>
        )}
      </span>
      <strong className="font-display text-[20px] font-normal text-ink-strong">{title}</strong>
      <span className="font-body text-body-sm text-ink-light">{hint}</span>
    </button>
  )
}
