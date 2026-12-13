// Bidirectional mappers: DTO ↔ view‑model (the existing `appStore` interfaces).
//
// Central enum mapping so the frontend can speak the same language as the backend without
// scattering `|| 'unknown'` and `String(foo)` across components. The backend `StrEnum` values
// are already lowercase, so the heavy lifting is merging the frontend unions (e.g. `AgentStatus`,
// `TaskStatus`) with the narrower backend enums. For liveness, we map `checking`/`hung` into a
// conservative online/offline bucket.
//
// The store uses these mappers on hydration and mutation responses: every entity comes
// through these functions before entering Zustand.

import { isWorkspaceRole } from './permissions'
import type {
  ArtifactDTO,
  CommentDTO,
  CriterionDTO,
  InboxItemDTO,
  MariusDTO,
  OnboardingDTO,
  ProjectDTO,
  ProjectDetailDTO,
  SkillDTO,
  TaskCardCountsDTO,
  TaskDTO,
  TaskLogEntryDTO,
  WorkspaceDTO,
} from './api'
import type { UserDTO } from './auth'
import type {
  AgentStatus,
  Artifact,
  ChecklistItem,
  InboxItemVM,
  Marius,
  OnboardingSessionVM,
  Priority,
  Project,
  ProjectPhase,
  ProjectSeat,
  Skill,
  Task,
  TaskCardCounts,
  TaskComment,
  TaskLogEntryVM,
  TaskStatus,
  TraceEvent,
  User,
  Workspace,
} from '@/store/appStore'

// ── Enums ─────────────────────────────────────────────────────────────────────────────

export function livenessToAgentStatus(liveness: string): AgentStatus {
  switch (liveness) {
    case 'offline':
    case 'hung':
      return 'offline'
    case 'checking':
      return 'idle' // conservative: probing → idle/online bucket
    case 'online':
    case 'working':
    case 'idle':
      return 'online' // working/idle → online (the "available" bucket)
    default:
      return 'offline'
  }
}

/**
 * What an agent is doing, as the screens show it: liveness, plus whether a run is in hand.
 *
 * Two facts from two places. Liveness says the agent can be reached; `running` says it is
 * carrying out a run right now. A run on a person's machine changes only the second, so a
 * screen reading liveness alone showed a whole team idle while it was building. An agent that
 * cannot be reached is offline whatever its last run says.
 */
export function agentStatusOf(dto: { liveness: string; running?: boolean | null }): AgentStatus {
  const status = livenessToAgentStatus(dto.liveness)
  return status !== 'offline' && dto.running ? 'working' : status
}

export function taskStatusFromDTO(status: string): TaskStatus {
  // Backend enum is a subset of the frontend union; pass through known values,
  // fallback to a safe default.
  const known: Record<string, TaskStatus> = {
    draft: 'draft',
    backlog: 'backlog',
    todo: 'todo',
    in_progress: 'in_progress',
    in_review: 'in_review',
    blocked: 'blocked',
    done: 'done',
    cancelled: 'cancelled',
  }
  return known[status] ?? 'todo'
}

/** Backend tiers → the board's own labels. Unknown/absent lands on the middle tier.
 *
 * This used to return a constant `'P2'` on the grounds that `TaskOut` carried no
 * priority. It carries one — so every card on the board drew the same tier no matter what
 * the patron chose, and the patron's choice was silently discarded on the way to the
 * screen. The result must stay a key the board's badge/border maps define; a value they
 * do not define crashed the whole board once (#70).
 */
const PRIORITY_FROM_DTO: Record<string, Priority> = {
  critical: 'P0',
  high: 'P1',
  medium: 'P2',
  low: 'P3',
}

export function priorityFromDTO(value?: string | null): Priority {
  return PRIORITY_FROM_DTO[(value ?? '').toLowerCase()] ?? 'P2'
}

/** The way back, for the edit form (FR-070a). */
export const PRIORITY_TO_DTO: Record<string, string> = {
  P0: 'critical',
  P1: 'high',
  P2: 'medium',
  P3: 'low',
}

// ── Workspace ───────────────────────────────────────────────────────────────────────────

export function workspaceToVM(dto: WorkspaceDTO): Workspace {
  return {
    id: dto.id,
    name: dto.name,
    // Read from the server, never guessed from who is signed in (spec 005 R11): with more
    // than one person in a workspace, *the signed-in user* and *the owner* stopped being the
    // same thing.
    myRole: isWorkspaceRole(dto.my_role) ? dto.my_role : undefined,
    ownerNames: dto.owner_names ?? [],
    description: dto.slug, // backend has no description field – repurpose slug as a stopgap
    workspaceAgentId: dto.workspace_agent_id ?? undefined,
  }
}

// ── Project ─────────────────────────────────────────────────────────────────────────────

const PROJECT_PHASES: readonly ProjectPhase[] = [
  'setup',
  'planning',
  'operating',
  'maintaining',
  'closed',
]

/** Map the backend phase, tolerating the pre-spec-001 names an old tab may still hold. */
export function projectPhaseFromDTO(raw: string | null | undefined): ProjectPhase {
  if (raw === 'active') return 'operating'
  if (raw === 'archived') return 'closed'
  return PROJECT_PHASES.includes(raw as ProjectPhase) ? (raw as ProjectPhase) : 'setup'
}

export function projectToVM(dto: ProjectDTO): Project {
  // List-level projects carry `status` + seat *counts* (backend `ProjectOut`) so the grid
  // shows a real status chip and roster fill without opening the detail. The full `seats`
  // array stays detail-only (filled by `projectDetailToVM` when a project is opened); the
  // counts are the list-view fallback the card uses when no detail is loaded yet.
  return {
    id: dto.id,
    name: dto.name,
    key: dto.key ?? undefined,
    description: dto.description ?? undefined,
    workspaceId: dto.workspace_id ?? '',
    status: projectPhaseFromDTO(dto.status),
    objective: dto.objective ?? undefined,
    seatsTotal: dto.seats_total ?? 0,
    seatsFilled: dto.seats_filled ?? 0,
    patronUserId: dto.patron_user_id ?? undefined,
    createdAt: dto.created_at ?? undefined,
  }
}

export function projectDetailToVM(dto: ProjectDetailDTO): Project {
  const seats: ProjectSeat[] = []
  for (const role of dto.roster) {
    for (const seat of role.seated) {
      seats.push({
        id: `${dto.id}-${seat.marius_id}-${role.key}`,
        projectId: dto.id,
        mariusId: seat.marius_id,
        role: role.key,
      })
    }
    // Unfilled seats appear as empty slots with the role key (no mariusId).
    for (let i = role.filled; i < role.seats; i++) {
      seats.push({
        id: `${dto.id}-${role.key}-${i}-empty`,
        projectId: dto.id,
        mariusId: null,
        role: role.key,
      })
    }
  }
  return {
    id: dto.id,
    name: dto.name,
    key: dto.key ?? undefined,
    description: dto.description ?? undefined,
    workspaceId: dto.workspace_id ?? '',
    status: projectPhaseFromDTO(dto.status),
    objective: dto.objective ?? undefined,
    githubUrl: dto.github_url ?? undefined,
    patronUserId: dto.patron_user_id ?? undefined,
    createdAt: dto.created_at ?? undefined,
    seats,
  }
}

// ── Marius ──────────────────────────────────────────────────────────────────────────────

/** The signed-in person, as the screens read them.
 *
 *  The two onboarding fields are defaulted here rather than left optional downstream: a server
 *  that does not send them is an older server, and the right thing to do with somebody an older
 *  server describes is leave them alone — not walk them through a flow meant for new accounts.
 */
export function userToVM(dto: UserDTO): User {
  return {
    id: dto.id,
    name: dto.full_name,
    email: dto.email,
    onboardingStep: dto.onboarding_step ?? 0,
    onboarded: dto.onboarded ?? true,
  }
}

export function mariusToVM(dto: MariusDTO): Marius {
  return {
    id: dto.id,
    name: dto.name,
    role: dto.role,
    // An agent's status is its liveness and nothing else. It used to be read off an invite
    // lifecycle first, but that lifecycle marked exactly one moment — the minting of the
    // agent's own token — and there is no such token any more (FR-014a).
    status: agentStatusOf(dto),
    workspaceId: dto.workspace_id ?? '',
    projectIds: [], // populated by the frontend from roster grants
    skills: dto.skills,
    skillIds: dto.skill_ids,
    description: dto.description ?? '',
    instructions: dto.instructions ?? '',
    systemInstructions: dto.system_instructions ?? '',
    adapterType: dto.adapter_type,
    runtimeOptions: dto.runtime_options ?? {},
    runtime: dto.runtime ?? undefined,
    // An agent whose owner left is offline for that reason above any other (spec 005 FR-016).
    offlineReason: dto.suspended ? 'owner_left' : (dto.offline_reason ?? undefined),
    lastSeen: dto.last_seen_at ?? undefined,
    ownerUserId: dto.owner_user_id ?? undefined,
    access: dto.access ?? 'workspace',
    grantedUserIds: dto.granted_user_ids ?? [],
    // An older server says nothing about rights, and everybody could run everything then.
    canRun: dto.can_run ?? true,
    suspended: dto.suspended ?? false,
  }
}

// ── Task ────────────────────────────────────────────────────────────────────────────────

export function taskToVM(dto: TaskDTO): Task {
  return {
    id: dto.id,
    identifier: dto.identifier ?? undefined,
    title: dto.title,
    description: dto.description ?? undefined,
    status: taskStatusFromDTO(dto.status),
    priority: priorityFromDTO(dto.priority),
    projectId: dto.project_id ?? '',
    assigneeId: dto.assigned_marius_id ?? undefined,
    statusReason: dto.status_reason ?? undefined,
    planItemId: dto.plan_item_id ?? undefined,
    drive: dto.drive ?? undefined,
    driveCode: dto.drive_code ?? undefined,
    stalled: dto.stalled ?? false,
    stalledReasonCode: dto.stalled_reason_code ?? undefined,
    definitionOfDone: dto.definition_of_done ?? undefined,
    dueDate: dto.due_date ?? null,
    createdAt: dto.created_at ?? new Date().toISOString(),
    updatedAt: dto.updated_at ?? undefined,
    trace: [],
    comments: [],
    artifacts: [],
    checklist: [],
    dependencies: [],
  }
}

/** The board card's tallies, as the counts route reports them. */
export function cardCountsToVM(dto: TaskCardCountsDTO): TaskCardCounts {
  return {
    comments: dto.comments,
    artifacts: dto.artifacts,
    criteriaTotal: dto.criteria_total,
    criteriaPassed: dto.criteria_passed,
  }
}

/** One acceptance criterion. `done` mirrors a *passed* score so the older tick UI works. */
export function criterionToVM(dto: CriterionDTO): ChecklistItem {
  return {
    id: dto.id,
    text: dto.text,
    done: dto.result === 'passed',
    result: dto.result,
    evidenceArtifactId: dto.evidence_artifact_id ?? undefined,
  }
}

// ── Comment ─────────────────────────────────────────────────────────────────────────────

export function commentToVM(dto: CommentDTO): TaskComment {
  return {
    id: dto.id,
    taskId: dto.task_id ?? '',
    authorId: dto.author_marius_id ?? dto.author_user_id ?? 'unknown',
    authorName: undefined, // populated by joining mariuses
    content: dto.body,
    timestamp: dto.created_at ?? new Date().toISOString(),
  }
}

// ── Artifact ────────────────────────────────────────────────────────────────────────────

export function artifactToVM(dto: ArtifactDTO): Artifact {
  return {
    id: dto.id,
    taskId: dto.task_id ?? '',
    type: dto.kind === 'link' ? 'link' : 'file',
    title: dto.name,
    name: dto.name,
    url: dto.uri ?? undefined,
  }
}

// ── Label ───────────────────────────────────────────────────────────────────────────────


// ── Skill ───────────────────────────────────────────────────────────────────────────────

export function skillToVM(dto: SkillDTO): Skill {
  return {
    id: dto.id,
    slug: dto.slug,
    name: dto.name,
    description: dto.description ?? undefined,
    workspaceId: dto.workspace_id ?? undefined,
    // The server never sends a built-in (spec 003 FR-123), so there is no kind for one here.
    type: dto.source === 'imported' ? 'github' : 'custom',
    files: Object.entries(dto.files).map(([name, content]) => ({
      id: `${dto.id}-${name}`,
      name,
      path: name,
      language: name.endsWith('.md') ? 'markdown' : 'typescript',
      description: '',
      content,
      workspaceId: dto.workspace_id ?? undefined,
    })),
  }
}

// ── Onboarding (agent-driven, question-window project setup · #61) ─────────────────────

export function onboardingToVM(dto: OnboardingDTO): OnboardingSessionVM {
  const collected = dto.collected ?? {}
  return {
    id: dto.id,
    workspaceId: dto.workspace_id ?? '',
    status:
      dto.status === 'finalized' ? 'finalized' : dto.status === 'abandoned' ? 'abandoned' : 'open',
    transcript: (dto.transcript ?? []).map((t, i) => ({
      id: `${dto.id}-${i}`,
      role: t.role === 'patron' ? 'patron' : t.role === 'agent' ? 'agent' : 'system',
      text: t.text,
      timestamp: t.ts ?? new Date().toISOString(),
    })),
    collected,
    phase: collected.phase === 'complete' ? 'complete' : 'asking',
    pendingQuestion: collected.pending_question ?? null,
    draft: collected.draft ?? null,
    createdProjectId: dto.created_project_id ?? undefined,
  }
}

// ── Trace event (SSE payload) ─────────────────────────────────────────────────────────────

/** Normalize either the internal `{used,total,prompt,completion}` shape or the gateway's
 *  `{input_tokens,output_tokens,total_tokens}` usage shape into the VM token counts. */
function normalizeTokens(raw: unknown): TraceEvent['tokens'] | undefined {
  if (!raw || typeof raw !== 'object') return undefined
  const t = raw as Record<string, unknown>
  const num = (v: unknown): number | undefined =>
    v === undefined || v === null ? undefined : Number(v)
  const prompt = num(t.prompt ?? t.input_tokens ?? t.input)
  const completion = num(t.completion ?? t.output_tokens ?? t.output)
  const total = num(t.total ?? t.total_tokens) ?? (prompt !== undefined || completion !== undefined ? (prompt ?? 0) + (completion ?? 0) : undefined)
  const used = num(t.used) ?? total
  if (prompt === undefined && completion === undefined && total === undefined && used === undefined) return undefined
  return { prompt, completion, total, used }
}

/**
 * Parse a run event (live SSE `data:` JSON, or a backfilled `RunEventDTO`) into a
 * `TraceEvent` view‑model — or `null` to DROP it.
 *
 * Maps the real gateway/wake vocabulary (`assistant.message`, `tool.started`, `tool.completed`,
 * `run.completed`, …) — not the guessed `assistant.tool`/`assistant.complete` names the old
 * mapper expected, which is why tool calls and agent text never rendered (#113). Pure lifecycle
 * events with nothing to show (`run.started`, `message.started`, `assistant.completed`,
 * `run.queued`, `run.finished`, `tool.completed` acks) are dropped so the Room shows no empty
 * bubbles.
 *
 * `meta` lets the caller pin a stable identity + timestamp: backfill passes `${run_id}:${seq}`
 * and the durable `created_at`; live tee events carry `(_run_id,_seq)` in the payload, so both
 * paths yield the SAME id and de-duplicate on overlap.
 */
export function traceEventFromVM(
  eventData: unknown,
  meta?: { id?: string; timestamp?: string; taskId?: string },
): TraceEvent | null {
  if (!eventData || typeof eventData !== 'object') return null
  const d = eventData as Record<string, unknown>

  const type = String(d.event_type ?? d.type ?? '')
  const payload = d.payload
  if (!payload || typeof payload !== 'object') return null
  const p = payload as Record<string, unknown>

  // `opening` is the summarised head of a tool result (FR-043a) — the only body a completion
  // event has, and it is read last so it never shadows a real message field.
  const content = String(p.content ?? p.text ?? p.delta ?? p.message ?? p.error ?? p.opening ?? '')
  // The daemon says what went wrong as a code with its details, never as a sentence
  // (Constitution VII). Reading only the text fields drops those events on the floor: the log
  // records exactly why a run stopped and the reader is shown a blank. The sentence is built
  // where the language is known — the card — so what travels from here is the code itself.
  const code = typeof p.code === 'string' && /^[a-z0-9_]+$/.test(p.code) ? p.code : undefined
  const codeParams = code ? aboutTheCode(p) : undefined
  // Why part of this event is missing (FR-043b, FR-047). The same run arrives here two ways and
  // they do not look alike: the stored log carries these as columns **beside** the payload,
  // while the live stream folds them **into** it under underscored names — a push has no payload
  // wrapper to put them beside. Reading one shape only is how a run explains itself after it has
  // finished and stays silent while it runs, which is the half a person is watching (FR-046).
  const reason = String(d.omission_reason ?? p._omission_reason ?? '')
  const originalBytes = Number(d.original_byte_size ?? p._original_byte_size ?? NaN)
  const omission = reason
    ? { reason, ...(Number.isFinite(originalBytes) ? { originalBytes } : {}) }
    : undefined
  const redacted = Boolean(d.redacted ?? p._redacted)
  const agentId = p.marius_id ? String(p.marius_id) : undefined
  const model = p.model ? String(p.model) : undefined
  const toolName = (p.tool_name ?? p.name ?? p.tool) ? String(p.tool_name ?? p.name ?? p.tool) : undefined
  const rawArgs = p.args ?? p.arguments ?? p.input
  const args = rawArgs && typeof rawArgs === 'object' ? (rawArgs as Record<string, unknown>) : undefined
  const tokens = normalizeTokens(p.tokens ?? p.usage)

  // Classify into the FE union, or leave null to decide-then-drop.
  let vmType: TraceEvent['type'] | null = null
  if (type === 'assistant.delta' || type === 'run.delta' || type === 'assistant.message') vmType = 'run.delta'
  else if (type === 'assistant.tool' || type === 'run.tool' || type === 'tool.started' || type === 'tool.call' || type === 'tool_call') vmType = 'run.tool'
  else if (type === 'tool.completed' || type === 'tool.result' || type === 'tool_result') {
    // A completion ack that says nothing is redundant with the call bubble → drop it. But
    // *saying nothing* and *carrying no prose* are not the same: a completion whose whole point
    // is that the result was cut, or that this CLI never revealed it, is the one a reader must
    // not lose — dropping it puts back exactly the gap FR-047 exists to remove.
    if (!content && !omission) return null
    vmType = 'run.tool'
  } else if (type === 'assistant.usage' || type === 'run.usage' || type === 'run.completed') vmType = 'run.usage'
  else if (type === 'assistant.error' || type === 'run.error') vmType = 'run.error'
  else if (type === 'agent.comment' || type === 'comment') vmType = 'agent.comment'
  else if (type === 'agent.status' || type === 'status_change') vmType = 'agent.status'
  else if (type === 'thought' || type === 'assistant.thinking') vmType = 'thought'

  // Kill empty bubbles: an event with nothing renderable is dropped whatever its type
  // (this is what silences the lifecycle noise: run.started/queued/finished, …).
  const hasBody = Boolean(content || toolName || tokens || args || code || omission)
  if (!hasBody) return null
  if (vmType === null) vmType = 'message' // renderable but unknown → generic bubble

  // Stable identity: live tee payload carries (_run_id,_seq); else use meta.id; else random.
  const runId = p._run_id ? String(p._run_id) : undefined
  const seq = typeof p._seq === 'number' ? p._seq : undefined
  const id = meta?.id
    ?? (runId && seq !== undefined ? `${runId}:${seq}` : `tr_${Date.now()}_${Math.random().toString(36).slice(2, 9)}`)

  return {
    id,
    taskId: meta?.taskId ?? '',
    type: vmType,
    agentId,
    content,
    timestamp: meta?.timestamp ?? new Date().toISOString(),
    model,
    toolName,
    args,
    tokens,
    code,
    codeParams,
    omission,
    redacted,
  }
}

/** The details that travel beside an error code, minus the bookkeeping nobody reads.
 *
 * Kept as data rather than folded into a string here: the card interpolates them into whichever
 * sentence the reader's language has, and a sentence assembled at this end would be one language
 * baked into the mapper. */
function aboutTheCode(p: Record<string, unknown>): Record<string, unknown> {
  const said: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(p)) {
    if (key === 'code' || key.startsWith('_')) continue
    if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
      said[key] = value
    }
  }
  return said
}

/**
 * Parse a workspace SSE `data:` JSON into a synthetic store event the UI can react to.
 *
 * The backend publishes `marius.status_changed` with `{marius_id, status}`; the
 * workspace-events hook reconciles it into the store and hands it to any listener.
 */
export function workspaceEventFromVM(eventData: unknown): { type: string; payload: Record<string, unknown> } | null {
  if (!eventData || typeof eventData !== 'object') return null
  const d = eventData as Record<string, unknown>
  const type = String(d.type ?? d.event_type ?? '')
  const payload = d.payload

  if (!payload || typeof payload !== 'object') return null

  // Known workspace event types from the backend.
  if (type === 'marius.status_changed' || type === 'marius.online' || type === 'marius.liveness') {
    return { type: 'marius.liveness', payload: payload as Record<string, unknown> }
  }

  return { type, payload: payload as Record<string, unknown> }
}

// ── Task change log · patron inbox (spec 001) ─────────────────────────────────────────

/** `actor_kind` is a closed set server-side; anything else is a bug, so fall back to
 * `system` rather than widening the view-model union. */
function actorKindFromDTO(raw: string): TaskLogEntryVM['actorKind'] {
  return raw === 'user' || raw === 'agent' ? raw : 'system'
}

export function taskLogEntryFromDTO(dto: TaskLogEntryDTO): TaskLogEntryVM {
  return {
    id: dto.id,
    taskId: dto.task_id ?? '',
    seq: dto.seq,
    kind: dto.kind,
    actorKind: actorKindFromDTO(dto.actor_kind),
    actorId: dto.actor_marius_id ?? dto.actor_user_id ?? undefined,
    before: dto.before ?? undefined,
    after: dto.after ?? undefined,
    reason: dto.reason ?? undefined,
    detail: dto.detail ?? {},
    timestamp: dto.created_at ?? '',
  }
}

export function inboxItemFromDTO(dto: InboxItemDTO): InboxItemVM {
  return {
    id: dto.id,
    workspaceId: dto.workspace_id ?? undefined,
    projectId: dto.project_id ?? undefined,
    taskId: dto.task_id ?? undefined,
    kind: dto.kind,
    status: dto.status === 'resolved' ? 'resolved' : 'pending',
    title: dto.title,
    body: dto.body ?? undefined,
    reminderTier: dto.reminder_tier ?? 0,
    attemptDossier: dto.attempt_dossier ?? {},
    createdAt: dto.created_at ?? '',
    lastRemindedAt: dto.last_reminded_at ?? undefined,
    resolvedAt: dto.resolved_at ?? undefined,
    automationId: dto.automation_id ?? undefined,
    automationRunId: dto.automation_run_id ?? undefined,
  }
}
