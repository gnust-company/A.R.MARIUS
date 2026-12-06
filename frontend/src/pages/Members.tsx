// The people of a workspace (spec 005 FR-006, contracts/user-surface.md, screen 1).
//
// Everybody in the workspace can read who else is in it. Owners and coordinators also see the
// pending invitations and can invite: Armarius sends no email, so inviting ends with a link the
// inviter copies and sends themselves. The link exists only in that one answer — the server
// keeps a hash of its secret, not the secret — so the dialog says plainly that it will not be
// shown again.
//
// Owners and coordinators also change roles and remove people, row by row; whatever touches the
// owner role is an owner's to do (FR-010). Everyone can leave, except the last owner, who is told
// why rather than shown a button that would only be refused (FR-011, FR-012).

import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Check, Copy, ExternalLink, Link2, Loader2, LogOut, MailPlus, UserMinus, UserRound, X } from 'lucide-react';

import PageTitle from '@/components/PageTitle';
import { DOCS } from '@/lib/docs';
import Modal from '@/components/Modal';
import ConfirmDialog from '@/components/ConfirmDialog';
import Dropdown from '@/components/Dropdown';
import { onWorkspaceEvent } from '@/hooks/use-workspace-events';
import {
  changeMemberRole,
  inviteToWorkspace,
  leaveWorkspace,
  removeMember,
  listInvitations,
  listMembers,
  revokeInvitation,
  type InvitableRole,
  type InvitationCreatedDTO,
  type InvitationDTO,
  type MemberDTO,
} from '@/lib/api';
import { errorText } from '@/lib/errors';
import { notifyLoadFailed } from '@/lib/notify';
import { can, mayChangeRole, rolesOffered, type WorkspaceRole } from '@/lib/permissions';
import { cn } from '@/lib/utils';
import { formatDate } from '@/components/project/projectFormat';
import { useAppStore } from '@/store/appStore';

const MEMBER_CHANGED = 'member.changed';

export default function Members() {
  const { t, i18n } = useTranslation();
  const { workspaceId } = useParams();
  const currentUser = useAppStore((s) => s.currentUser);
  const myRole = useAppStore((s) => s.workspaces.find((w) => w.id === workspaceId)?.myRole);
  const mayInvite = can(myRole, 'manage_people');

  const [members, setMembers] = useState<MemberDTO[] | null>(null);
  const [invitations, setInvitations] = useState<InvitationDTO[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [inviting, setInviting] = useState(false);
  const [withdrawing, setWithdrawing] = useState<InvitationDTO | null>(null);
  const [removing, setRemoving] = useState<MemberDTO | null>(null);
  const [leaving, setLeaving] = useState(false);
  const navigate = useNavigate();
  const refreshWorkspaces = useAppStore((s) => s.refreshWorkspaces);

  // No state set on the way in, only on the way back: the first read is announced by
  // `members` still being null.
  const load = useCallback(() => {
    if (!workspaceId) return Promise.resolve();
    return Promise.all([
      listMembers(workspaceId),
      mayInvite ? listInvitations(workspaceId) : Promise.resolve([] as InvitationDTO[]),
    ])
      .then(([people, pending]) => {
        setMembers(people);
        setInvitations(pending);
        setError(null);
      })
      .catch((e) => {
        notifyLoadFailed(e);
        setError(errorText(e, t));
      });
  }, [workspaceId, mayInvite, t]);

  useEffect(() => {
    void load();
  }, [load]);

  // Someone joined, an invitation was made or withdrawn: re-read rather than patch (Constitution IV).
  useEffect(() => onWorkspaceEvent((event) => {
    if (event.type === MEMBER_CHANGED) void load();
  }), [load]);

  const when = (iso?: string | null) => (iso ? formatDate(iso, i18n.language) ?? '—' : '—');

  const ownerCount = members?.filter((m) => m.role === 'owner').length ?? 0;
  const lastOwner = myRole === 'owner' && ownerCount <= 1;

  async function setRole(member: MemberDTO, role: WorkspaceRole) {
    if (!workspaceId || role === member.role) return;
    try {
      await changeMemberRole(workspaceId, member.user_id, role);
      // My own role may be the one that changed; the buttons on every screen follow it.
      if (member.user_id === currentUser?.id) await refreshWorkspaces();
      await load();
    } catch (e) {
      setError(errorText(e, t));
    }
  }

  const inviteButton = mayInvite ? (
    <button type="button" className="btn btn-primary" onClick={() => setInviting(true)}>
      <MailPlus className="h-4 w-4" aria-hidden />
      {t('members.invite')}
    </button>
  ) : null;

  return (
    <div className="mx-auto flex w-full max-w-[1240px] flex-col gap-6 pb-10">
      <PageTitle
        eyebrow={t('members.eyebrow')}
        title={t('members.title')}
        subtitle={t('members.subtitle')}
        actions={
          <>
            {/* What each role may do is a table, not a sentence: the guide holds it. */}
            <a href={DOCS.members} target="_blank" rel="noreferrer" className="btn-text shrink-0">
              {t('members.guide')}
              <ExternalLink className="h-3.5 w-3.5" aria-hidden />
            </a>
            {inviteButton}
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

      {members === null ? (
        <div className="flex items-center justify-center gap-2 py-12 font-body text-body-md text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t('members.loading')}
        </div>
      ) : (
        <section className="surface overflow-hidden" aria-labelledby="members-heading">
          <div className="flex items-center justify-between gap-3 px-4 py-4 sm:px-6">
            <h2 id="members-heading" className="font-display text-[19px] font-normal text-ink-strong">
              {t('members.title')}
            </h2>
            <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-ink-muted">
              {t('members.count', { count: members.length })}
            </span>
          </div>
          <div className="hidden border-t border-line px-6 py-2.5 md:grid md:grid-cols-[1.3fr_1.4fr_1fr_0.7fr_44px] md:gap-5">
            {[t('members.colName'), t('members.colEmail'), t('members.colRole'), t('members.colJoined')].map((h) => (
              <span key={h} className="font-mono text-[10px] uppercase tracking-[0.14em] text-ink-muted">{h}</span>
            ))}
          </div>
          <ul>
            {members.map((m) => (
              <li
                key={m.user_id}
                className="grid grid-cols-1 gap-1.5 border-t border-line px-4 py-3.5 sm:px-6 md:grid-cols-[1.3fr_1.4fr_1fr_0.7fr_44px] md:items-center md:gap-5"
              >
                <div className="flex min-w-0 items-center gap-2.5">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-canvas-deep text-ink-muted">
                    <UserRound className="h-4 w-4" aria-hidden />
                  </span>
                  <span className="truncate font-body text-body-md text-ink-strong">{m.name || m.email}</span>
                  {m.user_id === currentUser?.id && (
                    <span className="shrink-0 rounded-sm border border-line px-1.5 py-0.5 font-mono text-[10px] text-ink-muted">
                      {t('members.you')}
                    </span>
                  )}
                </div>
                <span className="truncate font-body text-body-sm text-ink-light">{m.email}</span>
                {/* Others, by role; oneself only as an owner who is not the last one — stepping
                    down is allowed then (FR-011), and anyone else leaves instead. */}
                {(m.user_id !== currentUser?.id || (myRole === 'owner' && !lastOwner)) &&
                rolesOffered(myRole, m.role).length > 1 ? (
                  <Dropdown
                    size="sm"
                    value={m.role}
                    onChange={(v) => void setRole(m, v as WorkspaceRole)}
                    ariaLabel={t('members.changeRole', { name: m.name || m.email })}
                    items={rolesOffered(myRole, m.role).map((r) => ({ value: r, label: t(`roles.${r}`) }))}
                    className="max-w-[220px]"
                  />
                ) : (
                  <span className="font-body text-body-sm text-ink">{t(`roles.${m.role}`)}</span>
                )}
                <span className="font-body text-body-sm text-ink-muted">{when(m.joined_at)}</span>
                {m.user_id !== currentUser?.id && mayChangeRole(myRole, m.role) ? (
                  <button
                    type="button"
                    className="flex h-11 w-11 items-center justify-center rounded-md text-ink-muted transition-colors hover:bg-danger-soft hover:text-danger"
                    onClick={() => setRemoving(m)}
                    aria-label={t('members.remove', { name: m.name || m.email })}
                    title={t('members.remove', { name: m.name || m.email })}
                  >
                    <UserMinus className="h-4 w-4" aria-hidden />
                  </button>
                ) : (
                  <span aria-hidden />
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {mayInvite ? (
        <section className="surface overflow-hidden" aria-labelledby="pending-heading">
          <h2 id="pending-heading" className="px-4 py-4 font-display text-[19px] font-normal text-ink-strong sm:px-6">
            {t('members.pendingTitle')}
          </h2>
          {invitations.length === 0 ? (
            <p className="border-t border-line px-4 py-5 font-body text-body-sm text-ink-muted sm:px-6">
              {t('members.pendingEmpty')}
            </p>
          ) : (
            <ul>
              {invitations.map((inv) => (
                <li
                  key={inv.id}
                  className="flex flex-col gap-2 border-t border-line px-4 py-3.5 sm:flex-row sm:items-center sm:gap-5 sm:px-6"
                >
                  <span className="min-w-0 flex-1 truncate font-body text-body-md text-ink-strong">{inv.email}</span>
                  <span className="font-body text-body-sm text-ink">{t(`roles.${inv.role}`)}</span>
                  <span className="font-body text-body-sm text-ink-muted">
                    {t('members.expiresOn', { date: when(inv.expires_at) })}
                  </span>
                  <button type="button" className="btn btn-ghost self-start sm:self-auto" onClick={() => setWithdrawing(inv)}>
                    <X className="h-4 w-4" aria-hidden />
                    {t('members.revoke')}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : (
        members !== null && (
          <p className="font-body text-body-sm text-ink-muted">{t('members.managersOnly')}</p>
        )
      )}

      {members !== null && (
        <section className="surface flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div className="min-w-0">
            <h2 className="font-display text-[17px] font-normal text-ink-strong">{t('members.leaveTitle')}</h2>
            <p className="mt-0.5 font-body text-body-sm text-ink-light">
              {lastOwner ? t('members.lastOwnerHint') : t('members.leaveHint')}
            </p>
          </div>
          <button
            type="button"
            className="btn btn-secondary shrink-0 self-start sm:self-auto"
            disabled={lastOwner}
            onClick={() => setLeaving(true)}
          >
            <LogOut className="h-4 w-4" aria-hidden />
            {t('members.leave')}
          </button>
        </section>
      )}

      {workspaceId && (
        <InviteDialog
          isOpen={inviting}
          workspaceId={workspaceId}
          onClose={() => setInviting(false)}
          onInvited={() => void load()}
        />
      )}

      <ConfirmDialog
        isOpen={withdrawing !== null}
        onClose={() => setWithdrawing(null)}
        onConfirm={async () => {
          if (!workspaceId || !withdrawing) return;
          try {
            await revokeInvitation(workspaceId, withdrawing.id);
          } catch (e) {
            setError(errorText(e, t));
          }
          setWithdrawing(null);
          await load();
        }}
        title={t('members.revokeTitle')}
        message={t('members.revokeBody', { email: withdrawing?.email ?? '' })}
        confirmLabel={t('members.revoke')}
        cancelLabel={t('members.cancel')}
        danger
      />

      <ConfirmDialog
        isOpen={removing !== null}
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          if (!workspaceId || !removing) return;
          try {
            await removeMember(workspaceId, removing.user_id);
          } catch (e) {
            setError(errorText(e, t));
          }
          setRemoving(null);
          await load();
        }}
        title={t('members.removeTitle', { name: removing?.name || removing?.email || '' })}
        message={t('members.removeBody')}
        confirmLabel={t('members.removeConfirm')}
        cancelLabel={t('members.cancel')}
        danger
      />

      <ConfirmDialog
        isOpen={leaving}
        onClose={() => setLeaving(false)}
        onConfirm={async () => {
          if (!workspaceId) return;
          try {
            await leaveWorkspace(workspaceId);
            setLeaving(false);
            await refreshWorkspaces();
            navigate('/workspaces', { replace: true });
          } catch (e) {
            setLeaving(false);
            setError(errorText(e, t));
          }
        }}
        title={t('members.leaveConfirmTitle')}
        message={t('members.leaveConfirmBody')}
        confirmLabel={t('members.leave')}
        cancelLabel={t('members.cancel')}
        danger
      />
    </div>
  );
}

// ─── Inviting ────────────────────────────────────────────────────────────────

const ROLES: InvitableRole[] = ['member', 'coordinator'];

function InviteDialog({
  isOpen,
  workspaceId,
  onClose,
  onInvited,
}: {
  isOpen: boolean;
  workspaceId: string;
  onClose: () => void;
  onInvited: () => void;
}) {
  const { t } = useTranslation();
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<InvitableRole>('member');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<InvitationCreatedDTO | null>(null);
  const [copied, setCopied] = useState(false);

  const close = () => {
    setEmail('');
    setRole('member');
    setError(null);
    setCreated(null);
    setCopied(false);
    onClose();
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setCreated(await inviteToWorkspace(workspaceId, email.trim(), role));
      onInvited();
    } catch (err) {
      setError(errorText(err, t));
    }
    setBusy(false);
  }

  async function copy() {
    if (!created) return;
    try {
      await navigator.clipboard.writeText(created.link);
      setCopied(true);
    } catch {
      // No clipboard (an http page on another machine): the link is selectable in the box.
      setCopied(false);
    }
  }

  const hints = useMemo(
    () => ({ member: t('members.roleMemberHint'), coordinator: t('members.roleCoordinatorHint') }),
    [t],
  );

  return (
    <Modal
      isOpen={isOpen}
      onClose={close}
      eyebrow={t('members.eyebrow')}
      title={created ? t('members.linkTitle') : t('members.inviteTitle')}
      footer={
        created ? (
          <button type="button" className="btn btn-primary" onClick={close}>
            {t('members.done')}
          </button>
        ) : (
          <>
            <button type="button" className="btn btn-ghost" onClick={close}>
              {t('members.cancel')}
            </button>
            <button type="submit" form="invite-form" className="btn btn-primary" disabled={busy || !email.trim()}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Link2 className="h-4 w-4" aria-hidden />}
              {t('members.create')}
            </button>
          </>
        )
      }
    >
      {created ? (
        <div className="space-y-3">
          <p className="font-body text-body-sm text-ink-light">{t('members.linkHint', { email: created.email })}</p>
          <div className="flex items-stretch gap-2">
            <input
              readOnly
              value={created.link}
              onFocus={(e) => e.currentTarget.select()}
              aria-label={t('members.linkTitle')}
              className="field min-w-0 flex-1 font-mono text-[12px]"
            />
            <button type="button" className="btn btn-secondary shrink-0" onClick={copy}>
              {copied ? <Check className="h-4 w-4 text-success" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
              {copied ? t('members.copied') : t('members.copy')}
            </button>
          </div>
        </div>
      ) : (
        <form id="invite-form" onSubmit={submit} className="space-y-4">
          <p className="font-body text-body-sm text-ink-light">{t('members.inviteLead')}</p>
          <div>
            <label htmlFor="invite-email" className="mb-1.5 block font-body text-body-sm font-medium text-ink">
              {t('members.emailLabel')}
            </label>
            <input
              id="invite-email"
              type="email"
              required
              autoComplete="off"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="field"
            />
          </div>
          <fieldset>
            <legend className="mb-1.5 block font-body text-body-sm font-medium text-ink">{t('members.roleLabel')}</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {ROLES.map((r) => (
                <label
                  key={r}
                  className={cn(
                    'cursor-pointer rounded-md border px-3 py-2.5 transition-colors',
                    role === r ? 'border-sapphire-strong bg-sapphire-soft' : 'border-line hover:border-line-strong',
                  )}
                >
                  <input
                    type="radio"
                    name="invite-role"
                    value={r}
                    checked={role === r}
                    onChange={() => setRole(r)}
                    className="sr-only"
                  />
                  <span className="block font-body text-body-sm font-medium text-ink-strong">{t(`roles.${r}`)}</span>
                  <span className="mt-0.5 block font-body text-[12px] leading-snug text-ink-light">{hints[r]}</span>
                </label>
              ))}
            </div>
          </fieldset>
          {error && (
            <p role="alert" className="font-body text-body-sm text-danger">
              {error}
            </p>
          )}
        </form>
      )}
    </Modal>
  );
}
