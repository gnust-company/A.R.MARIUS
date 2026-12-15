// One run of an automation (spec 006 T019, FR-071, FR-073).
//
// What it says, in the order a person asks: how did it end and why, what is the result, what
// did the agent do. The result is the agent's last message, shown as Markdown with a copy button;
// the log is the same windowed log the full run page uses, fed by the same hook.

import { lazy, Suspense, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, ArrowLeft, Check, Copy, Download, ExternalLink, FileText, Loader2, Square } from 'lucide-react'

import StatusChip from '@/components/StatusChip'
import { StaticMarkdown } from '@/components/chat/ChatBubbles'
import { useRunTrace } from '@/hooks/use-run-trace'
import {
  cancelAutomationRun,
  downloadAutomationRunFile,
  type AutomationRunDTO,
  type AutomationRunFileDTO,
} from '@/lib/api'
import { errorText } from '@/lib/errors'
import { cn, wsHref } from '@/lib/utils'
import { VirtualLog } from '@/pages/RunTrace'

import { useWhen } from './useWhen'
import { useRunReason } from './workflow/useFaultText'
const WorkflowRunMap = lazy(() => import('./workflow/WorkflowRunMap'))

const LABEL = 'font-body text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-muted'

export default function RunView({
  run,
  workflow,
  workspaceId,
  timeZone,
  personName,
  onBack,
  onChanged,
}: {
  run: AutomationRunDTO
  /** A Workflow's run: its log lives on each Agent block, drawn on the graph it walked. */
  workflow: boolean
  workspaceId?: string
  timeZone?: string
  personName: (userId?: string | null) => string | null
  onBack: () => void
  onChanged: (run: AutomationRunDTO) => void
}) {
  const { t } = useTranslation()
  const when = useWhen(timeZone)
  const runReason = useRunReason()
  const [cancelling, setCancelling] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [fetching, setFetching] = useState<string | null>(null)
  const agentRunId = run.agent_run_ids[run.agent_run_ids.length - 1]
  const open = run.status === 'queued' || run.status === 'running'

  useEffect(() => {
    if (!copied) return
    const id = window.setTimeout(() => setCopied(false), 1600)
    return () => window.clearTimeout(id)
  }, [copied])

  async function cancel() {
    setCancelling(true)
    setError(null)
    try {
      onChanged(await cancelAutomationRun(run.id))
    } catch (e) {
      setError(errorText(e, t))
    } finally {
      setCancelling(false)
    }
  }

  // Fetched with the session's token and handed to the browser as a blob, then released at once.
  async function save(file: AutomationRunFileDTO) {
    setFetching(file.id)
    setError(null)
    try {
      const blob = await downloadAutomationRunFile(run.id, file.id)
      const href = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = href
      link.download = file.name
      link.click()
      URL.revokeObjectURL(href)
    } catch (e) {
      setError(errorText(e, t))
    } finally {
      setFetching(null)
    }
  }

  async function copy() {
    if (!run.output_text) return
    try {
      await navigator.clipboard.writeText(run.output_text)
      setCopied(true)
    } catch {
      // A browser that refuses the clipboard leaves the text on screen to select by hand.
    }
  }

  const reason = runReason(run.reason_code, run.reason_params)
  const startedBy = personName(run.started_by_user_id)
  const payload =
    run.input_payload && typeof run.input_payload === 'object'
      ? JSON.stringify(run.input_payload, null, 2)
      : null

  return (
    <article className="flex min-w-0 flex-col gap-5" data-testid="automation-run-view" data-status={run.status}>
      <button type="button" className="btn-text self-start lg:hidden" onClick={onBack}>
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
        {t('automation.runs.back')}
      </button>

      <header className="flex flex-wrap items-start gap-3">
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <span className="flex flex-wrap items-center gap-2">
            <StatusChip status={run.status} label={t(`automation.runStatus.${run.status}`)} size="md" />
            <span className="font-body text-[13px] text-ink-light">{t(`automation.source.${run.source}`)}</span>
          </span>
          {reason && (
            <p
              className={cn(
                'flex items-start gap-1.5 font-body text-body-sm',
                run.status === 'failed' ? 'text-danger' : 'text-ink-light',
              )}
            >
              {run.status === 'failed' && <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />}
              {reason}
            </p>
          )}
        </div>
        {open && run.can_manage && (
          <button type="button" className="btn btn-ghost" disabled={cancelling} onClick={() => void cancel()}>
            {cancelling ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Square className="h-4 w-4" aria-hidden />}
            {cancelling ? t('automation.runs.cancelling') : t('automation.runs.cancel')}
          </button>
        )}
      </header>

      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        <div>
          <dt className={LABEL}>{t('automation.runs.trigger')}</dt>
          <dd className="font-body text-[13px] tabular-nums text-ink">{when(run.trigger_at ?? run.created_at, 'medium')}</dd>
        </div>
        <div>
          <dt className={LABEL}>{t('automation.runs.started')}</dt>
          <dd className="font-body text-[13px] tabular-nums text-ink">{when(run.started_at, 'medium') || '—'}</dd>
        </div>
        <div>
          <dt className={LABEL}>{t('automation.runs.finished')}</dt>
          <dd className="font-body text-[13px] tabular-nums text-ink">{when(run.finished_at, 'medium') || '—'}</dd>
        </div>
        {startedBy && (
          <div>
            <dt className={LABEL}>{t('automation.runs.startedBy')}</dt>
            <dd className="font-body text-[13px] text-ink">{startedBy}</dd>
          </div>
        )}
      </dl>

      {run.input_text && (
        <section className="flex flex-col gap-1.5">
          <h3 className={LABEL}>{t('automation.runs.input')}</h3>
          <p className="whitespace-pre-wrap break-words rounded-md border border-line bg-canvas-deep px-3 py-2 font-body text-[13px] text-ink">
            {run.input_text}
          </p>
        </section>
      )}

      {payload && (
        <details className="group rounded-md border border-line">
          <summary className="cursor-pointer px-3 py-2 font-body text-[13px] text-ink-light">{t('automation.runs.payload')}</summary>
          <pre className="max-h-72 overflow-auto border-t border-line bg-canvas-deep px-3 py-2 font-mono text-[12px] text-ink">
            {payload}
          </pre>
        </details>
      )}

      <section className="flex flex-col gap-2" aria-label={t('automation.runs.result')}>
        <div className="flex items-center gap-2">
          <h3 className="font-display text-[17px] font-normal text-ink-strong">{t('automation.runs.result')}</h3>
          {run.output_text && (
            <button type="button" className="btn-text ml-auto" onClick={() => void copy()}>
              {copied ? <Check className="h-3.5 w-3.5" aria-hidden /> : <Copy className="h-3.5 w-3.5" aria-hidden />}
              {copied ? t('automation.runs.copied') : t('automation.runs.copy')}
            </button>
          )}
        </div>
        {run.output_text ? (
          <div className="rounded-md border border-line bg-field px-4 py-3" data-testid="automation-run-result">
            <StaticMarkdown text={run.output_text} />
          </div>
        ) : (
          <p className="font-body text-body-sm text-ink-muted">
            {open ? t('automation.runs.resultPending') : run.status === 'completed' ? t('automation.runs.resultEmpty') : '—'}
          </p>
        )}
      </section>

      {run.files.length > 0 && (
        <section className="flex flex-col gap-2" aria-label={t('automation.runs.files')}>
          <h3 className="font-display text-[17px] font-normal text-ink-strong">
            {t('automation.runs.files')} <span className="font-body text-[13px] text-ink-muted">({run.files.length})</span>
          </h3>
          <ul className="divide-y divide-line rounded-md border border-line" data-testid="automation-run-files">
            {run.files.map((file) => (
              <li key={file.id} className="flex items-center gap-3 px-3 py-2">
                <FileText className="h-4 w-4 shrink-0 text-ink-muted" aria-hidden />
                <span className="min-w-0 flex-1 truncate font-body text-[13px] text-ink">{file.name}</span>
                <span className="shrink-0 font-body text-[12px] tabular-nums text-ink-muted">{sizeOf(file.byte_size)}</span>
                <button
                  type="button"
                  className="btn-text shrink-0"
                  disabled={fetching === file.id}
                  onClick={() => void save(file)}
                >
                  {fetching === file.id ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
                  ) : (
                    <Download className="h-3.5 w-3.5" aria-hidden />
                  )}
                  {t('automation.runs.download')}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {error && (
        <p className="flex items-start gap-1.5 rounded-md border border-danger/35 bg-danger/[0.08] px-3 py-2 font-body text-[12px] text-danger" role="alert">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          {error}
        </p>
      )}

      {workflow && run.graph && (
        <Suspense fallback={<Loader2 className="animate-spin" />}>
        <WorkflowRunMap
          run={run}
          workspaceId={workspaceId}
          renderLog={(runId) => <RunLog runId={runId} timeZone={timeZone} />}
        />
        </Suspense>
      )}

      {!workflow && (
      <section className="flex flex-col gap-2" aria-label={t('automation.runs.log')}>
        <div className="flex items-center gap-2">
          <h3 className="font-display text-[17px] font-normal text-ink-strong">{t('automation.runs.log')}</h3>
          {agentRunId && workspaceId && (
            <Link to={wsHref(workspaceId, `/runs/${agentRunId}`)} className="btn-text ml-auto">
              <ExternalLink className="h-3.5 w-3.5" aria-hidden />
              {t('automation.runs.openFullLog')}
            </Link>
          )}
        </div>
        {agentRunId ? (
          <RunLog runId={agentRunId} timeZone={timeZone} />
        ) : (
          <p className="font-body text-body-sm text-ink-muted">
            {run.status === 'queued' ? t('automation.runs.waitingSlot') : t('automation.runs.noLog')}
          </p>
        )}
      </section>
      )}
    </article>
  )
}

function RunLog({ runId, timeZone }: { runId: string; timeZone?: string }) {
  const { t } = useTranslation()
  const trace = useRunTrace(runId)
  if (trace.loading && trace.events.length === 0) {
    return (
      <p className="flex items-center gap-2 font-body text-body-sm text-ink-muted">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t('automation.runs.loading')}
      </p>
    )
  }
  if (trace.error) {
    return <p className="font-body text-body-sm text-danger">{trace.error}</p>
  }
  if (trace.events.length === 0) {
    return <p className="font-body text-body-sm text-ink-muted">{t('automation.runs.waitingSlot')}</p>
  }
  return (
    <div className="surface overflow-hidden">
      <VirtualLog runId={runId} events={trace.events} timeZone={timeZone} />
    </div>
  )
}

/** A byte count in the unit a person reads it in. */
function sizeOf(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
