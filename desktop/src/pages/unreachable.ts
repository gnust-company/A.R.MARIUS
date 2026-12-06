// Shown when the saved server does not answer, or answers as something that is not Armarius.
import { bridge, byId, start } from './common'

async function main(): Promise<void> {
  const { context, t } = await start()
  const url = context.serverUrl ?? ''
  const reason = new URLSearchParams(location.search).get('reason')
  const notArmarius = reason === 'not_armarius'
  byId('title').textContent = t('unreachable.title')
  byId('lead').textContent = notArmarius
    ? t('unreachable.notArmarius', { url })
    : t('unreachable.lead', { url })
  byId('hint').textContent = notArmarius ? '' : t('unreachable.hint')

  const retry = byId<HTMLButtonElement>('retry')
  retry.addEventListener('click', async () => {
    retry.disabled = true
    byId('notice').textContent = t('setup.checking', { url })
    await bridge().retry()
    retry.disabled = false
    byId('notice').textContent = ''
  })
  byId('change').addEventListener('click', () => void bridge().changeServer())
}

void main()
