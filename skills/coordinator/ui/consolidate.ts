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
const reviewable = (w: Work) =>
  complete(w) || (['shown', 'in-review', 'ready'].includes(w.state) && !abandoned(w))

function projectGroups(p: Project): Group[] {
  const byId = new Map(p.work.filter((w) => w.state !== 'scrapped').map((w) => [w.id, w]))
  const leaders = new Map<Work, Work | undefined>()
  /* The last result along the chain that can be reviewed now. */
  function leader(w: Work): Work | undefined {
    if (leaders.has(w)) return leaders.get(w)
    leaders.set(w, undefined)
    const next = w.coveredBy ? byId.get(w.coveredBy) : undefined
    const top = (next && leader(next)) ?? (reviewable(w) ? w : undefined)
    leaders.set(w, top)
    return top
  }
  const older = new Map<Work, Work[]>()
  for (const w of p.work) {
    if (!reviewable(w) || (complete(w) && w.seen)) continue
    const top = leader(w)!
    if (top === w) older.set(w, older.get(w) ?? [])
    else if (!complete(top) || !top.seen) older.set(top, [...(older.get(top) ?? []), w])
    /* Work that finished after its cover was reviewed is still news. */
    else if (!(reachedAt(w) <= reachedAt(top))) older.set(w, [])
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

/* Changes when any result on the card does, so an action never covers a version the user hasn't seen. */
export const reviewVersion = ({ p, w, older }: Group) =>
  JSON.stringify([p.name, w.id, w.key, ...older.map((x) => x.key)])
