import { Suspense, useEffect, useState } from 'react';
import { Outlet, Navigate, useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import CommandPalette from './CommandPalette';
import DesktopNotice from './DesktopNotice';
import MobileNav from './MobileNav';
import Navbar from './Navbar';
import TopBar from './TopBar';
import { useAppStore } from '@/store/appStore';
import { useDocumentTitle } from '@/hooks/use-document-title';
import { onPatronEvent, useInboxCount } from '@/hooks/use-inbox-count';
import { useWorkspaceEvents } from '@/hooks/use-workspace-events';
import { cn } from '@/lib/utils';
import { useViewport } from '@/hooks/use-viewport';
import { notifyLoadFailed } from '@/lib/notify';
import { ApiError } from '@/lib/errors';

export default function Layout() {
  // The URL is the source of truth for which workspace is open. Everything below the
  // Layout lives under /w/:workspaceId, so `workspaceId` is always present here.
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const collapsed = useAppStore((s) => s.sidebarCollapsed);
  const viewport = useViewport();
  const workspaces = useAppStore((s) => s.workspaces);
  const activeWorkspaceId = useAppStore((s) => s.activeWorkspaceId);
  const setActiveWorkspace = useAppStore((s) => s.setActiveWorkspace);
  const hydrateWorkspace = useAppStore((s) => s.hydrateWorkspace);
  const refreshWorkspaces = useAppStore((s) => s.refreshWorkspaces);
  const navigate = useNavigate();
  const { t } = useTranslation();

  // Sync the active workspace to the URL and load its slice (agents/projects/SKILLS).
  // This is what makes a hard refresh on e.g. /w/<id>/skills keep the skills — boot only
  // hydrates the workspace *list*; the per-workspace slice is loaded here from the URL.
  useEffect(() => {
    if (!workspaceId) return;
    if (workspaceId !== activeWorkspaceId) setActiveWorkspace(workspaceId);
    void hydrateWorkspace(workspaceId).catch((e) => {
      // *Not found* on a workspace this person had a moment ago means they lost it: removed, or
      // the workspace was deleted. Take them back to their list and say so (spec 005 Edge Cases).
      if (e instanceof ApiError && e.status === 404) void lostWorkspace(workspaceId);
      else notifyLoadFailed(e);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- lostWorkspace reads the latest store
  }, [workspaceId, activeWorkspaceId, setActiveWorkspace, hydrateWorkspace]);

  // Removed while looking at the workspace: the server says so on the person's own channel, since
  // the workspace's channel closes on them at the same moment (spec 005 FR-015, R9).
  //
  // The event is a reason to re-read, never the verdict (contracts/push-events.md, principle 1):
  // the channel replays its recent past to a stream that reconnects, so a `membership.revoked`
  // from before someone was invited back arrives again later. Only the server's list says
  // whether this person is still in the workspace.
  async function lostWorkspace(id: string) {
    const name = useAppStore.getState().workspaces.find((w) => w.id === id)?.name ?? '';
    try {
      await refreshWorkspaces();
    } catch {
      return; // could not ask — leave the person where they are rather than guess
    }
    if (useAppStore.getState().workspaces.some((w) => w.id === id)) return;
    toast.info(t('members.removedNotice', { name }), { id: `removed-${id}` });
    navigate('/workspaces', { replace: true });
  }

  useEffect(
    () =>
      onPatronEvent((event) => {
        if (event.type !== 'membership.revoked') return;
        const lost = String(event.data.workspace_id ?? '');
        if (lost && lost === workspaceId) void lostWorkspace(lost);
        else void refreshWorkspaces().catch(() => {});
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- lostWorkspace reads the latest store
    [workspaceId, refreshWorkspaces],
  );

  // Subscribe to this workspace's control-plane SSE.
  useWorkspaceEvents(workspaceId ?? null);

  // And to the patron's own inbox channel, which is a different channel on purpose: a letter is
  // addressed to a person, not to a workspace, so it arrives keyed by who is asking. Mounted
  // here because the sidebar shows the count on every screen.
  useInboxCount(workspaceId);

  // The tab says which screen it holds and how many letters are waiting.
  useDocumentTitle();

  // ⌘K / Ctrl+K opens "go anywhere" from every in-workspace page.
  const [commandOpen, setCommandOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCommandOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // A stale/unknown workspace id (e.g. an old deep link) → back to the launcher. Guard
  // only after the list has loaded so we don't bounce during the initial hydrate.
  if (workspaces.length > 0 && workspaceId && !workspaces.some((w) => w.id === workspaceId)) {
    return <Navigate to="/workspaces" replace />;
  }

  return (
    <div className="min-h-[100dvh]">
      <Navbar />

      {/* Main content area — margin tracks the rail: none on a phone (drawer), the icon rail
          below desktop, and the person's own collapse choice on desktop (68px / 240px). */}
      <div
        className={cn(
          'transition-[margin] duration-300',
          viewport === 'tablet' && 'ml-[68px]',
          viewport === 'desktop' && (collapsed ? 'ml-[68px]' : 'ml-[240px]')
        )}
      >
        <TopBar onOpenCommand={() => setCommandOpen(true)} />
        {/* On a phone the bottom bar sits over the page, so the page keeps clear of it. */}
        <main className={cn('px-4 py-6 sm:px-6 sm:py-8 xl:px-9', viewport === 'phone' && 'pb-28')}>
          {/* Inside the desktop app only: this computer's daemon has stopped taking work (T057). */}
          <div className="empty:hidden mb-6">
            <DesktopNotice />
          </div>
          {/* Each screen is its own chunk. While one loads, only this area waits: the shell
              around it stays, and the reserved height keeps the footer from jumping up. */}
          <Suspense fallback={<div className="min-h-[60vh]" aria-busy="true" />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
      {viewport === 'phone' && <MobileNav />}
      <CommandPalette open={commandOpen} onClose={() => setCommandOpen(false)} />
    </div>
  );
}
