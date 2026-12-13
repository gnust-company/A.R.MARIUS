// The machines screen (T069, FR-003, FR-007a, FR-033).
//
// A person links a machine and, until now, had nowhere to look at it again. The only list of
// workplaces feeds the "add an agent" form, and that one deliberately shows **ready ones
// only** — right for choosing, wrong for looking: the thing somebody most needs to see is the
// workplace that has just broken, and who is stranded on it.
//
// So this screen shows everything, and says why when something cannot take work. The reason
// arrives as a **code** and is worded here, in the reader's own language (Constitution VI,
// Constitution VII); a code with no phrase still produces a sentence rather than leaking the
// key onto the screen.
//
// Layout follows the Đài quan sát "Máy & runtime" view: a summary strip, then one card per
// machine (identity · last beat · concurrency stepper) over a runtime table.
import { useAppStore } from '@/store/appStore';
import { useEffect, useState, useCallback } from 'react';
import { Link, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { motion } from 'framer-motion';
import {
  AlertTriangle,
  AppWindow,
  Bot,
  CloudOff,
  Cpu,
  ExternalLink,
  HeartPulse,
  Laptop,
  Loader2,
  Minus,
  Pencil,
  Plug,
  Plus,
  PlusCircle,
  RefreshCw,
  Terminal,
  Trash2,
  WifiOff,
} from 'lucide-react';
import {
  bringMachineIn,
  listMachineAutomations,
  listMachines,
  myMachines,
  removeMachine,
  takeMachineOut,
  updateMachine,
  type MachineDTO,
  type MachineWorkplaceDTO,
  type OwnedMachineDTO,
  type MachineAutomationDTO,
} from '@/lib/api';
import { AUTOMATION_CHANGED } from '@/components/automation/scheduleText';
import { machineRights, machinesToBringIn } from '@/lib/machineRights';
import PageTitle from '@/components/PageTitle';
import StatusChip from '@/components/StatusChip';
import { DOCS } from '@/lib/docs';
import { cn } from '@/lib/utils';
import { errorText } from '@/lib/errors';
import { onWorkspaceEvent } from '@/hooks/use-workspace-events';
import { MACHINE_LINKED, WORKPLACES_REPORTED } from '@/lib/sse';

/** The server's bounds for the per-machine ceiling (MIN_CEILING / MAX_CEILING, FR-008). The
 *  server still has the last word — an out-of-range number comes back as its own error. */
const CEILING_MIN = 1;
const CEILING_MAX = 64;

function relative(iso: string | null, language: string): string {
  if (!iso) return '—';
  const rtf = new Intl.RelativeTimeFormat(language || 'en', { numeric: 'auto' });
  const diff = (new Date(iso).getTime() - Date.now()) / 1000;
  const abs = Math.abs(diff);
  if (abs < 60) return rtf.format(Math.round(diff), 'second');
  if (abs < 3600) return rtf.format(Math.round(diff / 60), 'minute');
  if (abs < 86400) return rtf.format(Math.round(diff / 3600), 'hour');
  return rtf.format(Math.round(diff / 86400), 'day');
}

/** Put the `commands` a sentence names in code type, so `armarius-daemon start` reads as
 *  something to type rather than as prose. The words themselves come from i18n untouched. */
function withCode(text: string) {
  return text.split('`').map((part, i) =>
    i % 2 === 1 ? (
      <code key={i} className="rounded-xs border border-line bg-canvas-deep px-1 py-px font-mono text-mono-sm text-gold">
        {part}
      </code>
    ) : (
      <span key={i}>{part}</span>
    )
  );
}

// ─── One agent CLI on one machine: a row of the runtime table ────────────────

function Workplace({ place }: { place: MachineWorkplaceDTO }) {
  const { t } = useTranslation();
  // An unknown code still becomes a sentence. Falling back to the code itself would put a
  // developer's key in front of a patron, which is the thing the code/phrase split exists
  // to prevent.
  const why = place.not_ready_reason
    ? t(`machines.notReady.${place.not_ready_reason}`, {
        defaultValue: t('machines.notReady.unknown'),
      })
    : null;

  return (
    <div className="grid grid-cols-1 gap-3 border-t border-line px-[19px] py-[17px] md:min-h-[72px] md:grid-cols-[1fr_1fr_1.25fr] md:items-center md:gap-5 md:px-6 md:py-3">
      <div className="flex min-w-0 items-center gap-2.5">
        <Terminal className="h-[19px] w-[19px] shrink-0 text-ink-muted" aria-hidden />
        <div className="min-w-0">
          <p className="truncate font-mono text-[13px] font-medium text-ink-strong">{place.cli_kind}</p>
          <p className="truncate font-mono text-[10px] text-ink-muted">{place.cli_version || '—'}</p>
        </div>
      </div>

      <div className="min-w-0">
        {place.ready ? (
          <StatusChip status="online" label={t('machines.ready')} />
        ) : (
          <StatusChip status="blocked" label={t('machines.notReadyChip')} />
        )}
        {why && <p className="mt-1.5 font-body text-[12px] leading-snug text-ink-light">{why}</p>}
      </div>

      <div className="flex min-w-0 flex-wrap items-center gap-1.5">
        <span className="sr-only">{t('machines.agentsHeading')}</span>
        {place.agents.length > 0 ? (
          place.agents.map((agent) => (
            <span
              key={agent.id}
              className="inline-flex max-w-full items-center gap-1.5 rounded-sm border border-line px-[7px] py-1 font-body text-[11px] text-ink-light"
            >
              <Bot className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden />
              <span className="truncate">{agent.name}</span>
            </span>
          ))
        ) : (
          <span className="font-body text-[12px] text-ink-muted">{t('machines.noAgentsHere')}</span>
        )}
      </div>
    </div>
  );
}

// ─── The concurrency stepper ─────────────────────────────────────────────────

function CeilingStepper({
  machine,
  onChanged,
}: {
  machine: MachineDTO;
  onChanged: (m: MachineDTO) => void;
}) {
  const { t } = useTranslation();
  const { workspaceId } = useParams();
  // What is typed, or nothing typed yet. Held as *the edit* rather than as a copy of the
  // machine, so a reload or somebody else's change corrects the box without an effect
  // reaching in to overwrite it — and dropping the edit is all it takes to follow the server.
  const [typed, setTyped] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const current = machine.max_concurrent;
  const shown = typed ?? String(current);
  const name = machine.display_name || t('machines.unnamed');

  function commit(wanted: number) {
    if (!workspaceId || !Number.isInteger(wanted) || wanted === current) {
      setTyped(null);
      return;
    }
    setSaving(true);
    setError(null);
    updateMachine(workspaceId, machine.id, { max_concurrent: wanted })
      .then(onChanged)
      .catch((e) => setError(errorText(e, t)))
      .finally(() => {
        setSaving(false);
        setTyped(null);
      });
  }

  const step =
    'grid h-[38px] w-[38px] place-items-center text-ink-light transition-colors hover:enabled:bg-surface-hover hover:enabled:text-ink-strong disabled:cursor-not-allowed disabled:opacity-40';

  return (
    <div className="min-w-0">
      {/* The ceiling (FR-008). Beside the machine rather than inside a settings page: it is
          a fact about this machine, and the person setting it is looking at the machine. */}
      <label htmlFor={`ceiling-${machine.id}`} className="mb-[5px] block font-body text-[11px] text-ink-muted">
        {t('machines.ceilingLabel')}
      </label>
      <div className="flex items-center gap-2">
        <div className="inline-flex items-center overflow-hidden rounded-md border border-line-strong bg-surface">
          <button
            type="button"
            className={step}
            disabled={saving || current <= CEILING_MIN}
            onClick={() => commit(current - 1)}
            aria-label={t('machines.ceilingDown', { name })}
          >
            <Minus className="h-4 w-4" aria-hidden />
          </button>
          <input
            id={`ceiling-${machine.id}`}
            type="number"
            inputMode="numeric"
            min={CEILING_MIN}
            max={CEILING_MAX}
            value={shown}
            disabled={saving}
            onChange={(e) => setTyped(e.target.value)}
            onBlur={() => commit(Number(shown))}
            onKeyDown={(e) => {
              if (e.key === 'Enter') e.currentTarget.blur();
            }}
            className="h-[38px] w-[46px] border-x border-line bg-transparent text-center font-mono text-[13px] text-ink-strong outline-none [appearance:textfield] focus:bg-canvas-deep disabled:opacity-60 [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
          />
          <button
            type="button"
            className={step}
            disabled={saving || current >= CEILING_MAX}
            onClick={() => commit(current + 1)}
            aria-label={t('machines.ceilingUp', { name })}
          >
            <Plus className="h-4 w-4" aria-hidden />
          </button>
        </div>
        {saving && <Loader2 className="h-4 w-4 animate-spin text-ink-muted" aria-hidden />}
      </div>
      {error && (
        <p className="mt-1.5 max-w-[260px] font-body text-[12px] text-danger" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

// ─── One machine ─────────────────────────────────────────────────────────────

/**
 * The machine's name, and for its owner a way to change it (spec 005 FR-028, T062). The name
 * is the machine's, one for every workspace it serves, so only its owner sees the pencil; the
 * hostname it reported is only where the name starts.
 */
function MachineName({
  machine,
  mayRename,
  onChanged,
}: {
  machine: MachineDTO;
  mayRename: boolean;
  onChanged: (m: MachineDTO) => void;
}) {
  const { t } = useTranslation();
  const { workspaceId } = useParams();
  // The edit in progress, or null when not editing: the shown name always follows the server.
  const [typed, setTyped] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const name = machine.display_name || t('machines.unnamed');
  const heading =
    'min-w-0 truncate font-display text-[22px] font-normal leading-tight tracking-[-0.015em] text-ink-strong sm:text-[24px]';

  function save() {
    if (typed === null || !workspaceId) return;
    const wanted = typed.trim();
    if (!wanted) {
      setError(t('errors.machine_name_empty'));
      return;
    }
    if (wanted === machine.display_name) {
      setTyped(null);
      return;
    }
    setSaving(true);
    setError(null);
    updateMachine(workspaceId, machine.id, { name: wanted })
      .then((m) => {
        onChanged(m);
        setTyped(null);
      })
      .catch((e) => setError(errorText(e, t)))
      .finally(() => setSaving(false));
  }

  if (typed === null) {
    return (
      <>
        <h2 className={heading}>{name}</h2>
        {mayRename && (
          <button
            type="button"
            className="grid h-8 w-8 shrink-0 place-items-center rounded-md text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink-strong"
            aria-label={t('machines.rename', { name })}
            title={t('machines.rename', { name })}
            onClick={() => {
              setError(null);
              setTyped(machine.display_name);
            }}
          >
            <Pencil className="h-4 w-4" aria-hidden />
          </button>
        )}
      </>
    );
  }

  return (
    <form
      className="flex w-full min-w-0 flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <label htmlFor={`machine-name-${machine.id}`} className="sr-only">
        {t('machines.nameLabel')}
      </label>
      <input
        id={`machine-name-${machine.id}`}
        className="field min-w-0 flex-[1_1_200px] w-auto"
        value={typed}
        maxLength={200}
        autoFocus
        disabled={saving}
        onChange={(e) => {
          setTyped(e.target.value);
          setError(null);
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            setTyped(null);
            setError(null);
          }
        }}
      />
      <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
        {saving ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : null}
        {t('machines.renameSave')}
      </button>
      <button
        type="button"
        className="btn btn-ghost btn-sm"
        disabled={saving}
        onClick={() => {
          setTyped(null);
          setError(null);
        }}
      >
        {t('machines.renameCancel')}
      </button>
      <p className="basis-full font-body text-[12px] text-ink-light">{t('machines.renameHint')}</p>
      {error && (
        <p className="basis-full font-body text-[12px] text-danger" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

/** The automations set to run on one of my machines, with my CLI account (spec 006 FR-011).
 *  Name and creator only; re-read when an automation of the workspace changes. Nothing is drawn
 *  when there are none, so a machine card without automations looks as it always did. */
function MachineAutomations({ machineId }: { machineId: string }) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<MachineAutomationDTO[]>([]);
  const load = useCallback(() => {
    listMachineAutomations(machineId)
      .then(setRows)
      .catch(() => undefined);
  }, [machineId]);
  useEffect(() => {
    load();
  }, [load]);
  useEffect(
    () =>
      onWorkspaceEvent((event) => {
        if (event.type === AUTOMATION_CHANGED) load();
      }),
    [load],
  );
  if (rows.length === 0) return null;
  return (
    <section className="border-t border-line px-[19px] py-3 md:px-6" aria-label={t('machines.automations.title')} data-testid="machine-automations">
      <h4 className="font-mono text-[9px] uppercase tracking-[0.11em] text-ink-muted">{t('machines.automations.title')}</h4>
      <ul className="mt-2 flex flex-col gap-1.5">
        {rows.map((row) => (
          <li key={row.automation_id} className="flex min-w-0 flex-wrap items-baseline gap-x-2 font-body text-body-sm">
            <span className="min-w-0 truncate text-ink">{row.name}</span>
            <span className="text-[12px] text-ink-muted">{t('machines.automations.by', { name: row.created_by_name })}</span>
          </li>
        ))}
      </ul>
      <p className="mt-2 font-body text-[12px] text-ink-muted">{t('machines.automations.hint')}</p>
    </section>
  );
}

function Machine({
  machine,
  onChanged,
  onRemoved,
}: {
  machine: MachineDTO;
  onChanged: (m: MachineDTO) => void;
  onRemoved: (id: string) => void;
}) {
  const { t, i18n } = useTranslation();
  // Two ways to remove a machine, and they do very different things (spec 004 FR-006e): out of
  // this workspace only, where it keeps its token and every other workspace; or outright, where
  // its token stops working and the daemon has to link again. So it asks which, and the question
  // names the machine: a person with four machines on screen needs to know which one this is.
  const [confirming, setConfirming] = useState(false);
  const [removing, setRemoving] = useState<'leave' | 'remove' | null>(null);
  const [removeError, setRemoveError] = useState<string | null>(null);
  const { workspaceId } = useParams();
  const online = machine.reachable;
  const me = useAppStore((s) => s.currentUser?.id);
  const myRole = useAppStore((s) => s.workspaces.find((w) => w.id === workspaceId)?.myRole);
  const mine = Boolean(machine.owner_user_id && machine.owner_user_id === me);
  // Out of this workspace: its owner or an owner of the workspace. Outright, and the ceiling,
  // which counts across every workspace it serves: its owner only (FR-006f).
  const rights = machineRights(machine, me, myRole);

  function remove(how: 'leave' | 'remove') {
    if (!workspaceId) return;
    setRemoving(how);
    setRemoveError(null);
    const call = how === 'leave' ? takeMachineOut(workspaceId, machine.id) : removeMachine(workspaceId, machine.id);
    call
      .then(() => onRemoved(machine.id))
      .catch((e) => {
        setRemoveError(errorText(e, t));
        setRemoving(null);
        setConfirming(false);
      });
  }

  return (
    <motion.section
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className={cn('overflow-hidden rounded-lg border border-line', online ? 'bg-surface' : 'bg-surface/75')}
    >
      <header className="grid grid-cols-1 gap-[18px] p-[19px] md:grid-cols-[minmax(0,1fr)_auto] md:items-center md:gap-6 md:px-6 md:py-[22px] xl:grid-cols-[minmax(0,1fr)_minmax(160px,0.55fr)_auto]">
        <div className="flex min-w-0 items-center gap-3.5">
          {online ? (
            <Laptop className="h-7 w-7 shrink-0 text-sapphire-strong" strokeWidth={1.4} aria-hidden />
          ) : (
            <WifiOff className="h-7 w-7 shrink-0 text-ink-muted" strokeWidth={1.4} aria-hidden />
          )}
          <div className="min-w-0">
            <p className={cn('eyebrow', online && 'text-success')}>
              {online ? t('machines.online') : t('machines.offline')}
            </p>
            <div className="mt-[3px] mb-px flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1">
              <MachineName machine={machine} mayRename={rights.mayTune} onChanged={onChanged} />
              {/* Linked by the desktop app rather than by hand (spec 004 FR-008). */}
              {machine.linked_by === 'desktop' && (
                <span
                  className="inline-flex shrink-0 items-center gap-1 rounded-sm border border-sapphire/30 bg-sapphire-soft px-1.5 py-0.5 font-body text-[11px] font-medium text-sapphire-strong"
                  data-testid="machine-desktop-badge"
                >
                  <AppWindow className="h-3.5 w-3.5" aria-hidden />
                  {t('machines.desktopBadge')}
                </span>
              )}
            </div>
            {machine.owner_name && (
              <p className="truncate font-body text-[12px] text-ink" data-testid="machine-owner">
                {mine ? t('machines.yours') : t('machines.ownedBy', { name: machine.owner_name })}
              </p>
            )}
            <p className="truncate font-body text-[12px] text-ink-light">
              <span className="font-mono">{machine.platform || '—'}</span>
              {' · '}
              {t('machines.daemonVersion')} <span className="font-mono">{machine.daemon_version || '—'}</span>
              <span className="hidden md:inline xl:hidden">
                {' · '}
                {t('machines.lastBeat')} {relative(machine.last_heartbeat_at, i18n.language)}
              </span>
            </p>
          </div>
        </div>

        {/* On a phone the last beat and the stepper share one row; from md up they become
            columns of the header grid (`md:contents`). */}
        <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-3 md:contents">
        {/* Last beat: its own column on a wide screen, folded into the subline at md. */}
        <div className="flex items-center gap-2.5 self-center md:hidden xl:flex">
          <span className={cn('status-dot', online ? 'bg-success' : 'bg-ink-faint')} aria-hidden />
          <div className="min-w-0">
            <p className="font-body text-[11px] text-ink-muted">{t('machines.lastBeat')}</p>
            <p className="mt-0.5 font-body text-[12px] font-medium text-ink-light">
              {relative(machine.last_heartbeat_at, i18n.language)}
            </p>
          </div>
        </div>

        {rights.mayTune ? (
          <CeilingStepper machine={machine} onChanged={onChanged} />
        ) : (
          <p className="self-center font-body text-[12px] text-ink-light">
            {t('machines.ceilingReadOnly', { count: machine.max_concurrent })}
          </p>
        )}
        </div>
      </header>

      {/* Why this machine's daemon is not keeping itself current (FR-008n, revised
          2026-10-28). It used to say so only in its own log, which is where the owner's
          machine said it for weeks while nobody looked. A code from the daemon, worded here. */}
      {machine.update_problem && (
        <div
          className="mx-[18px] mb-4 flex items-start gap-3 rounded-md border border-warning/30 bg-warning/[0.07] px-[15px] py-[13px] md:mx-6 md:mb-[18px]"
          role="status"
        >
          <CloudOff className="mt-0.5 h-5 w-5 shrink-0 text-warning" aria-hidden />
          <p className="min-w-0 font-body text-[12px] leading-relaxed text-ink">
            {t(`machines.updateProblem.${machine.update_problem}`, {
              defaultValue: t('machines.updateProblem.unknown'),
            })}
          </p>
        </div>
      )}

      {machine.workplaces.length > 0 ? (
        <div>
          <div
            className="hidden border-t border-line bg-canvas-deep/40 px-6 py-3 font-mono text-[9px] uppercase tracking-[0.11em] text-ink-muted md:grid md:grid-cols-[1fr_1fr_1.25fr] md:gap-5"
            aria-hidden
          >
            <span>{t('machines.runtimeColumn')}</span>
            <span>{t('machines.statusColumn')}</span>
            <span>{t('machines.agentsHeading')}</span>
          </div>
          {machine.workplaces.map((place) => (
            <Workplace key={place.id} place={place} />
          ))}
        </div>
      ) : (
        // Two ways to have no workplaces, and they need different things done about them.
        // A machine that has never sent a beat was linked and then never started — the
        // discovery that registers workplaces happens in `start`, not in `login`. A machine
        // that *is* beating and still reports nothing has been asked and genuinely found no
        // agent CLI installed. Saying only "this machine has reported no agent CLI" is true of
        // both and useful for neither (FR-008h).
        <p className="border-t border-line px-[19px] py-4 font-body text-body-sm text-ink-light md:px-6">
          {withCode(machine.last_heartbeat_at === null ? t('machines.neverStarted') : t('machines.noCliFound'))}
        </p>
      )}

      {mine && <MachineAutomations machineId={machine.id} />}

      {rights.mayLeave && (
      <footer className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-line px-[19px] py-3 md:px-6">
        <p className="min-w-0 flex-[1_1_240px] font-body text-[12px] text-ink-muted">
          {rights.mayTune ? t('machines.ceilingHint') : t('machines.notYoursHint')}
        </p>
        {!confirming && (
          <button type="button" onClick={() => setConfirming(true)} className="btn btn-ghost btn-sm text-danger hover:enabled:text-danger">
            <Trash2 className="h-4 w-4" aria-hidden /> {t('machines.remove')}
          </button>
        )}
      </footer>
      )}

      {confirming && (
        <div className="mx-[18px] mb-4 rounded-md border border-danger/30 bg-danger-soft px-4 py-3 md:mx-6" data-testid="machine-remove-choice">
          <p className="font-body text-body-sm font-medium text-ink-strong">
            {t('machines.removeAsk', { name: machine.display_name || machine.id })}
          </p>
          <div className="mt-3 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <div className="min-w-0 sm:flex-[1_1_240px]">
              <button type="button" onClick={() => remove('leave')} disabled={removing !== null} className="btn btn-secondary btn-sm">
                {removing === 'leave' && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
                {t('machines.leaveThis')}
              </button>
              <p className="mt-1.5 font-body text-[12px] leading-snug text-ink-light">{t('machines.leaveThisHint')}</p>
            </div>
            {rights.mayRemove && (
              <div className="min-w-0 sm:flex-[1_1_240px]">
                <button type="button" onClick={() => remove('remove')} disabled={removing !== null} className="btn btn-danger btn-sm">
                  {removing === 'remove' && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
                  {t('machines.removeForGood')}
                </button>
                <p className="mt-1.5 font-body text-[12px] leading-snug text-ink-light">{t('machines.removeForGoodHint')}</p>
              </div>
            )}
          </div>
          <button type="button" onClick={() => setConfirming(false)} disabled={removing !== null} className="btn-text mt-3 text-[13px]">
            {t('machines.removeNo')}
          </button>
        </div>
      )}
      {removeError && (
        <p className="mx-[18px] mb-4 font-body text-body-sm text-danger md:mx-6" role="alert">
          {removeError}
        </p>
      )}
    </motion.section>
  );
}

// ─── The screen ──────────────────────────────────────────────────────────────

/** What makes this screen read its machines again (spec 005 T063, Constitution IV): a machine
 *  linked or brought in here; one that reported its runtimes, stopped, was renamed, retuned,
 *  taken out or removed; and a person leaving, whose machines leave with them. */
const REREAD_ON = new Set([MACHINE_LINKED, WORKPLACES_REPORTED, 'member.changed']);
/** A daemon starting in one workspace is heard in every one it serves, often back to back. */
const REREAD_DEBOUNCE_MS = 300;

export default function Machines() {
  const { workspaceId } = useParams();
  const { t } = useTranslation();
  const [machines, setMachines] = useState<MachineDTO[] | null>(null);
  const [owned, setOwned] = useState<OwnedMachineDTO[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [reloading, setReloading] = useState(false);
  const [bringing, setBringing] = useState<string | null>(null);
  const [bringError, setBringError] = useState<string | null>(null);

  // No state set on the way in, only on the way back: the first read is announced by
  // `machines` still being null, and the spinner on the button belongs to the person who
  // pressed it.
  const load = useCallback(() => {
    if (!workspaceId) return Promise.resolve();
    // The person's own machines too: those not here yet are offered to bring in (FR-006b). A
    // failure there only hides the offer; the list of this workspace's machines still shows.
    void myMachines()
      .then(setOwned)
      .catch(() => setOwned([]));
    return listMachines(workspaceId)
      .then((rows) => {
        setMachines(rows);
        setError(null);
      })
      .catch((e) => setError(errorText(e, t)));
  }, [workspaceId, t]);

  function bringIn(machineId: string) {
    if (!workspaceId) return;
    setBringing(machineId);
    setBringError(null);
    bringMachineIn(workspaceId, machineId)
      .then(() => load())
      .catch((e) => setBringError(errorText(e, t)))
      .finally(() => setBringing(null));
  }

  const toBringIn = machines ? machinesToBringIn(owned, machines) : [];
  const bringInSection =
    toBringIn.length > 0 ? (
      <section className="surface flex flex-col gap-4 px-[18px] py-5 sm:px-[22px]" data-testid="machines-bring-in">
        <div className="flex items-start gap-3">
          <PlusCircle className="mt-0.5 h-[22px] w-[22px] shrink-0 text-sapphire-strong" aria-hidden />
          <div className="min-w-0">
            <h3 className="font-display text-[20px] font-normal text-ink-strong">{t('machines.bringInTitle')}</h3>
            <p className="mt-1 font-body text-[13px] leading-relaxed text-ink-light">{t('machines.bringInBody')}</p>
          </div>
        </div>
        <ul className="flex flex-col gap-2">
          {toBringIn.map((machine) => (
            <li
              key={machine.id}
              className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-md border border-line px-4 py-3"
            >
              <div className="min-w-0">
                <p className="truncate font-body text-body-md font-medium text-ink-strong">
                  {machine.display_name || t('machines.unnamed')}
                </p>
                <p className="truncate font-mono text-[11px] text-ink-muted">
                  {machine.platform}
                  {machine.linked_by === 'desktop' ? ` · ${t('machines.desktopBadge')}` : ''}
                </p>
              </div>
              <button type="button" onClick={() => bringIn(machine.id)} disabled={bringing !== null} className="btn btn-primary btn-sm">
                {bringing === machine.id && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
                {t('machines.bringIn')}
              </button>
            </li>
          ))}
        </ul>
        {bringError && (
          <p className="font-body text-body-sm text-danger" role="alert">
            {bringError}
          </p>
        )}
      </section>
    ) : null;

  useEffect(() => {
    void load();
  }, [load]);

  // Pushed, never polled: the event is a reason to read again, not the state (T063).
  useEffect(() => {
    let pending: ReturnType<typeof setTimeout> | null = null;
    const off = onWorkspaceEvent((event) => {
      if (!REREAD_ON.has(event.type) || pending) return;
      pending = setTimeout(() => {
        pending = null;
        void load();
      }, REREAD_DEBOUNCE_MS);
    });
    return () => {
      off();
      if (pending) clearTimeout(pending);
    };
  }, [load]);

  const reload = () => {
    setReloading(true);
    void load().finally(() => setReloading(false));
  };

  const onlineCount = machines?.filter((m) => m.reachable).length ?? 0;
  // Only versions machines actually reported — no "latest release" is known on this side.
  const versions = [...new Set((machines ?? []).map((m) => m.daemon_version).filter(Boolean))];

  const linkButton = (
    <Link to="/link" className="btn btn-primary">
      <Plug className="h-4 w-4" aria-hidden />
      {t('machines.linkMachine')}
    </Link>
  );

  return (
    <div className="mx-auto flex w-full max-w-[1240px] flex-col gap-6 pb-10">
      <PageTitle
        eyebrow={t('machines.eyebrow')}
        title={t('machines.title')}
        subtitle={t('machines.subtitle')}
        actions={
          <>
            <button type="button" onClick={reload} disabled={reloading} className="btn btn-ghost">
              <RefreshCw className={cn('h-4 w-4', reloading && 'animate-spin')} aria-hidden />
              {t('machines.refresh')}
            </button>
            {linkButton}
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

      {machines === null ? (
        <div className="flex items-center justify-center gap-2 py-12 font-body text-body-md text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t('machines.loading')}
        </div>
      ) : machines.length === 0 ? (
        <section className="surface flex flex-col items-center px-5 py-12 text-center sm:px-8">
          <span className="mb-4 flex h-14 w-14 items-center justify-center rounded-full border border-line bg-canvas-deep text-ink-muted">
            <Cpu className="h-6 w-6" strokeWidth={1.5} aria-hidden />
          </span>
          <h2 className="font-display text-display-sm text-ink-strong">{t('machines.empty.title')}</h2>
          <p className="mt-2 max-w-xl font-body text-body-md text-ink-light">{t('machines.empty.description')}</p>
          {bringInSection && <div className="mt-6 w-full max-w-2xl text-left">{bringInSection}</div>}
          {/* Two ways out, because the old screen offered none: it named a command and left the
              reader to work out what a daemon is and where to get one (FR-008h). */}
          <div className="mt-6 flex flex-wrap items-center justify-center gap-2.5">
            {linkButton}
            <a href={DOCS.machines} target="_blank" rel="noreferrer" className="btn btn-secondary">
              {t('machines.empty.readGuide')}
              <ExternalLink className="h-3.5 w-3.5 text-ink-muted" aria-hidden />
            </a>
          </div>
        </section>
      ) : (
        <>
          <div className="surface flex items-center gap-3.5 px-4 py-4 sm:px-[22px] sm:py-[18px]">
            <HeartPulse className={cn('h-[22px] w-[22px] shrink-0', onlineCount > 0 ? 'text-success' : 'text-ink-muted')} aria-hidden />
            <div className="min-w-0 flex-1">
              <p className="font-display text-[17px] font-normal text-ink-strong sm:text-[19px]">
                {t('machines.summary', { online: onlineCount, total: machines.length })}
              </p>
              <p className="mt-0.5 font-body text-[12px] text-ink-light">{t('machines.summaryHint')}</p>
            </div>
            {versions.length > 0 && (
              <code className="hidden shrink-0 font-mono text-[11px] text-ink-muted md:block">
                armarius-daemon {versions.join(' · ')}
              </code>
            )}
          </div>

          <div className="flex flex-col gap-3.5">
            {machines.map((machine) => (
              <Machine
                key={machine.id}
                machine={machine}
                onChanged={(fresh) =>
                  setMachines((rows) => (rows ?? []).map((row) => (row.id === fresh.id ? fresh : row)))
                }
                onRemoved={(id) => setMachines((rows) => (rows ?? []).filter((row) => row.id !== id))}
              />
            ))}
          </div>

          {bringInSection}

          <section className="flex flex-col gap-3 rounded-lg border border-dashed border-line-strong px-[18px] py-5 sm:flex-row sm:items-center sm:gap-[15px] sm:px-[22px]">
            <Terminal className="h-[23px] w-[23px] shrink-0 text-gold" aria-hidden />
            <div className="min-w-0 flex-1">
              <h3 className="font-display text-[20px] font-normal text-ink-strong">{t('machines.noteTitle')}</h3>
              <p className="mt-1 font-body text-[13px] leading-relaxed text-ink-light">{withCode(t('machines.noteBody'))}</p>
            </div>
            <a href={DOCS.machines} target="_blank" rel="noreferrer" className="btn-text shrink-0">
              {t('machines.guide')}
              <ExternalLink className="h-3.5 w-3.5" aria-hidden />
            </a>
          </section>
        </>
      )}
    </div>
  );
}
