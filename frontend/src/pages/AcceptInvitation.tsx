// The page an invitation link opens: `/invite/:token` (spec 005 FR-004, contracts/user-surface.md
// screen 2).
//
// Taking an invitation up needs two things together: this link, and an account at the address
// it was made out to. Armarius does not verify addresses at sign-up, so the address alone is not
// proof — the link is (decided 2026-12-05).
//
// Signed out, the page sends the person to sign in or sign up and brings them back here after;
// the token rides on the address (`/login?next=/invite/…`), never in storage that outlives the
// tab. Signed in with the wrong account, it says so without saying whose invitation it is.

import { useEffect, useState } from 'react';
import { Navigate, useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { motion } from 'framer-motion';
import { ArrowLeft, Check, Loader2, MailOpen, TriangleAlert } from 'lucide-react';

import EntryFrame from '@/components/EntryFrame';
import { acceptInvitation, previewInvitation, type InvitationPreviewDTO } from '@/lib/api';
import { ApiError, errorText } from '@/lib/errors';
import { formatDate } from '@/components/project/projectFormat';
import { wsHref } from '@/lib/utils';
import { useAppStore } from '@/store/appStore';

type State =
  | { kind: 'loading' }
  | { kind: 'ready'; preview: InvitationPreviewDTO }
  | { kind: 'other-email' }
  | { kind: 'gone' }
  | { kind: 'failed'; message: string };

export default function AcceptInvitation() {
  const { token = '' } = useParams();
  const currentUser = useAppStore((s) => s.currentUser);

  if (!currentUser) {
    return <Navigate to={`/login?next=${encodeURIComponent(`/invite/${token}`)}`} replace />;
  }
  return <Invitation token={token} />;
}

function Invitation({ token }: { token: string }) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const hydrateWorkspaces = useAppStore((s) => s.hydrateWorkspaces);
  const setActiveWorkspace = useAppStore((s) => s.setActiveWorkspace);
  const logout = useAppStore((s) => s.logout);
  const [state, setState] = useState<State>({ kind: 'loading' });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    previewInvitation(token)
      .then((preview) => alive && setState({ kind: 'ready', preview }))
      .catch((e) => {
        if (!alive) return;
        setState(classify(e, t));
      });
    return () => {
      alive = false;
    };
  }, [token, t]);

  async function accept() {
    setBusy(true);
    try {
      const joined = await acceptInvitation(token);
      await hydrateWorkspaces();
      setActiveWorkspace(joined.workspace_id);
      navigate(wsHref(joined.workspace_id, '/home'), { replace: true });
    } catch (e) {
      setState(classify(e, t));
    }
    setBusy(false);
  }

  function switchAccount() {
    logout();
    navigate(`/login?next=${encodeURIComponent(`/invite/${token}`)}`, { replace: true });
  }

  const back = (
    <button type="button" className="btn btn-ghost" onClick={() => navigate('/workspaces')}>
      <ArrowLeft className="h-4 w-4" aria-hidden />
      {t('invitation.back')}
    </button>
  );

  return (
    <EntryFrame>
      <motion.div
        className="w-full max-w-[520px]"
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2 }}
      >
        <div className="surface shadow-[var(--shadow)] px-[18px] py-7 text-center sm:p-9">
          {state.kind === 'loading' && (
            <p className="flex items-center justify-center gap-2 font-body text-body-md text-ink-muted">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t('invitation.loading')}
            </p>
          )}

          {state.kind === 'ready' && (
            <div className="space-y-3">
              <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-full border border-line bg-surface">
                <MailOpen className="h-5 w-5 text-sapphire-strong" aria-hidden />
              </span>
              <p className="eyebrow">{t('invitation.eyebrow')}</p>
              <h1 className="font-display text-[28px] font-normal leading-[1.12] tracking-[-0.03em] text-ink-strong sm:text-[32px]">
                {t('invitation.title', { workspace: state.preview.workspace_name })}
              </h1>
              <p className="font-body text-body-md text-ink-light">
                {state.preview.invited_by_name
                  ? t('invitation.lead', { name: state.preview.invited_by_name })
                  : t('invitation.leadNoName')}
              </p>
              <p className="font-body text-body-md text-ink">
                {t('invitation.role', { role: t(`roles.${state.preview.role}`) })}
              </p>
              <p className="font-body text-body-sm text-ink-muted">
                {t('invitation.expires', {
                  date: formatDate(state.preview.expires_at, i18n.language) ?? '—',
                })}
              </p>
              <div className="pt-3">
                <button type="button" className="btn btn-primary" onClick={accept} disabled={busy}>
                  {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Check className="h-4 w-4" aria-hidden />}
                  {t('invitation.accept')}
                </button>
              </div>
            </div>
          )}

          {(state.kind === 'other-email' || state.kind === 'gone' || state.kind === 'failed') && (
            <div className="space-y-3">
              <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-full border border-danger/30 bg-danger-soft">
                <TriangleAlert className="h-5 w-5 text-danger" aria-hidden />
              </span>
              <h1 className="font-display text-[26px] font-normal leading-[1.15] text-ink-strong">
                {state.kind === 'other-email'
                  ? t('invitation.otherEmailTitle')
                  : state.kind === 'gone'
                    ? t('invitation.goneTitle')
                    : t('invitation.eyebrow')}
              </h1>
              <p className="font-body text-body-md text-ink-light">
                {state.kind === 'other-email'
                  ? t('invitation.otherEmailBody')
                  : state.kind === 'gone'
                    ? t('invitation.goneBody')
                    : state.message}
              </p>
              <div className="flex flex-wrap items-center justify-center gap-2 pt-3">
                {state.kind === 'other-email' && (
                  <button type="button" className="btn btn-secondary" onClick={switchAccount}>
                    {t('invitation.signOut')}
                  </button>
                )}
                {back}
              </div>
            </div>
          )}
        </div>
      </motion.div>
    </EntryFrame>
  );
}

function classify(e: unknown, t: Parameters<typeof errorText>[1]): State {
  if (e instanceof ApiError && e.code === 'invitation_for_other_email') return { kind: 'other-email' };
  if (e instanceof ApiError && (e.code === 'invitation_gone' || e.status === 410)) return { kind: 'gone' };
  return { kind: 'failed', message: errorText(e, t) };
}
