// What every local page shares: the bridge the preload gives it, and its strings.
import { translate, type Locale, type MessageKey, type Params } from '../main/i18n'
import type { AppOption, ConnectResult, DaemonDetails, DaemonState, LocalContext, UpdateStatus } from '../shared/bridge'
import { LOGO_SVG } from './logo'

export interface ArmariusLocal {
  context(): Promise<LocalContext>
  connect(url: string): Promise<ConnectResult>
  retry(): Promise<void>
  changeServer(): Promise<void>
  details(): Promise<DaemonDetails>
  setOption(option: AppOption, value: boolean): Promise<void>
  restartDaemon(): Promise<void>
  openLogFolder(): void
  onUpdateStatus(listener: (status: UpdateStatus) => void): () => void
  checkUpdate(): Promise<void>
  installUpdate(): void
  openDownloadPage(): void
  onDaemonState(listener: (state: DaemonState) => void): () => void
}

declare global {
  interface Window {
    armariusLocal?: ArmariusLocal
  }
}

export function bridge(): ArmariusLocal {
  if (!window.armariusLocal) throw new Error('armariusLocal is missing: the preload did not run')
  return window.armariusLocal
}

export type Translate = (key: MessageKey, params?: Params) => string

/** Fill every `data-i18n` element and set the page's language. */
export async function start(): Promise<{ context: LocalContext; t: Translate }> {
  const context = await bridge().context()
  const locale: Locale = context.locale
  const t: Translate = (key, params) => translate(locale, key, params)
  document.documentElement.lang = locale
  for (const element of document.querySelectorAll<HTMLElement>('[data-i18n]')) {
    element.textContent = t(element.dataset.i18n as MessageKey)
  }
  for (const element of document.querySelectorAll<HTMLElement>('[data-i18n-placeholder]')) {
    element.setAttribute('placeholder', t(element.dataset.i18nPlaceholder as MessageKey))
  }
  const brand = document.querySelector('.brand')
  if (brand) brand.insertAdjacentHTML('afterbegin', LOGO_SVG)
  document.title = t('app.name')
  return { context, t }
}

export function byId<T extends HTMLElement>(id: string): T {
  const element = document.getElementById(id)
  if (!element) throw new Error(`#${id} is missing`)
  return element as T
}
