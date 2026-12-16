import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { getAutomationSecret, rotateAutomationSecret, setAutomationApi, type AutomationDTO } from '@/lib/api'
import { errorText } from '@/lib/errors'

export default function ApiPanel({ automation, onChanged }: {
  automation: AutomationDTO
  onChanged: (updated: AutomationDTO) => void
}) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const url = `${window.location.origin}/v1/flows/${automation.id}/run`
  async function act(action: 'toggle' | 'copy' | 'rotate') {
    if (action === 'rotate' && !window.confirm(t('automation.flowApi.confirm'))) return
    setBusy(true)
    try {
      if (action === 'toggle') {
        onChanged(await setAutomationApi(automation.id, !automation.api_enabled))
      } else if (action === 'copy') {
        const secret = await getAutomationSecret(automation.id, 'api_key')
        await navigator.clipboard.writeText(secret.value)
        toast.success(t('automation.webhook.copied'))
      } else {
        await rotateAutomationSecret(automation.id, 'api_key')
        toast.success(t('automation.flowApi.rotated'))
      }
    } catch (e) {
      toast.error(errorText(e, t))
    } finally {
      setBusy(false)
    }
  }
  return (
    <fieldset disabled={busy} className="flex min-w-0 flex-col gap-3 rounded-lg border border-line p-4 text-body-sm text-ink">
      <label className="flex items-center gap-2 font-semibold">
        <input type="checkbox" checked={automation.api_enabled} onChange={() => void act('toggle')} />
        {t('automation.flowApi.title')}
      </label>
      {automation.api_enabled && <>
        <code className="break-all">{url}</code>
        <div className="flex flex-wrap items-center gap-3">
          <span>{t('automation.flowApi.key')} · ••••••••••••</span>
          <button type="button" className="btn-text" onClick={() => void act('copy')}>{t('automation.webhook.copy')}</button>
          <button type="button" className="btn-text" onClick={() => void act('rotate')}>{t('automation.flowApi.rotate')}</button>
        </div>
        <p className="text-ink-muted">{t('automation.flowApi.hint')}</p>
        <pre className="overflow-auto rounded-md bg-field p-3 text-xs">{`printf 'x-api-key: %s\\n' "$FLOW_KEY" | curl '${url}' -H @- \\
  -H 'Accept: text/plain' \\
  -H 'Content-Type: application/json' \\
  -d '{"input_value":"Hello"}'`}</pre>
      </>}
    </fieldset>
  )
}
