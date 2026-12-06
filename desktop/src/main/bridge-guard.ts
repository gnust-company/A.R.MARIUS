// Who may call the main process (research R3, contracts/desktop-bridge.md *Luật*). Pure, so it
// runs under plain Node in vitest; bridge.ts feeds it what Electron says about each sender.
import { decideNavigation } from './navigation'

export interface Sender {
  /** `event.sender.id`. */
  webContentsId: number
  /** `event.senderFrame.url`, or null when the frame is gone. */
  frameUrl: string | null
  /** Whether the call came from the top frame rather than an iframe inside the page. */
  isMainFrame: boolean
}

/** A call on a web-UI channel: the main window's top frame, on the saved server's origin. */
export function isWebSender(
  sender: Sender,
  mainWindowId: number | null,
  serverOrigin: string | null,
): boolean {
  if (mainWindowId === null || serverOrigin === null) return false
  if (sender.webContentsId !== mainWindowId || !sender.isMainFrame || !sender.frameUrl) return false
  return decideNavigation(sender.frameUrl, serverOrigin) === 'allow'
}

/** A call on a local-page channel: one of the app's windows, showing one of its own pages. */
export function isLocalSender(
  sender: Sender,
  appWindowIds: ReadonlySet<number>,
  pagesUrl: string,
): boolean {
  if (!appWindowIds.has(sender.webContentsId) || !sender.isMainFrame || !sender.frameUrl) {
    return false
  }
  let url: URL
  try {
    url = new URL(sender.frameUrl)
  } catch {
    return false
  }
  // The origin of a `file:` URL is opaque; compare the normalised location without query.
  return url.protocol === 'file:' && `${url.protocol}//${url.host}${url.pathname}`.startsWith(pagesUrl)
}
