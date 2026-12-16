// A check fault, a block failure or a run's reason, in words: the code picks the sentence, its
// params fill it.

import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'

import type { WorkflowError } from '@/lib/workflowPorts'

export function useFaultText() {
  const { t } = useTranslation()
  return useCallback(
    (e: Pick<WorkflowError, 'code' | 'params'>) => {
      const params = { ...(e.params ?? {}) }
      // A place's problem travels as its own error code; say it the way the rest of the app does.
      if (params.reason) params.reason = t(`errors.${params.reason}`, { defaultValue: params.reason })
      return t(`automation.workflowCheck.${e.code}`, {
        ...params,
        defaultValue: t(`automation.runReason.${e.code}`, { ...params, defaultValue: e.code }),
      })
    },
    [t],
  )
}

/** Why a run ended the way it did. `block_failed` names the block and carries the block's own
 *  code, which is said in words too rather than shown raw (T037). */
export function useRunReason() {
  const { t } = useTranslation()
  const fault = useFaultText()
  return useCallback(
    (code?: string | null, params?: Record<string, string | number> | null) => {
      if (!code) return null
      // Runs recorded before Phase 7 used the API refusal code for archive cancellation.
      if (code === 'automation_archived') return t('automation.runReason.archived')
      const filled: Record<string, string | number> = { ...(params ?? {}) }
      const problem = code === 'block_failed' ? filled.code : code
      if (problem === 'structured_output_invalid' && (filled.detail === 'missing' || filled.detail === 'wrong_type')) {
        const detail = t(`automation.runReason.structured_${filled.detail}`, { field: filled.field })
        if (code !== 'block_failed') return detail
        filled.detail = detail
      } else if (code === 'block_failed' && typeof filled.code === 'string') {
        filled.detail = fault({ code: filled.code })
      }
      // A Workflow skipped for one Agent block's machine names that block (FR-037).
      if (filled.block && (code === 'runtime_offline' || code === 'runtime_gone')) {
        return t(`automation.runReason.${code}_block`, { defaultValue: code, ...filled })
      }
      // A block's own code (regex_timeout, …) is a check phrase, not a run reason.
      return t(`automation.runReason.${code}`, {
        ...filled,
        defaultValue: fault({ code, params: filled as Record<string, string> }),
      })
    },
    [t, fault],
  )
}
