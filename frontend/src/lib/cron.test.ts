import { describe, expect, it } from 'vitest'

import { buildCron, clockOf, parseQuick, type QuickSchedule } from './cron'

const pick = (over: Partial<QuickSchedule>): QuickSchedule => ({
  every: 'weekdays',
  hour: 8,
  minute: 0,
  weekday: 1,
  ...over,
})

describe('buildCron', () => {
  it('writes each of the four shapes', () => {
    expect(buildCron(pick({ every: 'weekdays' }))).toBe('0 8 * * 1-5')
    expect(buildCron(pick({ every: 'day', hour: 7, minute: 30 }))).toBe('30 7 * * *')
    expect(buildCron(pick({ every: 'week', weekday: 0, hour: 18 }))).toBe('0 18 * * 0')
    expect(buildCron(pick({ every: 'hour', minute: 15 }))).toBe('15 * * * *')
  })

  it('never writes a field cron would refuse', () => {
    expect(buildCron(pick({ every: 'day', hour: 31, minute: -4 }))).toBe('0 23 * * *')
    expect(buildCron(pick({ every: 'week', weekday: 9 }))).toBe('0 8 * * 6')
  })
})

describe('parseQuick', () => {
  it('reads back every cron it writes', () => {
    for (const q of [
      pick({ every: 'weekdays', hour: 8, minute: 0 }),
      pick({ every: 'day', hour: 21, minute: 45 }),
      pick({ every: 'week', weekday: 3, hour: 9, minute: 5 }),
      pick({ every: 'hour', minute: 10 }),
    ]) {
      const back = parseQuick(buildCron(q))
      expect(back?.every).toBe(q.every)
      expect(back?.minute).toBe(q.minute)
      if (q.every !== 'hour') expect(back?.hour).toBe(q.hour)
      if (q.every === 'week') expect(back?.weekday).toBe(q.weekday)
    }
  })

  it('treats 7 as Sunday, as cron does', () => {
    expect(parseQuick('0 8 * * 7')).toEqual({ every: 'week', hour: 8, minute: 0, weekday: 0 })
  })

  it('says nothing about a cron the picks cannot express', () => {
    for (const cron of ['*/5 * * * *', '0 8 1 * *', '0 8 * * 1,3', '0 8-17 * * *', '0 8 * *', '', 'x x x x x']) {
      expect(parseQuick(cron)).toBeNull()
    }
  })
})

describe('clockOf', () => {
  it('pads hours and minutes', () => {
    expect(clockOf({ hour: 8, minute: 5 })).toBe('08:05')
  })
})
