// Quick schedule picks for people who do not write cron (spec 006 FR-040).
//
// Four shapes cover the jobs this feature is for — a daily digest, a weekday report, a weekly
// round-up, something every hour. Anything else is written as raw cron in the box beside the
// picks. `parseQuick` reads a cron back into a pick only when it is exactly one of the four, so
// the picks never pretend to show a schedule they cannot express.
//
// The server is the judge of a cron: it reads it, refuses it by code, and previews its next runs
// in the automation's own timezone. Nothing here computes times.

export type QuickEvery = 'day' | 'weekdays' | 'week' | 'hour'

export interface QuickSchedule {
  every: QuickEvery
  /** 0–23. Ignored for `hour`. */
  hour: number
  /** 0–59. */
  minute: number
  /** 0 = Sunday … 6 = Saturday, as cron counts. Only for `week`. */
  weekday: number
}

export const DEFAULT_QUICK: QuickSchedule = { every: 'weekdays', hour: 8, minute: 0, weekday: 1 }

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, Math.trunc(n)))

export function buildCron(q: QuickSchedule): string {
  const minute = clamp(q.minute, 0, 59)
  const hour = clamp(q.hour, 0, 23)
  switch (q.every) {
    case 'hour':
      return `${minute} * * * *`
    case 'day':
      return `${minute} ${hour} * * *`
    case 'weekdays':
      return `${minute} ${hour} * * 1-5`
    case 'week':
      return `${minute} ${hour} * * ${clamp(q.weekday, 0, 6)}`
  }
}

const NUM = /^\d{1,2}$/

function num(raw: string, lo: number, hi: number): number | null {
  if (!NUM.test(raw)) return null
  const n = Number(raw)
  return n >= lo && n <= hi ? n : null
}

/** The pick a cron is, or null when it is not exactly one of the four shapes. */
export function parseQuick(cron: string | null | undefined): QuickSchedule | null {
  const parts = (cron ?? '').trim().split(/\s+/)
  if (parts.length !== 5) return null
  const [m, h, dom, mon, dow] = parts
  const minute = num(m, 0, 59)
  if (minute === null || dom !== '*' || mon !== '*') return null
  if (h === '*') {
    return dow === '*' ? { every: 'hour', hour: 0, minute, weekday: 1 } : null
  }
  const hour = num(h, 0, 23)
  if (hour === null) return null
  if (dow === '*') return { every: 'day', hour, minute, weekday: 1 }
  if (dow === '1-5') return { every: 'weekdays', hour, minute, weekday: 1 }
  const weekday = num(dow, 0, 7)
  if (weekday === null) return null
  return { every: 'week', hour, minute, weekday: weekday === 7 ? 0 : weekday }
}

/** "08:05" — the time of day a pick fires at. */
export function clockOf(q: Pick<QuickSchedule, 'hour' | 'minute'>): string {
  return `${String(q.hour).padStart(2, '0')}:${String(q.minute).padStart(2, '0')}`
}

/** Timezones offered first in the picker; any IANA name may still be typed. */
export const COMMON_TIMEZONES = [
  'Asia/Ho_Chi_Minh',
  'Asia/Bangkok',
  'Asia/Singapore',
  'Asia/Tokyo',
  'Europe/London',
  'Europe/Berlin',
  'America/New_York',
  'America/Los_Angeles',
  'UTC',
]
