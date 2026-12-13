// Words for a schedule, shared by the list and the settings tab (spec 006 FR-040).

import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'

import { clockOf, parseQuick } from '@/lib/cron'

/** Pushed on the workspace channel when an automation is made or changed. */
export const AUTOMATION_CHANGED = 'automation.changed'

/** "08:00 on weekdays" for a cron the quick picks can say, the raw cron otherwise. */
export function useScheduleSummary(): (cron: string | null | undefined) => string {
  const { t } = useTranslation()
  return useCallback(
    (cron) => {
      const q = parseQuick(cron)
      if (!q) return t('automation.schedule.summaryCustom', { cron: cron ?? '' })
      const time = clockOf(q)
      switch (q.every) {
        case 'weekdays':
          return t('automation.schedule.summaryWeekdays', { time })
        case 'day':
          return t('automation.schedule.summaryDay', { time })
        case 'week':
          return t('automation.schedule.summaryWeek', {
            time,
            weekday: t(`automation.weekdays.${q.weekday}`).toLowerCase(),
          })
        case 'hour':
          return t('automation.schedule.summaryHour', { minute: q.minute })
      }
    },
    [t],
  )
}
