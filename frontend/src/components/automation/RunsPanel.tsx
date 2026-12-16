// The Runs tab of an automation (spec 006 T019): run it now, its history, one run opened.
//
// Kept live by the automation's own channel (Constitution IV): a run that moves is re-read, never
// polled. A viewer who loses sight of the automation — it was made private again — is told so and
// sent back to the list by the page.

import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Eye, EyeOff, Loader2, Play } from 'lucide-react'

import {
  getAutomationRun,
  listAutomationRuns,
  previewAutomationPrompt,
  runAutomation,
  type AutomationDTO,
  type AutomationRunDTO,
} from '@/lib/api'
import { errorText } from '@/lib/errors'
import { notifyLoadFailed } from '@/lib/notify'
import {
  AUTOMATION_ACCESS_REVOKED,
  AUTOMATION_BLOCK_CHANGED,
  AUTOMATION_RUN_CHANGED,
  subscribeAutomationEvents,
} from '@/lib/sse'
import { cn } from '@/lib/utils'

import RunList from './RunList'
import RunView from './RunView'

const PAGE = 30

export default function RunsPanel({
  automation,
  workspaceId,
  chosen,
  onChoose,
  personName,
  onRevoked,
}: {
  automation: AutomationDTO
  workspaceId?: string
  chosen: string | null
  onChoose: (runId: string | null) => void
  personName: (userId?: string | null) => string | null
  onRevoked: () => void
}) {
  const { t } = useTranslation()
  const [runs, setRuns] = useState<AutomationRunDTO[]>([])
  const [loading, setLoading] = useState(true)
  const [hasMore, setHasMore] = useState(false)
  const [opened, setOpened] = useState<AutomationRunDTO | null>(null)
  const [input, setInput] = useState('')
  const [starting, setStarting] = useState(false)
  const [runError, setRunError] = useState<string | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [previewing, setPreviewing] = useState(false)
  // Which run is open, for the channel's callback: it outlives renders, and re-subscribing on
  // every choice would replay the channel's backlog each time.
  const chosenRef = useRef(chosen)
  useEffect(() => {
    chosenRef.current = chosen
  }, [chosen])

  const automationId = automation.id
  const paused = automation.status !== 'active'
  const workflow = automation.kind === 'workflow'
  const neverEnabled = automation.status_reason_code === 'not_enabled_yet'

  const reload = useCallback(() => {
    listAutomationRuns(automationId, { limit: PAGE })
      .then((found) => {
        setRuns(found)
        setHasMore(found.length === PAGE)
      })
      .catch(notifyLoadFailed)
      .finally(() => setLoading(false))
  }, [automationId])

  const reloadOpened = useCallback((runId: string) => {
    getAutomationRun(runId)
      .then((found) => {
        if (chosenRef.current === runId) setOpened(found)
      })
      .catch(notifyLoadFailed)
  }, [])

  useEffect(() => {
    reload()
  }, [reload])

  useEffect(() => {
    if (!chosen) return
    reloadOpened(chosen)
  }, [chosen, reloadOpened])

  useEffect(
    () =>
      subscribeAutomationEvents(automationId, (event) => {
        if (event.type === AUTOMATION_RUN_CHANGED) {
          reload()
          const runId = String(event.data.automation_run_id ?? '')
          if (runId && runId === chosenRef.current) reloadOpened(runId)
        } else if (event.type === AUTOMATION_BLOCK_CHANGED) {
          // Only the open run's canvas cares which block moved; the list waits for the run to.
          const runId = String(event.data.automation_run_id ?? '')
          if (runId && runId === chosenRef.current) reloadOpened(runId)
        } else if (event.type === AUTOMATION_ACCESS_REVOKED && !automation.can_manage) {
          onRevoked()
        }
      }),
    [automationId, automation.can_manage, reload, reloadOpened, onRevoked],
  )

  function more() {
    const last = runs[runs.length - 1]
    if (!last?.created_at) return
    setLoading(true)
    listAutomationRuns(automationId, { before: last.created_at, limit: PAGE })
      .then((older) => {
        setRuns((had) => [...had, ...older])
        setHasMore(older.length === PAGE)
      })
      .catch(notifyLoadFailed)
      .finally(() => setLoading(false))
  }

  async function runNow() {
    setStarting(true)
    setRunError(null)
    try {
      const made = await runAutomation(automationId, input)
      setInput('')
      setRuns((had) => [made, ...had.filter((r) => r.id !== made.id)])
      onChoose(made.id)
    } catch (e) {
      setRunError(errorText(e, t))
    } finally {
      setStarting(false)
    }
  }

  async function togglePreview() {
    if (preview !== null) {
      setPreview(null)
      return
    }
    setPreviewing(true)
    try {
      setPreview((await previewAutomationPrompt(automationId)).prompt)
    } catch (e) {
      setRunError(errorText(e, t))
    } finally {
      setPreviewing(false)
    }
  }

  const shown = opened && opened.id === chosen ? opened : null

  return (
    <div className="flex flex-col gap-5">
      {automation.can_manage && automation.status !== 'archived' && (
        <section className="surface flex flex-col gap-3 px-4 py-4 sm:px-5" aria-label={t('automation.runs.runNow')}>
          <label htmlFor="automation-run-input" className="font-body text-[13px] font-medium text-ink">
            {t('automation.runs.inputLabel')}
          </label>
          <textarea
            id="automation-run-input"
            rows={2}
            className="field resize-y py-2 leading-relaxed"
            value={input}
            disabled={paused || starting}
            placeholder={t('automation.runs.inputPlaceholder')}
            onChange={(e) => setInput(e.target.value)}
          />
          <p className="font-body text-[12px] text-ink-muted">
            {neverEnabled
              ? t('automation.runs.notEnabledHint')
              : paused
                ? t('automation.runs.pausedHint')
                : workflow
                  ? t('automation.runs.inputHintWorkflow')
                  : t('automation.runs.inputHint')}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="btn btn-primary" disabled={paused || starting} onClick={() => void runNow()}>
              {starting ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Play className="h-4 w-4" aria-hidden />}
              {starting ? t('automation.runs.running') : t('automation.runs.runNow')}
            </button>
            {/* A Workflow has no single prompt to show: each Agent block builds its own. */}
            {!workflow && (
            <button type="button" className="btn btn-ghost" disabled={previewing} onClick={() => void togglePreview()}>
              {previewing ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              ) : preview !== null ? (
                <EyeOff className="h-4 w-4" aria-hidden />
              ) : (
                <Eye className="h-4 w-4" aria-hidden />
              )}
              {preview !== null ? t('automation.runs.hidePrompt') : t('automation.runs.showPrompt')}
            </button>
            )}
          </div>
          {runError && (
            <p className="flex items-start gap-1.5 rounded-md border border-danger/35 bg-danger/[0.08] px-3 py-2 font-body text-[12px] text-danger" role="alert">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
              {runError}
            </p>
          )}
          {preview !== null && (
            <div className="flex flex-col gap-1.5">
              <span className="font-body text-[12px] font-semibold text-ink-light">{t('automation.runs.promptTitle')}</span>
              <pre
                data-testid="automation-prompt-preview"
                className="max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-md border border-line bg-canvas-deep px-3 py-2 font-mono text-[12px] leading-relaxed text-ink"
              >
                {preview}
              </pre>
            </div>
          )}
        </section>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
        <section
          className={cn('surface min-w-0 overflow-hidden', chosen && 'hidden lg:block')}
          aria-label={t('automation.tabs.runs')}
        >
          <RunList
            runs={runs}
            chosen={chosen}
            onChoose={(runId) => onChoose(runId)}
            timeZone={automation.timezone}
            loading={loading}
            hasMore={hasMore}
            onMore={more}
          />
        </section>
        <section className={cn('min-w-0', !chosen && 'hidden lg:block')}>
          {shown ? (
            <div className="surface px-4 py-5 sm:px-6">
              <RunView
                run={shown}
                workflow={workflow}
                workspaceId={workspaceId}
                timeZone={automation.timezone}
                personName={personName}
                onBack={() => onChoose(null)}
                onChanged={(run) => {
                  setOpened(run)
                  reload()
                }}
              />
            </div>
          ) : chosen ? (
            <p className="flex items-center gap-2 px-4 py-6 font-body text-body-sm text-ink-muted">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t('automation.runs.loading')}
            </p>
          ) : (
            <p className="rounded-md border border-dashed border-line px-4 py-10 text-center font-body text-body-sm text-ink-muted">
              {t('automation.runs.choose')}
            </p>
          )}
        </section>
      </div>
    </div>
  )
}
