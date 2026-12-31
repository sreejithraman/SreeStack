import { complete } from './shared'
import type { Project, Work } from './types'

/* One card in Reviews: a result, plus the unreviewed finished work it covers. */
export interface Group {
  p: Project
  w: Work
  older: Work[]
  at: number
  earlier: boolean
}

const week = 7 * 86400000
/* Fixed until the page reloads, so a card never moves while someone is reading or replying to it. */
const cutoff = Date.now() - week
const reachedAt = (w: Work) => Date.parse(w.stateAt ?? w.checkedAt ?? '')
/* Undated work goes last and keeps its recorded order. */
const newestFirst = (a: Work, b: Work) => (reachedAt(b) || 0) - (reachedAt(a) || 0)

/* Every pull request was closed without merging, so there is nothing left to review. */
const abandoned = (w: Work) => !!w.layers?.length && w.layers.every((layer) => layer.status === 'closed')
/* Anything finished and unreviewed always shows, even when the user already reviewed what covers it. */
const pending = (w: Work) =>
  complete(w) ? !w.seen : ['shown', 'in-review', 'ready'].includes(w.state) && !abandoned(w)

function projectGroups(p: Project): Group[] {
  const byId = new Map(p.work.filter((w) => w.state !== 'scrapped').map((w) => [w.id, w]))
  const leaders = new Map<Work, Work | undefined>()
  /* The last result along the chain that still needs a review. */
  function leader(w: Work): Work | undefined {
    if (leaders.has(w)) return leaders.get(w)
    leaders.set(w, undefined)
    const next = w.coveredBy ? byId.get(w.coveredBy) : undefined
    const top = (next && leader(next)) ?? (pending(w) ? w : undefined)
    leaders.set(w, top)
    return top
  }
  const older = new Map<Work, Work[]>()
  for (const w of p.work) {
    if (!pending(w)) continue
    const top = leader(w)!
    if (!older.has(top)) older.set(top, [])
    if (top !== w) older.get(top)!.push(w)
  }
  return [...older].map(([w, rest]) => {
    const members = [w, ...rest]
    return {
      p,
      w,
      older: rest.sort(newestFirst),
      at: Math.max(...members.map((x) => reachedAt(x) || 0)),
      earlier: members.every((x) => complete(x) && reachedAt(x) < cutoff),
    }
  })
}

/* Work ready to review, then finished work, each newest first. */
export const reviewGroups = (projects: Project[]) =>
  projects
    .flatMap(projectGroups)
    .sort((a, b) => Number(complete(a.w)) - Number(complete(b.w)) || b.at - a.at)

export const reviewRows = (projects: Project[]) => reviewGroups(projects).filter((group) => !group.earlier)

/* Every result these cards stand for. */
export const groupWork = (groups: Group[]) => groups.flatMap(({ w, older }) => [w, ...older])

/* Changes when any result on the card does, so an action never covers a version the user hasn't seen. */
export const reviewVersion = ({ p, w, older }: Group) =>
  JSON.stringify([p.name, w.id, w.key, ...older.map((x) => x.key)])

/* Combined cards that would keep their title but swap what is underneath. */
export function swappedGroups(shown: string[], next: Group[]) {
  const lead = (version: string) => JSON.stringify(JSON.parse(version).slice(0, 3))
  const incoming = new Map(next.map(reviewVersion).map((version) => [lead(version), version]))
  return shown.filter((version) => (incoming.get(lead(version)) ?? version) !== version)
}
