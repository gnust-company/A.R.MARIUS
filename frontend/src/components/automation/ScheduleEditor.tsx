// When an automation runs (spec 006 FR-040): quick picks for the common shapes, raw cron for
// the rest, an IANA timezone, and the next five runs as the server reads them.
//
// The preview is asked for when the schedule changes (debounced), never on a timer: it is an
// answer to an edit, not a status to keep fresh (Constitution IV). The times are shown in the
// automation's own zone, so "8:00" reads as 8:00 whatever zone the viewer's browser is in.

import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Loader2 } from 'lucide-react'

import Dropdown from '@/components/Dropdown'
import { previewSchedule } from '@/lib/api'
import { buildCron, COMMON_TIMEZONES, DEFAULT_QUICK, parseQuick, type QuickEvery, type QuickSchedule } from '@/lib/cron'
import { errorText } from '@/lib/errors'
import { cn } from '@/lib/utils'

const LABEL = 'mb-1.5 block font-body text-[13px] font-semibold text-ink'
const HINT = 'mt-1.5 font-body text-[12px] leading-relaxed text-ink-muted'
const EVERY: (QuickEvery | 'custom')[] = ['weekdays', 'day', 'week', 'hour', 'custom']
const pad = (n: number) => String(n).padStart(2, '0')

export default function ScheduleEditor({
  workspaceId,
  cron,
  timezone,
  onChange,
  disabled = false,
}: {
  workspaceId: string
  cron: string
  timezone: string
  onChange: (next: { cron: string; timezone: string }) => void
  disabled?: boolean
}) {
  const { t, i18n } = useTranslation()
  const quick = parseQuick(cron)
  // A cron the picks cannot say opens in raw mode; the person may also choose raw on purpose.
  const [custom, setCustom] = useState(() => quick === null && cron.trim() !== '')
  const mode: QuickEvery | 'custom' = custom || !quick ? 'custom' : quick.every
  const pick: QuickSchedule = quick ?? DEFAULT_QUICK

  const [preview, setPreview] = useState<string[] | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const canPreview = Boolean(workspaceId && cron.trim() && timezone.trim())

  useEffect(() => {
    if (!canPreview) return
    let gone = false
    const timer = setTimeout(() => {
      setLoading(true)
      previewSchedule(workspaceId, cron, timezone)
        .then((r) => {
          if (gone) return
          setPreview(r.next)
          setPreviewError(null)
        })
        .catch((e) => {
          if (gone) return
          setPreview(null)
          setPreviewError(errorText(e, t))
        })
        .finally(() => !gone && setLoading(false))
    }, 350)
    return () => {
      gone = true
      clearTimeout(timer)
    }
  }, [canPreview, workspaceId, cron, timezone, t])

  const fmt = useMemo(() => {
    try {
      return new Intl.DateTimeFormat(i18n.language.startsWith('vi') ? 'vi-VN' : 'en-GB', {
        weekday: 'long',
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        timeZone: timezone || undefined,
      })
    } catch {
      return null // an unknown zone: the server's refusal below says why
    }
  }, [i18n.language, timezone])

  const setPick = (next: Partial<QuickSchedule>) =>
    onChange({ cron: buildCron({ ...pick, ...next }), timezone })

  const zones = COMMON_TIMEZONES.includes(timezone) ? COMMON_TIMEZONES : [timezone, ...COMMON_TIMEZONES]

  return (
    <div className="grid gap-4">
      <div>
        <span className={LABEL}>{t('automation.schedule.label')}</span>
        <div role="radiogroup" aria-label={t('automation.schedule.label')} className="flex flex-wrap gap-1.5">
          {EVERY.map((every) => {
            const on = mode === every
            return (
              <button
                key={every}
                type="button"
                role="radio"
                aria-checked={on}
                disabled={disabled}
                onClick={() => {
                  if (every === 'custom') {
                    setCustom(true)
                    if (!cron.trim()) onChange({ cron: buildCron(pick), timezone })
                    return
                  }
                  setCustom(false)
                  setPick({ every })
                }}
                className={cn(
                  'min-h-[36px] rounded-md border px-3 font-body text-[13px] transition-colors',
                  on ? 'border-sapphire bg-sapphire-soft text-ink-strong' : 'border-field-line bg-field text-ink-light hover:border-sapphire',
                  disabled && 'cursor-not-allowed opacity-60',
                )}
              >
                {t(`automation.schedule.every.${every}`)}
              </button>
            )
          })}
        </div>
      </div>

      {mode === 'custom' ? (
        <div>
          <label htmlFor="automation-cron" className={LABEL}>
            {t('automation.schedule.cron')}
          </label>
          <input
            id="automation-cron"
            className="field font-mono"
            value={cron}
            disabled={disabled}
            spellCheck={false}
            onChange={(e) => onChange({ cron: e.target.value, timezone })}
            placeholder="0 8 * * 1-5"
          />
          <p className={HINT}>{t('automation.schedule.cronHint')}</p>
        </div>
      ) : (
        <div className="flex flex-wrap items-end gap-3">
          {mode === 'week' && (
            <div className="min-w-[160px]">
              <span className={LABEL}>{t('automation.schedule.weekday')}</span>
              <Dropdown
                value={String(pick.weekday)}
                disabled={disabled}
                ariaLabel={t('automation.schedule.weekday')}
                onChange={(v) => setPick({ weekday: Number(v) })}
                items={[1, 2, 3, 4, 5, 6, 0].map((d) => ({ value: String(d), label: t(`automation.weekdays.${d}`) }))}
              />
            </div>
          )}
          {mode === 'hour' ? (
            <div className="w-[120px]">
              <label htmlFor="automation-minute" className={LABEL}>
                {t('automation.schedule.minute')}
              </label>
              <input
                id="automation-minute"
                type="number"
                min={0}
                max={59}
                className="field"
                disabled={disabled}
                value={pick.minute}
                onChange={(e) => setPick({ minute: Number(e.target.value) })}
              />
            </div>
          ) : (
            <div className="w-[140px]">
              <label htmlFor="automation-time" className={LABEL}>
                {t('automation.schedule.at')}
              </label>
              <input
                id="automation-time"
                type="time"
                className="field"
                disabled={disabled}
                value={`${pad(pick.hour)}:${pad(pick.minute)}`}
                onChange={(e) => {
                  const [h, m] = e.target.value.split(':').map(Number)
                  if (Number.isFinite(h) && Number.isFinite(m)) setPick({ hour: h, minute: m })
                }}
              />
            </div>
          )}
        </div>
      )}

      <div className="max-w-[320px]">
        <span className={LABEL}>{t('automation.schedule.timezone')}</span>
        <Dropdown
          value={timezone}
          disabled={disabled}
          ariaLabel={t('automation.schedule.timezone')}
          onChange={(v) => onChange({ cron, timezone: v })}
          items={zones.map((z) => ({ value: z, label: z }))}
        />
      </div>

      <div className="rounded-md border border-line bg-canvas-deep px-4 py-3">
        <p className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-ink-muted">
          {t('automation.schedule.preview')}
          {loading && <Loader2 className="h-3 w-3 animate-spin" aria-hidden />}
        </p>
        {canPreview && previewError ? (
          <p className="mt-2 flex items-start gap-1.5 font-body text-[13px] text-danger" role="alert">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            {previewError}
          </p>
        ) : canPreview && preview ? (
          <ol className="mt-2 grid gap-1" data-testid="schedule-preview">
            {preview.map((iso) => (
              <li key={iso} className="font-body text-[13px] text-ink">
                {fmt ? fmt.format(new Date(iso)) : iso}
              </li>
            ))}
          </ol>
        ) : (
          <p className="mt-2 font-body text-[13px] text-ink-muted">{t('automation.schedule.previewLoading')}</p>
        )}
      </div>
    </div>
  )
}
