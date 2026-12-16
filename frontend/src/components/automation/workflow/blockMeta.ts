// How each kind of Workflow block looks on the canvas: its icon, and the one line under its name.

import {
  ArrowRightFromLine,
  ArrowRightToLine,
  Bot,
  Braces,
  CalendarClock,
  Combine,
  FileJson,
  GitBranch,
  Route,
  Repeat,
  ScanText,
  type LucideIcon,
} from 'lucide-react'
import type { TFunction } from 'i18next'

import type { AutomationBlockResultDTO, AutomationBlockStatus } from '@/lib/api'
import { variablesIn, type WorkflowBlock } from '@/lib/workflowPorts'

export const BLOCK_ICON: Record<string, LucideIcon> = {
  input: ArrowRightToLine,
  agent: Bot,
  router: Route,
  structured: FileJson,
  template: Braces,
  condition: GitBranch,
  extract: ScanText,
  loop: Repeat,
  join: Combine,
  datetime: CalendarClock,
  output: ArrowRightFromLine,
}

/** What a block is set to do, in a few words, for its card. */
export function blockSummary(block: WorkflowBlock, t: TFunction): string {
  const c = block.config
  const clip = (s: unknown) => {
    const text = typeof s === 'string' ? s.replace(/\s+/g, ' ').trim() : ''
    return text.length > 60 ? `${text.slice(0, 57)}…` : text
  }
  switch (block.type) {
    case 'agent':
      return clip(c.prompt) || t('automation.workflow.summary.noPrompt')
    case 'template':
      return clip(c.template) || t('automation.workflow.summary.noTemplate')
    case 'condition': {
      const op = String(c.operator ?? 'contains')
      const label = t(`automation.workflow.operators.${op}`, { defaultValue: op })
      return op === 'is_empty' ? label : `${label} “${clip(c.operand)}”`
    }
    case 'extract': {
      const mode = String(c.mode ?? 'split')
      const label = t(`automation.workflow.modes.${mode}`, { defaultValue: mode })
      const detail = mode === 'split' ? c.separator : mode === 'regex' ? c.pattern : c.path
      return detail ? `${label}: ${clip(detail)}` : label
    }
    case 'join': {
      const n = typeof c.inputs === 'number' ? c.inputs : 0
      return n === 0 ? t('automation.workflow.joinList') : t('automation.workflow.joinTexts', { count: n })
    }
    case 'datetime':
      return t(`automation.workflow.formats.${String(c.format ?? 'date')}`, { defaultValue: String(c.format ?? '') })
    default:
      return ''
  }
}

export function needsPlace(block: WorkflowBlock): boolean {
  return (block.type === 'agent' || block.type === 'router') && !block.config.place_id
}

export function promptVariables(block: WorkflowBlock): string[] {
  return variablesIn(block.type === 'agent' ? block.config.prompt : block.config.template)
}

/** One status for a block across every loop iteration it ran in: the worst one wins, so a block
 *  that failed in iteration 3 reads as failed, and one still at work reads as running. */
export function blockStatus(results: AutomationBlockResultDTO[]): AutomationBlockStatus | undefined {
  if (results.length === 0) return undefined
  const has = (s: AutomationBlockStatus) => results.some((r) => r.status === s)
  if (has('failed')) return 'failed'
  if (has('running')) return 'running'
  if (has('completed')) return 'completed'
  return 'not_reached'
}
