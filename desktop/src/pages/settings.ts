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
  byId('developer-mode').addEventListener('click', () => local.openDeveloperSettings())
  let phase: DaemonState['phase'] | null = null
  const restartLabel = () => t(phase === 'binary_missing' ? 'settings.copyDaemonBack' : 'settings.restartDaemon')

  async function refreshDetails(): Promise<void> {
    const details = await local.details()
    set('daemon-version', details.version ? t('settings.daemonVersion', { version: details.version }) : '')
    set('token', details.tokenExpiresAt ? t('settings.tokenExpires', { date: day.format(new Date(details.tokenExpiresAt)) }) : '')
    set('token-error', details.tokenRenewError ? t('settings.tokenRenewError', { reason: details.tokenRenewError }) : '')
    set(
      'service',
      t(
        details.service === 'systemd'
          ? 'settings.serviceSystemd'
          : details.service === 'scheduler'
            ? 'settings.serviceScheduler'
            : details.service === 'autostart'
              ? 'settings.serviceAutostart'
              : 'settings.serviceNone',
      ),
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
    restart.textContent = restartLabel()
    await refreshDetails()
  })

  local.onDaemonState((state: DaemonState) => {
    set('phase', t(`phase.${state.phase}` as MessageKey))
    byId('phase').dataset.phase = state.phase
    set('machine', state.machineId ? t('settings.machineId', { id: state.machineId }) : '')
    set('runs', state.phase === 'running' ? t('settings.runningRuns', { count: state.runningRuns }) : '')
    set('beat', t('settings.lastBeat', { time: state.lastBeatOkAt ? time.format(new Date(state.lastBeatOkAt)) : t('settings.never') }))
    byId('paused').hidden = state.phase !== 'recovery_paused'
    phase = state.phase
    // FR-016: on Windows without Developer Mode, the page of Windows that turns it on.
    byId('developer-mode').hidden = state.phase !== 'needs_developer_mode'
    // FR-017: a missing daemon is copied back from the app by the same button.
    if (!restart.disabled) restart.textContent = restartLabel()
    byId('restart-hint').hidden = state.phase === 'binary_missing'
    // The pushed state is the cue to read the rest again; nothing here asks in a loop.
    void refreshDetails()
  })
}

void main()
