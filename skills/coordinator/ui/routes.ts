import type { Batch, Entry, Lists, Project } from './types'
import { answerFor, complete, confirmsInT3 } from './shared'
import { groupWork, reviewRows } from './consolidate'

export function navigate(url: string, replace = false) {
  if (replace) history.replaceState(null, '', url)
  else history.pushState(null, '', url)
  window.dispatchEvent(new Event('popstate'))
}
export function currentProject(pages: Project[]) {
  const name = new URLSearchParams(location.hash.split('?')[1]).get('project')
  return pages.find((p) => p.name === name)
}
export const suffix = (p?: Project) => (p ? '?project=' + encodeURIComponent(p.name) : '')
export const inboxRoute = () => (/^#confirm(?:[/?]|$)/.test(location.hash) ? '#confirm' : '#inbox')
export const messageURL = (id: string, p?: Project) => inboxRoute() + '/' + encodeURIComponent(id) + suffix(p)

export function queues(programs: Project[]): Lists {
  const lists: Lists = { Inbox: [], Review: [], Progress: [] }
  for (const p of programs) {
    for (const d of p.decisions)
      if (inboxRoute() !== '#confirm' || confirmsInT3(d))
        lists.Inbox.push({ p, id: p.name + '/' + (d.id || d.key), d })
    lists.Progress.push(p)
  }
  const batches = new Map<string, Batch>()
  for (const group of reviewRows(programs).filter(({ w }) => complete(w))) {
    const { p, w } = group
    const title = w.repo || p.title
    const id = p.name + '/' + title
    if (!batches.has(id)) batches.set(id, { p, id, title, items: [] })
    batches.get(id)!.items.push(group)
  }
  for (const batch of batches.values()) {
    const total = groupWork(batch.items).length
    lists.Review.push({ ...batch, title: batch.title + ' · ' + total + (total === 1 ? ' change' : ' changes') })
  }
  const deadline = ({ d }: Entry) => (d.dueAt ? Date.parse(d.dueAt) : Infinity)
  lists.Inbox.sort(
    (a, b) => deadline(a) - deadline(b) || (b.d.blocks?.length ?? 0) - (a.d.blocks?.length ?? 0)
  )
  return lists
}
const localLater = new Map<string, string>()

const laterPrefix = 'coordinator-later/'
export function wakeTime(entry: Entry) {
  const key = laterKey(entry)
  let value = localLater.get(key)
  if (value === undefined) {
    try {
      value = localStorage.getItem(key) ?? ''
    } catch {
      return 0
    }
  }
  return value === '1' ? Infinity : Number(value) || 0
}

export const isLater = (entry: Entry) => wakeTime(entry) > Date.now()

export function toggleLater(entry: Entry, project?: Project, minutes?: number) {
  const key = laterKey(entry)
  const value = minutes ? String(Date.now() + minutes * 60000) : isLater(entry) ? '' : '1'
  try {
    if (value) localStorage.setItem(key, value)
    else localStorage.removeItem(key)
    localLater.delete(key)
  } catch {
    localLater.set(key, value)
  }
  navigate(inboxRoute() + suffix(project), true)
  return localLater.has(key)
}
export function laterChanged(key: string | null) {
  if (key && !key.startsWith(laterPrefix)) return false
  if (key) localLater.delete(key)
  else localLater.clear()
  return true
}
export const laterKey = ({ p, d }: Entry) => laterPrefix + p.name + '/' + d.key
export function queueName(entry: Entry) {
  const answer = answerFor(entry.d)
  if (answer) return answer.sent && confirmsInT3(entry.d) ? 'confirm' : 'sent'
  return isLater(entry) ? 'later' : 'open'
}
