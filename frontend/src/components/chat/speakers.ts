// Who said a line of a shared conversation (spec 005 FR-040, FR-041). Several people share one
// chat with an agent, so each person's bubble carries a name, and the person who has to wait
// for their turn is told whose it is.
import type { TFunction } from 'i18next'

import { ApiError, errorText } from '@/lib/errors'

/** The name over a person's bubble: "You" for the viewer, otherwise the name they had when
 *  they said it. Empty for a line written before people were named. */
export function speakerName(
  turn: { author_user_id?: string | null; author_name?: string | null },
  me: string | undefined,
  t: TFunction,
): string {
  if (!turn.author_user_id) return ''
  if (me && turn.author_user_id === me) return t('inbox.you')
  return turn.author_name || t('people.departed')
}

/** A refused message, worded. When it was refused because the agent is still answering
 *  someone, say who (FR-041). */
export function chatErrorText(e: unknown, t: TFunction, who: 'leader' | 'agent'): string {
  if (
    e instanceof ApiError &&
    (e.code === 'leader_still_replying' || e.code === 'agent_still_replying') &&
    e.params?.turn_held_by
  ) {
    return t(who === 'leader' ? 'leaderChat.turnHeldBy' : 'agentChat.turnHeldBy', {
      name: e.params.turn_held_by,
    })
  }
  return errorText(e, t)
}
