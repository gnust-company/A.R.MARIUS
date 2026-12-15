import type { TFunction } from 'i18next';
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  FileQuestion,
  GitBranch,
  ScrollText,
  type LucideIcon,
} from 'lucide-react';

import type { InboxItemDTO } from '@/lib/api';
import { ApiError } from '@/lib/errors';

/** Somebody else in the letter's group answered it first (spec 005 FR-031). The screen says
 *  so and re-reads, so the letter turns into *answered by …* instead of offering buttons that
 *  can only fail. */
export function answeredElsewhere(e: unknown): boolean {
  return e instanceof ApiError && e.code === 'already_answered';
}

/** The server files each letter under a kind; each kind has its own mark. */
const KIND_ICON: Record<string, LucideIcon> = {
  output_acceptance: CheckCircle2,
  plan_approval: ScrollText,
  major_change_approval: GitBranch,
  phase_decision: GitBranch,
  escalation: AlertTriangle,
  question: FileQuestion,
  automation_run_ended: CalendarClock,
  automation_paused: CalendarClock,
};

/** What a letter about an automation run carries (spec 006, R12): codes and values only. */
export interface AutomationRunNews {
  source: string
  status: string
  reason_code?: string | null
  reason_params?: Record<string, string | number> | null
  file_count: number
}

export function automationRunOf(item: InboxItemDTO): AutomationRunNews | null {
  const raw = item.attempt_dossier?.automation_run
  if (!raw || typeof raw !== 'object') return null
  const r = raw as Record<string, unknown>
  return {
    source: String(r.source ?? ''),
    status: String(r.status ?? ''),
    reason_code: typeof r.reason_code === 'string' ? r.reason_code : null,
    reason_params: r.reason_params && typeof r.reason_params === 'object' ? (r.reason_params as Record<string, string | number>) : null,
    file_count: typeof r.file_count === 'number' ? r.file_count : 0,
  }
}

export function kindIcon(kind: string): LucideIcon {
  return KIND_ICON[kind] ?? FileQuestion;
}

/** Decisions about direction (a plan, a big change, a phase) carry the patron's gold. */
const DIRECTION_KINDS = new Set(['plan_approval', 'major_change_approval', 'phase_decision']);

/** Colour of a letter's mark. An escalation is something already stuck, so it reads as
 *  danger; a call about direction is gold; a sign-off or a question is sapphire. A letter
 *  that is no longer waiting goes quiet. */
export function kindTone(item: InboxItemDTO): string {
  if (item.status !== 'pending') return 'text-ink-muted';
  if (item.kind === 'escalation') return 'text-danger';
  if (item.kind === 'automation_run_ended') {
    const status = automationRunOf(item)?.status;
    return status === 'failed' ? 'text-danger' : status === 'skipped' ? 'text-warning' : 'text-success';
  }
  if (DIRECTION_KINDS.has(item.kind)) return 'text-gold';
  return 'text-sapphire-strong';
}

export function relativeTime(iso: string | null | undefined, t: TFunction): string {
  if (!iso) return '';
  const minutes = Math.floor((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return t('common.justNow');
  if (minutes < 60) return t('common.minutesAgo', { count: minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return t('common.hoursAgo', { count: hours });
  return t('common.daysAgo', { count: Math.floor(hours / 24) });
}
