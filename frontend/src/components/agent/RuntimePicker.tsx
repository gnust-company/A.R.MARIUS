// Where the workspace's host is going to work (spec 003 FR-122, FR-125).
//
// Every ready runtime is one row a person can pick, named by its CLI and its machine: the same
// CLI on two machines is otherwise two identical rows. Runtimes that cannot take work are on
// the list too, greyed out and with the machine's reason beside them, because a list that only
// shows what can be picked tells the person whose CLI is not logged in nothing at all.
//
// The picker holds no choice of its own. What is picked is the parent's, derived through
// `currentRuntimeChoice` on every render, so a runtime that goes away under the person cannot
// stay picked here.

import { useTranslation } from 'react-i18next'
import { Check, Laptop } from 'lucide-react'

import type { MachineDTO, WorkplaceChoiceDTO } from '@/lib/api'
import { hasDesktop } from '@/lib/desktop'
import { unavailableRuntimes } from '@/lib/runtimeChoice'
import { cn } from '@/lib/utils'
import { WithCommands } from '@/components/EntryFrame';

export default function RuntimePicker({
  ready,
  machines,
  chosen,
  onChoose,
  loading = false,
  disabled = false,
  purpose = 'agent',
}: {
  ready: WorkplaceChoiceDTO[]
  machines: MachineDTO[]
  chosen: string | null
  onChoose: (workplaceId: string) => void
  loading?: boolean
  disabled?: boolean
  /** What the place is chosen for. An agent keeps its place for life (FR-007) and the picker
   *  says so; an automation is not an agent — its place is a setting its manager may change
   *  (spec 006 FR-011), and the words about someone else's machine name the run, not an agent. */
  purpose?: 'agent' | 'automation'
}) {
  const { t } = useTranslation()
  const unavailable = unavailableRuntimes(machines, ready)

  if (loading && ready.length === 0 && unavailable.length === 0) {
    return <p className="font-body text-body-md text-ink-muted">{t('runtimePicker.loading')}</p>
  }

  return (
    <div className="space-y-2">
      {ready.length === 0 && (
        <div className="rounded-md border border-dashed border-line-strong px-4 py-3">
          <p className="font-body text-body-md text-ink">{t('runtimePicker.noneReady')}</p>
          <p className="mt-0.5 font-body text-body-sm text-ink-light">
            {/* Inside the desktop app the app runs the daemon: no command to tell anyone to type. */}
            <WithCommands
              text={hasDesktop() ? t('runtimePicker.noneReadyHintDesktop') : t('runtimePicker.noneReadyHint')}
            />
          </p>
        </div>
      )}

      {ready.length > 0 && (
        <div role="radiogroup" aria-label={t('runtimePicker.label')} className="space-y-2">
          {ready.map((one) => {
            const on = one.id === chosen
            // Ready means the CLI is there; it says nothing about the machine being on. A place on
            // a machine that stopped answering is still a place, but the person should see that.
            const off = machines.some((m) => !m.reachable && m.workplaces.some((w) => w.id === one.id))
            return (
              <button
                key={one.id}
                type="button"
                role="radio"
                aria-checked={on}
                disabled={disabled}
                onClick={() => onChoose(one.id)}
                className={cn(
                  'flex min-h-[44px] w-full items-center gap-3 rounded-md border px-4 py-3 text-left transition-colors',
                  on
                    ? 'border-sapphire bg-sapphire-soft ring-1 ring-sapphire'
                    : 'border-line bg-surface hover:border-line-strong hover:bg-surface-hover',
                  disabled && 'cursor-not-allowed opacity-60',
                )}
              >
                <span
                  className={cn(
                    'flex h-5 w-5 shrink-0 items-center justify-center rounded-full border-2',
                    on ? 'border-sapphire-strong bg-sapphire-strong text-sapphire-ink' : 'border-line-strong bg-surface',
                  )}
                  aria-hidden
                >
                  {on && <Check className="h-3 w-3" strokeWidth={3} />}
                </span>
                <span className="min-w-0">
                  <span className="block truncate font-mono text-[13px] text-ink-strong">{one.cli_kind}</span>
                  <span className="flex min-w-0 items-center gap-1.5 font-body text-body-sm text-ink-light">
                    <Laptop className="h-3.5 w-3.5 shrink-0" aria-hidden />
                    <span className="truncate">{t('runtimePicker.onMachine', { machine: one.machine_name })}</span>
                    {off && (
                      <span className="shrink-0 rounded-sm border border-line-strong px-1 font-body text-[11px] text-ink-muted" data-testid="machine-off">
                        {t('runtimePicker.machineOff')}
                      </span>
                    )}
                  </span>
                  {one.on_someone_elses_machine && (
                    <span className="mt-1 block font-body text-body-sm text-gold" data-testid="someone-elses-machine">
                      {t(purpose === 'automation' ? 'runtimePicker.someoneElsesAutomation' : 'runtimePicker.someoneElses', {
                        name: one.machine_owner_name,
                      })}
                    </span>
                  )}
                </span>
              </button>
            )
          })}
        </div>
      )}

      {/* Shown, not hidden, so the person whose CLI is not ready learns why — in gold, the
          colour of *needs you*, because it is something they can go and fix. */}
      {unavailable.map((one) => (
        <div
          key={one.id}
          aria-disabled
          className="flex w-full items-start gap-3 rounded-md border border-dashed border-line-strong bg-canvas-deep px-4 py-3"
        >
          <span className="mt-0.5 h-5 w-5 shrink-0 rounded-full border-2 border-line" aria-hidden />
          <span className="min-w-0">
            <span className="block truncate font-mono text-[13px] text-ink-light">{one.cliKind}</span>
            <span className="flex min-w-0 items-center gap-1.5 font-body text-body-sm text-ink-light">
              <Laptop className="h-3.5 w-3.5 shrink-0" aria-hidden />
              <span className="truncate">{t('runtimePicker.onMachine', { machine: one.machineName })}</span>
            </span>
            <span className="mt-1 block font-body text-body-sm text-gold">
              {t(`machines.notReady.${one.reason}`, {
                defaultValue: t('machines.notReady.unknown'),
              })}
            </span>
          </span>
        </div>
      ))}

      {ready.length > 1 && !chosen && (
        <p className="font-body text-body-sm text-ink-light">{t('runtimePicker.chooseOne')}</p>
      )}
      {purpose === 'agent' && <p className="font-body text-body-sm text-ink-muted">{t('runtimePicker.forLife')}</p>}
    </div>
  )
}
