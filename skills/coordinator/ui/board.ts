import { useSyncExternalStore } from 'react'
import {
  currentProject,
  inboxRoute,
  isLater,
  laterChanged,
  laterKey,
  messageURL,
  navigate,
  queueName,
  queues,
  suffix,
} from './routes'
import { clearDraft, hasOverride } from './details'
import { recordActivity } from './work'
import { reviewGroups, reviewVersion, swappedGroups } from './consolidate'
import type { Entry, Project, Submit } from './types'

const desktop = matchMedia('(min-width:1080px)')
let state = {
  pages: [] as Project[],
  loaded: false,
  busy: false,
  notice: '',
  error: false,
  offline: false,
  deferred: false,
  changed: new Set<string>(),
  wide: desktop.matches,
  visit: 0,
}
const listeners = new Set<() => void>()
function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}
export const useBoard = () => useSyncExternalStore(subscribe, () => state)
function update(change: Partial<typeof state>) {
  state = { ...state, ...change }
  listeners.forEach((listener) => listener())
}
export function notify(notice: string, error = false) {
  update({ notice, error })
}
let request: AbortController | undefined

async function save(payload: object, label: string) {
  if (state.busy) return false
  request?.abort()
  request = undefined
  update({ busy: true, notice: 'Saving · ' + label, error: false })
  try {
    const response = await fetch('/reply', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: AbortSignal.timeout(45000),
      body: JSON.stringify(payload),
    })
    if (!response.ok) {
      notify(
        (response.status === 409
          ? 'Nothing saved. Copy any draft, then refresh and try again.'
          : 'Couldn’t save. Try again.') +
          ' · ' +
          label,
        true
      )
      return false
    }
    return true
  } catch {
    notify('We couldn’t tell if this saved. Refresh to check before trying again. · ' + label, true)
    return false
  } finally {
    update({ busy: false })
  }
}
function acknowledge(message: string) {
  notify(message)
  setTimeout(() => {
    if (state.notice === message) notify('')
  }, 4500)
  void load()
}

export const submit: Submit = async (p, action, items, text = '') => {
  const route = location.hash
  const [item] = items
  const label =
    items.length > 1 ? items.length + ' changes' : 'question' in item ? item.question : item.title
  if (!(await save({ name: p.name, action, keys: items.map((i) => i.key), text }, label))) return
  const stayed = location.hash === route
  if (action === 'seen') {
    for (const work of items) if ('state' in work) work.seen = true
  } else {
    clearDraft(p, item)
    if (!item.replies?.some((r) => r.action === action && r.text === text))
      item.replies = [...(item.replies || []), { action, text, sent: false }]
  }
  if (action === 'answer' && stayed) {
    const project = currentProject(state.pages)
    const next = queues(project ? [project] : state.pages).Inbox.find((x) => queueName(x) === 'open')
    navigate(next ? messageURL(next.id, project) : inboxRoute() + suffix(project), true)
  }
  acknowledge(stayed ? (action === 'seen' ? 'Marked as reviewed · ' : 'Saved · ') + label : '')
}

export function canAccept(entry: Entry) {
  const { p, d } = entry
  return (
    Number.isInteger(d.batchChoice) &&
    !!d.options?.[d.batchChoice!] &&
    !d.replies?.length &&
    !isLater(entry) &&
    !hasOverride(p, d)
  )
}
export async function accept(preview: Entry[], project?: Project) {
  const entries = new Map(queues(state.pages).Inbox.map((entry) => [laterKey(entry), entry]))
  const batch = preview.map((entry) => entries.get(laterKey(entry)))
  if (!batch.length || !batch.every((entry) => entry !== undefined) || !batch.every(canAccept)) {
    notify('Your selection changed. Nothing saved. Check your choices again.')
    return
  }
  const route = location.hash
  const picks = batch.map(({ p, d }) => [p.name, d.key])
  const label = batch.length === 1 ? '1 recommendation' : batch.length + ' recommendations'
  if (!(await save({ action: 'accept-recommendations', picks }, label))) return
  const accepted = new Set(batch.map(({ d }) => d))
  for (const { p, d } of batch) clearDraft(p, d)
  update({
    pages: state.pages.map((p) => ({
      ...p,
      decisions: p.decisions.map((d) => {
        if (!accepted.has(d)) return d
        const text = d.options![d.batchChoice!].label
        return { ...d, replies: [{ action: 'answer', text, sent: false }] }
      }),
    })),
  })
  if (location.hash === route) navigate(inboxRoute() + suffix(project), true)
  acknowledge('Saved · ' + label)
}

const signature = (list: Project[]) =>
  JSON.stringify(
    list.map(({ synced, ...p }) => p),
    (key, value) => (key === 'activity' && value ? { ...value, at: undefined } : value)
  )

export async function load(force = false) {
  if (state.busy || (request && !force)) return
  request?.abort()
  const current = (request = new AbortController())
  const timeout = setTimeout(() => current.abort(), 45000)
  try {
    const res = await fetch('/board', { signal: current.signal })
    if (!res.ok) throw Error()
    const next: Project[] = await res.json()
    if (current.signal.aborted) return
    const version = document.querySelector<HTMLElement>('.review-sheet')?.dataset.version
    if (!force && signature(next) !== signature(state.pages)) {
      const groups = reviewGroups(next)
      const incoming = new Set(groups.map(reviewVersion))
      const combined = [...document.querySelectorAll<HTMLElement>('[data-group]')]
        .filter((card) => card.checkVisibility())
        .map((card) => card.dataset.group!)
      const swapped = swappedGroups(combined, groups).length > 0
      const editing =
        document.querySelector(
          'textarea:focus,input:focus,details[open]:not(.fold,.saved:has(.fold)),dialog[open]:not(.graph-full)'
        ) || [...document.querySelectorAll('video')].some((v) => !v.paused)
      if ((version && !incoming.has(version)) || swapped || editing) {
        const retained = reviewGroups(state.pages).map(reviewVersion)
        update({ changed: new Set(retained.filter((key) => !incoming.has(key))), deferred: !!editing })
        return
      }
    }
    recordActivity(state.pages, next)
    update({ pages: next, loaded: true, offline: false, deferred: false, changed: new Set<string>() })
  } catch {
    if (request === current && !state.busy) update({ offline: true })
  } finally {
    clearTimeout(timeout)
    if (request === current) request = undefined
  }
}

export function connect() {
  desktop.addEventListener('change', () => update({ wide: desktop.matches }))
  window.addEventListener('popstate', () => {
    document.querySelectorAll<HTMLDialogElement>('dialog[open]').forEach((d) => d.close())
    update({ visit: state.visit + 1, notice: state.busy ? state.notice : '' })
  })
  window.addEventListener('storage', (event) => {
    if (laterChanged(event.key)) update({})
  })
  let events: EventSource | undefined
  function listen() {
    events?.close()
    if (document.hidden || !window.EventSource) return
    events = new EventSource('/events')
    events.onmessage = () => load()
  }
  void load()
  listen()
  document.addEventListener('visibilitychange', listen)
  window.addEventListener('pagehide', () => events?.close())
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) listen()
  })
  setInterval(() => load(), 20000)
}
