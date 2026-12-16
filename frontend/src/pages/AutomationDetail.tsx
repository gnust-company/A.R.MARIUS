// One automation (spec 006): its settings, as its viewer may see them (FR-060a).
//
// The same form makes a new automation (`/automation/new`, `?kind=workflow` for a Workflow) and
// edits one. A Basic automation cannot exist without a place to run and a prompt, so there is no
// half-made one to open first; a Workflow is made with a name and built on its Canvas tab, where
// it stays paused until its graph is turned on. Managers edit; anybody else the creator opened it
// to reads it. Who may choose who sees it is its creator alone, not even an owner.

import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, ArrowLeft, Check, History, Inbox, Loader2, Lock, Settings2, Workflow } from 'lucide-react'
import { toast } from 'sonner'

import PageTitle from '@/components/PageTitle'
import RuntimeOptionFields from '@/components/RuntimeOptionFields'
import StatusChip from '@/components/StatusChip'
import RuntimePicker from '@/components/agent/RuntimePicker'
import ApiPanel from "@/components/automation/ApiPanel"
import DeliveryList from '@/components/automation/DeliveryList'
import RunsPanel from '@/components/automation/RunsPanel'
import WebhookPanel from '@/components/automation/WebhookPanel'
import { draftToFilters, filtersToDraft, type FilterDraft } from '@/components/automation/webhookFilters'
import ScheduleEditor from '@/components/automation/ScheduleEditor'
import WorkflowBar, { type WorkflowTab } from '@/components/automation/workflow/WorkflowBar'
import { AUTOMATION_CHANGED } from '@/components/automation/scheduleText'
import SkillChips from '@/components/skills/SkillChips'
import { onWorkspaceEvent } from '@/hooks/use-workspace-events'
import { useRuntimeOffer } from '@/hooks/use-runtime-offer'
import {
  changeAutomationState,
  createAutomation,
  getAutomation,
  listMembers,
  updateAutomation,
  type AutomationDTO,
  type AutomationKind,
  type AutomationTrigger,
  type AutomationVisibility,
} from '@/lib/api'
import { buildCron, DEFAULT_QUICK } from '@/lib/cron'
import { machineOf } from '@/lib/runtimeChoice'
import { errorText } from '@/lib/errors'
import { notifyLoadFailed } from '@/lib/notify'
import { peopleIndex, whoDid, type PeopleIndex } from '@/lib/people'
import { MACHINE_LINKED, WORKPLACES_REPORTED } from '@/lib/sse'
import { cn, wsHref } from '@/lib/utils'
import { afterSave, asGraph, startingGraph, type WorkflowGraph } from '@/lib/workflowPorts'
import { useAppStore } from '@/store/appStore'

const WorkflowEditor = lazy(() => import("@/components/automation/workflow/WorkflowEditor"))
const LABEL = 'mb-1.5 block font-body text-[13px] font-semibold text-ink'
const HINT = 'mt-1.5 font-body text-[12px] leading-relaxed text-ink-muted'

interface Draft {
  name: string
  placeId: string | null
  options: Record<string, string>
  skillIds: string[]
  prompt: string
  trigger: AutomationTrigger
  cron: string
  timezone: string
  visibility: AutomationVisibility
  eventFilters: FilterDraft[]
}

const EMPTY: Draft = {
  name: '',
  placeId: null,
  options: {},
  skillIds: [],
  prompt: '',
  trigger: 'schedule',
  cron: buildCron(DEFAULT_QUICK),
  timezone: 'Asia/Ho_Chi_Minh',
  visibility: 'private',
  eventFilters: [],
}

function draftOf(a: AutomationDTO): Draft {
  return {
    name: a.name,
    placeId: a.place_id ?? null,
    options: { ...a.options },
    skillIds: [...a.skill_ids],
    prompt: a.prompt ?? '',
    trigger: a.trigger_mode,
    cron: a.cron ?? buildCron(DEFAULT_QUICK),
    timezone: a.timezone,
    visibility: a.visibility,
    eventFilters: filtersToDraft(a.event_filters ?? []),
  }
}

export default function AutomationDetail() {
  const { t } = useTranslation()
  const { workspaceId, id } = useParams()
  const creating = id === undefined
  const navigate = useNavigate()
  const me = useAppStore((s) => s.currentUser?.id)
  const myRole = useAppStore((s) => s.workspaces.find((w) => w.id === workspaceId)?.myRole)
  const skills = useAppStore((s) => s.skills)
  const offer = useRuntimeOffer(workspaceId)
  const [params, setParams] = useSearchParams()
  const [automation, setAutomation] = useState<AutomationDTO | null>(null)
  const kind: AutomationKind = automation?.kind ?? (params.get('kind') === 'workflow' ? 'workflow' : 'basic')
  const isWorkflow = kind === 'workflow'
  type Tab = 'runs' | 'deliveries' | 'settings' | 'canvas'
  const asked = params.get('tab')
  const chosenRun = params.get('run')
  // A Workflow opens on its canvas, unless a run was asked for (a letter in the inbox links to one).
  const fallback: Tab = isWorkflow && !chosenRun ? 'canvas' : 'runs'
  const tab: Tab = creating
    ? 'settings'
    : asked === 'settings' || asked === 'deliveries' || asked === 'runs' || (asked === 'canvas' && isWorkflow)
      ? asked
      : fallback
  const showTab = (next: Tab) =>
    setParams(
      (prev) => {
        const out = new URLSearchParams(prev)
        if (next === 'runs' && !isWorkflow) out.delete('tab')
        else out.set('tab', next)
        return out
      },
      { replace: true },
    )
  const chooseRun = useCallback(
    (runId: string | null) =>
      setParams((prev) => {
        const out = new URLSearchParams(prev)
        out.set('tab', 'runs')
        if (runId) out.set('run', runId)
        else out.delete('run')
        return out
      }),
    [setParams],
  )

  const [draft, setDraft] = useState<Draft>(EMPTY)
  const [people, setPeople] = useState<PeopleIndex>(() => new Map())
  const [loadError, setLoadError] = useState<string | null>(null)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  // The Workflow draft as the canvas edits it; kept here so another tab and back loses nothing.
  const [graph, setGraphState] = useState<WorkflowGraph | null>(null)
  const [graphDirty, setGraphDirty] = useState(false)
  // How many edits the person has made to the draft. A save that comes back reads the count as
  // it is now, not as its callback saw it when sent, to tell whether anything was edited since.
  const [revision, setRevision] = useState(0)
  const revisionNow = useRef(0)
  const graphNow = useRef<WorkflowGraph | null>(null)
  const setGraph = useCallback((next: WorkflowGraph | null) => {
    graphNow.current = next
    setGraphState(next)
  }, [])
  // A Workflow is made with an empty draft; the canvas offers an Input and an Output to start
  // from, as an unsaved change, so turning it on saves them first.
  const openGraph = useCallback(
    (a: AutomationDTO) => {
      const saved = asGraph(a.draft_graph)
      const empty = !saved || saved.blocks.length === 0
      setGraph(empty ? startingGraph() : saved)
      setGraphDirty(empty && a.kind === 'workflow' && a.can_manage)
    },
    [setGraph],
  )

  const load = useCallback(() => {
    if (!workspaceId) return
    const reads: [Promise<AutomationDTO | null>, ReturnType<typeof listMembers>] = [
      creating ? Promise.resolve(null) : getAutomation(id!),
      listMembers(workspaceId),
    ]
    Promise.all(reads)
      .then(([found, members]) => {
        setPeople(peopleIndex(members))
        if (found) {
          setAutomation(found)
          setDraft(draftOf(found))
          openGraph(found)
        }
        setLoadError(null)
      })
      .catch((e) => {
        notifyLoadFailed(e)
        setLoadError(errorText(e, t))
      })
  }, [workspaceId, id, creating, t, openGraph])

  useEffect(() => {
    load()
  }, [load])

  // A Workflow is built on its canvas: choosing to make one makes it at once, under a name to
  // change later, and opens the canvas. There is no form to fill first (owner, 2026-12-15).
  const makingWorkflow = useRef(false)
  useEffect(() => {
    if (!creating || !isWorkflow || !workspaceId || makingWorkflow.current) return
    makingWorkflow.current = true
    createAutomation(workspaceId, {
      name: t('automation.workflow.untitled'),
      kind: 'workflow',
      trigger_mode: 'schedule',
      cron: buildCron(DEFAULT_QUICK),
      timezone: EMPTY.timezone,
    })
      .then((made) => navigate(wsHref(workspaceId, `/automation/${made.id}?tab=canvas`), { replace: true }))
      .catch((e) => {
        makingWorkflow.current = false
        setLoadError(errorText(e, t))
      })
  }, [creating, isWorkflow, workspaceId, navigate, t])

  // Machines come and go, and somebody else may change this automation: re-read on the push.
  useEffect(
    () =>
      onWorkspaceEvent((event) => {
        if (event.type === WORKPLACES_REPORTED || event.type === MACHINE_LINKED) offer.reload()
        if (!creating && event.type === AUTOMATION_CHANGED && event.payload?.automation_id === id && !saving) {
          getAutomation(id!)
            .then((found) => {
              setAutomation(found)
              // Somebody else saved the draft: take theirs, unless this page has its own unsaved.
              if (!graphDirty) openGraph(found)
            })
            .catch(() => undefined)
        }
      }),
    [offer, creating, id, saving, graphDirty, openGraph],
  )

  // Made private while a viewer had it open (R13): say why, and take them back to the list.
  const onRevoked = useCallback(() => {
    toast.info(t('automation.runs.revoked'))
    navigate(wsHref(workspaceId, '/automation'), { replace: true })
  }, [navigate, t, workspaceId])

  const archived = automation?.status === 'archived'
  const canEdit = creating || Boolean(automation?.can_manage && !archived)
  const canSetVisibility = creating || Boolean(automation?.can_set_visibility && !archived)
  const chosenPlace = offer.ready.find((w) => w.id === draft.placeId)
  const placeGone = !creating && draft.placeId !== null && !offer.loading && !offer.failed && !offer.machines.some(m => m.workplaces.some(w => w.id === draft.placeId))
  const set = (patch: Partial<Draft>) => {
    setSaved(false)
    setDraft((d) => ({ ...d, ...patch }))
  }
  const complete = draft.name.trim() !== '' && (isWorkflow || (draft.placeId !== null && draft.prompt.trim() !== ''))
  // Only machines this person may put work on (FR-011 = spec 005 FR-025): somebody else's machine
  // is not "down" for them, it is simply not theirs to pick.
  const myMachines = offer.machines.filter((m) => myRole === 'owner' || m.owner_user_id === me)

  const placeLabel = useMemo(() => {
    for (const m of offer.machines) {
      const w = m.workplaces.find((p) => p.id === draft.placeId)
      if (w) return `${w.cli_kind} · ${m.display_name}`
    }
    return null
  }, [offer.machines, draft.placeId])

  async function save() {
    if (!workspaceId || !complete) {
      setSaveError(isWorkflow ? t('automation.form.requiredWorkflow') : t('automation.form.required'))
      return
    }
    setSaving(true)
    setSaveError(null)
    const body = {
      name: draft.name.trim(),
      // A Workflow has no place, skills or prompt of its own: each Agent block carries its own.
      ...(isWorkflow
        ? {}
        : { place_id: draft.placeId ?? undefined, options: draft.options, skill_ids: draft.skillIds, prompt: draft.prompt }),
      trigger_mode: draft.trigger,
      cron: draft.trigger === 'schedule' ? draft.cron : null,
      timezone: draft.timezone,
      ...(canSetVisibility ? { visibility: draft.visibility } : {}),
      ...(draft.trigger === 'webhook' ? { event_filters: draftToFilters(draft.eventFilters) } : {}),
    }
    try {
      if (creating) {
        const made = await createAutomation(workspaceId, { ...body, kind, name: body.name })
        navigate(wsHref(workspaceId, `/automation/${made.id}${isWorkflow ? '?tab=canvas' : ''}`), { replace: true })
        return
      }
      const updated = await updateAutomation(id!, body)
      setAutomation(updated)
      setDraft(draftOf(updated))
      setSaved(true)
    } catch (e) {
      setSaveError(errorText(e, t))
    } finally {
      setSaving(false)
    }
  }

  if (loadError) {
    return (
      <div className="mx-auto flex w-full max-w-[900px] flex-col gap-4 pb-10">
        <BackLink workspaceId={workspaceId} />
        <div className="flex items-start gap-2 rounded-md border border-danger/30 bg-danger-soft px-4 py-3 font-body text-body-sm text-danger" role="alert">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <span className="min-w-0">{loadError}</span>
        </div>
      </div>
    )
  }

  if ((!creating && !automation) || (creating && isWorkflow)) {
    return (
      <div className="flex items-center justify-center gap-2 py-16 font-body text-body-md text-ink-muted">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t('automation.loading')}
      </div>
    )
  }

  const creator = automation
    ? whoDid(people, automation.created_by, me, { you: t('automation.you'), departed: t('people.departed') })
    : null
  const personName = (userId?: string | null) =>
    userId ? whoDid(people, userId, me, { you: t('automation.you'), departed: t('people.departed') }) : null

  function onGraph(next: WorkflowGraph) {
    revisionNow.current += 1
    setRevision(revisionNow.current)
    setGraph(next)
    setGraphDirty(true)
  }

  function onGraphSaved(updated: AutomationDTO, sentRevision: number) {
    setAutomation(updated)
    const saved = asGraph(updated.draft_graph)
    if (!graphNow.current || !saved) return openGraph(updated)
    const next = afterSave({ graph: graphNow.current, revision: revisionNow.current, dirty: true }, sentRevision, saved)
    setGraph(next.graph)
    setGraphDirty(next.dirty)
  }

  async function rename(next: string) {
    try {
      const updated = await updateAutomation(id!, { name: next })
      setAutomation(updated)
      setDraft((d) => ({ ...d, name: updated.name }))
    } catch (e) {
      toast.error(errorText(e, t))
      throw e
    }
  }

  async function changeState(action: 'pause' | 'archive' | 'take-over' | 'enable') {
    if (!automation || saving) return
    if (action === 'archive' && !window.confirm(t('automation.lifecycle.confirm'))) return
    setSaving(true)
    try {
      const updated = await changeAutomationState(automation.id, action)
      setAutomation(updated)
      if (action === 'archive' || action === 'take-over') {
        openGraph(updated)
      }
    } catch (e) {
      toast.error(errorText(e, t))
    } finally {
      setSaving(false)
    }
  }

  const missingPlaces = isWorkflow && canEdit && !offer.loading && !offer.failed
    ? graph?.blocks.filter(b => (b.type === 'agent' || b.type === 'router') && b.config.place_id &&
        !offer.machines.some(m => m.workplaces.some(w => w.id === b.config.place_id))) ?? []
    : []

  const settingsBlock = (
    <>
      {!canEdit && (
        <p className="flex items-start gap-2 rounded-md border border-line bg-canvas-deep px-4 py-3 font-body text-body-sm text-ink-light">
          <Lock className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          {archived ? t('automation.status.archived') : t('automation.form.readOnly')}
        </p>
      )}

      {automation && canEdit && (
        <div className="flex flex-wrap items-center gap-3">
          {automation.status === 'active' ? (
            <button type="button" className="btn btn-ghost" disabled={saving} onClick={() => void changeState('pause')}>
              {t('automation.lifecycle.pause')}
            </button>
          ) : automation.status_reason_code === 'creator_left' ? (
            myRole === 'owner' && <button type="button" className="btn btn-primary" disabled={saving} onClick={() => void changeState('take-over')}>
              {t('automation.lifecycle.takeOver')}
            </button>
          ) : !isWorkflow && (
            <button type="button" className="btn btn-primary" disabled={saving} onClick={() => void changeState('enable')}>
              {t('automation.workflow.enable')}
            </button>
          )}
          <button type="button" className="btn btn-ghost ml-auto text-danger" disabled={saving} onClick={() => void changeState('archive')}>
            {t('automation.lifecycle.archive')}
          </button>
        </div>
      )}
      {automation?.config_warnings.map((w, i) => w.code === 'skill_removed' && (
        <p key={i} className="text-body-sm text-warning">
          {w.params?.block && <strong>{w.params.block} · </strong>}
          {t('automation.lifecycle.skill_removed', { skill: w.params?.skill })}
        </p>
      ))}
      {missingPlaces.map(b => <p key={b.key} className="text-body-sm text-warning">
        {t('automation.form.blockPlaceUnavailable', { block: b.key })}
      </p>)}
      <section className="surface grid gap-6 px-4 py-5 sm:px-6" aria-label={t('automation.detail.settings')}>
        <h2 className="font-display text-[19px] font-normal text-ink-strong">{t('automation.detail.settings')}</h2>

        <div>
          <label htmlFor="automation-name" className={LABEL}>
            {t('automation.form.name')} <span className="text-danger">*</span>
          </label>
          <input
            id="automation-name"
            className="field"
            maxLength={120}
            value={draft.name}
            disabled={!canEdit}
            placeholder={t('automation.form.namePlaceholder')}
            onChange={(e) => set({ name: e.target.value })}
          />
        </div>

        {isWorkflow && (
          <p className="font-body text-[13px] leading-relaxed text-ink-light">{t('automation.form.workflowSettingsHint')}</p>
        )}

        {!isWorkflow && (
        <>
        <div>
          <span className={LABEL}>
            {t('automation.form.place')} <span className="text-danger">*</span>
          </span>
          {canEdit ? (
            <RuntimePicker
              ready={offer.ready}
              machines={myMachines}
              purpose="automation"
              chosen={draft.placeId}
              loading={offer.loading}
              onChoose={(placeId) => set({ placeId, options: placeId === draft.placeId ? draft.options : {} })}
            />
          ) : (
            <p className="font-body text-body-md text-ink">{placeLabel ?? '—'}</p>
          )}
          {canEdit && placeGone && (
            <p className="mt-1.5 flex items-start gap-1.5 font-body text-[12px] text-warning">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
              {t('automation.form.placeUnavailable', { place: placeLabel ?? '—' })}
            </p>
          )}
          <p className={HINT}>{t('automation.form.placeHint')}</p>
        </div>

        {canEdit && chosenPlace && (
          <RuntimeOptionFields
            machine={machineOf(offer.machines, draft.placeId)}
            idPrefix="automation-option"
            options={chosenPlace.options ?? []}
            chosen={draft.options}
            onChange={(key, value) => set({ options: { ...draft.options, [key]: value } })}
          />
        )}

        <div>
          <span className={LABEL}>{t('automation.form.skills')}</span>
          {skills.length === 0 ? (
            <p className="font-body text-body-sm text-ink-muted">{t('automation.form.skillsNone')}</p>
          ) : (
            <SkillChips
              skills={skills}
              selected={draft.skillIds}
              disabled={!canEdit}
              onToggle={(skillId) =>
                set({
                  skillIds: draft.skillIds.includes(skillId)
                    ? draft.skillIds.filter((s) => s !== skillId)
                    : [...draft.skillIds, skillId],
                })
              }
            />
          )}
          {skills.length > 0 && <p className={HINT}>{t('automation.form.skillsHint')}</p>}
        </div>

        <div>
          <label htmlFor="automation-prompt" className={LABEL}>
            {t('automation.form.prompt')} <span className="text-danger">*</span>
          </label>
          <textarea
            id="automation-prompt"
            rows={6}
            className="field resize-y py-2.5 leading-relaxed"
            value={draft.prompt}
            disabled={!canEdit}
            placeholder={t('automation.form.promptPlaceholder')}
            onChange={(e) => set({ prompt: e.target.value })}
          />
          <p className={HINT}>{t('automation.form.promptHint')}</p>
        </div>
        </>
        )}

        <div>
          <span className={LABEL}>{t('automation.form.trigger')}</span>
          <div role="radiogroup" aria-label={t('automation.form.trigger')} className="flex flex-wrap gap-1.5">
            {(['schedule', 'webhook'] as const).map((mode) => {
              const on = draft.trigger === mode
              return (
                <button
                  key={mode}
                  type="button"
                  role="radio"
                  aria-checked={on}
                  disabled={!canEdit}
                  onClick={() => set({ trigger: mode })}
                  className={cn(
                    'min-h-[36px] rounded-md border px-3 font-body text-[13px] transition-colors',
                    on ? 'border-sapphire bg-sapphire-soft text-ink-strong' : 'border-field-line bg-field text-ink-light hover:border-sapphire',
                    !canEdit && 'cursor-not-allowed opacity-60 hover:border-field-line',
                  )}
                >
                  {t(`automation.trigger.${mode}`)}
                </button>
              )
            })}
          </div>
          {draft.trigger === 'webhook' && <p className={HINT}>{t('automation.trigger.webhookHint')}</p>}
        </div>

        {automation?.kind === "workflow" && canEdit && <ApiPanel key={automation.id} automation={automation} onChanged={setAutomation} />}

        {draft.trigger === 'webhook' &&
          (automation && automation.trigger_mode === 'webhook' ? (
            <WebhookPanel
              automation={automation}
              canEdit={canEdit}
              filters={draft.eventFilters}
              onFiltersChange={(eventFilters) => set({ eventFilters })}
              onChanged={(updated) => setAutomation(updated)}
            />
          ) : (
            <p className={HINT}>{t('automation.webhook.saveFirst')}</p>
          ))}

        {draft.trigger === 'schedule' && workspaceId && (
          <ScheduleEditor
            workspaceId={workspaceId}
            cron={draft.cron}
            timezone={draft.timezone}
            disabled={!canEdit}
            onChange={({ cron, timezone }) => set({ cron, timezone })}
          />
        )}

        <div>
          <span className={LABEL}>{t('automation.visibility.label')}</span>
          <div role="radiogroup" aria-label={t('automation.visibility.label')} className="grid gap-2 sm:grid-cols-2">
            {(['private', 'workspace'] as const).map((v) => {
              const on = draft.visibility === v
              return (
                <button
                  key={v}
                  type="button"
                  role="radio"
                  aria-checked={on}
                  disabled={!canSetVisibility}
                  onClick={() => set({ visibility: v })}
                  className={cn(
                    'flex min-h-[44px] items-center gap-2 rounded-md border px-3 py-2 text-left font-body text-[13px] transition-colors',
                    on ? 'border-sapphire bg-sapphire-soft text-ink-strong' : 'border-line bg-surface text-ink-light hover:border-line-strong',
                    !canSetVisibility && 'cursor-not-allowed opacity-70',
                  )}
                >
                  {on && <Check className="h-3.5 w-3.5 shrink-0 text-sapphire-strong" aria-hidden />}
                  {t(`automation.visibility.${v}`)}
                </button>
              )
            })}
          </div>
          <p className={HINT}>
            {canSetVisibility ? t('automation.visibility.hint') : t('automation.visibility.creatorOnly')}
          </p>
        </div>

        {saveError && (
          <p className="flex items-start gap-1.5 rounded-md border border-danger/35 bg-danger/[0.08] px-3 py-2 font-body text-[12px] text-danger" role="alert">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            {saveError}
          </p>
        )}

        {canEdit && (
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className="btn btn-primary" disabled={saving || !complete} onClick={() => void save()}>
              {saving && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
              {saving ? t('automation.form.saving') : creating ? t('automation.form.create') : t('automation.form.save')}
            </button>
            {creating && (
              <Link to={wsHref(workspaceId, '/automation')} className="btn btn-ghost">
                {t('automation.form.cancel')}
              </Link>
            )}
            {saved && (
              <span className="flex items-center gap-1 font-body text-[13px] text-success">
                <Check className="h-4 w-4" aria-hidden />
                {t('automation.form.saved')}
              </span>
            )}
          </div>
        )}
      </section>
    </>
  )

  // A Workflow wears one thin bar on every tab instead of the page header, and its canvas takes
  // the whole height left under the app's own bar (the page's padding is given back for it).
  if (!creating && automation && isWorkflow) {
    const bar = (actions?: ReactNode) => (
      <WorkflowBar
        automation={automation}
        workspaceId={workspaceId}
        tab={tab as WorkflowTab}
        onTab={showTab}
        onRename={rename}
        actions={actions}
      />
    )
    if (tab === 'canvas') {
      return (
        <div className="-mx-4 -mt-6 h-[calc(100dvh-124px)] max-md:-mb-28 sm:-mx-6 sm:-mt-8 md:-mb-8 md:h-[calc(100dvh-72px)] xl:-mx-9">
          {graph && (
            <Suspense fallback={<Loader2 className="animate-spin" />}>
            <WorkflowEditor
              automation={automation}
              graph={graph}
              dirty={graphDirty}
              revision={revision}
              renderBar={bar}
              onGraph={onGraph}
              onSaved={onGraphSaved}
              offer={offer}
              machines={myMachines}
              skills={skills}
            />
            </Suspense>
          )}
        </div>
      )
    }
    return (
      <div className="-mx-4 -mt-6 flex flex-col gap-5 pb-10 sm:-mx-6 sm:-mt-8 xl:-mx-9">
        {bar()}
        <div className={cn('mx-auto flex w-full flex-col gap-5 px-4 sm:px-6 xl:px-9', tab === 'runs' ? 'max-w-[1240px]' : 'max-w-[960px]')}>
          {tab === 'runs' && (
            <RunsPanel
              automation={automation}
              workspaceId={workspaceId}
              chosen={chosenRun}
              onChoose={chooseRun}
              personName={personName}
              onRevoked={onRevoked}
            />
          )}
          {tab === 'deliveries' && <DeliveryList automation={automation} onOpenRun={(runId) => chooseRun(runId)} />}
          {tab === 'settings' && settingsBlock}
        </div>
      </div>
    )
  }

  return (
    <div className={cn('mx-auto flex w-full flex-col gap-6 pb-10', 'max-w-[900px]')}>
      <BackLink workspaceId={workspaceId} />
      <PageTitle
        eyebrow={creating ? t('automation.chooseKind.eyebrow') : t(`automation.kind.${automation!.kind}`)}
        title={creating ? (isWorkflow ? t('automation.form.newWorkflowTitle') : t('automation.form.newTitle')) : automation!.name}
        subtitle={
          creator
            ? t('automation.detail.createdBy', { name: creator })
            : isWorkflow
              ? t('automation.kind.workflowHint')
              : t('automation.kind.basicHint')
        }
        actions={
          automation && (
            <span className="flex flex-col items-start gap-1 md:items-end">
              <StatusChip status={automation.status} label={t(`automation.status.${automation.status}`)} size="md" />
              {automation.status_reason_code && (
                <span className="font-body text-[12px] text-ink-muted">
                  {t(`automation.reason.${automation.status_reason_code}`, { defaultValue: '' })}
                </span>
              )}
            </span>
          )
        }
      />

      {!creating && (
        <div role="tablist" aria-label={t('automation.tabs.label')} className="no-scrollbar -mb-2 flex gap-0.5 overflow-x-auto border-b border-line sm:gap-1">
          {(
            [
              ...(isWorkflow ? ([['canvas', Workflow]] as const) : []),
              ['runs', History],
              ...(automation?.trigger_mode === 'webhook' ? ([['deliveries', Inbox]] as const) : []),
              ['settings', Settings2],
            ] as const
          ).map(([tabId, Icon]) => {
            const active = tab === tabId
            return (
              <button
                key={tabId}
                type="button"
                role="tab"
                aria-selected={active}
                data-tab={tabId}
                onClick={() => showTab(tabId)}
                className={cn(
                  '-mb-px inline-flex min-h-[48px] shrink-0 items-center gap-2 whitespace-nowrap border-b-2 px-2.5 font-body text-[14px] transition-colors sm:px-3.5',
                  active ? 'border-sapphire text-ink-strong' : 'border-transparent text-ink-light hover:text-ink-strong',
                )}
              >
                <Icon className="h-[17px] w-[17px]" aria-hidden />
                {t(`automation.tabs.${tabId}`)}
              </button>
            )
          })}
        </div>
      )}

      {!creating && tab === 'runs' && automation && (
        <RunsPanel
          automation={automation}
          workspaceId={workspaceId}
          chosen={chosenRun}
          onChoose={chooseRun}
          personName={personName}
          onRevoked={onRevoked}
        />
      )}

      {!creating && tab === 'deliveries' && automation && (
        <DeliveryList automation={automation} onOpenRun={(runId) => chooseRun(runId)} />
      )}


      {tab === 'settings' && settingsBlock}
    </div>
  )
}

function BackLink({ workspaceId }: { workspaceId?: string }) {
  const { t } = useTranslation()
  return (
    <Link to={wsHref(workspaceId, '/automation')} className="btn-text self-start">
      <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
      {t('automation.detail.back')}
    </Link>
  )
}
