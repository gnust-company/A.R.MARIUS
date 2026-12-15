// A letter about how an automation's run ended (spec 006 T020, FR-076).
//
// News, not a decision: it says how the run ended and why, how many files it handed back, and
// opens the automation at that run. Reading it is all it asks for, so it closes with *Seen*.

import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { ArrowUpRight, Check } from 'lucide-react';

import StatusChip from '@/components/StatusChip';
import { resolveInboxItem, type InboxItemDTO } from '@/lib/api';
import { errorText } from '@/lib/errors';
import { wsHref } from '@/lib/utils';

import { useRunReason } from '@/components/automation/workflow/useFaultText';

import { answeredElsewhere, automationRunOf } from './inbox-utils';

export default function AutomationLetter({
  item,
  workspaceId,
  busy,
  setBusy,
  onError,
  onDone,
}: {
  item: InboxItemDTO;
  workspaceId?: string;
  busy: boolean;
  setBusy: (id: string | null) => void;
  onError: (message: string | null) => void;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const runReason = useRunReason();
  const run = automationRunOf(item);
  const pending = item.status === 'pending';

  const seen = async () => {
    setBusy(item.id);
    try {
      await resolveInboxItem(item.id);
      onDone();
    } catch (e) {
      onError(errorText(e, t));
      if (answeredElsewhere(e)) onDone();
    }
    setBusy(null);
  };

  return (
    <div className="mt-5 flex flex-col gap-4" data-testid="inbox-automation-letter">
      {item.kind === 'automation_paused' && <p>{t('automation.lifecycle.autoPaused')}</p>}
      {run && (
        <div className="flex flex-col gap-2 rounded-md border border-line px-4 py-3">
          <span className="flex flex-wrap items-center gap-2">
            <StatusChip status={run.status} label={t(`automation.runStatus.${run.status}`, { defaultValue: run.status })} />
            <span className="font-body text-[13px] text-ink-light">
              {t(`automation.source.${run.source}`, { defaultValue: run.source })}
            </span>
            {run.file_count > 0 && (
              <span className="font-body text-[13px] text-ink-light">
                · {t('inbox.automation.files', { count: run.file_count })}
              </span>
            )}
          </span>
          {run.reason_code && (
            <p className="font-body text-body-sm text-ink">
              {runReason(run.reason_code, run.reason_params)}
            </p>
          )}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {item.automation_id && (
          <Link
            to={wsHref(
              workspaceId,
              `/automation/${item.automation_id}${item.automation_run_id ? `?run=${item.automation_run_id}` : ''}`,
            )}
            className="btn btn-primary"
            data-testid="inbox-open-automation"
          >
            {t('inbox.automation.open')} <ArrowUpRight className="h-4 w-4" aria-hidden />
          </Link>
        )}
        {pending && (
          <button
            type="button"
            className="btn btn-secondary"
            disabled={busy}
            data-testid="inbox-seen"
            onClick={() => void seen()}
          >
            <Check className="h-4 w-4" aria-hidden /> {t('inbox.automation.seen')}
          </button>
        )}
      </div>
    </div>
  );
}
