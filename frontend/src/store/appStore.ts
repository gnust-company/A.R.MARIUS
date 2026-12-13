import type { WorkspaceRole } from '../lib/permissions'
import { create } from 'zustand'

import { getToken, signOut } from '@/lib/auth'
import { desktopSignedIn } from '@/lib/desktop'
import * as api from '@/lib/api'
import type { OnboardingCollected, OnboardingDraft, OnboardingQuestion } from '@/lib/api'
import {
  artifactToVM,
  cardCountsToVM,
  commentToVM,
  criterionToVM,
  mariusToVM,
  onboardingToVM,
  projectDetailToVM,
  PRIORITY_TO_DTO,
  projectToVM,
  skillToVM,
  taskToVM,
  userToVM,
  workspaceToVM,
} from '@/lib/mappers'
import { loadTaskTrace } from '@/lib/trace'

/** Replace an item by id, or append it. Used to upsert hydrated entities into the store. */
function upsertById<T extends { id: string }>(list: T[], item: T): T[] {
  const idx = list.findIndex((x) => x.id === item.id)
  if (idx === -1) return [...list, item]
  const copy = [...list]
  copy[idx] = item
  return copy
}

/** Load a project's tasks and attach everything a board card draws that is not a field on
 * the task row: the `blocked_by` edges (#91), and the criteria/comment/artifact tallies
 * (T177).
 *
 * The tallies used to be missing outright. A card reads them off `comments`/`artifacts`/
 * `checklist`, which only `hydrateTask` ever fills — and `hydrateTask` is the single-task
 * screen. So on the board those arrays were empty for every card, on every load, and three
 * of the four badges could not appear at all. Three project-wide reads, not three per
 * card: the board re-runs this on every push. */
async function loadProjectTasksWithDeps(projectId: string): Promise<Task[]> {
  const [taskDtos, edges, counts] = await Promise.all([
    api.listTasks(projectId),
    api.listProjectDependencies(projectId),
    api.listTaskCardCounts(projectId),
  ])
  const byTask = new Map<string, string[]>()
  for (const e of edges) {
    const arr = byTask.get(e.task_id) ?? []
    arr.push(e.blocks_task_id)
    byTask.set(e.task_id, arr)
  }
  const countsByTask = new Map(counts.map((c) => [c.task_id, cardCountsToVM(c)]))
  return taskDtos.map((dto) => ({
    ...taskToVM(dto),
    dependencies: byTask.get(dto.id) ?? [],
    // A task the server left out has none of anything, which is what EMPTY_CARD_COUNTS says.
    cardCounts: countsByTask.get(dto.id) ?? EMPTY_CARD_COUNTS,
  }))
}

/** Merge incoming list-level projects into the store without clobbering richer
 * detail-level entries (e.g. a project already opened via `hydrateProject`, which
 * carries seats). Existing entries win; incoming ones are added. */
function mergeProjects(existing: Project[], incoming: Project[]): Project[] {
  const map = new Map(existing.map((p) => [p.id, p]))
  for (const p of incoming) if (!map.has(p.id)) map.set(p.id, p)
  return [...map.values()]
}

/** Refresh ONE workspace's project slice from a list-level fetch while preserving any
 * detail-level fields already loaded via `hydrateProject`. A bare list refresh must NOT blank
 * an opened project's `seats` array — doing so re-triggered the Roster loading gate forever
 * and reset the project card to 0/0 (#70). List-level fields (name/status/objective/counts)
 * take the fresh value; `seats`/`githubUrl` are kept from the existing detail entry. */
function mergeWorkspaceProjects(
  existing: Project[],
  workspaceId: string,
  incoming: Project[],
): Project[] {
  const byId = new Map(existing.map((p) => [p.id, p]))
  const refreshed = incoming.map((p) => {
    const prev = byId.get(p.id)
    return prev?.seats
      ? { ...p, seats: prev.seats, githubUrl: prev.githubUrl ?? p.githubUrl }
      : p
  })
  return [...existing.filter((p) => p.workspaceId !== workspaceId), ...refreshed]
}

// Persist the active workspace across reloads so a hard refresh on `/projects` (whose URL
// carries no workspace id) doesn't drop the user out of context.
const ACTIVE_WS_KEY = 'armarius.activeWorkspace'
function loadActiveWorkspace(): string | null {
  try {
    return localStorage.getItem(ACTIVE_WS_KEY)
  } catch {
    return null
  }
}
function saveActiveWorkspace(id: string | null): void {
  try {
    if (id) localStorage.setItem(ACTIVE_WS_KEY, id)
    else localStorage.removeItem(ACTIVE_WS_KEY)
  } catch {
    // storage unavailable — non-fatal
  }
}

// ── Types ───────────────────────────────────────────

/** What an agent is, as far as a screen is concerned — and it is only ever liveness.
 *
 *  There used to be three more: `invited`, `pending`, `revoked`, read off an invite
 *  lifecycle. Nothing has produced one since the approval step went away and every agent
 *  started life approved; the lifecycle itself is gone now too, along with the token whose
 *  minting was the only moment it ever marked (FR-014a). */
export type AgentStatus = 'idle' | 'working' | 'offline' | 'online'

/** One place an agent can be put to work — an agent CLI on one of the patron's machines.
 *  The screen only ever sees the ready ones, so there is no state to render here. */
export interface WorkplaceChoice {
  id: string
  cliKind: string
  machineName: string
  /** Whose machine it is when not the viewer's (spec 005 FR-026); only owners are offered one. */
  machineOwnerName?: string
  onSomeoneElsesMachine?: boolean
  /** What may be set on an agent put here (FR-007k). Empty is ordinary and means this
   *  workplace offers nothing to choose — its agents run on the tool's own defaults. */
  options: PlacementOption[]
}

/** One setting a person picks for an agent, and what this workplace's tool takes for it. */
export interface PlacementOption {
  key: string
  values: string[]
  /** `tool_declared` and `known_names` are closed lists; anything else is a suggestion the person
   *  may go past. */
  source: string
  /** Readable names for values, as the tool gave them (`Opus 5.5`). */
  labels?: Record<string, string>
  /** Picking a value narrows another setting, by that setting's key, to these values. */
  narrows?: Record<string, Record<string, string[]>>
}

export interface Marius {
  id: string
  name: string
  displayName?: string
  role: string
  avatar?: string
  status: AgentStatus
  workspaceId: string
  projectIds: string[]
  description?: string
  /** How this agent behaves. Since roles by project were removed this is the only thing that
   *  says it (FR-007l), and it is editable on the agent screen (FR-007m). */
  instructions?: string
  /** The product's half of the prompt, for the one agent the product made. Read-only: shown
   *  so an owner can see what their host is already told, never so they can delete it. */
  systemInstructions?: string
  skills?: string[]
  /** Ids of the skills this agent carries — what a *remove* has to send back a shorter list of. */
  skillIds?: string[]
  adapterType?: string
  /** What this agent is set to, out of what its workplace offers (FR-007k). Empty means
   *  nothing was picked and its tool runs on its own defaults. */
  runtimeOptions: Record<string, string>
  /** Which agent CLI, on which machine, this agent works at (FR-007o). Undefined when it
   *  works nowhere. */
  runtime?: { cli_kind: string; machine_name: string }
  isWorkspaceAgent?: boolean
  lastSeen?: string
  /** Code for why this agent has nowhere to work (FR-006c). Undefined when it does. */
  offlineReason?: string
  roleKey?: string
  /** Who made it, and who may run it (spec 005 FR-020 → FR-023). */
  ownerUserId?: string
  access?: 'private' | 'workspace' | 'selected'
  grantedUserIds?: string[]
  /** Whether the signed-in person may give it work, seat it, mention it or chat to it. Every
   *  picker filters on this; the directory still lists everything for the owners to manage. */
  canRun?: boolean
  suspended?: boolean
}

/** What a board card draws besides the task's own fields.
 *
 * A separate count rather than `task.comments.length` because the two loaders disagree by
 * design: the board loads task rows only, the single-task screen loads the full arrays. The
 * card reading the arrays meant it drew nothing on the board, ever (T177). Both loaders fill
 * this, so there is one number and one place it comes from. */
export interface TaskCardCounts {
  comments: number
  artifacts: number
  criteriaTotal: number
  criteriaPassed: number
}

export const EMPTY_CARD_COUNTS: TaskCardCounts = {
  comments: 0,
  artifacts: 0,
  criteriaTotal: 0,
  criteriaPassed: 0,
}

export interface Task {
  id: string
  title: string
  description?: string
  status: TaskStatus
  priority: Priority
  projectId: string
  assigneeId?: string
  seatId?: string
  identifier?: string
  parentId?: string | null
  dependencies?: string[]
  artifacts?: TaskArtifact[]
  trace?: TraceEvent[]
  comments?: TaskComment[]
  checklist?: ChecklistItem[]
  cardCounts?: TaskCardCounts
  definitionOfDone?: string
  /** Hạn chót (FR-070a). Người chủ sửa được, và xoá được. */
  dueDate?: string | null
  /** Why the task sits where it does — mandatory on blocked/cancelled/send-back (FR-030). */
  statusReason?: string
  /** The approved plan item that makes this task in scope (FR-027); absent = outside it. */
  planItemId?: string
  /** What is going to move it forward (FR-056). */
  drive?: string
  /** Which shape of that drive, worded on screen by `driveText` — `blocked_by_task` covers
   *  waiting behind another task and waiting for a free machine (FR-008a, FR-008b). */
  driveCode?: string
  /** The safety net dropped a flag: every door into `done` is sealed (FR-058). */
  stalled?: boolean
  /** Which stall it is, as a code — worded on screen by `stallText` (T200). */
  stalledReasonCode?: string
  createdAt: string
  updatedAt?: string
}

/** A patch, or a function over the whole task. The store merges a patch onto the
 * current task — which is what every call site has always passed. */
export type TaskUpdate = Partial<Task> | ((prev: Task) => Task)

/** Bản vá người chủ gửi lên. Mọi trường đều tuỳ chọn; `null` là xoá. */
export interface TaskEditPatch {
  title?: string
  description?: string | null
  priority?: Priority
  dueDate?: string | null
  definitionOfDone?: string | null
}

export type TaskStatus = 'pending' | 'in-progress' | 'review' | 'done' | 'cancelled' | 'todo' | 'in_review' | 'in_progress' | 'backlog' | 'blocked' | 'draft'
export type Priority = 'low' | 'normal' | 'high' | 'urgent' | 'P0' | 'P1' | 'P2' | 'P3'

// Backend draft-task status — a Leader-proposed draft only promotes to `todo` on Patron
// approval in the Leader chat (#82).
// Alias kept so the mappers module can speak the backend artifact shape generically.
export type Artifact = TaskArtifact

export interface TaskArtifact {
  id: string
  taskId: string
  type: 'file' | 'code' | 'doc' | 'link'
  title: string
  name?: string
  content?: string
  url?: string
  path?: string
}

/** What a caller can actually supply when publishing: the server mints id/taskId. */
export type NewArtifact = Pick<TaskArtifact, 'type'> &
  Partial<Pick<TaskArtifact, 'name' | 'title' | 'url' | 'content'>>

export type TraceEventType =
  | 'run.delta'
  | 'run.tool'
  | 'run.usage'
  | 'run.complete'
  | 'run.error'
  | 'agent.comment'
  | 'agent.status'
  // legacy shapes kept so older fixtures still type-check
  | 'thought'
  | 'tool_call'
  | 'tool_result'
  | 'message'
  | 'comment'
  | 'status_change'

export interface TraceEvent {
  id: string
  taskId: string
  type: TraceEventType
  agentId?: string
  content: string
  timestamp: string
  model?: string
  tokens?: { input?: number; output?: number; used?: number; total?: number; prompt?: number; completion?: number }
  toolName?: string
  args?: Record<string, unknown>
  /** The daemon says what went wrong as a code plus its details, never as a sentence
   *  (Constitution VII). The sentence is built here, in the reader's own language. */
  code?: string
  codeParams?: Record<string, unknown>
  /** Why part of this event is missing, and how big the whole thing was (FR-043b, FR-047).
   *  Two reasons that look alike on screen and mean opposite things, so they are kept apart. */
  omission?: { reason: string; originalBytes?: number }
  /** A secret was masked out of this event on the user's machine before it left (FR-048). */
  redacted?: boolean
}

export interface TaskComment {
  id: string
  taskId: string
  authorId: string
  authorName?: string
  content: string
  timestamp: string
}

/** The five project phases (spec 001 FR-001). A full roster opens *planning*, not work. */
export type ProjectPhase = 'setup' | 'planning' | 'operating' | 'maintaining' | 'closed'

/** One line of a task's history (spec 001 §10) — follows the task, not one agent run. */
export interface TaskLogEntryVM {
  id: string
  taskId: string
  seq: number
  kind: string
  actorKind: 'user' | 'agent' | 'system'
  actorId?: string
  before?: string
  after?: string
  reason?: string
  detail: Record<string, unknown>
  timestamp: string
}

/** A decision parked on the current patron (spec 001 §11). */
export interface InboxItemVM {
  id: string
  workspaceId?: string
  projectId?: string
  taskId?: string
  kind: string
  status: 'pending' | 'resolved'
  title: string
  body?: string
  /** 0 → 1 → 2 → 3 as the thinning reminders go out (FR-065). */
  reminderTier: number
  /** Only on escalations: what was tried, and the exact question to answer (FR-061). */
  attemptDossier: Record<string, unknown>
  createdAt: string
  lastRemindedAt?: string
  resolvedAt?: string
  /** Spec 006 (R12): a letter about an automation opens it, at this run. */
  automationId?: string
  automationRunId?: string
}

export interface ChecklistItem {
  id: string
  text: string
  done: boolean
  /** The score (FR-019). `done` is kept in step with it for the older checklist UI. */
  result?: 'unrated' | 'passed' | 'failed'
  /** Which published artifact proves this criterion. */
  evidenceArtifactId?: string
}

export interface ProjectSeat {
  id: string
  projectId: string
  mariusId: string | null
  role: string
}

export interface DraftTask {
  title: string
  description?: string
  priority?: Priority
  assigneeId?: string
  dependencies?: string[]
  checklist?: ChecklistItem[]
  workers?: DraftWorker[]
}

export interface DraftWorker {
  mariusId: string
  role: string
}

// ── Onboarding view-model (backend OnboardingOut → UI) ───────────────────────────────
// The agent-assisted project-setup chat. The Workspace Agent runs a scripted playbook
// (greet → propose the project → confirm); `finalize` creates a real project and the
// store swaps the session for the new project id.
export interface OnboardingTurn {
  id: string
  role: 'agent' | 'patron' | 'system'
  text: string
  timestamp: string
}

export interface OnboardingSessionVM {
  id: string
  workspaceId: string
  status: 'open' | 'finalized' | 'abandoned'
  transcript: OnboardingTurn[]
  collected: OnboardingCollected
  /** 'asking' while the agent is interviewing; 'complete' once a draft is ready to confirm. */
  phase: 'asking' | 'complete'
  /** The current tick-select question, or null when none is pending. */
  pendingQuestion: OnboardingQuestion | null
  /** The proposed project, present once the interview is complete. */
  draft: OnboardingDraft | null
  createdProjectId?: string
}

export interface SkillFile {
  /**
   * Path inside the skill bundle — the file's identity. The API keys files by it
   * (`files: Record<path, content>`), and the editor adds, selects and deletes by
   * it, so it is the one field that is always present.
   */
  path: string
  content?: string
  language?: string
  /**
   * Set when the file came from the API; a file the editor has just added has
   * neither until it is saved and mapped back. Nothing reads them today.
   */
  id?: string
  name?: string
  description?: string
  code?: string
  workspaceId?: string
}

export interface Skill {
  id: string
  /** Stable URL-safe id: the directory a skill is written into on a machine. */
  slug?: string
  name: string
  description?: string
  mariusId?: string
  workspaceId?: string
  type?: 'github' | 'custom'
  /** Present for GitHub-imported skills; absent for manual ones. */
  sourceUrl?: string
  /** Never absent — `skillToVM` always builds it, empty at worst. */
  files: SkillFile[]
}

export interface Workspace {
  id: string
  name: string
  /** The signed-in person's role here (spec 005). Undefined only before the server answered. */
  myRole?: WorkspaceRole
  ownerNames: string[]
  description?: string
  /** The designated host Marius (Workspace Agent) — undefined until one is seated (#32). */
  workspaceAgentId?: string
}

export interface Project {
  id: string
  name: string
  /** JIRA-style KEY — prefix of task identifiers "{key}-{n}". */
  key?: string
  description?: string
  workspaceId: string
  seatIds?: string[]
  seats?: ProjectSeat[]
  // List-view seat fill (from `ProjectOut`) — the card's fallback when no detail `seats`
  // array is loaded. Detail hydration (`seats`) is authoritative when present.
  seatsTotal?: number
  seatsFilled?: number
  /**
   * Five project phases (spec 001): setup → planning → operating ⇄ maintaining → closed.
   * Never absent — `projectPhaseFromDTO` falls back to `setup` for anything it
   * cannot recognise, so every mapped project carries a phase.
   */
  status: ProjectPhase
  definitionOfDone?: string
  objective?: string
  githubUrl?: string
  /** Who answers for the project (spec 005 FR-030); its letters go to them. */
  patronUserId?: string
  createdAt?: string
}

export interface User {
  id: string
  name: string
  email?: string
  avatar?: string
  defaultWorkspaceId?: string
  /** How far through the three first steps, and whether they are done with them. Read from
   *  the server rather than the browser: those steps are once for an account, not once per
   *  device (FR-104). Absent on an older server means *leave this person alone*. */
  onboardingStep: number
  onboarded: boolean
}

export interface ChatMessage {
  id: string
  taskId: string
  senderId: string
  content: string
  timestamp: string
}


// ── Store interface ─────────────────────────────────

interface AppStoreState {
  // Data
  currentUser: User | null
  workspaces: Workspace[]
  projects: Project[]
  mariuses: Marius[]
  tasks: Task[]
  skills: Skill[]
  messages: ChatMessage[]
  comments: TaskComment[]
  traceEvents: TraceEvent[]
  activeWorkspaceId: string | null
  activeOnboarding: OnboardingSessionVM | null
  sseConnected: boolean
  sidebarCollapsed: boolean
  /** The navigation drawer below desktop width (phone drawer, tablet overlay). */
  navDrawerOpen: boolean
  /** How many inbox letters are waiting on the patron right now (FR-061).
   *
   *  Lives in the store rather than on the Inbox page because the sidebar needs it too, and the
   *  dot beside *Hộp thư Patron* used to be a literal `true` in the nav table — a lamp that was
   *  always on, which is the same as no lamp. Read once and then kept true by the inbox channel;
   *  never polled (Hiến pháp — Điều IV). */
  inboxPending: number

  // Actions
  /** Invite a new agent into the active workspace (operator-invite, #63): the backend mints
   * the token at invite time and pushes the setup prompt to the agent's gateway. Returns the
   * new agent. The token is never exposed, and nothing is pushed anywhere (FR-007g). */
  /** The workplaces a new agent may be put on, in the active workspace (FR-007f).
   *  Deliberately not kept in the store: it is read when the invite form opens and is
   *  stale the moment a machine goes down, so a copy living on would only mislead. */
  listWorkplaces: () => Promise<WorkplaceChoice[]>
  inviteNewAgent: (input: {
    name: string
    /** What the agent is told to be. Goes down with every run (FR-007i). */
    instructions: string
    /** What the team calls it. Never reaches the agent (FR-007j). */
    description: string
    /** Where this agent works — chosen once, never changed afterwards (FR-007). */
    workplaceId: string
    skillIds: string[]
    /** What was picked out of what the chosen workplace offers (FR-007k). Left out means the
     *  tool's own default applies. */
    runtimeOptions?: Record<string, string>
    /** Seat the newcomer as Workspace Agent; a sitting host is demoted, kept (#32). */
    isWorkspaceAgent?: boolean
  }) => Promise<{ agent: Marius }>
  /** Link additional skills to an agent (#74). Nothing is pushed: a skill travels down with
   *  the work that needs it, and the agent installs it on its next run (FR-011b). */
  installAgentSkills: (
    mariusId: string,
    skillIds: string[],
  ) => Promise<{ installedSlugs: string[] }>
  /** Hand the Workspace Agent seat to this Marius (real endpoint in API mode, #32). */
  designateWorkspaceAgent: (mariusId: string) => Promise<void>
  /** Put the workspace's host on the runtime the person chose (spec 003 FR-125, FR-128).
   *  Refusals are left to the caller, which words them; the host row is replaced only on
   *  success, from the server's answer. */
  placeHost: (
    workspaceId: string,
    mariusId: string,
    workplaceId: string,
    alongside?: { instructions?: string; name?: string },
  ) => Promise<Marius>
  /** Internal: stamp WA flags + the workspace pointer after a designation (#32). */
  applyDesignation: (workspaceId: string, mariusId: string) => void
  setCurrentUser: (user: User | null) => void
  logout: () => void
  setSidebarCollapsed: (collapsed: boolean) => void
  setNavDrawerOpen: (open: boolean) => void
  setSseConnected: (connected: boolean) => void
  setInboxPending: (count: number) => void
  updateTask: (taskId: string, updater: TaskUpdate) => Promise<void>
  /** Người chủ sửa thẳng một đầu việc, có hiệu lực ngay (FR-070, FR-070a).
   *  Chỉ gửi đi những khoá thật sự có trong bản vá: khoá vắng mặt là *không đụng*,
   *  còn khoá mang giá trị rỗng là *xoá* — hai chuyện khác nhau ở phía máy chủ. */
  editTask: (taskId: string, patch: TaskEditPatch) => Promise<void>
  /** Add a blocked_by edge (this task waits on blocksTaskId), then refresh its blocker list. */
  addTaskDependency: (taskId: string, blocksTaskId: string) => Promise<void>
  /** Remove a blocked_by edge. */
  removeTaskDependency: (taskId: string, blocksTaskId: string) => Promise<void>
  addComment: (taskId: string, comment: Partial<TaskComment> & { authorId: string; content: string }) => Promise<void>
  /** Append one live run event to a task's trace (de-duplicated by id, #113). */
  appendTrace: (taskId: string, event: Partial<TraceEvent> & { type: TraceEvent['type']; content: string }) => void
  publishArtifact: (taskId: string, artifact: NewArtifact) => Promise<void>
  createSkill: (input: Omit<Skill, 'id'> & { id?: string }) => Promise<Skill>
  importSkill: (url: string, workspaceId?: string) => Promise<Skill>
  updateSkill: (skillId: string, skill: Partial<Skill>) => void
  deleteSkill: (skillId: string) => Promise<void>
  createWorkspace: (name: string) => Promise<Workspace>
  updateWorkspace: (workspaceId: string, name: string) => Promise<void>
  deleteWorkspace: (workspaceId: string) => Promise<void>
  updateMarius: (
    mariusId: string,
    patch: {
      name?: string
      instructions?: string
      description?: string
      skillIds?: string[]
      runtimeOptions?: Record<string, string>
    },
  ) => Promise<void>
  /** What may be changed about how one agent runs (FR-007k), asked of the place it works at. */
  listAgentOptions: (mariusId: string) => Promise<PlacementOption[]>
  deleteMarius: (mariusId: string) => Promise<void>
  setActiveWorkspace: (workspaceId: string) => void
  createProject: (input: {
    name: string
    key?: string
    description?: string
    objective?: string
    workspaceId?: string
    leaderId?: string
    leaderDescription?: string
    /** The agents joining besides the Leader. No roles — an agent joins as itself (FR-007l). */
    memberIds?: string[]
    /** How many workers the project is asking for (FR-007n). Not the same as `memberIds`:
     *  a workspace with no agents yet still says how large the project is. */
    workerCount?: number
  }) => Promise<Project>
  createTask: (task: Partial<Task> & { title: string; status: TaskStatus; priority: Priority; projectId: string }) => Promise<Task>
  deleteProject: (projectId: string) => Promise<void>
  /** Put an agent in the project's leader seat. */
  seatLeader: (projectId: string, mariusId: string) => Promise<void>
  /** Put an agent on the project. One call, and it names no role (FR-007l). */
  addProjectMember: (projectId: string, mariusId: string) => Promise<void>
  /** Take an agent off the project. */
  removeProjectMember: (projectId: string, mariusId: string) => Promise<void>

  // ── Onboarding (agent-driven, question-window project setup · #61) ─────────────────
  /** Open a FRESH agent-setup chat and ask the first question (never rejoins stale history). */
  startOnboarding: () => Promise<OnboardingSessionVM>
  /** Answer the pending tick-select question; the agent asks the next (or emits the draft). */
  answerOnboarding: (answer: string, otherText?: string) => Promise<OnboardingSessionVM>
  /** Confirm the draft → creates a real project. */
  finalizeOnboarding: () => Promise<OnboardingSessionVM>
  /** Drop the active chat. */
  abandonOnboarding: () => Promise<void>
  /** Rehydrate the active chat on mount, if one is open. */
  hydrateActiveOnboarding: () => Promise<void>

  // ── API hydration thunks ───────────────────────────────────────
  hydrateMe: () => Promise<void>
  hydrateWorkspaces: () => Promise<void>
  /** Re-read only the workspace list — names, my role, owners (spec 005). What a
   *  `member.changed` or `membership.revoked` push triggers; far lighter than hydrating. */
  refreshWorkspaces: () => Promise<void>
  hydrateWorkspace: (workspaceId: string) => Promise<void>
  refreshMariuses: (workspaceId: string) => Promise<void>
  hydrateProject: (projectId: string) => Promise<void>
  hydrateTask: (taskId: string) => Promise<void>
  setTaskCriteria: (taskId: string, texts: string[]) => Promise<void>
  reopenTask: (taskId: string, reason: string) => Promise<void>
}

// ── Store ───────────────────────────────────────────

export const useAppStore = create<AppStoreState>((set, get) => ({
  currentUser: null,
  workspaces: [],
  projects: [],
  mariuses: [],
  tasks: [],
  skills: [],
  messages: [],
  comments: [],
  traceEvents: [],
  activeWorkspaceId: loadActiveWorkspace(),
  activeOnboarding: null,
  sseConnected: false,
  sidebarCollapsed: false,
  navDrawerOpen: false,
  inboxPending: 0,

  listWorkplaces: async () => {
    const workspaceId = get().activeWorkspaceId || 'w1'
    const rows = await api.listWorkplaces(workspaceId)
    return rows.map((r) => ({
      id: r.id,
      cliKind: r.cli_kind,
      machineName: r.machine_name,
      machineOwnerName: r.machine_owner_name ?? '',
      onSomeoneElsesMachine: r.on_someone_elses_machine ?? false,
      options: (r.options ?? []).map((o) => ({
        key: o.key,
        values: o.values ?? [],
        source: o.source,
        labels: o.labels ?? {},
        narrows: o.narrows ?? {},
      })),
    }))
  },

  inviteNewAgent: async ({
    name,
    instructions,
    description,
    workplaceId,
    skillIds,
    runtimeOptions,
    isWorkspaceAgent,
  }) => {
    const workspaceId = get().activeWorkspaceId || 'w1'
    const skillNames = get()
      .skills.filter((s) => skillIds.includes(s.id))
      .map((s) => s.name)

    // A name, what it is told to be, and where it works (FR-007g). No role is set here —
    // how an agent behaves comes from its instructions, not from a seat (Constitution V).
    const dto = await api.inviteMarius(workspaceId, {
      name,
      instructions,
      description,
      skills: skillNames,
      skill_ids: skillIds,
      workplace_id: workplaceId,
      runtime_options: runtimeOptions ?? {},
      is_workspace_agent: isWorkspaceAgent ?? false,
    })
    const agent: Marius = {
      ...mariusToVM(dto),
      // A new agent is live but not yet online: it counts as online once the machine it
      // was put on reports in, which is not something this call waits for.
      status: 'offline',
      displayName: name,
      isWorkspaceAgent: isWorkspaceAgent === true,
    }
    set({ mariuses: [...get().mariuses, agent] })
    if (isWorkspaceAgent) get().applyDesignation(workspaceId, agent.id)
    return { agent }
  },

  installAgentSkills: async (mariusId, skillIds) => {
    const marius = get().mariuses.find((m) => m.id === mariusId)
    const workspaceId = marius?.workspaceId || get().activeWorkspaceId || 'w1'
    const dto = await api.installSkills(workspaceId, mariusId, skillIds)
    // Refresh this workspace's slice from server truth so the agent's skill pills
    // reflect the freshly linked names — instead of guessing id→name from a skills
    // list that may not be loaded on the page the call was made from.
    await get().hydrateWorkspace(workspaceId).catch(() => {})
    return { installedSlugs: dto.installed }
  },

  applyDesignation: (workspaceId: string, mariusId: string) => {
    set({
      mariuses: get().mariuses.map((m) =>
        m.workspaceId !== workspaceId
          ? m
          : {
              ...m,
              isWorkspaceAgent: m.id === mariusId,
              // Mirror the backend swap: the new host wears the role, the demoted one
              // drops to a plain agent (kept, not revoked — #32).
              role: m.id === mariusId ? 'Workspace Agent' : m.isWorkspaceAgent ? '' : m.role,
            },
      ),
      workspaces: get().workspaces.map((w) =>
        w.id === workspaceId ? { ...w, workspaceAgentId: mariusId } : w,
      ),
    })
  },

  placeHost: async (workspaceId, mariusId, workplaceId, alongside) => {
    const dto = await api.placeHost(workspaceId, mariusId, {
      workplace_id: workplaceId,
      ...(alongside?.instructions !== undefined ? { instructions: alongside.instructions } : {}),
      ...(alongside?.name !== undefined ? { name: alongside.name } : {}),
    })
    // The seat is read off the workspace, not off the agent row, so it is carried over rather
    // than re-derived: this call never moves it.
    const placed: Marius = { ...mariusToVM(dto), isWorkspaceAgent: true }
    set({
      mariuses: get().mariuses.some((m) => m.id === mariusId)
        ? get().mariuses.map((m) => (m.id === mariusId ? { ...m, ...placed } : m))
        : [...get().mariuses, placed],
    })
    return placed
  },

  designateWorkspaceAgent: async (mariusId: string) => {
    const workspaceId =
      get().mariuses.find((m) => m.id === mariusId)?.workspaceId ||
      get().activeWorkspaceId ||
      ''
    await api.designateWorkspaceAgent(workspaceId, mariusId)
    get().applyDesignation(workspaceId, mariusId)
  },

  setCurrentUser: (user) => set({ currentUser: user }),

  setSidebarCollapsed: (collapsed) => set({ sidebarCollapsed: collapsed }),
  setNavDrawerOpen: (open) => set({ navDrawerOpen: open }),

  setSseConnected: (connected) => set({ sseConnected: connected }),

  setInboxPending: (count) => set({ inboxPending: count }),

  logout: () => {
    signOut()
    saveActiveWorkspace(null)
    set({ currentUser: null, activeWorkspaceId: null })
  },

  setTaskCriteria: async (taskId: string, texts: string[]) => {
    // No optimistic write: the server refuses (409) once the worker has started, and a
    // yardstick that flickers into place and then vanishes is worse than a moment's wait.
    const items = await api.setTaskCriteria(taskId, texts)
    set({
      tasks: get().tasks.map((t) =>
        t.id === taskId ? { ...t, checklist: items.map(criterionToVM) } : t,
      ),
    })
  },

  reopenTask: async (taskId: string, reason: string) => {
    const dto = await api.reopenTask(taskId, reason)
    set({ tasks: get().tasks.map((t) => (t.id === taskId ? { ...t, ...taskToVM(dto) } : t)) })
  },

  updateTask: async (taskId: string, updater: TaskUpdate) => {
    const prev = get().tasks.find((t) => t.id === taskId)
    if (!prev) return
    const newTask = typeof updater === 'function' ? (updater as (prev: Task) => Task)(prev) : { ...prev, ...updater }
    set({ tasks: get().tasks.map((t) => (t.id === taskId ? newTask : t)) })
    // Real mode: persist a status transition; revert optimistically on rejection (e.g. the
    // backend DONE-gate returns 409 when artifacts are missing). Call sites are fire-and-
    // forget, so we revert + log rather than throw (avoids unhandled promise rejections).
    if (newTask.status !== prev.status) {
      try {
        // The reason rides along: blocked/cancelled and sending work back are refused
        // without one (spec 001 FR-030).
        await api.updateTaskStatus(taskId, newTask.status, newTask.statusReason)
      } catch (e) {
        set({ tasks: get().tasks.map((t) => (t.id === taskId ? prev : t)) })
        console.error('updateTask status failed, reverted:', e)
      }
    }
  },

  editTask: async (taskId, patch) => {
    // Dựng thân yêu cầu từ đúng những khoá người gọi đưa vào, không phải từ cả đầu việc:
    // trải một đối tượng đầy đủ vào đây là lặng lẽ ghi đè mọi trường, và làm mất luôn
    // phân biệt "không đụng" với "xoá" mà cả lối này dựa vào.
    const body: Record<string, unknown> = {}
    if ('title' in patch) body.title = patch.title
    if ('description' in patch) body.description = patch.description
    if ('priority' in patch) body.priority = PRIORITY_TO_DTO[patch.priority as string] ?? patch.priority
    if ('dueDate' in patch) body.due_date = patch.dueDate
    if ('definitionOfDone' in patch) body.definition_of_done = patch.definitionOfDone
    // Lỗi để nổi lên: ô sửa cần hiện câu từ chối của máy chủ chứ không nuốt đi.
    const dto = await api.editTask(taskId, body)
    const fresh = taskToVM(dto)
    set({
      tasks: get().tasks.map((t) => (t.id === taskId ? { ...t, ...fresh } : t)),
    })
  },

  addTaskDependency: async (taskId, blocksTaskId) => {
    // Server rejects self-loop/duplicate/cross-project/cycle (422) — let it bubble so the
    // caller can surface the message; the store only updates on success.
    await api.addTaskDependency(taskId, blocksTaskId)
    set({
      tasks: get().tasks.map((t) =>
        t.id === taskId
          ? { ...t, dependencies: [...(t.dependencies || []), blocksTaskId] }
          : t,
      ),
    })
  },

  removeTaskDependency: async (taskId, blocksTaskId) => {
    await api.removeTaskDependency(taskId, blocksTaskId)
    set({
      tasks: get().tasks.map((t) =>
        t.id === taskId
          ? { ...t, dependencies: (t.dependencies || []).filter((d) => d !== blocksTaskId) }
          : t,
      ),
    })
  },

  addComment: async (taskId, comment) => {
    const dto = await api.postComment(taskId, comment.content)
    const full = commentToVM(dto)
    full.authorName = comment.authorName // author display name resolved client-side
    set({ tasks: get().tasks.map((t) => (t.id === taskId ? { ...t, comments: [...(t.comments || []), full] } : t)) })
  },

  appendTrace: (taskId, event) => {
    const state = get()
    const full: TraceEvent = {
      id: event.id ?? `tr_${Date.now()}_${Math.floor(Math.random() * 1000)}`,
      taskId,
      type: event.type,
      agentId: event.agentId,
      content: event.content,
      timestamp: event.timestamp ?? new Date().toISOString(),
      model: event.model,
      tokens: event.tokens,
      toolName: event.toolName,
      args: event.args,
    }
    const updatedTasks = state.tasks.map((t) => {
      if (t.id !== taskId) return t
      // De-dup by id: a backfilled event may also arrive on the SSE backlog replay (#113).
      if ((t.trace || []).some((e) => e.id === full.id)) return t
      return { ...t, trace: [...(t.trace || []), full] }
    })
    set({ tasks: updatedTasks })
  },

  publishArtifact: async (taskId: string, artifact: NewArtifact) => {
    const kind = artifact.type === 'link' ? 'link' : 'file'
    const name = artifact.name || artifact.title || 'artifact'
    const dto = await api.publishArtifact(taskId, name, kind, artifact.url)
    const full = artifactToVM(dto)
    set({ tasks: get().tasks.map((t) => (t.id === taskId ? { ...t, artifacts: [...(t.artifacts || []), full] } : t)) })
  },

  createSkill: async (input) => {
    const workspaceId = input.workspaceId || get().activeWorkspaceId || undefined
    if (!workspaceId) throw new Error('createSkill: no active workspace')
    // Persist manual skills through the backend so they survive an F5 and carry a real id
    // (the detail route resolves against it). GitHub imports go through the dedicated
    // importSkill() path — the backend clones + persists them there.
    const dto = await api.createManualSkill(workspaceId, {
      name: input.name,
      description: input.description,
    })
    const vm = skillToVM(dto)
    set({ skills: [...get().skills, vm] })
    return vm
  },

  importSkill: async (url: string, workspaceId?: string) => {
    const wsId = workspaceId || get().activeWorkspaceId || undefined
    if (!wsId) throw new Error('importSkill: no active workspace')
    // The backend actually clones the GitHub folder (detects SKILL.md, pulls that folder)
    // and persists the skill — so it survives F5 and carries a real id. A bad URL / missing
    // SKILL.md throws here (the modal surfaces the message); we never fabricate a
    // placeholder skill (issues #41, #42).
    const dto = await api.importSkill(wsId, url)
    const vm = skillToVM(dto)
    set({ skills: [...get().skills, vm] })
    return vm
  },

  updateSkill: (skillId: string, skillUpdate: Partial<Skill>) => {
    const state = get()
    const updatedSkills = state.skills.map((s) =>
      s.id === skillId ? { ...s, ...skillUpdate } : s
    )
    set({ skills: updatedSkills })
  },

  deleteSkill: async (skillId: string) => {
    const skill = get().skills.find((s) => s.id === skillId)
    const workspaceId = skill?.workspaceId || get().activeWorkspaceId
    if (workspaceId) {
      await api.deleteSkill(workspaceId, skillId)
    }
    set({ skills: get().skills.filter((s) => s.id !== skillId) })
  },

  createWorkspace: async (name: string) => {
    const dto = await api.createWorkspace(name)
    const vm = workspaceToVM(dto)
    set({ workspaces: [...get().workspaces, vm] })
    return vm
  },

  updateWorkspace: async (workspaceId: string, name: string) => {
    await api.updateWorkspace(workspaceId, name)
    set({
      workspaces: get().workspaces.map((w) => (w.id === workspaceId ? { ...w, name } : w)),
    })
  },

  deleteWorkspace: async (workspaceId: string) => {
    await api.deleteWorkspace(workspaceId)
    // Drop the workspace and everything scoped to it (the backend cascades server-side).
    const remaining = get().workspaces.filter((w) => w.id !== workspaceId)
    set({
      workspaces: remaining,
      projects: get().projects.filter((p) => p.workspaceId !== workspaceId),
      mariuses: get().mariuses.filter((m) => m.workspaceId !== workspaceId),
      skills: get().skills.filter((s) => s.workspaceId !== workspaceId),
    })
    // If the deleted workspace was active, fall back to another (or none).
    if (get().activeWorkspaceId === workspaceId) {
      const next = remaining[0]?.id ?? null
      saveActiveWorkspace(next)
      set({ activeWorkspaceId: next })
    }
  },

  listAgentOptions: async (mariusId: string) => {
    const m = get().mariuses.find((x) => x.id === mariusId)
    const workspaceId = m?.workspaceId || get().activeWorkspaceId
    if (!workspaceId) return []
    const rows = await api.listAgentOptions(workspaceId, mariusId)
    return rows.map((o) => ({
      key: o.key,
      values: o.values ?? [],
      source: o.source,
      labels: o.labels ?? {},
      narrows: o.narrows ?? {},
    }))
  },

  updateMarius: async (
    mariusId: string,
    patchBody: {
      name?: string
      instructions?: string
      description?: string
      skillIds?: string[]
      runtimeOptions?: Record<string, string>
    },
  ) => {
    const m = get().mariuses.find((x) => x.id === mariusId)
    const workspaceId = m?.workspaceId || get().activeWorkspaceId
    let settled: Record<string, string> | undefined
    let echoed:
      | { skills: string[]; skillIds: string[]; instructions: string; description: string }
      | undefined
    if (workspaceId) {
      const dto = await api.updateMarius(workspaceId, mariusId, {
        name: patchBody.name,
        instructions: patchBody.instructions,
        description: patchBody.description,
        skill_ids: patchBody.skillIds,
        runtime_options: patchBody.runtimeOptions,
      })
      // Read back rather than assumed for the same reason the settings are: a shorter skill
      // list means *these and no others*, and the names beside the ids are the server's to
      // resolve, not this side's to guess.
      echoed = {
        skills: dto.skills,
        skillIds: dto.skill_ids,
        instructions: dto.instructions ?? '',
        description: dto.description ?? '',
      }
      // Where the settings ended up is the server's answer, not this side's arithmetic: only
      // some of them were sent, and the ones that were not stay whatever they already were.
      settled = dto.runtime_options ?? {}
    }
    set({
      mariuses: get().mariuses.map((x) =>
        x.id === mariusId
          ? {
              ...x,
              // Wire contract renames on `name` (mariusToVM maps dto.name → name), so write
              // `name` — the canonical field — not just `displayName` (issue #29). Keep
              // displayName in sync so the Directory's `displayName || name` render matches.
              ...(patchBody.name ? { name: patchBody.name, displayName: patchBody.name } : {}),
              ...(settled ? { runtimeOptions: settled } : {}),
              ...(echoed ?? {}),
            }
          : x,
      ),
    })
  },

  deleteMarius: async (mariusId: string) => {
    const m = get().mariuses.find((x) => x.id === mariusId)
    const workspaceId = m?.workspaceId || get().activeWorkspaceId
    if (workspaceId) {
      await api.deleteMarius(workspaceId, mariusId)
    }
    set({
      mariuses: get().mariuses.filter((x) => x.id !== mariusId),
      // If the deleted agent held the Workspace Agent seat, vacate the pointer so the
      // WA badge clears immediately — the backend does the same on its side (#50).
      workspaces: get().workspaces.map((w) =>
        w.workspaceAgentId === mariusId ? { ...w, workspaceAgentId: undefined } : w,
      ),
    })
  },

  setActiveWorkspace: (workspaceId: string) => {
    saveActiveWorkspace(workspaceId)
    set({ activeWorkspaceId: workspaceId })
  },

  seatLeader: async (projectId: string, mariusId: string) => {
    // The backend seats the agent (system-only) and recomputes setup→planning.
    await api.seatLeader(projectId, { marius_id: mariusId })
    await get().hydrateProject(projectId)
  },

  addProjectMember: async (projectId: string, mariusId: string) => {
    await api.addProjectMember(projectId, { marius_id: mariusId })
    await get().hydrateProject(projectId)
  },

  removeProjectMember: async (projectId: string, mariusId: string) => {
    await api.removeProjectMember(projectId, mariusId)
    await get().hydrateProject(projectId)
  },

  createTask: async (task) => {
    const dto = await api.createTask(task.projectId, {
      title: task.title,
      description: task.description,
    })
    const newTask = taskToVM(dto)
    set({ tasks: [...get().tasks, newTask] })
    return newTask
  },

  deleteProject: async (projectId: string) => {
    // Drop the project + its tasks locally either way; the backend cascade
    // (tasks/artifacts/comments/seats/roles) is triggered in real mode.
    await api.deleteProject(projectId)
    set({
      projects: get().projects.filter((p) => p.id !== projectId),
      tasks: get().tasks.filter((t) => t.projectId !== projectId),
    })
  },

  createProject: async (input) => {
    const workspaceId = input.workspaceId || get().activeWorkspaceId || ''
    // Straight through: the wizard names the Leader and the agents joining, and there is no
    // roster to reconstruct on the way. It used to emit one entry per seat, which this had to
    // group back into role specs by display title — a shape that existed only because adding
    // an agent went through a role (FR-007l).
    const body: api.CreateProjectBody = {
      name: input.name,
      key: input.key,
      description: input.description,
      objective: input.objective,
      leader: { marius_id: input.leaderId || undefined, description: input.leaderDescription?.trim() || '' },
      members: input.memberIds ?? [],
      worker_count: input.workerCount,
    }
    const dto = await api.createProject(workspaceId, body)
    const project = projectDetailToVM(dto)
    set({ projects: upsertById(get().projects, project) })
    return project
  },

  // ── Onboarding (agent-driven, question-window project setup · #61) ─────────────────
  startOnboarding: async () => {
    const workspaceId = get().activeWorkspaceId || ''
    // Always open a FRESH session — the backend abandons any prior open chat, so re-entering
    // the agent flow never resurrects stale history (#61).
    const dto = await api.startOnboarding(workspaceId)
    const vm = onboardingToVM(dto)
    set({ activeOnboarding: vm })
    return vm
  },

  answerOnboarding: async (answer: string, otherText?: string) => {
    const session = get().activeOnboarding
    if (!session) throw new Error('no active onboarding session')
    const dto = await api.answerOnboarding(session.id, answer, otherText)
    const vm = onboardingToVM(dto)
    set({ activeOnboarding: vm })
    return vm
  },

  finalizeOnboarding: async () => {
    const session = get().activeOnboarding
    if (!session) throw new Error('no active onboarding session')
    const dto = await api.finalizeOnboarding(session.id)
    const vm = onboardingToVM(dto)
    set({ activeOnboarding: vm })
    return vm
  },

  abandonOnboarding: async () => {
    const session = get().activeOnboarding
    if (!session) return
    await api.abandonOnboarding(session.id)
    set({ activeOnboarding: null })
  },

  hydrateActiveOnboarding: async () => {
    const workspaceId = get().activeWorkspaceId || ''
    if (!workspaceId) return
    const dto = await api.getActiveOnboarding(workspaceId)
    set({ activeOnboarding: dto ? onboardingToVM(dto) : null })
  },

  // ── API hydration thunks ───────────────────────────────────────────────────────────
  hydrateMe: async () => {
    try {
      const user = await api.getMe()
      set({ currentUser: userToVM(user) })
      // Inside the desktop app, a window reopened on a session that is still good tells the app
      // who is here too — not only a fresh sign-in or a refresh does. That is what lets a daemon
      // whose token the server refused get a new one without signing out (FR-007a). The app
      // ignores it when the machine is already linked to this person; outside the app it is a no-op.
      const token = getToken()
      if (token) desktopSignedIn(user.id, token)
    } catch {
      // Not logged in (401) — leave currentUser null; the auth guard redirects to Landing.
    }
  },

  refreshWorkspaces: async () => {
    const dtos = await api.listWorkspaces()
    set({ workspaces: dtos.map((d) => workspaceToVM(d)) })
  },

  hydrateWorkspaces: async () => {
    const dtos = await api.listWorkspaces()
    const vms = dtos.map((d) => workspaceToVM(d))
    // Fan out each workspace's projects AND mariuses so the launcher's project/agent counts
    // are correct and stable from first paint (otherwise they read 0 until a workspace is
    // opened, then flip to the real count — the "ảo ảo" inconsistency). Merge, don't replace,
    // so an already-opened project keeps its detail-level seats.
    const [perWsProjects, perWsMariuses] = await Promise.all([
      Promise.all(dtos.map((d) => api.listProjects(d.id).catch(() => []))),
      Promise.all(dtos.map((d) => api.listMariuses(d.id).catch(() => []))),
    ])
    const incomingProjects = perWsProjects.flat().map(projectToVM)
    // Stamp each agent's WA badge from its workspace's designated-host pointer (#32).
    const hostByWs = new Map(dtos.map((d) => [String(d.id), d.workspace_agent_id ?? null]))
    const incomingMariuses = perWsMariuses
      .flat()
      .map(mariusToVM)
      .map((m) => ({ ...m, isWorkspaceAgent: hostByWs.get(m.workspaceId) === m.id }))
    // Keep the persisted active workspace if it still exists; otherwise fall back to the
    // first workspace (and persist that choice).
    const prevActive = get().activeWorkspaceId
    const activeWorkspaceId =
      prevActive && vms.some((w) => w.id === prevActive) ? prevActive : (vms[0]?.id ?? null)
    saveActiveWorkspace(activeWorkspaceId)
    // Replace the mariuses for the workspaces we just loaded; keep any others intact.
    const loadedWsIds = new Set(dtos.map((d) => String(d.id)))
    set((s) => ({
      workspaces: vms,
      projects: mergeProjects(s.projects, incomingProjects),
      mariuses: [
        ...s.mariuses.filter((m) => !loadedWsIds.has(m.workspaceId)),
        ...incomingMariuses,
      ],
      activeWorkspaceId,
    }))
  },

  hydrateWorkspace: async (workspaceId: string) => {
    const [mariuses, projects, skills] = await Promise.all([
      api.listMariuses(workspaceId),
      api.listProjects(workspaceId),
      api.listSkills(workspaceId).catch(() => []),
    ])
    // The designated-host pointer came in with hydrateWorkspaces (boot runs it first).
    const hostId = get().workspaces.find((w) => w.id === workspaceId)?.workspaceAgentId
    // Replace ONLY this workspace's slice — keep other workspaces' data intact. The
    // previous version reassigned the whole array, so opening workspace B wiped A's
    // agents/projects/skills (and made the launcher counts flap back to 0).
    set((s) => ({
      mariuses: [
        ...s.mariuses.filter((m) => m.workspaceId !== workspaceId),
        ...mariuses.map(mariusToVM).map((m) => ({
          ...m,
          isWorkspaceAgent: hostId != null && m.id === hostId,
        })),
      ],
      projects: mergeWorkspaceProjects(s.projects, workspaceId, projects.map(projectToVM)),
      skills: [
        ...s.skills.filter((sk) => sk.workspaceId !== workspaceId),
        ...skills.map(skillToVM),
      ],
    }))
  },

  // Re-read just this workspace's agents. What a `marius.*` push event triggers: the event
  // is a signal, and this is the read (contracts/push-events.md, principle 1).
  //
  // Narrower than `hydrateWorkspace` on purpose — that one also fetches projects and skills,
  // and an agent coming back online is no reason to refetch a board. Shares the host-stamping
  // step with it because an agent's WA badge lives on its workspace, not on the agent row.
  refreshMariuses: async (workspaceId: string) => {
    const mariuses = await api.listMariuses(workspaceId)
    const hostId = get().workspaces.find((w) => w.id === workspaceId)?.workspaceAgentId
    set((s) => ({
      mariuses: [
        ...s.mariuses.filter((m) => m.workspaceId !== workspaceId),
        ...mariuses.map(mariusToVM).map((m) => ({
          ...m,
          isWorkspaceAgent: hostId != null && m.id === hostId,
        })),
      ],
    }))
  },

  hydrateProject: async (projectId: string) => {
    const [detail, tasks] = await Promise.all([
      api.getProject(projectId),
      loadProjectTasksWithDeps(projectId),
    ])
    const project = projectDetailToVM(detail)
    set({
      projects: upsertById(get().projects, project),
      tasks: [...get().tasks.filter((t) => t.projectId !== projectId), ...tasks],
    })
  },

  hydrateTask: async (taskId: string) => {
    const [taskDto, comments, artifacts, blockers, criteria, trace] = await Promise.all([
      api.getTask(taskId),
      api.listComments(taskId),
      api.listArtifacts(taskId),
      api.listTaskDependencies(taskId),
      api.listTaskCriteria(taskId).catch(() => [] as api.CriterionDTO[]),
      // Backfill the whole session trace here (single writer) so it can't be clobbered by
      // this hydrate overwriting the task object — the live SSE tail only appends after (#113).
      loadTaskTrace(taskId).catch(() => [] as TraceEvent[]),
    ])
    const full: Task = {
      ...taskToVM(taskDto),
      comments: comments.map(commentToVM),
      artifacts: artifacts.map(artifactToVM),
      dependencies: blockers.map((b) => b.id),
      checklist: criteria.map(criterionToVM),
      trace,
      // Derived from the arrays just loaded rather than fetched again. The card reads only
      // this field, so leaving it stale here would make opening a task *shrink* its own
      // badges back to whatever the board last saw.
      cardCounts: {
        comments: comments.length,
        artifacts: artifacts.length,
        criteriaTotal: criteria.length,
        criteriaPassed: criteria.filter((c) => c.result === 'passed').length,
      },
    }
    // Ensure the project's sibling tasks are present (so the blocked-by list can resolve
    // titles + the add-dependency picker has candidates) without blanking loaded detail.
    let next = get().tasks
    if (taskDto.project_id) {
      const siblings = await loadProjectTasksWithDeps(taskDto.project_id)
      const known = new Set(next.map((t) => t.id))
      next = [...next, ...siblings.filter((s) => !known.has(s.id) && s.id !== taskId)]
    }
    set({ tasks: upsertById(next, full) })
  },
}))
