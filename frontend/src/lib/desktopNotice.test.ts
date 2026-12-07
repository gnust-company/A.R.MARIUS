import { describe, expect, it } from 'vitest'
import { desktopNoticeFor as noticeFor, type DaemonState } from './desktop'

const state = (phase: DaemonState['phase']): DaemonState => ({
  phase,
  machineId: null,
  runningRuns: 0,
  lastBeatOkAt: null,
  lastError: null,
})

describe('the desktop notice band', () => {
  it('shows for the two things the person has to fix (FR-016, FR-017)', () => {
    expect(noticeFor(state('needs_developer_mode'))).toBe('needs_developer_mode')
    expect(noticeFor(state('binary_missing'))).toBe('binary_missing')
  })

  it('stays away for everything that heals on its own, and outside the app', () => {
    for (const phase of ['running', 'starting', 'stopped', 'recovering', 'not_linked', 'signed_out'] as const) {
      expect(noticeFor(state(phase)), phase).toBeNull()
    }
    expect(noticeFor(null)).toBeNull()
  })
})
