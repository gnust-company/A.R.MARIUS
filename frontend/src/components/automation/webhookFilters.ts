import type { WebhookEventFilter } from '@/lib/api'

/** One filter row as edited: actions as typed text, split on save. */
export interface FilterDraft {
  event: string
  actions: string
}

export function filtersToDraft(filters: WebhookEventFilter[]): FilterDraft[] {
  return filters.map((f) => ({ event: f.event, actions: f.actions.join(', ') }))
}

export function draftToFilters(rows: FilterDraft[]): WebhookEventFilter[] {
  return rows
    .map((r) => ({
      event: r.event.trim(),
      actions: r.actions
        .split(',')
        .map((a) => a.trim())
        .filter(Boolean),
    }))
    .filter((r) => r.event !== '')
}
