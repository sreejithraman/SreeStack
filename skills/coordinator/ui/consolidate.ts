import { complete } from './shared'
import type { Project, Work } from './types'

const week = 7 * 86400000
const reachedAt = (w: Work) => Date.parse(w.stateAt ?? w.checkedAt ?? '')
const stamp = (w: Work) => reachedAt(w) || 0
/* Undated work goes last and keeps its recorded order. */
export const newestFirst = (a: Work, b: Work) => stamp(b) - stamp(a)

/* Every pull request was closed without merging, so there is nothing left to review. */
const abandoned = (w: Work) => !!w.layers?.length && w.layers.every((layer) => layer.status === 'closed')
const reviewable = (w: Work) =>
  complete(w) || (['shown', 'in-review', 'ready'].includes(w.state) && !abandoned(w))

/* The newest result that covers this one and can be reviewed now. */
function leader(p: Project, w: Work) {
  let top = w
  const visited = new Set<Work>()
  for (let at: Work | undefined = w; at && !visited.has(at); ) {
    visited.add(at)
    if (reviewable(at)) top = at
    const next: string | undefined = at.coveredBy
    at = next ? p.work.find((x) => x.id === next && x.state !== 'scrapped') : undefined
  }
  return top
}

export const covers = (p: Project, w: Work) =>
  p.work.filter((x) => x !== w && complete(x) && !x.seen && leader(p, x) === w)

export function needsReview(p: Project, w: Work) {
  if (!reviewable(w) || (complete(w) && w.seen)) return false
  const top = leader(p, w)
  if (top === w) return true
  /* Work that finished after its cover was reviewed is still news. */
  return !!top.seen && !(reachedAt(w) <= reachedAt(top))
}

export const isEarlier = (w: Work) => complete(w) && Date.now() - reachedAt(w) > week

export const withCovered = (p: Project, items: Work[]) => [
  ...new Set(items.flatMap((w) => [w, ...covers(p, w)])),
]
