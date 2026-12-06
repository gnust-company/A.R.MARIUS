// The app's settings (research R10): this machine's daemon and the server address. The log,
// the switches and the restart button come with US2 (T035).
import { bridge, byId, start } from './common'
import type { MessageKey } from '../main/i18n'

async function main(): Promise<void> {
  const { context, t } = await start()
  byId('app-version').textContent = t('settings.appVersion', { version: context.appVersion })
  byId('server').textContent = context.serverUrl ?? ''
  byId('change').addEventListener('click', () => void bridge().changeServer())

  const time = new Intl.DateTimeFormat(context.locale, { dateStyle: 'medium', timeStyle: 'medium' })
  bridge().onDaemonState((state) => {
    byId('phase').textContent = t(`phase.${state.phase}` as MessageKey)
    byId('machine').textContent = state.machineId ? t('settings.machineId', { id: state.machineId }) : ''
    byId('runs').textContent =
      state.phase === 'running' ? t('settings.runningRuns', { count: state.runningRuns }) : ''
    byId('beat').textContent = t('settings.lastBeat', {
      time: state.lastBeatOkAt ? time.format(new Date(state.lastBeatOkAt)) : t('settings.never'),
    })
  })
}

void main()
