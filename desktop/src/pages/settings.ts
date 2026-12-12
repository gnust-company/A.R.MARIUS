// The app's settings (FR-014, research R10): this machine's daemon, its log, the three switches,
// the server address, and a restart button that is always there.
import { bridge, byId, start } from './common'
import type { MessageKey } from '../main/i18n'
import type { AppOption, DaemonState } from '../shared/bridge'

const OPTIONS: AppOption[] = ['runAtLogin', 'stopDaemonOnQuit', 'autoUpdate']

async function main(): Promise<void> {
  const { context, t } = await start()
  const local = bridge()
  const time = new Intl.DateTimeFormat(context.locale, { dateStyle: 'medium', timeStyle: 'medium' })
  const day = new Intl.DateTimeFormat(context.locale, { dateStyle: 'long' })
  const set = (id: string, text: string) => {
    byId(id).textContent = text
  }

  set('app-version', t('settings.appVersion', { version: context.appVersion }))
  set('server', context.serverUrl ?? '')
  byId('change').addEventListener('click', () => void local.changeServer())
  byId('open-log').addEventListener('click', () => local.openLogFolder())

  async function refreshDetails(): Promise<void> {
    const details = await local.details()
    set('daemon-version', details.version ? t('settings.daemonVersion', { version: details.version }) : '')
    set('token', details.tokenExpiresAt ? t('settings.tokenExpires', { date: day.format(new Date(details.tokenExpiresAt)) }) : '')
    set('token-error', details.tokenRenewError ? t('settings.tokenRenewError', { reason: details.tokenRenewError }) : '')
    set(
      'service',
      t(details.service === 'systemd' ? 'settings.serviceSystemd' : details.service === 'autostart' ? 'settings.serviceAutostart' : 'settings.serviceNone'),
    )
    // FR-014: the workspaces this machine serves, by name once the web UI has said them.
    const served = byId('workspaces')
    served.replaceChildren(
      ...(details.workspaces.length
        ? details.workspaces.map((workspace) => {
            const item = document.createElement('li')
            const name = document.createElement('span')
            name.className = 'served-name'
            name.textContent = workspace.name ?? t('settings.workspaceUnnamed', { id: workspace.id.slice(0, 8) })
            const count = document.createElement('span')
            count.className = 'served-count'
            count.textContent = t('settings.workspaceRuntimes', { count: workspace.runtimes, ready: workspace.ready })
            item.append(name, count)
            return item
          })
        : [Object.assign(document.createElement('li'), { textContent: t('settings.workspacesNone') })]),
    )
    for (const option of OPTIONS) byId<HTMLInputElement>(`opt-${option}`).checked = details.options[option]
    const log = byId('log')
    const atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 4
    log.textContent = details.log.length ? details.log.join('\n') : t('settings.logEmpty')
    if (atBottom) log.scrollTop = log.scrollHeight
    // The reason is the last line: show the end, not the start.
    const paused = byId('paused-log')
    paused.textContent = details.pausedLog.join('\n')
    paused.scrollTop = paused.scrollHeight
  }

  for (const option of OPTIONS) {
    const box = byId<HTMLInputElement>(`opt-${option}`)
    box.addEventListener('change', async () => {
      box.disabled = true
      await local.setOption(option, box.checked)
      box.disabled = false
      await refreshDetails()
    })
  }

  const restart = byId<HTMLButtonElement>('restart')
  restart.addEventListener('click', async () => {
    restart.disabled = true
    restart.textContent = t('settings.restarting')
    await local.restartDaemon()
    restart.disabled = false
    restart.textContent = t('settings.restartDaemon')
    await refreshDetails()
  })

  // Updates (FR-018, FR-019): what the updater says, pushed; the buttons for what can be done.
  const check = byId<HTMLButtonElement>('update-check')
  const install = byId<HTMLButtonElement>('update-install')
  const download = byId<HTMLButtonElement>('update-download')
  check.addEventListener('click', () => void local.checkUpdate())
  install.addEventListener('click', () => local.installUpdate())
  download.addEventListener('click', () => local.openDownloadPage())
  local.onUpdateStatus((status) => {
    const params = { version: status.version ?? '', percent: status.percent ?? 0, error: status.error ?? '' }
    set('update-status', t(`update.${status.state}` as MessageKey, params))
    check.disabled = status.state === 'checking' || status.state === 'downloading'
    check.hidden = status.state === 'unavailable'
    install.hidden = status.state !== 'downloaded'
    install.textContent = t('update.install', params)
    download.hidden = status.state !== 'manual'
  })

  local.onDaemonState((state: DaemonState) => {
    set('phase', t(`phase.${state.phase}` as MessageKey))
    byId('phase').dataset.phase = state.phase
    set('machine', state.machineId ? t('settings.machineId', { id: state.machineId }) : '')
    set('runs', state.phase === 'running' ? t('settings.runningRuns', { count: state.runningRuns }) : '')
    set('beat', t('settings.lastBeat', { time: state.lastBeatOkAt ? time.format(new Date(state.lastBeatOkAt)) : t('settings.never') }))
    byId('paused').hidden = state.phase !== 'recovery_paused'
    // The pushed state is the cue to read the rest again; nothing here asks in a loop.
    void refreshDetails()
  })
}

void main()
