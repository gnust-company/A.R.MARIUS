// Real API client (Sprint 6 golden-path scope).
//
// Typed fetch wrapper that injects the Bearer token, handles 401→refresh→retry, and exposes
// every endpoint the golden-path needs: auth/me, workspaces, projects (list/create/get),
// roster (detail/grant), mariuses, labels, skills, tasks (CRUD + comments + artifacts),
// and the two SSE routes (for URL construction only; the stream itself lives in sse.ts).
//
// Error responses raise an `ApiError` carrying the server's cause code and parameters
// (FR-084a). Callers put it on screen through `errorText`, which words it in the patron's
// language; `ApiError.message` is the server's English rendering, kept as the fallback.

import type { WorkspaceRole } from './permissions'
import { getToken, logout, refreshAccessToken, type UserDTO } from './auth'
import { ApiError, throwApiError } from './errors'
import type { WorkflowError, WorkflowGraph } from './workflowPorts'
import { API_BASE } from './env'

// The refusal type and the body reader both live in `./errors`, below this module and
// below `auth.ts`, so the login screen gets the same coded refusals every other page does.
export { ApiError } from './errors'

// Single-flight token refresh. When several authenticated requests 401 at once (common on an
// F5 that fans out many GETs after the access token expired), they must all await the SAME
// refresh and then retry — not race. A boolean guard let the first request refresh while the
// rest skipped it and returned the stale 401 (spurious failures / logout). A shared promise
// makes every 401'd caller wait for one refresh, then each retries once.
let refreshPromise: Promise<boolean> | null = null

function refreshOnce(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        return await refreshAccessToken()
      } finally {
        refreshPromise = null
      }
    })()
  }
  return refreshPromise
}

async function fetchWithAuth(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  let token = getToken()

  const headers: Record<string, string> = {
    ...((init?.headers as Record<string, string>) ?? undefined),
    Accept: 'application/json',
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }
  if (init?.body && !(init.body instanceof FormData) && !(init.body instanceof URLSearchParams)) {
    headers['Content-Type'] = 'application/json'
  }

  let res = await fetch(`${API_BASE}${input}`, {
    ...init,
    headers,
  })

  // 401 → refresh once (shared across concurrent callers), then retry the original request.
  if (res.status === 401 && token) {
    const ok = await refreshOnce()

    if (ok) {
      token = getToken()
      if (token) {
        headers.Authorization = `Bearer ${token}`
      }
      res = await fetch(`${API_BASE}${input}`, {
        ...init,
        headers,
      })
    } else {
      // Refresh failed → logged out; clear local state and surface the 401.
      logout()
      // The one refusal the client raises on its own behalf: no server said this, the
      // refresh simply did not come back. Coded all the same, so it is worded like the
      // rest instead of being the one English sentence on a Vietnamese screen.
      throw new ApiError('Session expired. Please log in again.', 401, 'session_expired')
    }
  }

  return res
}

async function get<T>(path: string): Promise<T> {
  const res = await fetchWithAuth(path)
  if (!res.ok) {
    await throwApiError(res)
  }
  return (await res.json()) as T
}

// Like `get`, but a 404 resolves to `null` instead of throwing — for "may not exist yet"
// lookups (e.g. the active onboarding chat before one is opened).
async function getOrNull<T>(path: string): Promise<T | null> {
  try {
    return await get<T>(path)
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null
    throw e
  }
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetchWithAuth(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    await throwApiError(res)
  }
  return (await res.json()) as T
}

async function patch<T>(path: string, body: unknown): Promise<T> {
  const res = await fetchWithAuth(path, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    await throwApiError(res)
  }
  return (await res.json()) as T
}

async function put<T>(path: string, body: unknown): Promise<T> {
  const res = await fetchWithAuth(path, {
    method: 'PUT',
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    await throwApiError(res)
  }
  return (await res.json()) as T
}

// DELETE that tolerates a 204 (no body). Surfaces the server `detail` on 4xx so callers
// can toast the constraint message (e.g. "Built-in skills can't be deleted.").
async function del(path: string): Promise<void> {
  const res = await fetchWithAuth(path, { method: 'DELETE' })
  if (!res.ok && res.status !== 204) {
    await throwApiError(res)
  }
}

// ── DTOs (golden-path only — a thin typed contract over the backend schemas) ─────────────

export interface WorkspaceDTO {
  id: string
  name: string
  slug: string
  /** The designated host Marius (Workspace Agent) — null until one is seated (#32). */
  workspace_agent_id?: string | null
  created_at?: string | null
  /** The caller's role here, from the server (spec 005 R11). */
  my_role?: WorkspaceRole | null
  owner_names?: string[]
}

export interface ProjectDTO {
  id: string
  workspace_id?: string | null
  name: string
  slug: string
  /** JIRA-style KEY — prefix of task identifiers "{key}-{n}". */
  key?: string | null
  description?: string | null
  status?: string | null
  objective?: string | null
  // Roster fill for the project card (filled / total) — list-level, no detail fetch needed.
  seats_total?: number | null
  seats_filled?: number | null
  /** The person who answers for the project (spec 005 FR-030). */
  patron_user_id?: string | null
  created_at?: string | null
}

export interface ProjectDetailDTO {
  id: string
  workspace_id?: string | null
  name: string
  slug: string
  /** JIRA-style KEY — prefix of task identifiers "{key}-{n}". */
  key?: string | null
  description?: string | null
  status: string
  objective?: string | null
  github_url?: string | null
  patron_user_id?: string | null
  created_at?: string | null
  updated_at?: string | null
  roster: RosterRoleDTO[]
}

export interface RosterRoleDTO {
  key: string
  title: string
  seats: number
  is_leader: boolean
  description: string
  skill_ids: string[]
  filled: number
  seated: SeatDTO[]
}

export interface SeatDTO {
  marius_id: string
  name: string
  role_key: string
  liveness: string
  is_primary: boolean
}

export interface MariusDTO {
  id: string
  workspace_id?: string | null
  name: string
  role: string
  skills: string[]
  skill_ids: string[]
  /** What the agent is told to be. Sent to it on every run (FR-007i), and editable after it
   *  was made (FR-007m). */
  instructions?: string
  /** The product's half of the prompt, for the one agent the product made — the workspace
   *  host. Empty for every agent a person made. **Read-only**: no door accepts it, and the
   *  screen shows it so an owner can see what their host is already told. */
  system_instructions?: string
  /** What the team calls it. Never sent to the agent (FR-007j). */
  description?: string
  adapter_type: string
  liveness: string
  /** Why this agent has nowhere to work, when it has nowhere to work (FR-006c). A code —
   *  `not_placed`, `machine_unreachable`, `cli_removed`, `link_unsupported`,
   *  `daemon_stopped`, `quota_exhausted` — never a
   *  sentence; this side writes the sentence. Absent when the place is open. */
  offline_reason?: string | null
  /** What this agent was set to, out of what its workplace offers (FR-007k). An absent key
   *  means nothing was picked and the tool's own default applies. */
  runtime_options?: Record<string, string>
  /** Where this agent works: which agent CLI, on which machine (FR-007o). `null` when it works
   *  nowhere — never placed, or its machine was taken out of the workspace. */
  runtime?: AgentRuntimeDTO | null
  /** Whether this agent is carrying out a run right now. Absent from an older server. */
  running?: boolean
  /** Who it belongs to and who may run it (spec 005 FR-020 → FR-023). `can_run` is about the
   *  person asking: pickers list only agents where it is true. */
  owner_user_id?: string | null
  access?: AgentAccess
  granted_user_ids?: string[]
  can_run?: boolean
  suspended?: boolean
  last_seen_at?: string | null
  created_at?: string | null
}

export type AgentAccess = 'private' | 'workspace' | 'selected'

/** Who may run this agent (spec 005 FR-021). Its owner only; the server refuses anyone else. */
/** An owner takes over an agent whose owner left the workspace (spec 005 FR-016). */
export async function takeOverAgent(workspaceId: string, mariusId: string): Promise<MariusDTO> {
  return post<MariusDTO>(`/v1/workspaces/${workspaceId}/mariuses/${mariusId}/take-over`, {})
}

export async function setAgentAccess(
  workspaceId: string,
  mariusId: string,
  access: AgentAccess,
  userIds: string[] = [],
): Promise<MariusDTO> {
  return patch<MariusDTO>(`/v1/workspaces/${workspaceId}/mariuses/${mariusId}/access`, {
    access,
    user_ids: userIds,
  })
}

export interface AgentRuntimeDTO {
  cli_kind: string
  machine_name: string
}

// POST /workspaces/{id}/mariuses response (backend `MariusCreatedOut`). The agent's token is
// never returned — it is a secret, and nothing on this side has any use for it. There is no
// send to report either: the machine the agent runs on asks for work rather than being
// called, so creating one sends nothing anywhere (FR-007g).
export type MariusCreatedDTO = MariusDTO


export interface SkillDTO {
  id: string
  workspace_id?: string | null
  slug: string
  name: string
  description?: string
  source: string
  source_url: string
  files: Record<string, string>
  created_at?: string | null
}

export interface TaskDTO {
  id: string
  project_id?: string | null
  /** Human-readable code "{project.key}-{seq}", e.g. "CALC-7". */
  identifier?: string | null
  title: string
  description?: string | null
  status: string
  status_reason?: string | null
  priority?: string
  due_date?: string | null
  definition_of_done?: string | null
  /** The approved plan item this task belongs to (spec 001 FR-027); null = out of scope. */
  plan_item_id?: string | null
  /** What is going to move this task forward (FR-056); null on a closed task. */
  drive?: string | null
  /** Which shape of that drive, when the kind covers more than one. `blocked_by_task` is
   *  two different waits — behind another task, or behind a busy machine (FR-008a). */
  drive_code?: string | null
  /** The system dropped this task — every door into `done` is sealed (FR-058). */
  stalled?: boolean
  /** The server's English rendering of the stall verdict — for agents and raw readers. */
  stalled_reason?: string | null
  /** The verdict as a code; the screen words it (see `lib/stall.ts`). */
  stalled_reason_code?: string | null
  /** Who has signed the work now in review (FR-033a). Empty means nobody has. */
  signatures?: { signer_kind: 'leader' | 'patron'; result: 'approve' | 'reject'; is_auto?: boolean; reason?: string | null; signed_at?: string | null }[]
  assigned_marius_id?: string | null
  next_action?: string | null
  created_at?: string | null
  updated_at?: string | null
}

/** One acceptance criterion — a checkable true/false statement (FR-019). */
export interface CriterionDTO {
  id: string
  task_id?: string | null
  text: string
  order: number
  result: 'unrated' | 'passed' | 'failed'
  evidence_artifact_id?: string | null
}

export interface CommentDTO {
  id: string
  task_id?: string | null
  author_kind: string
  author_marius_id?: string | null
  author_user_id?: string | null
  body: string
  mentions: string[]
  created_at?: string | null
}

export interface ArtifactDTO {
  id: string
  project_id?: string | null
  task_id?: string | null
  marius_id?: string | null
  name: string
  kind: string
  uri: string
  stored?: boolean
  size_bytes?: number | null
  created_at?: string | null
}

// One system→agent dispatch (backend `RunOut`). The agent-detail view lists these as the
// system↔agent interaction log; `RunEventOut` is the per-run trace, fetched on expand.
export interface WakeCauseDTO {
  code: string
  params?: Record<string, string>
}

export interface RunDTO {
  id: string
  task_id?: string | null
  marius_id?: string | null
  adapter_type: string
  wake_source: string
  /**
   * Why the run was woken, as data: a code from the server's closed list plus its
   * parameters. Rendered here through i18n so the line follows the reader's language —
   * the server cannot word it for us, because the same wake also goes to an agent and
   * that copy is always English (Hiến pháp VII).
   */
  trigger_causes?: WakeCauseDTO[]
  /** The English rendering the agent's packet carried. Only shown for runs recorded
   * before the codes existed, which have no causes to render. */
  trigger_detail?: string | null
  status: string
  external_run_id?: string | null
  error?: string | null
  next_action?: string | null
  continuation_attempt?: number
  usage_json?: Record<string, unknown>
  started_at?: string | null
  finished_at?: string | null
  created_at?: string | null
}

export interface RunEventDTO {
  seq: number
  type: string
  payload: Record<string, unknown>
  // Beside the payload, not inside it: why this row is short, and whether a secret was taken
  // out of it before it was written down (FR-043b, FR-047, FR-048).
  truncated?: boolean
  original_byte_size?: number | null
  omission_reason?: string | null
  redacted?: boolean
  /** When the row carries only the opening of something long, which payload key the rest
   *  belongs to and how big the whole of it is (FR-049). Null means the payload is whole —
   *  and note this is *not* an omission: the rest is here, one request away. */
  full_field?: string | null
  full_byte_size?: number | null
  created_at?: string | null
}

/** The whole of one long field, fetched for the one event a reader opened (FR-049). */
export interface RunEventFullDTO {
  seq: number
  field: string
  byte_size: number
  content: string
}


// ── Auth ─────────────────────────────────────────────────────────────────────────────

export async function getMe(): Promise<UserDTO> {
  return get<UserDTO>('/auth/me')
}

/** Change what a person may change about themselves: their display name, and how far they got
 *  through the first steps. Only the fields sent are touched, so saving one does not undo
 *  another changed in a second tab. */
export async function updateMe(body: {
  full_name?: string
  onboarding_step?: number
  onboarding_done?: boolean
}): Promise<UserDTO> {
  return patch<UserDTO>('/auth/me', body)
}

// ── Workspaces ─────────────────────────────────────────────────────────────────────────

export async function listWorkspaces(): Promise<WorkspaceDTO[]> {
  return get<WorkspaceDTO[]>('/v1/workspaces')
}

export async function createWorkspace(name: string): Promise<WorkspaceDTO> {
  return post<WorkspaceDTO>('/v1/workspaces', { name })
}

export async function updateWorkspace(workspaceId: string, name: string): Promise<WorkspaceDTO> {
  return patch<WorkspaceDTO>(`/v1/workspaces/${workspaceId}`, { name })
}

export async function deleteWorkspace(workspaceId: string): Promise<void> {
  return del(`/v1/workspaces/${workspaceId}`)
}

// ── Members and invitations (spec 005) ─────────────────────────────────────────────────

export interface MemberDTO {
  user_id: string
  name: string
  email: string
  role: WorkspaceRole
  joined_at?: string | null
}

export async function listMembers(workspaceId: string): Promise<MemberDTO[]> {
  return get<MemberDTO[]>(`/v1/workspaces/${workspaceId}/members`)
}

export async function changeMemberRole(
  workspaceId: string,
  userId: string,
  role: WorkspaceRole,
): Promise<MemberDTO> {
  return patch<MemberDTO>(`/v1/workspaces/${workspaceId}/members/${userId}`, { role })
}

export async function removeMember(workspaceId: string, userId: string): Promise<void> {
  return del(`/v1/workspaces/${workspaceId}/members/${userId}`)
}

export async function leaveWorkspace(workspaceId: string): Promise<void> {
  return post(`/v1/workspaces/${workspaceId}/leave`, {})
}

export type InvitableRole = Exclude<WorkspaceRole, 'owner'>

export interface InvitationDTO {
  id: string
  email: string
  role: InvitableRole
  expires_at: string
}

/** Only ever returned when an invitation is made or renewed — the server keeps no copy. */
export interface InvitationCreatedDTO extends InvitationDTO {
  link: string
}

export async function inviteToWorkspace(
  workspaceId: string,
  email: string,
  role: InvitableRole,
): Promise<InvitationCreatedDTO> {
  return post<InvitationCreatedDTO>(`/v1/workspaces/${workspaceId}/invitations`, { email, role })
}

export async function listInvitations(workspaceId: string): Promise<InvitationDTO[]> {
  return get<InvitationDTO[]>(`/v1/workspaces/${workspaceId}/invitations`)
}

export async function revokeInvitation(workspaceId: string, invitationId: string): Promise<void> {
  return del(`/v1/workspaces/${workspaceId}/invitations/${invitationId}`)
}

/** How many invitations wait for the signed-in address — no workspace, no inviter (FR-004). */
export interface PendingInvitationsDTO {
  pending_count: number
  earliest_expires_at?: string | null
}

export async function getPendingInvitations(): Promise<PendingInvitationsDTO> {
  return get<PendingInvitationsDTO>('/v1/invitations')
}

export interface InvitationPreviewDTO {
  workspace_id: string
  workspace_name: string
  role: InvitableRole
  invited_by_name: string
  expires_at: string
}

export async function previewInvitation(token: string): Promise<InvitationPreviewDTO> {
  return get<InvitationPreviewDTO>(`/v1/invitations/by-token/${encodeURIComponent(token)}`)
}

export async function acceptInvitation(
  token: string,
): Promise<{ workspace_id: string; role: InvitableRole }> {
  return post(`/v1/invitations/by-token/${encodeURIComponent(token)}/accept`, {})
}

// ── Machines (spec 002) ────────────────────────────────────────────────────────────────

/** A machine waiting to be let into a workspace.
 *
 *  `hostname`, `platform` and `daemon_version` are what the machine *said about itself* at
 *  the start of the link — not a verified identity. They exist so a person can recognise
 *  their own box, and the screen has to say so. */
export interface PendingMachineLinkDTO {
  code: string
  hostname: string
  platform: string
  daemon_version: string
  expires_at: string | null
}

export async function getMachineLink(code: string): Promise<PendingMachineLinkDTO> {
  return get<PendingMachineLinkDTO>(`/v1/machines/link/${encodeURIComponent(code)}`)
}

/** Let the machine in. This is the only door a machine ever enters a workspace through —
 *  there is no path by which one admits itself. */
/** Approve a waiting machine **for the signed-in person** (spec 004 FR-006). No workspace is
 *  named: the machine serves every workspace they own; others they add it to themselves. */
export async function approveMachineLink(code: string): Promise<PendingMachineLinkDTO> {
  return post<PendingMachineLinkDTO>(`/v1/machines/link/${encodeURIComponent(code)}/approve`, {})
}

// ── Projects ───────────────────────────────────────────────────────────────────────────

export interface CreateProjectBody {
  name: string
  description?: string
  objective?: string
  /** JIRA-style project KEY (2–10 uppercase chars). Omitted/blank → server suggests from name. */
  key?: string
  leader?: { marius_id?: string | null; description?: string }
  /** The agents on the project besides its Leader. No roles: an agent joins as itself, and
   *  what it does is written on the agent (FR-007l). The server refuses an unknown field, so
   *  a stale `roles` here would be a 422 rather than a project with nobody on it. */
  members?: string[]
  /** How many workers this project is asking for (FR-007n). Separate from `members`, and that
   *  is the point: a workspace with no agents yet can still say a project needs three people
   *  and be shown three empty places. A floor, not a cap. */
  worker_count?: number
}

export async function listProjects(workspaceId: string): Promise<ProjectDTO[]> {
  return get<ProjectDTO[]>(`/v1/workspaces/${workspaceId}/projects`)
}

export async function createProject(workspaceId: string, body: CreateProjectBody): Promise<ProjectDetailDTO> {
  return post<ProjectDetailDTO>(`/v1/workspaces/${workspaceId}/projects`, body)
}

export async function getProject(projectId: string): Promise<ProjectDetailDTO> {
  return get<ProjectDetailDTO>(`/v1/projects/${projectId}`)
}

/** Edit a project's brief, or how many workers it is asking for. Only the fields sent change. */
export async function updateProject(
  projectId: string,
  body: {
    description?: string
    objective?: string
    success_metrics?: Record<string, unknown> | null
    target_date?: string | null
    github_url?: string | null
    context?: string | null
    worker_count?: number
  },
): Promise<ProjectDetailDTO> {
  return patch<ProjectDetailDTO>(`/v1/projects/${projectId}`, body)
}

export async function deleteProject(projectId: string): Promise<void> {
  const res = await fetchWithAuth(`/v1/projects/${projectId}`, { method: 'DELETE' })
  if (!res.ok && res.status !== 204) {
    await throwApiError(res)
  }
}

// ── Mariuses ───────────────────────────────────────────────────────────────────────────

export async function listMariuses(workspaceId: string): Promise<MariusDTO[]> {
  return get<MariusDTO[]>(`/v1/workspaces/${workspaceId}/mariuses`)
}

/** A workplace an agent may be put on — one agent CLI on one of the patron's machines.
 *  Only ready ones are ever returned, so there is nothing to filter here (FR-007f). */
export interface WorkplaceChoiceDTO {
  id: string
  cli_kind: string
  /** The machine's own name. Without it, the same CLI on two machines is two identical rows. */
  machine_name: string
  /** What may be set on an agent put here, as this workplace's tool answered it (FR-007k). */
  options?: PlacementOptionDTO[]
  /** Whose machine it is when it is not the viewer's — only ever offered to an owner of the
   *  workspace (spec 005 FR-025, FR-026). */
  machine_owner_name?: string
  on_someone_elses_machine?: boolean
}

/** One setting a person may pick for an agent, and what the tool behind this workplace takes.
 *
 *  `source` decides how it is rendered, and the difference is not cosmetic: a complete set is
 *  a closed list, while examples are suggestions beside a box the person may type into.
 *  Rendering the second as the first refuses a perfectly good value on the day the tool gains
 *  one more. */
export interface PlacementOptionDTO {
  key: string
  values: string[]
  source: 'tool_declared' | 'tool_examples' | 'known_names' | 'tool_listed' | string
  /** Readable names for values, as the tool gave them (FR-007k, revised 2026-10-26). */
  labels?: Record<string, string>
  /** Picking a value narrows another setting, by that setting's key, to these values. An empty
   *  list means only blank. */
  narrows?: Record<string, Record<string, string[]>>
}

export async function listWorkplaces(workspaceId: string): Promise<WorkplaceChoiceDTO[]> {
  return get<WorkplaceChoiceDTO[]>(`/v1/workspaces/${workspaceId}/workplaces`)
}

/** One agent living at a workplace. */
export interface ResidentAgentDTO {
  id: string
  name: string
}

/** One agent CLI on one machine — what it is, whether it can work, and who is on it. */
export interface MachineWorkplaceDTO {
  id: string
  cli_kind: string
  cli_version: string
  ready: boolean
  /** A code, never a sentence: the screen words it in the reader's own language. */
  not_ready_reason: string | null
  agents: ResidentAgentDTO[]
}

/** One machine the patron has linked. */
export interface MachineDTO {
  id: string
  display_name: string
  platform: string
  daemon_version: string
  last_heartbeat_at: string | null
  reachable: boolean
  /** How many runs this machine may hold at once (FR-008). The patron's number, not the machine's. */
  max_concurrent: number
  /** Why its daemon is not keeping itself current, as a code (FR-008n, revised 2026-10-28). */
  update_problem?: string | null
  /** Who linked it: their machine, their CLI accounts (spec 005 FR-025). */
  owner_user_id?: string | null
  owner_name?: string
  /** `desktop` when the desktop app linked it, `manual` when somebody ran the daemon by hand
   *  (spec 004 FR-008). */
  linked_by?: 'manual' | 'desktop'
  workplaces: MachineWorkplaceDTO[]
}

/** One of the signed-in person's own machines, wherever it serves (spec 004 FR-006b). */
export interface OwnedMachineDTO {
  id: string
  display_name: string
  platform: string
  linked_by: 'manual' | 'desktop'
  reachable: boolean
}

/**
 * Every machine in this workspace, including the workplaces that cannot take work.
 *
 * Deliberately not `listWorkplaces`: that one lists only the ready ones, because it feeds a
 * picker. This screen exists for the opposite case — something has gone wrong and the person
 * wants to see what, and who is stranded on it (FR-033).
 */
export async function listMachines(workspaceId: string): Promise<MachineDTO[]> {
  return get<MachineDTO[]>(`/v1/workspaces/${workspaceId}/machines`)
}

/**
 * Set how many runs one machine may hold at once (FR-008).
 *
 * Answers with the machine as it now stands, so the screen redraws from the server's word
 * rather than from what it hoped it had written.
 */
/** Take a machine out of a workspace — and take its credential with it (FR-001d).
 *
 *  Not a tidy-up: every linked machine holds a live token, so this is the only way to revoke
 *  one. Agents that lived there are NOT deleted; they become unplaced, which has a defined
 *  meaning and a way back. */
export async function removeMachine(workspaceId: string, machineId: string): Promise<void> {
  await del(`/v1/workspaces/${workspaceId}/machines/${machineId}`)
}

/** Take a machine out of this workspace only: it keeps its token and its other workspaces
 *  (spec 004 FR-006e). Its owner or an owner of the workspace may. */
export async function takeMachineOut(workspaceId: string, machineId: string): Promise<void> {
  await del(`/v1/workspaces/${workspaceId}/machines/${machineId}/membership`)
}

/** Every machine the signed-in person owns (spec 004 FR-006b). */
export async function myMachines(): Promise<OwnedMachineDTO[]> {
  return get<OwnedMachineDTO[]>('/v1/me/machines')
}

/** The owner brings their own machine into a workspace they belong to (spec 004 FR-006b). */
export async function bringMachineIn(workspaceId: string, machineId: string): Promise<void> {
  await put<unknown>(`/v1/workspaces/${workspaceId}/machines/${machineId}/membership`, {})
}

export async function updateMachine(
  workspaceId: string,
  machineId: string,
  // Either or both; the name is the machine's, the same in every workspace it serves.
  body: { max_concurrent?: number; name?: string },
): Promise<MachineDTO> {
  return patch<MachineDTO>(`/v1/workspaces/${workspaceId}/machines/${machineId}`, body)
}

export interface InviteMariusBody {
  name: string
  /** What the agent is told to be. Goes down with every run (FR-007i). */
  instructions?: string
  /** What the team calls it among themselves. Never reaches the agent (FR-007j). */
  description?: string
  skills?: string[]
  skill_ids?: string[]
  /** Which tool runs this agent is not asked here: it follows from the workplace, and a
   *  runtime named on the wire could be one nothing can run (FR-007g1). */
  /** Where this agent will work. Required and fixed for life — an agent is never moved
   *  to another workplace afterwards (FR-007, FR-007f). */
  workplace_id: string
  /** What was picked out of what that workplace said its tool takes (FR-007k). A key it never
   *  offered, or a value outside a set it stated in full, is refused by the server. */
  runtime_options?: Record<string, string>
  /** Seat the newcomer as Workspace Agent on creation; a sitting host is demoted (#32). */
  is_workspace_agent?: boolean
}

/** Editable fields on an existing Marius (backend `UpdateMariusIn`). */
export interface UpdateMariusBody {
  name?: string
  /** How this agent behaves. An empty string is a real value — *no instructions of its own* —
   *  and is not the same as leaving the field out (FR-007m). */
  instructions?: string
  description?: string
  skills?: string[]
  /** The skills this agent carries, in full. A **shorter** list is how one is taken off: there
   *  is no per-skill remove door, and a whole list says *these and no others*. */
  skill_ids?: string[]
  adapter_type?: string
  adapter_config?: Record<string, unknown>
  /** What to change about how this agent runs (FR-007k). Only the settings named here are
   *  touched — leaving one out is not the same as clearing it — and an empty value means the
   *  tool's own default. It takes effect on the agent's **next** run: what it was set to is
   *  read when a machine claims a run, so one already out of the door keeps what it left with. */
  runtime_options?: Record<string, string>
}

/** What may be changed about how one agent runs, as the place it works at answered it.
 *
 *  Asked per agent rather than read off `listWorkplaces`: that list is for choosing where to
 *  put a *new* agent, so it holds only the places still taking work and never says which one
 *  an existing agent sits at. An empty list is ordinary — nothing to pick, tool defaults. */
export async function listAgentOptions(
  workspaceId: string,
  mariusId: string,
): Promise<PlacementOptionDTO[]> {
  return get<PlacementOptionDTO[]>(`/v1/workspaces/${workspaceId}/mariuses/${mariusId}/options`)
}

export async function inviteMarius(workspaceId: string, body: InviteMariusBody): Promise<MariusCreatedDTO> {
  return post<MariusCreatedDTO>(`/v1/workspaces/${workspaceId}/mariuses`, body)
}

export async function designateWorkspaceAgent(
  workspaceId: string,
  mariusId: string,
): Promise<MariusDTO> {
  return post<MariusDTO>(`/v1/workspaces/${workspaceId}/mariuses/${mariusId}/designate`, {})
}

export interface PlaceHostBody {
  workplace_id: string
  /** Saved in the same write as the placement. Left out, the host keeps what it has; an empty
   *  string is a real value — the person cleared the box. */
  instructions?: string
  /** The host's new name, saved in the same write (spec 003 FR-122, revised 2026-10-26). A
   *  name another agent here answers to is refused with `agent_name_taken`, and nothing of the
   *  step is kept. */
  name?: string
}

/**
 * Put the workspace's host on a runtime the person chose (spec 003 FR-125, FR-128).
 *
 * The only agent this door takes is the host, and only while it has nowhere to work: every
 * other agent keeps the runtime it was made on (`placement_is_fixed`). A host that already has
 * one is refused with `agent_already_placed`, and that refusal carries `cli_kind` and
 * `machine_name` in its params — the place it is at — so a second window can say where it went
 * instead of only that it failed (FR-127).
 */
export async function placeHost(
  workspaceId: string,
  mariusId: string,
  body: PlaceHostBody,
): Promise<MariusDTO> {
  return post<MariusDTO>(`/v1/workspaces/${workspaceId}/mariuses/${mariusId}/placement`, body)
}

export async function updateMarius(
  workspaceId: string,
  mariusId: string,
  body: Partial<UpdateMariusBody>,
): Promise<MariusDTO> {
  return patch<MariusDTO>(`/v1/workspaces/${workspaceId}/mariuses/${mariusId}`, body)
}

export async function deleteMarius(workspaceId: string, mariusId: string): Promise<void> {
  return del(`/v1/workspaces/${workspaceId}/mariuses/${mariusId}`)
}

/** Result of linking more skills to an agent (#74, FR-011c). */
export interface InstallSkillsDTO {
  marius_id: string
  /** The full merged skill-id list after the link (de-duped). */
  skill_ids: string[]
  /** Slugs of the newly linked skills. The agent installs them on its next run. */
  installed: string[]
}

/** Link additional skills to an agent. Nothing is pushed — they travel with the work. */
export async function installSkills(
  workspaceId: string,
  mariusId: string,
  skillIds: string[],
): Promise<InstallSkillsDTO> {
  return post<InstallSkillsDTO>(
    `/v1/workspaces/${workspaceId}/mariuses/${mariusId}/install-skills`,
    { skill_ids: skillIds },
  )
}

// The agent's run history — the system↔agent interaction log the detail view tracks (#72).
export async function listMariusRuns(workspaceId: string, mariusId: string): Promise<RunDTO[]> {
  return get<RunDTO[]>(`/v1/workspaces/${workspaceId}/mariuses/${mariusId}/runs`)
}

// All runs of a task (every wake/turn), newest history for the Room's trace backfill (#113).
export async function listTaskRuns(taskId: string): Promise<RunDTO[]> {
  return get<RunDTO[]>(`/v1/tasks/${taskId}/runs`)
}

// The durable per-run trace (assistant deltas, tool calls, …) — reused from the §8.1 trace API.
//
// `types` narrows to the kinds being looked for (FR-052) and `afterSeq` walks a long run by
// the number it stopped at rather than by an offset — the numbering is the run's own and does
// not shift when a late batch lands in the middle of one.
export async function listRunEvents(
  runId: string,
  opts?: { types?: string[]; afterSeq?: number; limit?: number },
): Promise<RunEventDTO[]> {
  const query = new URLSearchParams()
  for (const type of opts?.types ?? []) query.append('type', type)
  if (opts?.afterSeq !== undefined) query.set('after_seq', String(opts.afterSeq))
  if (opts?.limit !== undefined) query.set('limit', String(opts.limit))
  const suffix = query.toString() ? `?${query}` : ''
  return get<RunEventDTO[]>(`/v1/runs/${runId}/events${suffix}`)
}

/** One run on its own. The log page reads it to explain an EMPTY log: a run that produced
 *  nothing is a fact about the run — it timed out, it failed, it is still starting — and the
 *  screen that cannot say which blames the filter instead (T171, SC-013). */
export async function getRun(runId: string): Promise<RunDTO> {
  return get<RunDTO>(`/v1/runs/${runId}`)
}

// The rest of a long field — asked for only when a reader opens that one event (FR-049).
export async function readRunEventInFull(runId: string, seq: number): Promise<RunEventFullDTO> {
  return get<RunEventFullDTO>(`/v1/runs/${runId}/events/${seq}/full`)
}

// ── Labels ─────────────────────────────────────────────────────────────────────────────


// ── Skills ─────────────────────────────────────────────────────────────────────────────

export async function listSkills(workspaceId: string): Promise<SkillDTO[]> {
  return get<SkillDTO[]>(`/v1/workspaces/${workspaceId}/skills`)
}

export async function createManualSkill(
  workspaceId: string,
  body: { name: string; description?: string },
): Promise<SkillDTO> {
  return post<SkillDTO>(`/v1/workspaces/${workspaceId}/skills/manual`, body)
}

export async function importSkill(workspaceId: string, sourceUrl: string): Promise<SkillDTO> {
  // The backend clones the GitHub folder (detects SKILL.md, pulls that folder) and
  // persists the skill in one call — throws (404 with a detail message) on a bad URL
  // or a folder with no SKILL.md, so nothing is created unless the fetch succeeded.
  return post<SkillDTO>(`/v1/workspaces/${workspaceId}/skills/import`, { source_url: sourceUrl })
}

export async function deleteSkill(workspaceId: string, skillId: string): Promise<void> {
  return del(`/v1/workspaces/${workspaceId}/skills/${skillId}`)
}

// ── Tasks ───────────────────────────────────────────────────────────────────────────────

export async function listTasks(projectId: string): Promise<TaskDTO[]> {
  return get<TaskDTO[]>(`/v1/projects/${projectId}/tasks`)
}

export async function getTask(taskId: string): Promise<TaskDTO> {
  return get<TaskDTO>(`/v1/tasks/${taskId}`)
}

export async function createTask(
  projectId: string,
  body: {
    title: string
    description?: string
    status?: string
    priority?: string
    due_date?: string
    definition_of_done?: string
    assigned_marius_id?: string
  },
): Promise<TaskDTO> {
  return post<TaskDTO>(`/v1/projects/${projectId}/tasks`, body)
}

/** A seated project agent — the manual add-task assignee dropdown source (#82). */
export interface ProjectAgentDTO {
  marius_id: string
  name: string
  role_key: string
  liveness: string
  is_primary: boolean
}

export async function listProjectAgents(projectId: string): Promise<ProjectAgentDTO[]> {
  return get<ProjectAgentDTO[]>(`/v1/projects/${projectId}/agents`)
}

export async function updateTaskStatus(taskId: string, status: string, reason?: string): Promise<TaskDTO> {
  return post<TaskDTO>(`/v1/tasks/${taskId}/status`, { status, reason })
}

/** The patron rewriting a task after it exists (FR-070a). Takes effect immediately.
 *
 * Send only the keys you mean to change: the server reads which fields were present, so
 * an omitted key is left alone while `due_date: null` clears a deadline entered by
 * mistake. Spreading a whole task object in here would silently rewrite every field. */
export async function editTask(
  taskId: string,
  body: {
    title?: string
    description?: string | null
    priority?: string
    due_date?: string | null
    definition_of_done?: string | null
  },
): Promise<TaskDTO> {
  return patch<TaskDTO>(`/v1/tasks/${taskId}`, body)
}


/** Bring a closed task back. The reason is mandatory — the server refuses without it. */
export async function reopenTask(taskId: string, reason: string): Promise<TaskDTO> {
  return post<TaskDTO>(`/v1/tasks/${taskId}/reopen`, { reason })
}

export async function listTaskCriteria(taskId: string): Promise<CriterionDTO[]> {
  return get<CriterionDTO[]>(`/v1/tasks/${taskId}/criteria`)
}

/** Replace the whole yardstick. Refused (409) once the worker has started (FR-019). */
export async function setTaskCriteria(taskId: string, texts: string[]): Promise<CriterionDTO[]> {
  return put<CriterionDTO[]>(`/v1/tasks/${taskId}/criteria`, {
    items: texts.map((text) => ({ text })),
  })
}

// ── Output acceptance: the two signatures that close a task (spec 001 Story 3) ──
/** One recorded signature. `is_auto` marks one the auto-approval switch supplied. */
export interface ApprovalDTO {
  id: string
  task_id?: string | null
  /** True once the work went back: this signature no longer speaks for what is in review. */
  superseded?: boolean
  signer_kind: 'leader' | 'patron'
  signer_marius_id?: string | null
  signer_user_id?: string | null
  result: 'approve' | 'reject'
  reason?: string | null
  is_auto: boolean
  signed_at?: string | null
}

export async function listTaskApprovals(taskId: string): Promise<ApprovalDTO[]> {
  return get<ApprovalDTO[]>(`/v1/tasks/${taskId}/approvals`)
}

/**
 * The patron's signature. Refusing needs a reason — it becomes the worker's next action,
 * so an empty one leaves them nothing to fix (FR-040).
 */
export async function signTaskApproval(
  taskId: string,
  approve: boolean,
  reason?: string,
): Promise<TaskDTO> {
  return post<TaskDTO>(`/v1/tasks/${taskId}/approval`, { approve, reason: reason ?? null })
}

/** This patron's own auto-approval switch on one project. Off until they turn it on. */
export interface AutoApprovalDTO {
  project_id?: string | null
  user_id: string
  enabled: boolean
  updated_at?: string | null
}

export async function getAutoApproval(projectId: string): Promise<AutoApprovalDTO> {
  return get<AutoApprovalDTO>(`/v1/projects/${projectId}/auto-approval`)
}

export async function setAutoApproval(
  projectId: string,
  enabled: boolean,
): Promise<AutoApprovalDTO> {
  return put<AutoApprovalDTO>(`/v1/projects/${projectId}/auto-approval`, { enabled })
}

// ── Dependencies (blocked_by edges, #91) ─────────────────────────────────────
/** A task that blocks another (rendered in the blocked-by list). */
export interface BlockerDTO {
  id: string
  identifier?: string | null
  title: string
  status: string
}

/** A raw blocked_by edge — the board flags cards that have an unfinished blocker. */
export interface TaskDependencyEdgeDTO {
  task_id: string
  blocks_task_id: string
}

export async function listTaskDependencies(taskId: string): Promise<BlockerDTO[]> {
  return get<BlockerDTO[]>(`/v1/tasks/${taskId}/dependencies`)
}

/** Add a blocked_by edge (task waits on blocksTaskId); returns the refreshed blocker list. */
export async function addTaskDependency(taskId: string, blocksTaskId: string): Promise<BlockerDTO[]> {
  return post<BlockerDTO[]>(`/v1/tasks/${taskId}/dependencies`, { blocks_task_id: blocksTaskId })
}

export async function removeTaskDependency(taskId: string, blocksTaskId: string): Promise<void> {
  return del(`/v1/tasks/${taskId}/dependencies/${blocksTaskId}`)
}

export async function listProjectDependencies(projectId: string): Promise<TaskDependencyEdgeDTO[]> {
  return get<TaskDependencyEdgeDTO[]>(`/v1/projects/${projectId}/task-dependencies`)
}

/** The tallies a board card draws that are not fields on the task row. Tasks with nothing
 * to report are absent from the list — read a missing task as all zeroes. */
export interface TaskCardCountsDTO {
  task_id: string
  comments: number
  artifacts: number
  criteria_total: number
  criteria_passed: number
}

export async function listTaskCardCounts(projectId: string): Promise<TaskCardCountsDTO[]> {
  return get<TaskCardCountsDTO[]>(`/v1/projects/${projectId}/task-counts`)
}

// ── Comments ───────────────────────────────────────────────────────────────────────────

export async function listComments(taskId: string): Promise<CommentDTO[]> {
  return get<CommentDTO[]>(`/v1/tasks/${taskId}/comments`)
}

export async function postComment(taskId: string, body: string, mentions?: string[]): Promise<CommentDTO> {
  return post<CommentDTO>(`/v1/tasks/${taskId}/comments`, {
    body,
    author_kind: 'human',
    extra_mentions: mentions ?? [],
  })
}

// ── Artifacts ───────────────────────────────────────────────────────────────────────────

export async function listArtifacts(taskId: string): Promise<ArtifactDTO[]> {
  return get<ArtifactDTO[]>(`/v1/tasks/${taskId}/artifacts`)
}

export async function publishArtifact(
  taskId: string,
  name: string,
  kind: 'file' | 'link',
  uri?: string,
): Promise<ArtifactDTO> {
  return post<ArtifactDTO>(`/v1/tasks/${taskId}/artifacts`, { name, kind, uri })
}
/**
 * The bytes of one published artifact.
 *
 * Fetched through the same door every other call goes through — token, refresh-once and all —
 * and handed back as a blob rather than linked to directly: the route needs an Authorization
 * header, and a plain `<a href>` carries none, which is how the artifact link on the task
 * screen came to point at a store path that resolves to nothing.
 */
export async function downloadArtifact(taskId: string, artifactId: string): Promise<Blob> {
  const answered = await fetchWithAuth(`/v1/tasks/${taskId}/artifacts/${artifactId}/content`)
  if (!answered.ok) {
    await throwApiError(answered)
  }
  return answered.blob()
}


// ── Chat with Leader (project-level 1-1 chat · #82) ───────────────────────────────────────

export interface LeaderChatTurn {
  role: string // 'patron' | 'leader' | 'system'
  /**
   * The agent's English copy of the turn. For a `system` turn (a wake the platform
   * delivered) this is NOT what the patron reads — `code` + `params` are, rendered through
   * the phrase table, because the Leader and the patron read the same turn in two
   * different languages (Constitution VII).
   */
  text: string
  /** `system` turns only: the wake cause, as a code from the closed list. */
  code?: string | null
  /** `system` turns only: what fills the cause's placeholders. */
  params?: Record<string, string> | null
  ts?: string | null
  /** A person's turn: who said it (spec 005 FR-040). Absent on turns written before. */
  author_user_id?: string | null
  author_name?: string | null
}

/** The direct conversation with one agent (FR-007p), shared by everyone who may run it. */
export interface AgentChatTurn {
  role: 'patron' | 'agent' | string
  text: string
  ts?: string
  author_user_id?: string | null
  author_name?: string | null
}

export interface AgentChatDTO {
  marius_id: string
  /** Read live: an agent that cannot be reached cannot be written to. */
  agent_online: boolean
  state: string // 'idle' | 'thinking' | 'failed'
  transcript: AgentChatTurn[]
}

export async function getAgentChat(workspaceId: string, mariusId: string): Promise<AgentChatDTO> {
  return get<AgentChatDTO>(`/v1/workspaces/${workspaceId}/mariuses/${mariusId}/chat`)
}

export async function sendAgentChatMessage(
  workspaceId: string,
  mariusId: string,
  message: string,
): Promise<AgentChatDTO> {
  return post<AgentChatDTO>(`/v1/workspaces/${workspaceId}/mariuses/${mariusId}/chat/messages`, {
    message,
  })
}

export interface LeaderChatDTO {
  project_id?: string | null
  leader_marius_id?: string | null
  leader_name?: string | null
  leader_online: boolean
  state: string // 'idle' | 'thinking' | 'failed'
  transcript: LeaderChatTurn[]
  updated_at?: string | null
}

export async function getLeaderChat(projectId: string): Promise<LeaderChatDTO> {
  return get<LeaderChatDTO>(`/v1/projects/${projectId}/leader-chat`)
}

export async function sendLeaderChatMessage(
  projectId: string,
  message: string,
): Promise<LeaderChatDTO> {
  return post<LeaderChatDTO>(`/v1/projects/${projectId}/leader-chat/messages`, { message })
}


export async function listProposedTasks(projectId: string): Promise<TaskDTO[]> {
  return get<TaskDTO[]>(`/v1/projects/${projectId}/proposed-tasks`)
}

export async function approveTask(taskId: string): Promise<TaskDTO> {
  return post<TaskDTO>(`/v1/tasks/${taskId}/approve`, {})
}

export async function rejectTask(taskId: string): Promise<TaskDTO> {
  return post<TaskDTO>(`/v1/tasks/${taskId}/reject`, {})
}

// ── Onboarding (agent‑driven, question-window project setup · #61) ─────────────────────

export interface OnboardingTranscriptTurn {
  role: 'agent' | 'patron' | 'system'
  text: string
  ts?: string | null
}

export interface OnboardingQuestionOption {
  id: string
  label: string
}

/** The pending question the agent is asking — rendered as a tick-select window. */
export interface OnboardingQuestion {
  key?: string
  question: string
  options: OnboardingQuestionOption[]
  multi?: boolean
}

/** The final project draft the agent proposes once the interview is complete.
 *
 *  The project, and nothing about the team: the interview asks about what is being built, and
 *  who works on it is picked by the patron from their own agents afterwards (FR-007l). */
export interface OnboardingDraft {
  name: string
  objective: string
  success_metrics?: Record<string, unknown> | null
  target_date?: string | null
  context?: string | null
}

export interface OnboardingCollected {
  end_reason?: 'workspace_agent_silent' | 'workspace_agent_run_failed'
  phase?: 'asking' | 'complete'
  answers?: Record<string, string>
  pending_question?: OnboardingQuestion | null
  draft?: OnboardingDraft | null
}

export interface OnboardingDTO {
  id: string
  workspace_id?: string | null
  status: 'open' | 'finalized' | 'abandoned'
  transcript: OnboardingTranscriptTurn[]
  collected: OnboardingCollected
  created_project_id?: string | null
  created_at?: string | null
  updated_at?: string | null
}

export async function startOnboarding(workspaceId: string): Promise<OnboardingDTO> {
  return post<OnboardingDTO>(`/v1/workspaces/${workspaceId}/onboarding`, {})
}

export async function getActiveOnboarding(workspaceId: string): Promise<OnboardingDTO | null> {
  // 404 = no live chat; return null so the caller can open one.
  return getOrNull<OnboardingDTO>(`/v1/workspaces/${workspaceId}/onboarding/active`)
}

export async function getOnboarding(sessionId: string): Promise<OnboardingDTO> {
  return get<OnboardingDTO>(`/v1/onboarding/${sessionId}`)
}

export async function answerOnboarding(
  sessionId: string,
  answer: string,
  otherText?: string,
): Promise<OnboardingDTO> {
  return post<OnboardingDTO>(`/v1/onboarding/${sessionId}/answer`, {
    answer,
    other_text: otherText ?? null,
  })
}

export async function finalizeOnboarding(sessionId: string): Promise<OnboardingDTO> {
  return post<OnboardingDTO>(`/v1/onboarding/${sessionId}/finalize`, {})
}

export async function abandonOnboarding(sessionId: string): Promise<OnboardingDTO> {
  return post<OnboardingDTO>(`/v1/onboarding/${sessionId}/abandon`, {})
}

// ── Seating an agent on a project (system‑only) ───────────────────────────────────────

/** Which agent to seat. Where is said by *which door* is called, not by a field. */
export interface SeatAgentBody {
  marius_id: string
}

/** A live seat. A vacated seat is a deleted row, so there is no status to carry. */
export interface SeatGrantDTO {
  id: string
  project_id?: string | null
  role_key: string
  marius_id?: string | null
  granted_at?: string | null
  created_at?: string | null
}

export async function seatLeader(projectId: string, body: SeatAgentBody): Promise<SeatGrantDTO> {
  return post<SeatGrantDTO>(`/v1/projects/${projectId}/leader`, body)
}

export async function addProjectMember(projectId: string, body: SeatAgentBody): Promise<SeatGrantDTO> {
  return post<SeatGrantDTO>(`/v1/projects/${projectId}/members`, body)
}

export async function removeProjectMember(projectId: string, mariusId: string): Promise<void> {
  return del(`/v1/projects/${projectId}/members/${mariusId}`)
}

// ── SSE URLs (the streams themselves are fetched in sse.ts) ───────────────────────────────

export function workspaceEventsUrl(workspaceId: string): string {
  return `${API_BASE}/v1/workspaces/${workspaceId}/events`
}

export function taskStreamUrl(taskId: string): string {
  return `${API_BASE}/v1/tasks/${taskId}/stream`
}

// ── Task change log · patron inbox · project thresholds (spec 001) ────────────────────────

/** One line of a task's history (spec 001 §10). Follows the task, not a single run. */
export interface TaskLogEntryDTO {
  id: string
  task_id?: string | null
  seq: number
  kind: string
  actor_kind: string
  actor_marius_id?: string | null
  actor_user_id?: string | null
  before?: string | null
  after?: string | null
  reason?: string | null
  detail: Record<string, unknown>
  created_at?: string | null
}

/** A decision waiting on the calling patron (spec 001 §11). */
export interface InboxItemDTO {
  id: string
  workspace_id?: string | null
  project_id?: string | null
  task_id?: string | null
  kind: string
  status: string
  title: string
  body?: string | null
  reminder_tier: number
  attempt_dossier: Record<string, unknown>
  created_at?: string | null
  last_reminded_at?: string | null
  resolved_at?: string | null
  /** Who the letter went to (spec 005 FR-031), in the order the group was worked out, and
   *  why each of them is in it: `patron`, `agent_owner`, `owner`. Names come from the member
   *  list, so somebody who has left reads as a former member. */
  recipient_user_ids?: string[]
  recipient_marks?: Record<string, string[]>
  answered_by_user_id?: string | null
  answered_by_name?: string | null
  /** Spec 006 (R12): a letter about an automation opens it, at this run. */
  automation_id?: string | null
  automation_run_id?: string | null
}

/** Effective timing thresholds — the system floor with the project's overrides applied. */
export interface ThresholdsDTO {
  hang_suspect_seconds: number
  hang_grace_seconds: number
  orchestration_cadence_seconds: number
  due_soon_hours: number[]
  patron_reminder_hours: number[]
  level1_recovery_attempts: number
  rejection_round_cap: number
  orchestration_wakes_per_hour: number
  orchestration_max_stretch: number
  orchestration_max_interval_seconds: number
  orchestration_min_interval_seconds: number
  level2_handover_attempts: number
}

/** One thing the last orchestration sweep found on the board (spec 001 FR-052).
 *
 * FR-052 names three kinds. `'silent'` is retired and nothing produces it any more; it
 * stays in the union so sweeps recorded before the retirement still render. */
export interface SnagDTO {
  kind: 'silent' | 'due_soon' | 'blocked' | 'awaiting_leader'
  task_id: string
  identifier: string
  title: string
  mark_hours?: number | null
  /**
   * The agent's English copy of this snag, kept for the audit record of what actually went
   * out in the wake packet. NOT for display — the screen builds its own sentence from the
   * fields above so the patron reads it in their language (Constitution VII).
   */
  detail: string
}

/**
 * The Leader's last look at a project's board (spec 001 FR-052 → FR-055).
 *
 * Reports the sweep that actually happened rather than a list computed on read: a
 * recomputed list would look healthy while the loop behind it was dead.
 */
export interface OrchestrationDTO {
  last_swept_at: string | null
  next_sweep_at: string | null
  interval_seconds: number
  woke_leader: boolean
  skipped_reason: string | null
  snags: SnagDTO[]
}

export async function getTaskLog(taskId: string): Promise<TaskLogEntryDTO[]> {
  return get<TaskLogEntryDTO[]>(`/v1/tasks/${taskId}/log`)
}

/** `status` accepts `pending` (default), `resolved`, `void` or `all`.
 *
 * `void` is a letter whose project closed before anyone answered it — off the waiting
 * list, but never claimed as answered. */
export async function getInbox(params?: {
  status?: 'pending' | 'resolved' | 'void' | 'all'
  projectId?: string
}): Promise<InboxItemDTO[]> {
  const query = new URLSearchParams()
  if (params?.status) query.set('status', params.status)
  if (params?.projectId) query.set('project_id', params.projectId)
  const suffix = query.toString() ? `?${query.toString()}` : ''
  return get<InboxItemDTO[]>(`/v1/inbox${suffix}`)
}

/** Hand the project to another member to answer for (spec 005 FR-030). Owner or the current
 *  patron only; the letters still waiting on the project follow the new patron. */
export async function changeProjectPatron(projectId: string, userId: string): Promise<ProjectDetailDTO> {
  return patch<ProjectDetailDTO>(`/v1/projects/${projectId}/patron`, { user_id: userId })
}

export async function resolveInboxItem(itemId: string): Promise<InboxItemDTO> {
  return post<InboxItemDTO>(`/v1/inbox/${itemId}/resolve`, {})
}

/** The patron's answer to a Mức 3 escalation (FR-061a, FR-061e).
 *
 * One call, not "act then close": the answer is a single decision, so the server lands the
 * action and the closing of the letter under one commit. That is also what makes pressing
 * again safe — a letter that is already answered means this call does nothing at all. */
export async function answerInboxItem(
  itemId: string,
  body: { answer: 'reassign' | 'next_action' | 'cancel' | 'handled'; marius_id?: string; text?: string },
): Promise<InboxItemDTO> {
  return post<InboxItemDTO>(`/v1/inbox/${itemId}/answer`, body)
}

export async function getProjectOrchestration(
  projectId: string,
): Promise<OrchestrationDTO> {
  return get<OrchestrationDTO>(`/v1/projects/${projectId}/orchestration`)
}

export async function getProjectThresholds(projectId: string): Promise<ThresholdsDTO> {
  return get<ThresholdsDTO>(`/v1/projects/${projectId}/thresholds`)
}

/** Replace the project's overrides. Omit a field to keep the system floor for it. */
export async function setProjectThresholds(
  projectId: string,
  overrides: Partial<ThresholdsDTO>,
): Promise<ThresholdsDTO> {
  return put<ThresholdsDTO>(`/v1/projects/${projectId}/thresholds`, overrides)
}

// ── Project context · plan · phase (spec 001) ─────────────────────────────────────────────

/** One version of the five-part project brief (spec 001 §2). */
export interface ProjectContextDTO {
  id: string
  project_id?: string | null
  version: number
  objective: string
  background: string
  constraints: string
  scope: string
  principles: string
  approval_status: string
  approved_at?: string | null
  approved_by_user_id?: string | null
  created_at?: string | null
  updated_at?: string | null
}

/** The brief in force, plus one awaiting the patron if the Leader submitted a change. */
export interface ProjectContextViewDTO {
  approved: ProjectContextDTO | null
  pending: ProjectContextDTO | null
}

export interface PlanItemDTO {
  id: string
  title: string
  description: string
  order: number
  definition_of_done: string
  depends_on: string[]
}

export interface PlanDTO {
  id: string
  project_id?: string | null
  version: number
  summary: string
  risks: string
  milestones: string
  status: string
  patron_note?: string | null
  submitted_at?: string | null
  decided_at?: string | null
  decided_by_user_id?: string | null
  items: PlanItemDTO[]
  created_at?: string | null
  updated_at?: string | null
}

/** The patron's three choices at the plan gate (FR-013). */
export type PlanDecisionValue = 'duyet' | 'yeu_cau_chinh' | 'hoi_lai'

export async function getProjectContext(projectId: string): Promise<ProjectContextViewDTO> {
  return get<ProjectContextViewDTO>(`/v1/projects/${projectId}/context`)
}

export async function approveProjectContext(
  projectId: string,
  approve: boolean,
  note?: string,
): Promise<ProjectContextDTO> {
  return post<ProjectContextDTO>(`/v1/projects/${projectId}/context/approve`, { approve, note })
}

/** 404 when the Leader has not submitted a plan yet — the caller renders the empty state. */
export async function getProjectPlan(projectId: string): Promise<PlanDTO> {
  return get<PlanDTO>(`/v1/projects/${projectId}/plan`)
}

export async function decideProjectPlan(
  projectId: string,
  decision: PlanDecisionValue,
  note?: string,
): Promise<PlanDTO> {
  return post<PlanDTO>(`/v1/projects/${projectId}/plan/decision`, { decision, note })
}

/** The third answer to a finished batch: another one (FR-043a).
 *
 * One call, not "close the letter, then go and tell the Leader": the server closes the
 * wrap-up letter and wakes the Leader with the note as a single decision. `answered` is false
 * when the letter had already been answered — nobody was called a second time. */
export async function openNextBatch(projectId: string, note?: string): Promise<{ answered: boolean }> {
  return post<{ answered: boolean }>(`/v1/projects/${projectId}/next-batch`, { note: note || null })
}

export async function changeProjectPhase(
  projectId: string,
  targetPhase: string,
  reason?: string,
): Promise<ProjectDetailDTO> {
  return post<ProjectDetailDTO>(`/v1/projects/${projectId}/phase`, {
    target_phase: targetPhase,
    reason,
  })
}

// ── Spec 006: automations ────────────────────────────────────────────────────────────────

export type AutomationKind = 'basic' | 'workflow'
export type AutomationTrigger = 'schedule' | 'webhook'
export type AutomationStatus = 'active' | 'paused' | 'archived'
export type AutomationVisibility = 'private' | 'workspace'

export interface AutomationLastRunDTO {
  id: string
  status: string
  source: string
  reason_code?: string | null
  reason_params?: Record<string, string> | null
  created_at?: string | null
  finished_at?: string | null
  excerpt?: string | null
}

/** One row of the list. Never carries a secret: no URL, no key (FR-050). */
export interface AutomationListItemDTO {
  id: string
  workspace_id: string
  name: string
  kind: AutomationKind
  trigger_mode: AutomationTrigger
  cron?: string | null
  timezone: string
  status: AutomationStatus
  status_reason_code?: string | null
  visibility: AutomationVisibility
  created_by: string
  can_manage: boolean
  next_run_at?: string | null
  last_run?: AutomationLastRunDTO | null
}

export interface AutomationDTO extends AutomationListItemDTO {
  can_set_visibility: boolean
  prompt?: string | null
  place_id?: string | null
  skill_ids: string[]
  options: Record<string, string>
  draft_graph?: Record<string, unknown> | null
  live_graph?: Record<string, unknown> | null
  graph_version: number
  // Workflow, managers only: what is wrong with the draft as it stands (FR-036).
  draft_errors: WorkflowError[]
  event_filters: WebhookEventFilter[]
  config_warnings: { code: string; params?: Record<string, string> }[]
  api_enabled: boolean
  // Never a secret (FR-050): whether there is a URL, its last four characters for a manager,
  // and whether signing is on.
  has_webhook: boolean
  webhook_hint?: string | null
  signing_enabled: boolean
  created_at?: string | null
  updated_at?: string | null
}

/** One event-filter row (FR-055): an event name and, optionally, the actions that count. */
export interface WebhookEventFilter {
  event: string
  actions: string[]
}

export interface AutomationWrite {
  name?: string
  place_id?: string
  skill_ids?: string[]
  options?: Record<string, string>
  prompt?: string
  trigger_mode?: AutomationTrigger
  cron?: string | null
  timezone?: string
  visibility?: AutomationVisibility
  event_filters?: WebhookEventFilter[]
}

export async function listAutomations(
  workspaceId: string,
  { archived = false }: { archived?: boolean } = {},
): Promise<AutomationListItemDTO[]> {
  return get<AutomationListItemDTO[]>(
    `/v1/workspaces/${workspaceId}/automations${archived ? '?archived=true' : ''}`,
  )
}

export async function createAutomation(
  workspaceId: string,
  body: AutomationWrite & { kind: AutomationKind; name: string },
): Promise<AutomationDTO> {
  return post<AutomationDTO>(`/v1/workspaces/${workspaceId}/automations`, body)
}

export async function getAutomation(automationId: string): Promise<AutomationDTO> {
  return get<AutomationDTO>(`/v1/automations/${automationId}`)
}

export async function updateAutomation(
  automationId: string,
  body: AutomationWrite,
): Promise<AutomationDTO> {
  return patch<AutomationDTO>(`/v1/automations/${automationId}`, body)
}

/** Keep a Workflow's draft as it is, right or wrong; its faults come back as `draft_errors`. */
export async function saveWorkflowGraph(automationId: string, graph: WorkflowGraph): Promise<AutomationDTO> {
  return put<AutomationDTO>(`/v1/automations/${automationId}/graph`, { graph })
}

/** Check the draft and, when it holds, make it the graph every run walks. A draft that does not
 *  hold is refused with `workflow_invalid` and the list of what is wrong (`ApiError.errors`). */
export async function changeAutomationState(id: string, action: 'pause' | 'archive' | 'take-over' | 'enable'): Promise<AutomationDTO> {
  return post<AutomationDTO>(`/v1/automations/${id}/${action}`, {})
}

export async function enableAutomation(automationId: string): Promise<AutomationDTO> {
  return changeAutomationState(automationId, 'enable')
}

/** The next five times a schedule fires, as the server reads it in the automation's zone. */
export async function previewSchedule(
  workspaceId: string,
  cron: string,
  timezone: string,
): Promise<{ next: string[] }> {
  return post<{ next: string[] }>(`/v1/workspaces/${workspaceId}/automations/schedule-preview`, {
    cron,
    timezone,
  })
}

// ── Spec 006: automation runs (US1) ──────────────────────────────────────────────────────

export type AutomationRunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'skipped' | 'cancelled'
export type AutomationRunSource = 'schedule' | 'webhook' | 'manual' | 'replay' | 'api'

/** One run. In a list `output_text` is left out and `excerpt` carries its opening. */
export interface AutomationRunDTO {
  id: string
  automation_id: string
  source: AutomationRunSource
  status: AutomationRunStatus
  reason_code?: string | null
  reason_params?: Record<string, string | number> | null
  started_by_user_id?: string | null
  trigger_at?: string | null
  input_text?: string | null
  input_payload?: unknown
  output_text?: string | null
  excerpt?: string | null
  missed_count?: number | null
  created_at?: string | null
  started_at?: string | null
  finished_at?: string | null
  agent_run_ids: string[]
  files: AutomationRunFileDTO[]
  blocks: AutomationBlockResultDTO[]
  // Workflow, detail only: the graph this run walks, as it was when the run began.
  graph?: WorkflowGraph | null
  can_manage: boolean
}

export type AutomationBlockStatus = 'running' | 'completed' | 'failed' | 'not_reached'

/** What one Workflow block did in one run, once per loop iteration (FR-071). */
export interface AutomationBlockResultDTO {
  block_key: string
  iteration: number
  status: AutomationBlockStatus
  input?: Record<string, unknown> | null
  output?: Record<string, unknown> | null
  run_id?: string | null
  reason_code?: string | null
  reason_params?: Record<string, string> | null
  started_at?: string | null
  finished_at?: string | null
}

/** A file a run handed back (FR-015). */
export interface AutomationRunFileDTO {
  id: string
  name: string
  byte_size: number
  media_type: string
  content_hash: string
  created_at?: string | null
}

/** The bytes of one file a run handed back, through the authenticated door (see
 *  `downloadArtifact`: a plain link carries no Authorization header). */
export async function downloadAutomationRunFile(runId: string, fileId: string): Promise<Blob> {
  const answered = await fetchWithAuth(`/v1/automation-runs/${runId}/files/${fileId}/content`)
  if (!answered.ok) {
    await throwApiError(answered)
  }
  return answered.blob()
}

/** An automation set to run on one of the caller's machines (FR-011): name and creator only. */
export interface MachineAutomationDTO {
  automation_id: string
  name: string
  created_by_name: string
  workspace_id: string
}

/** What automations run on this machine — answered for its owner alone. */
export async function listMachineAutomations(machineId: string): Promise<MachineAutomationDTO[]> {
  return get<MachineAutomationDTO[]>(`/v1/machines/${machineId}/automations`)
}

export async function runAutomation(automationId: string, inputText?: string): Promise<AutomationRunDTO> {
  return post<AutomationRunDTO>(`/v1/automations/${automationId}/runs`, {
    input_text: inputText?.trim() ? inputText : null,
  })
}

export async function listAutomationRuns(
  automationId: string,
  { before, limit = 50 }: { before?: string; limit?: number } = {},
): Promise<AutomationRunDTO[]> {
  const q = new URLSearchParams({ limit: String(limit) })
  if (before) q.set('before', before)
  return get<AutomationRunDTO[]>(`/v1/automations/${automationId}/runs?${q.toString()}`)
}

export async function getAutomationRun(runId: string): Promise<AutomationRunDTO> {
  return get<AutomationRunDTO>(`/v1/automation-runs/${runId}`)
}

export async function cancelAutomationRun(runId: string): Promise<AutomationRunDTO> {
  return post<AutomationRunDTO>(`/v1/automation-runs/${runId}/cancel`, {})
}

/** The message a manual run would send to the agent now: the prompt and the English frame. */
export async function previewAutomationPrompt(automationId: string): Promise<{ prompt: string }> {
  return get<{ prompt: string }>(`/v1/automations/${automationId}/prompt-preview`)
}

// ── Spec 006: webhooks (US2) ─────────────────────────────────────────────────────────────

export type AutomationSecretKind = 'webhook' | 'signing' | 'api_key'

export interface AutomationSecretDTO {
  kind: AutomationSecretKind
  value: string
  /** The webhook's path on this server, for the URL to copy. */
  url_path?: string | null
}

/** A secret's full value. Managers only; never kept in a list or a detail. */
export async function getAutomationSecret(automationId: string, kind: AutomationSecretKind): Promise<AutomationSecretDTO> {
  return get<AutomationSecretDTO>(`/v1/automations/${automationId}/secrets/${kind}`)
}

export async function rotateAutomationSecret(automationId: string, kind: AutomationSecretKind): Promise<AutomationSecretDTO> {
  return post<AutomationSecretDTO>(`/v1/automations/${automationId}/secrets/${kind}/rotate`, {})
}

export async function setAutomationApi(automationId: string, enabled: boolean): Promise<AutomationDTO> {
  return put<AutomationDTO>(`/v1/automations/${automationId}/api`, { enabled })
}

export async function setAutomationSigning(automationId: string, enabled: boolean): Promise<AutomationDTO> {
  return put<AutomationDTO>(`/v1/automations/${automationId}/signing`, { enabled })
}

export type DeliveryResponse = 'accepted' | 'skipped' | 'ignored' | 'duplicate' | 'rejected' | 'invalid'

/** One request an outside system sent. `payload` and `headers` come with the detail only. */
export interface DeliveryDTO {
  id: string
  automation_id: string
  received_at?: string | null
  event: string
  action?: string | null
  signature: 'none' | 'valid' | 'invalid'
  idempotency_key?: string | null
  response_status: DeliveryResponse
  http_status: number
  reason_code?: string | null
  automation_run_id?: string | null
  duplicate_of?: string | null
  replay_of?: string | null
  payload?: unknown
  headers: Record<string, string>
  can_replay: boolean
}

export async function listDeliveries(
  automationId: string,
  { before, limit = 50 }: { before?: string; limit?: number } = {},
): Promise<DeliveryDTO[]> {
  const q = new URLSearchParams({ limit: String(limit) })
  if (before) q.set('before', before)
  return get<DeliveryDTO[]>(`/v1/automations/${automationId}/deliveries?${q.toString()}`)
}

export async function getDelivery(deliveryId: string): Promise<DeliveryDTO> {
  return get<DeliveryDTO>(`/v1/automation-deliveries/${deliveryId}`)
}

export async function replayDelivery(deliveryId: string): Promise<DeliveryDTO> {
  return post<DeliveryDTO>(`/v1/automation-deliveries/${deliveryId}/replay`, {})
}
