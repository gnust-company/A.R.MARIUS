// The Deliveries tab: what outside systems sent to this automation's webhook (spec 006 T030, FR-056).
//
// A row says what a person checks first: how it was answered, which event it was, when. Opening one
// shows the payload and the headers that were kept, and a manager may replay it as a new delivery.

import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, ArrowLeft, Check, Loader2, Play, RotateCcw } from 'lucide-react'

import StatusChip from '@/components/StatusChip'
import { getDelivery, listDeliveries, replayDelivery, type AutomationDTO, type DeliveryDTO } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { notifyLoadFailed } from '@/lib/notify'
import { AUTOMATION_DELIVERY_RECEIVED, subscribeAutomationEvents } from '@/lib/sse'
import { cn } from '@/lib/utils'

import { useWhen } from './useWhen'

const LABEL = 'font-body text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-muted'

/** The colour a delivery's answer wears, reusing the run palette: accepted reads as done. */
const CHIP: Record<DeliveryDTO['response_status'], string> = {
  accepted: 'completed',
  skipped: 'skipped',
  ignored: 'queued',
  duplicate: 'queued',
  rejected: 'failed',
  invalid: 'failed',
}

export default function DeliveryList({
  automation,
  onOpenRun,
}: {
  automation: AutomationDTO
  onOpenRun: (runId: string) => void
}) {
  const { t } = useTranslation()
  const when = useWhen(automation.timezone)
  const [rows, setRows] = useState<DeliveryDTO[]>([])
  const [loading, setLoading] = useState(true)
  const [chosen, setChosen] = useState<string | null>(null)
  const [opened, setOpened] = useState<DeliveryDTO | null>(null)
  const [replaying, setReplaying] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const automationId = automation.id

  const reload = useCallback(() => {
    listDeliveries(automationId)
      .then(setRows)
      .catch(notifyLoadFailed)
      .finally(() => setLoading(false))
  }, [automationId])

  useEffect(() => {
    reload()
  }, [reload])

  useEffect(
    () =>
      subscribeAutomationEvents(automationId, (event) => {
        if (event.type === AUTOMATION_DELIVERY_RECEIVED) reload()
      }),
    [automationId, reload],
  )

  useEffect(() => {
    if (!chosen) return
    getDelivery(chosen).then(setOpened).catch(notifyLoadFailed)
  }, [chosen])

  async function replay(delivery: DeliveryDTO) {
    setReplaying(true)
    setError(null)
    setNotice(null)
    try {
      const fresh = await replayDelivery(delivery.id)
      setNotice(t('automation.deliveries.replayed'))
      reload()
      setChosen(fresh.id)
    } catch (e) {
      setError(errorText(e, t))
    } finally {
      setReplaying(false)
    }
  }

  const reason = (d: DeliveryDTO) =>
    d.reason_code ? t(`automation.deliveries.reason.${d.reason_code}`, { defaultValue: d.reason_code }) : null
  const shown = opened && opened.id === chosen ? opened : null

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
      <section className={cn('surface min-w-0 overflow-hidden', chosen && 'hidden lg:block')} aria-label={t('automation.tabs.deliveries')}>
        {loading && rows.length === 0 ? (
          <p className="flex items-center gap-2 px-4 py-6 font-body text-body-sm text-ink-muted">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t('automation.deliveries.loading')}
          </p>
        ) : rows.length === 0 ? (
          <p className="px-4 py-6 font-body text-body-sm text-ink-muted">{t('automation.deliveries.empty')}</p>
        ) : (
          <ul className="divide-y divide-line">
            {rows.map((d) => (
              <li key={d.id}>
                <button
                  type="button"
                  data-testid="delivery-row"
                  data-status={d.response_status}
                  aria-current={d.id === chosen ? 'true' : undefined}
                  onClick={() => setChosen(d.id)}
                  className={cn('flex w-full flex-col gap-1.5 px-4 py-3 text-left transition-colors', d.id === chosen ? 'bg-sapphire-soft' : 'hover:bg-canvas-deep')}
                >
                  <span className="flex flex-wrap items-center gap-2">
                    <StatusChip status={CHIP[d.response_status]} label={t(`automation.deliveries.status.${d.response_status}`)} />
                    {d.replay_of && <RotateCcw className="h-3.5 w-3.5 text-ink-muted" aria-label={t('automation.deliveries.replayOf')} />}
                    <span className="font-mono text-[11px] tabular-nums text-ink-muted">{d.http_status}</span>
                    <span className="ml-auto font-body text-[12px] tabular-nums text-ink-muted">{when(d.received_at)}</span>
                  </span>
                  <span className="truncate font-mono text-[12px] text-ink">{d.event}</span>
                  {reason(d) && <span className="line-clamp-1 font-body text-[12px] text-ink-light">{reason(d)}</span>}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className={cn('min-w-0', !chosen && 'hidden lg:block')}>
        {shown ? (
          <article className="surface flex flex-col gap-4 px-4 py-5 sm:px-6" data-testid="delivery-view">
            <button type="button" className="btn-text self-start lg:hidden" onClick={() => setChosen(null)}>
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
              {t('automation.deliveries.back')}
            </button>
            <header className="flex flex-wrap items-center gap-2">
              <StatusChip status={CHIP[shown.response_status]} label={t(`automation.deliveries.status.${shown.response_status}`)} size="md" />
              <span className="font-body text-[13px] text-ink-light">{t(`automation.deliveries.signature.${shown.signature}`)}</span>
              <span className="ml-auto flex flex-wrap gap-2">
                {shown.automation_run_id && (
                  <button type="button" className="btn btn-ghost" onClick={() => onOpenRun(shown.automation_run_id!)}>
                    <Play className="h-4 w-4" aria-hidden />
                    {t('automation.deliveries.openRun')}
                  </button>
                )}
                {shown.can_replay && (
                  <button type="button" className="btn btn-ghost" disabled={replaying} onClick={() => void replay(shown)}>
                    {replaying ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <RotateCcw className="h-4 w-4" aria-hidden />}
                    {replaying ? t('automation.deliveries.replaying') : t('automation.deliveries.replay')}
                  </button>
                )}
              </span>
            </header>
            <p className="break-all font-mono text-[13px] text-ink">{shown.event}</p>
            {reason(shown) && <p className="font-body text-body-sm text-ink-light">{reason(shown)}</p>}
            <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
              <div>
                <dt className={LABEL}>{t('automation.runs.trigger')}</dt>
                <dd className="font-body text-[13px] tabular-nums text-ink">{when(shown.received_at, 'medium')}</dd>
              </div>
              {shown.idempotency_key && (
                <div>
                  <dt className={LABEL}>{t('automation.deliveries.key')}</dt>
                  <dd className="break-all font-mono text-[12px] text-ink">{shown.idempotency_key}</dd>
                </div>
              )}
            </dl>
            {shown.replay_of && <p className="font-body text-[12px] text-ink-muted">{t('automation.deliveries.replayOf')}</p>}
            {shown.duplicate_of && <p className="font-body text-[12px] text-ink-muted">{t('automation.deliveries.duplicateOf')}</p>}
            <section className="flex flex-col gap-1.5">
              <h3 className={LABEL}>{t('automation.deliveries.headers')}</h3>
              <pre className="max-h-48 overflow-auto rounded-md border border-line bg-canvas-deep px-3 py-2 font-mono text-[12px] text-ink">
                {Object.entries(shown.headers).map(([k, v]) => `${k}: ${v}`).join('\n') || '—'}
              </pre>
            </section>
            <section className="flex flex-col gap-1.5">
              <h3 className={LABEL}>{t('automation.deliveries.payload')}</h3>
              {shown.payload === null || shown.payload === undefined ? (
                <p className="font-body text-body-sm text-ink-muted">{t('automation.deliveries.noPayload')}</p>
              ) : (
                <pre data-testid="delivery-payload" className="max-h-96 overflow-auto rounded-md border border-line bg-canvas-deep px-3 py-2 font-mono text-[12px] text-ink">
                  {JSON.stringify(shown.payload, null, 2)}
                </pre>
              )}
            </section>
            {notice && <p className="flex items-center gap-1.5 font-body text-[12px] text-success"><Check className="h-3.5 w-3.5" aria-hidden />{notice}</p>}
            {error && (
              <p className="flex items-start gap-1.5 rounded-md border border-danger/35 bg-danger/[0.08] px-3 py-2 font-body text-[12px] text-danger" role="alert">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
                {error}
              </p>
            )}
          </article>
        ) : chosen ? (
          <p className="flex items-center gap-2 px-4 py-6 font-body text-body-sm text-ink-muted">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t('automation.deliveries.loading')}
          </p>
        ) : (
          <p className="rounded-md border border-dashed border-line px-4 py-10 text-center font-body text-body-sm text-ink-muted">
            {t('automation.deliveries.choose')}
          </p>
        )}
      </section>
    </div>
  )
}
