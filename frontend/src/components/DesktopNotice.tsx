// The main window's word about the desktop app's daemon (spec 004 T057, FR-007a, FR-013).
//
// Inside the app, a daemon the server turned away or one the app gave up restarting means this
// computer has stopped taking work, and the agents placed on it are offline. The settings window
// says so, but nobody opens it to check; this band says it on every in-workspace screen until the
// daemon runs again. The state is pushed by the app (Constitution IV); nothing here asks in a loop.
// Outside the app it renders nothing.

import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertCircle } from 'lucide-react';

import {
  desktopNotice,
  foldDaemonState,
  hasDesktop,
  onDesktopDaemonState,
  openDesktopSettings,
  STOPPED_GRACE_MS,
  type SeenDaemonState,
} from '@/lib/desktop';
import { useAppStore } from '@/store/appStore';

function useSeenDaemonState(enabled: boolean): { seen: SeenDaemonState | null; now: number } {
  const [seen, setSeen] = useState<SeenDaemonState | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!enabled) return;
    return onDesktopDaemonState((state) => setSeen((prev) => foldDaemonState(prev, state, Date.now())));
  }, [enabled]);

  // A `stopped` that outlasts the grace period becomes news: one timer for the run, not a poll.
  const stoppedSince = seen?.stoppedSince ?? null;
  useEffect(() => {
    if (stoppedSince === null) return;
    const timer = setTimeout(() => setNow(Date.now()), Math.max(0, stoppedSince + STOPPED_GRACE_MS - Date.now()));
    return () => clearTimeout(timer);
  }, [stoppedSince]);

  return { seen, now };
}

export default function DesktopNotice() {
  const { t } = useTranslation();
  const inDesktop = hasDesktop();
  const { seen, now } = useSeenDaemonState(inDesktop);
  const [relinking, setRelinking] = useState(false);

  const stoppedFor = seen?.stoppedSince != null ? now - seen.stoppedSince : 0;
  const notice = desktopNotice(seen?.state ?? null, stoppedFor);
  if (!notice) return null;

  // Re-reading who is signed in hands the app a fresh session, and the app then links this same
  // computer again (FR-007a). If the web session is gone too, the auth guard takes over.
  async function relink() {
    setRelinking(true);
    try {
      await useAppStore.getState().hydrateMe();
    } catch {
      // hydrateMe already leaves a dead session to the auth guard
    }
    setRelinking(false);
  }

  return (
    <div
      className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-warning/35 bg-warning-soft px-3 py-2.5 font-body text-body-sm text-ink"
      role="alert"
      data-testid="desktop-notice"
      data-phase={notice.phase}
    >
      <span className="flex min-w-0 flex-[1_1_240px] items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden />
        <span>{t(`desktopNotice.${notice.phase}`)}</span>
      </span>
      {notice.action === 'relink' && (
        <button type="button" className="btn btn-secondary max-w-full whitespace-normal" disabled={relinking} onClick={() => void relink()}>
          {relinking ? t('desktopNotice.relinking') : t('desktopNotice.relink')}
        </button>
      )}
      {notice.action === 'settings' && (
        <button type="button" className="btn btn-secondary max-w-full whitespace-normal" onClick={openDesktopSettings}>
          {t('desktopNotice.openSettings')}
        </button>
      )}
    </div>
  );
}
