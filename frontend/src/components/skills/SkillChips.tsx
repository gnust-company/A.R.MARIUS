// The skills of the workspace as chips to toggle — the agent form and the automation form pick
// skills the same way (spec 006 FR-012), so they share this.
//
// Only skills people added are offered. The ones every agent carries are never in the list:
// they ride every run whether or not anybody picks them (spec 003 FR-123).

import { Check } from 'lucide-react'

import { cn } from '@/lib/utils'

export interface SkillChip {
  id: string
  name: string
}

export default function SkillChips({
  skills,
  selected,
  onToggle,
  disabled = false,
}: {
  skills: SkillChip[]
  selected: string[]
  onToggle: (skillId: string) => void
  disabled?: boolean
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {skills.map((skill) => {
        const on = selected.includes(skill.id)
        return (
          <button
            key={skill.id}
            type="button"
            onClick={() => onToggle(skill.id)}
            aria-pressed={on}
            disabled={disabled}
            className={cn(
              'inline-flex min-h-[36px] max-w-full items-center gap-1.5 rounded-md border px-3 font-mono text-[11px] transition-colors',
              on
                ? 'border-sapphire bg-sapphire-soft text-ink-strong'
                : 'border-field-line bg-field text-ink-light hover:border-sapphire',
              disabled && 'cursor-not-allowed opacity-60 hover:border-field-line',
            )}
          >
            {on && <Check className="h-3 w-3 shrink-0" aria-hidden />}
            <span className="truncate">{skill.name}</span>
          </button>
        )
      })}
    </div>
  )
}
