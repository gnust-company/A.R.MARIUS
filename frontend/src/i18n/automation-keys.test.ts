import { expect, it } from 'vitest'
import { variablesIn } from '../lib/workflowPorts'
import { en } from './en'
import { vi } from './vi'

function labels(tree: object, prefix = ''): string[] {
  return Object.entries(tree).flatMap(([key, value]) => {
    const path = prefix + key
    if (value && typeof value === 'object') return labels(value, path + '.')
    expect(typeof value).toBe('string')
    expect(value.trim(), path).not.toBe('')
    const variables = (value.match(/{{[^{}]+}}/g) ?? []).sort()
    return [`${path} ${variables.join(' ')}`]
  }).sort()
}

it('provides the same automation labels and interpolation variables in both languages', () => {
  expect(labels(vi.automation)).toEqual(labels(en.automation))
})

it('names workflow port types and explains deliveries interrupted by archiving', () => {
  for (const { automation } of [vi, en]) {
    for (const type of ['text', 'list', 'json']) {
      expect(automation.workflow).toHaveProperty(`portType.${type}`)
    }
    expect(automation.deliveries.reason).toHaveProperty('automation_archived')
  }
})

it('uses examples that create a real input port when copied into a workflow', () => {
  for (const { automation: { workflow } } of [vi, en]) {
    for (const hint of [workflow.blockHints.template, workflow.inspector.promptHint, workflow.inspector.templateHint]) {
      expect(variablesIn(hint)).toEqual(['title'])
    }
  }
})

it('explains lifecycle cancellations and a removed machine without its old label', () => {
  for (const { automation } of [vi, en]) {
    expect(automation.form.placeUnavailable).not.toContain('{{place}}')
    for (const code of ['archived', 'creator_left', 'automation_paused']) {
      expect(automation.runReason).toHaveProperty(code)
    }
  }
})
