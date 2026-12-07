// A band at the top of the app's window when this machine cannot take work for a reason the
// person has to act on (spec 004 FR-016, FR-017). Only inside the desktop app; in a browser
// there is no daemon state and nothing renders.
import { AlertTriangle } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { desktopNoticeFor, hasDesktop, openDesktopSettings } from '@/lib/desktop'
import { useDesktopDaemonState } from '@/hooks/use-desktop-daemon-state'

export default function DesktopNotice() {
  const { t } = useTranslation()
  const state = useDesktopDaemonState(hasDesktop())
  const notice = desktopNoticeFor(state)
  if (!notice) return null
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-danger/30 bg-danger-soft px-4 py-3 font-body text-body-sm text-ink-strong sm:px-6"
    >
      <AlertTriangle className="h-4 w-4 shrink-0 text-danger" aria-hidden />
      <p className="min-w-0 flex-1">
        <span className="font-medium">{t(`desktopNotice.${notice}.title`)}</span>{' '}
        {t(`desktopNotice.${notice}.body`)}
      </p>
      <button type="button" onClick={openDesktopSettings} className="btn btn-secondary btn-sm shrink-0">
        {t('desktopNotice.openSettings')}
      </button>
    </div>
  )
}
