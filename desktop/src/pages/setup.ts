// First page (FR-004): ask for the server address and check it before going on.
import { bridge, byId, start } from './common'

async function main(): Promise<void> {
  const { context, t } = await start()
  const form = byId<HTMLFormElement>('form')
  const input = byId<HTMLInputElement>('server')
  const button = byId<HTMLButtonElement>('connect')
  const notice = byId<HTMLDivElement>('notice')
  if (context.serverUrl) input.value = context.serverUrl
  input.focus()

  form.addEventListener('submit', async (event) => {
    event.preventDefault()
    const url = input.value.trim()
    button.disabled = true
    notice.className = 'notice info'
    notice.textContent = t('setup.checking', { url })
    const result = await bridge().connect(url)
    button.disabled = false
    if (result.kind === 'ok') {
      notice.textContent = ''
      return
    }
    notice.className = 'notice error'
    if (result.kind === 'invalid') notice.textContent = t('setup.invalid')
    else if (result.kind === 'unreachable') notice.textContent = t('setup.unreachable', { url })
    else notice.textContent = t('setup.notArmarius', { url })
    input.focus()
  })
  // Usable only now: a press before the handler above is attached would submit the form the
  // browser's own way and reload the page, losing what was typed.
  button.disabled = false
}

void main()
