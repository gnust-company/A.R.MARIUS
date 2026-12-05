// Who may use this agent (spec 005 FR-021, FR-022): its owner only, the whole workspace, or a
// few chosen people. *Use* means give it work, seat it, mention it, chat to it.
//
// Only the agent's owner changes it. Everyone else — a workspace owner included — reads it, with
// whose agent it is, because deciding who runs an agent is its owner's call (FR-022). The
// server refuses anyone else regardless; this is so nobody is offered a choice that can only
// fail.

import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Loader2, Save } from 'lucide-react'

import { listMembers, setAgentAccess, type AgentAccess, type MemberDTO } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { nameOf, peopleIndex } from '@/lib/people'
import { cn } from '@/lib/utils'
import { useAppStore, type Marius } from '@/store/appStore'
import SettingsSection from './SettingsSection'

const LEVELS: AgentAccess[] = ['private', 'workspace', 'selected']

export default function AccessSection({
  agent,
  workspaceId,
  index,
}: {
  agent: Marius
  workspaceId: string
  index: string
}) {
  const { t } = useTranslation()
  const me = useAppStore((s) => s.currentUser?.id)
  const refreshMariuses = useAppStore((s) => s.refreshMariuses)
  const [members, setMembers] = useState<MemberDTO[]>([])
  const current: AgentAccess = agent.access ?? 'private'
  const [level, setLevel] = useState<AgentAccess>(current)
  const [chosen, setChosen] = useState<string[]>(agent.grantedUserIds ?? [])
  const [saving, setSaving] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const isOwner = Boolean(me && agent.ownerUserId && agent.ownerUserId === me)

  useEffect(() => {
    let alive = true
    listMembers(workspaceId)
      .then((rows) => alive && setMembers(rows))
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [workspaceId])

  const people = peopleIndex(members)
  const ownerName =
    agent.ownerUserId === me ? t('inbox.you') : nameOf(people, agent.ownerUserId, t('people.departed'))
  const others = members.filter((m) => m.user_id !== agent.ownerUserId)
  const sameAsSaved =
    level === current &&
    (level !== 'selected' ||
      [...chosen].sort().join(',') === [...(agent.grantedUserIds ?? [])].sort().join(','))

  async function save() {
    setSaving(true)
    setError(null)
    setNote(null)
    try {
      await setAgentAccess(workspaceId, agent.id, level, level === 'selected' ? chosen : [])
      await refreshMariuses(workspaceId)
      setNote(t('agentDetail.access.saved'))
    } catch (e) {
      setError(errorText(e, t))
    } finally {
      setSaving(false)
    }
  }

  return (
    <SettingsSection
      index={index}
      title={t('agentDetail.access.heading')}
      hint={t('agentDetail.access.hint')}
    >
      <p className="font-body text-[13px] text-ink-light" data-testid="agent-owner-line">
        {t('agentDetail.access.owner', { name: ownerName })}
      </p>

      <fieldset className="grid gap-2" disabled={!isOwner || saving} data-testid="agent-access">
        <legend className="sr-only">{t('agentDetail.access.heading')}</legend>
        {LEVELS.map((value) => (
          <label
            key={value}
            className={cn(
              'flex items-start gap-3 rounded-md border px-3.5 py-3 font-body text-[14px]',
              level === value ? 'border-sapphire bg-sapphire-soft/40' : 'border-line',
              isOwner ? 'cursor-pointer' : 'cursor-default opacity-80',
            )}
          >
            <input
              type="radio"
              name={`access-${agent.id}`}
              value={value}
              checked={level === value}
              onChange={() => setLevel(value)}
              className="mt-1 accent-sapphire-strong"
            />
            <span className="min-w-0">
              <span className="block font-semibold text-ink-strong">
                {t(`agentDetail.access.level.${value}`)}
              </span>
              <span className="block text-[13px] text-ink-light">
                {t(`agentDetail.access.levelHint.${value}`)}
              </span>
            </span>
          </label>
        ))}

        {level === 'selected' && (
          <div className="grid gap-1.5 rounded-md border border-line px-3.5 py-3" data-testid="agent-access-people">
            {others.length === 0 ? (
              <span className="font-body text-[13px] text-ink-muted">{t('agentDetail.access.nobodyElse')}</span>
            ) : (
              others.map((m) => (
                <label key={m.user_id} className="flex items-center gap-2.5 font-body text-[14px] text-ink">
                  <input
                    type="checkbox"
                    checked={chosen.includes(m.user_id)}
                    onChange={(e) =>
                      setChosen((list) =>
                        e.target.checked ? [...list, m.user_id] : list.filter((id) => id !== m.user_id),
                      )
                    }
                    className="accent-sapphire-strong"
                  />
                  {m.name || m.email}
                </label>
              ))
            )}
          </div>
        )}
      </fieldset>

      {isOwner ? (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            className="btn btn-primary"
            disabled={saving || sameAsSaved}
            onClick={() => void save()}
            data-testid="agent-access-save"
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Save className="h-4 w-4" aria-hidden />}
            {t('agentDetail.access.save')}
          </button>
          {note && !error && (
            <span role="status" className="font-body text-[13px] text-ink-muted">
              {note}
            </span>
          )}
          {error && (
            <span role="alert" className="font-body text-[13px] text-danger">
              {error}
            </span>
          )}
        </div>
      ) : (
        <p className="font-body text-[13px] text-ink-muted" data-testid="agent-access-readonly">
          {t('agentDetail.access.readOnly', { name: ownerName })}
        </p>
      )}
    </SettingsSection>
  )
}
