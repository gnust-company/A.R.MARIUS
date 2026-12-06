// The desktop app's daemon state, as the app last pushed it (spec 004 FR-005a).
//
// Null until the first push arrives, and forever in a normal browser. Nothing here asks in a
// loop (Constitution IV): the app pushes, this keeps the latest.

import { useEffect, useState } from 'react'

import { onDesktopDaemonState, type DaemonState } from '@/lib/desktop'

export function useDesktopDaemonState(enabled: boolean): DaemonState | null {
  const [state, setState] = useState<DaemonState | null>(null)

  useEffect(() => {
    if (!enabled) return
    return onDesktopDaemonState(setState)
  }, [enabled])

  return enabled ? state : null
}
