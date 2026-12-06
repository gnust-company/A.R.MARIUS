// Who is who in a workspace: user id → name, for putting a name beside what a person did
// (spec 005 R10). Built from `GET /v1/workspaces/{id}/members`, so somebody who has left is
// simply not in it — `nameOf` then answers with the label the caller passes for that case
// ("Người đã rời" / "Former member"), never with a raw id.

export interface PersonEntry {
  user_id: string
  name: string
  email?: string
}

export type PeopleIndex = ReadonlyMap<string, string>

export function peopleIndex(members: readonly PersonEntry[]): PeopleIndex {
  const index = new Map<string, string>()
  for (const m of members) index.set(m.user_id, m.name || m.email || '')
  return index
}

export function nameOf(index: PeopleIndex, userId: string | null | undefined, departed: string): string {
  if (!userId) return departed
  const name = index.get(userId)
  return name ? name : departed
}

/** Who did something, as the reader sees it: *you* when it was the reader, their name while
 *  they are in the workspace, *former member* once they have left. */
export function whoDid(
  index: PeopleIndex,
  userId: string | null | undefined,
  me: string | null | undefined,
  labels: { you: string; departed: string },
): string {
  if (userId && me && userId === me) return labels.you
  return nameOf(index, userId, labels.departed)
}
