// The webhook part of an automation's settings (spec 006 T030, FR-050, FR-054, FR-055).
//
// The URL is a secret, so it is shown masked: only its last four characters, which the server sends
// to a manager. Copying fetches the whole value and puts it on the clipboard without showing it;
// showing it is a separate, deliberate click. The value is never kept after the panel unmounts.

import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Check, Copy, Eye, EyeOff, KeyRound, Loader2, Plus, RefreshCw, X } from 'lucide-react'

import {
  getAutomationSecret,
  rotateAutomationSecret,
  setAutomationSigning,
  type AutomationDTO,
  type AutomationSecretKind,
} from '@/lib/api'
import { errorText } from '@/lib/errors'

import type { FilterDraft } from './webhookFilters'

const LABEL = 'mb-1.5 block font-body text-[13px] font-semibold text-ink'
const HINT = 'mt-1.5 font-body text-[12px] leading-relaxed text-ink-muted'
const MASK = '••••••••••••••••'

/** The full URL a sender calls, from the path the server gave. */
function fullUrl(path: string): string {
  return `${window.location.origin}${path}`
}

export default function WebhookPanel({
  automation,
  canEdit,
  filters,
  onFiltersChange,
  onChanged,
}: {
  automation: AutomationDTO
  canEdit: boolean
  filters: FilterDraft[]
  onFiltersChange: (rows: FilterDraft[]) => void
  onChanged: (automation: AutomationDTO) => void
}) {
  const { t } = useTranslation()
  const [shown, setShown] = useState<string | null>(null)
  // A rotation answers with the new value before the automation is read again; until then its
  // last four characters are taken from that answer.
  const [rotatedHint, setRotatedHint] = useState<string | null>(null)
  const hint = rotatedHint ?? automation.webhook_hint ?? ''
  const [copied, setCopied] = useState<AutomationSecretKind | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const masked = `${window.location.origin}/v1/hooks/automations/armh_${MASK}${hint}`

  async function guarded(what: string, work: () => Promise<void>) {
    setBusy(what)
    setError(null)
    setNotice(null)
    try {
      await work()
    } catch (e) {
      setError(errorText(e, t))
    } finally {
      setBusy(null)
    }
  }

  const copy = (kind: AutomationSecretKind) =>
    guarded(`copy-${kind}`, async () => {
      const secret = await getAutomationSecret(automation.id, kind)
      await navigator.clipboard.writeText(kind === 'webhook' && secret.url_path ? fullUrl(secret.url_path) : secret.value)
      setCopied(kind)
      window.setTimeout(() => setCopied((c) => (c === kind ? null : c)), 1600)
    })

  const toggleShow = () =>
    guarded('show', async () => {
      if (shown) {
        setShown(null)
        return
      }
      const secret = await getAutomationSecret(automation.id, 'webhook')
      setShown(fullUrl(secret.url_path ?? ''))
    })

  const rotate = (kind: AutomationSecretKind) => {
    const question = kind === 'webhook' ? t('automation.webhook.rotateConfirm') : t('automation.webhook.signingRotateConfirm')
    if (!window.confirm(question)) return
    void guarded(`rotate-${kind}`, async () => {
      const secret = await rotateAutomationSecret(automation.id, kind)
      if (kind === 'webhook') {
        setRotatedHint(secret.value.slice(-4))
        setShown((s) => (s ? fullUrl(secret.url_path ?? '') : null))
        setNotice(t('automation.webhook.rotated'))
      }
    })
  }

  const setSigning = (enabled: boolean) =>
    guarded('signing', async () => {
      onChanged(await setAutomationSigning(automation.id, enabled))
    })

  if (!automation.has_webhook) {
    return <p className={HINT}>{t('automation.webhook.saveFirst')}</p>
  }

  return (
    <div className="grid gap-5 rounded-md border border-line bg-canvas-deep/40 px-4 py-4" data-testid="webhook-panel">
      <div>
        <span className={LABEL}>{t('automation.webhook.url')}</span>
        <div className="flex flex-wrap items-center gap-2">
          <code
            data-testid="webhook-url"
            className="min-w-0 flex-1 break-all rounded-md border border-field-line bg-field px-3 py-2 font-mono text-[12px] text-ink"
          >
            {shown ?? masked}
          </code>
          {canEdit && (
            <span className="flex flex-wrap gap-1.5">
              <button type="button" className="btn btn-ghost" disabled={busy !== null} onClick={() => void copy('webhook')}>
                {copied === 'webhook' ? <Check className="h-4 w-4" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
                {copied === 'webhook' ? t('automation.webhook.copied') : t('automation.webhook.copy')}
              </button>
              <button type="button" className="btn btn-ghost" disabled={busy !== null} onClick={() => void toggleShow()}>
                {shown ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
                {shown ? t('automation.webhook.hide') : t('automation.webhook.show')}
              </button>
              <button type="button" className="btn btn-ghost" disabled={busy !== null} onClick={() => rotate('webhook')}>
                {busy === 'rotate-webhook' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <RefreshCw className="h-4 w-4" aria-hidden />}
                {t('automation.webhook.rotate')}
              </button>
            </span>
          )}
        </div>
        <p className="mt-1.5 flex items-start gap-1.5 font-body text-[12px] text-warning">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          {t('automation.webhook.urlWarning')}
        </p>
      </div>

      <div>
        <span className={LABEL}>{t('automation.webhook.signing')}</span>
        <div className="flex flex-wrap items-center gap-2">
          {canEdit && (
            <button
              type="button"
              className="btn btn-ghost"
              disabled={busy !== null}
              onClick={() => void setSigning(!automation.signing_enabled)}
            >
              {busy === 'signing' ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <KeyRound className="h-4 w-4" aria-hidden />}
              {automation.signing_enabled ? t('automation.webhook.signingOff') : t('automation.webhook.signingOn')}
            </button>
          )}
          {canEdit && automation.signing_enabled && (
            <>
              <button type="button" className="btn btn-ghost" disabled={busy !== null} onClick={() => void copy('signing')}>
                {copied === 'signing' ? <Check className="h-4 w-4" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
                {copied === 'signing' ? t('automation.webhook.copied') : t('automation.webhook.copy')}
              </button>
              <button type="button" className="btn btn-ghost" disabled={busy !== null} onClick={() => rotate('signing')}>
                <RefreshCw className="h-4 w-4" aria-hidden />
                {t('automation.webhook.signingRotate')}
              </button>
            </>
          )}
        </div>
        <p className={HINT}>{t('automation.webhook.signingHint')}</p>
      </div>

      <div>
        <span className={LABEL}>{t('automation.webhook.filters')}</span>
        <div className="grid gap-2">
          {filters.map((row, i) => (
            <div key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_auto] items-center gap-2" data-testid="webhook-filter-row">
              <input
                className="field"
                aria-label={t('automation.webhook.filterEvent')}
                placeholder={t('automation.webhook.filterEventPlaceholder')}
                value={row.event}
                disabled={!canEdit}
                onChange={(e) => onFiltersChange(filters.map((r, j) => (j === i ? { ...r, event: e.target.value } : r)))}
              />
              <input
                className="field"
                aria-label={t('automation.webhook.filterActions')}
                placeholder={t('automation.webhook.filterActionsPlaceholder')}
                value={row.actions}
                disabled={!canEdit}
                onChange={(e) => onFiltersChange(filters.map((r, j) => (j === i ? { ...r, actions: e.target.value } : r)))}
              />
              {canEdit && (
                <button
                  type="button"
                  className="btn btn-ghost px-2"
                  aria-label={t('automation.webhook.removeFilter')}
                  onClick={() => onFiltersChange(filters.filter((_, j) => j !== i))}
                >
                  <X className="h-4 w-4" aria-hidden />
                </button>
              )}
            </div>
          ))}
          {canEdit && (
            <button
              type="button"
              className="btn-text justify-self-start"
              onClick={() => onFiltersChange([...filters, { event: '', actions: '' }])}
            >
              <Plus className="h-3.5 w-3.5" aria-hidden />
              {t('automation.webhook.addFilter')}
            </button>
          )}
        </div>
        <p className={HINT}>{t('automation.webhook.filtersHint')}</p>
      </div>

      {notice && <p className="flex items-center gap-1.5 font-body text-[12px] text-success"><Check className="h-3.5 w-3.5" aria-hidden />{notice}</p>}
      {error && (
        <p className="flex items-start gap-1.5 rounded-md border border-danger/35 bg-danger/[0.08] px-3 py-2 font-body text-[12px] text-danger" role="alert">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          {error}
        </p>
      )}
    </div>
  )
}
