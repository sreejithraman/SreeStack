import { useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { groupWork, reviewGroups, reviewVersion, type Group } from './consolidate'
import { Covers, Respond, ReviewFold } from './details'
import { ProjectIcon, ThreadLink, threadLink } from './identity'
import {
  complete,
  Control,
  Heading,
  Hold,
  ReviewEvidence,
  State,
  webLink,
  workLabel,
  workRole,
  workSlides,
} from './shared'
import type { Project, Submit } from './types'
import { AlbumProvider } from './viewer'
import { Gates } from './work'

type ReviewProps = {
  scope?: string
  projects: Project[]
  submit: Submit
  wide: boolean
  busy: boolean
  changed: ReadonlySet<string>
  refresh: () => void
}

const identity = ({ p, w }: Group) => JSON.stringify([p.name, w.id || w.key])

export function stepReview(delta: number): boolean {
  const label = delta < 0 ? 'Previous change' : 'Next change'
  const target = document.querySelector<HTMLButtonElement>(`.review-steps [aria-label="${label}"]`)
  if (!target || target.disabled) return false
  target.click()
  return true
}

function ReviewDetails({ inline, ...group }: Group & { inline: boolean }) {
  const { p, w } = group
  const links = [...(w.layers || []), ...(w.results || []), ...(w.evidence || []), ...(w.links || [])]
  const hasEvidence = w.diff || w.media?.length || w.explanation || links.some((link) => webLink(link.url))
  return (
    <>
      <div className="row">
        <Heading title={[p.title, w.repo].filter(Boolean).join(' · ')} project={p} />
        <State role={workRole(w)} text={workLabel(p, w)} />
      </div>
      <h3 tabIndex={inline ? -1 : undefined} aria-live={inline ? 'polite' : undefined}>
        {w.title}
      </h3>
      {w.description && <p className="context">{w.description}</p>}
      <Hold p={p} w={w} />
      <ReviewEvidence p={p} work={w} />
      {!hasEvidence && <p className="meta">No previews, links or files yet.</p>}
      <Covers group={group} />
    </>
  )
}

type ActionProps = Omit<ReviewProps, 'projects' | 'wide' | 'scope'>

function ReviewActions({ submit, changed: staleVersions, refresh, busy, ...group }: Group & ActionProps) {
  const { p, w, older } = group
  const changed = staleVersions.has(reviewVersion(group))
  return (
    <>
      {changed && (
        <button className="primary refresh-review" disabled={busy} onClick={refresh}>
          Refresh to see the latest version
        </button>
      )}
      {!changed && <Gates p={p} w={w} review />}
      <Respond p={p} item={w} submit={submit} stale={changed} />
      <ThreadLink
        source={threadLink(w.activity?.thread) ?? p.thread}
        label={threadLink(w.activity?.thread) ? 'Open in T3' : 'Coordinator in T3'}
      />
      {complete(w) && !changed && (
        <>
          <button className="primary review-mark" disabled={busy} onClick={() => submit(p, 'seen', groupWork([group]))}>
            {older.length ? `Mark all ${older.length + 1} as reviewed` : 'Mark as reviewed'}
          </button>
          <small>
            {older.length ? 'This hides only these versions.' : 'This hides only this version.'} It won’t approve or
            merge anything.
          </small>
        </>
      )}
    </>
  )
}

function ReviewQueue({
  rows,
  index,
  select,
}: {
  rows: Group[]
  index: number
  select: (index: number) => void
}) {
  const queue = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const box = queue.current
    const current = box?.querySelector<HTMLElement>('[aria-current]')
    if (box && current) box.scrollTop = current.offsetTop - (box.clientHeight - current.offsetHeight) / 2
  }, [index, rows.length])

  return (
    <div ref={queue} className="review-queue" role="group" aria-label="Review queue">
      {rows.map((row, i) => {
        const { p, w } = row
        const id = identity(row)
        return (
          <button key={id} aria-current={i === index ? 'true' : undefined} onClick={() => select(i)}>
            <small>
              <ProjectIcon project={p} />
              {workLabel(p, w)} · <span>{p.title}</span>
            </small>
            <b>{w.title}</b>
          </button>
        )
      })}
    </div>
  )
}

function Earlier({ groups, ...actions }: { groups: Group[] } & ActionProps) {
  const { changed, busy, submit, refresh } = actions
  if (!groups.length) return null
  return (
    <details className="saved earlier">
      <summary>Finished over a week ago · {groups.length}</summary>
      {[...new Set(groups.map(({ p }) => p))].map((p) => {
        const cards = groups.filter((group) => group.p === p)
        const all = groupWork(cards)
        const stale = cards.some((group) => changed.has(reviewVersion(group)))
        return (
          <section key={p.name}>
            <div className="row">
              <Heading title={p.title} project={p} />
              <button
                className="secondary"
                disabled={busy}
                aria-label={(stale ? 'Refresh' : `Mark all ${all.length} as reviewed`) + ' · ' + p.title}
                onClick={() => (stale ? refresh() : submit(p, 'seen', all))}
              >
                {stale ? 'Refresh' : `Mark all ${all.length} as reviewed`}
              </button>
            </div>
            <div className="list">
              {cards.map((group) => (
                <ReviewFold
                  key={group.w.id || group.w.key}
                  p={p}
                  w={group.w}
                  version={reviewVersion(group)}
                >
                  <Covers group={group} />
                  <div className="review-actions">
                    <ReviewActions {...group} {...actions} />
                  </div>
                </ReviewFold>
              ))}
            </div>
          </section>
        )
      })}
    </details>
  )
}

const positions = new Map<string | undefined, { selected?: string; focused: boolean }>()

export function Reviews({ projects, wide, scope, ...actions }: ReviewProps) {
  const groups = reviewGroups(projects)
  const rows = groups.filter((group) => !group.earlier)
  const [focused, setFocused] = useState(positions.get(scope)?.focused ?? false)
  const [selected, setSelected] = useState(positions.get(scope)?.selected)
  const index = Math.max(
    0,
    rows.findIndex((row) => identity(row) === selected)
  )
  const row = rows[index]
  const current = row && identity(row)
  const sheet = useRef<HTMLDivElement>(null)
  const toggle = useRef<HTMLButtonElement>(null)
  const start = useRef<{ clientX: number; clientY: number } | null>(null)
  const focusAfterMove = useRef<'toggle' | 'title' | null>(null)
  useLayoutEffect(() => {
    positions.set(scope, { selected: current, focused })
    if (selected !== current) setSelected(current)
    if (focusAfterMove.current === 'toggle') toggle.current?.focus()
    if (focusAfterMove.current === 'title') sheet.current?.querySelector('h3')?.focus()
    focusAfterMove.current = null
  }, [scope, current, selected, focused])

  function select(i: number) {
    if (actions.busy || !rows[i]) return
    if (index === i) {
      sheet.current?.querySelector('h3')?.focus()
      return
    }
    focusAfterMove.current = 'title'
    setSelected(identity(rows[i]))
  }

  const slides = rows.flatMap((r) => workSlides(r.p, r.w, () => setSelected(identity(r))))
  const earlier = <Earlier groups={groups.filter((group) => group.earlier)} {...actions} />
  const switchMode = !wide && rows.length > 1 && (
    <button
      className="review-focus"
      ref={toggle}
      onClick={() => {
        focusAfterMove.current = 'toggle'
        setFocused(!focused)
      }}
    >
      {focused ? 'Show list' : 'Single view'}
    </button>
  )

  if (!row)
    return (
      <>
        <h2>Reviews</h2>
        <p className="context">No changes to review.</p>
        {earlier}
      </>
    )
  if (!wide && (!focused || rows.length === 1)) {
    const group = (label: string, items: Group[]) =>
      items.length ? (
        <>
          <p className="eyebrow">
            {label} · {items.length}
          </p>
          <div className="list">
            {items.map((item) => (
              <section className="outcome" key={reviewVersion(item)}>
                <ReviewDetails {...item} inline={false} />
                <div className="review-actions">
                  <ReviewActions {...item} {...actions} />
                </div>
              </section>
            ))}
          </div>
        </>
      ) : null
    return (
      <AlbumProvider value={slides}>
        <div className="row page-title">
          <h2>Reviews</h2>
          {switchMode}
        </div>
        {group(
          'Ready to review',
          rows.filter(({ w }) => !complete(w))
        )}
        {group(
          'Recently finished',
          rows.filter(({ w }) => complete(w))
        )}
        {earlier}
      </AlbumProvider>
    )
  }

  const key = reviewVersion(row)
  const controls = (
    <div className="review-actions" key={'actions' + key}>
      <ReviewActions {...row} {...actions} />
    </div>
  )
  return (
    <AlbumProvider value={slides}>
      <div className="review-bar">
        <h2>Reviews</h2>
        {switchMode}
        <div className="review-steps">
          <Control
            label="Previous change"
            symbol="left"
            onClick={() => select(index - 1)}
            disabled={actions.busy || index === 0}
          />
          <span>
            {index + 1} / {rows.length}
          </span>
          <Control
            label="Next change"
            symbol="right"
            onClick={() => select(index + 1)}
            disabled={actions.busy || index === rows.length - 1}
          />
        </div>
      </div>
      <div
        ref={sheet}
        className="review-sheet"
        data-version={key}
        key={key}
        onTouchStart={(event) => {
          const interactive =
            event.target instanceof Element &&
            event.target.closest('a,button,input,textarea,details,pre,video')
          start.current = !wide && !interactive && event.touches.length === 1 ? event.touches[0] : null
        }}
        onTouchCancel={() => {
          start.current = null
        }}
        onTouchEnd={(event) => {
          const origin = start.current
          start.current = null
          if (!origin || event.touches.length || !event.changedTouches.length) return
          const end = event.changedTouches[0]
          const dx = end.clientX - origin.clientX
          const dy = end.clientY - origin.clientY
          if (Math.abs(dx) > 64 && Math.abs(dx) > 2 * Math.abs(dy)) select(index + (dx < 0 ? 1 : -1))
        }}
      >
        <ReviewDetails {...row} inline />
      </div>
      {wide
        ? createPortal(
            <>
              <ReviewQueue rows={rows} index={index} select={select} />
              {controls}
            </>,
            document.getElementById('inspector')!
          )
        : controls}
      {earlier}
    </AlbumProvider>
  )
}
