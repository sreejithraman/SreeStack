import { useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { covers, isEarlier, needsReview, newestFirst, withCovered } from './consolidate'
import { Covers, Respond } from './details'
import { ProjectIcon, ThreadLink, threadLink } from './identity'
import {
  complete,
  Control,
  Heading,
  Hold,
  Icon,
  ReviewEvidence,
  State,
  webLink,
  workLabel,
  workRole,
  workSlides,
} from './shared'
import type { Project, Submit, Work } from './types'
import { AlbumProvider } from './viewer'
import { Gates } from './work'

type Row = { p: Project; w: Work }
type ReviewProps = {
  scope?: string
  projects: Project[]
  submit: Submit
  wide: boolean
  busy: boolean
  changed: ReadonlySet<string>
  refresh: () => void
}

const identity = ({ p, w }: Row) => JSON.stringify([p.name, w.id || w.key])
export const reviewVersion = ({ p, w }: Row) => JSON.stringify([p.name, w.id, w.key])

const waiting = (projects: Project[]) =>
  projects
    .flatMap((p) => p.work.filter((w) => needsReview(p, w)).map((w) => ({ p, w })))
    .sort((a, b) => Number(complete(a.w)) - Number(complete(b.w)) || newestFirst(a.w, b.w))

export const reviewRows = (projects: Project[]): Row[] => waiting(projects).filter(({ w }) => !isEarlier(w))

export function stepReview(delta: number): boolean {
  const label = delta < 0 ? 'Previous change' : 'Next change'
  const target = document.querySelector<HTMLButtonElement>(`.review-steps [aria-label="${label}"]`)
  if (!target || target.disabled) return false
  target.click()
  return true
}

function ReviewDetails({ p, w, inline }: Row & { inline: boolean }) {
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
      <ReviewEvidence key={reviewVersion({ p, w })} p={p} work={w} />
      {!hasEvidence && <p className="meta">No previews, links or files yet.</p>}
      <Covers p={p} w={w} />
    </>
  )
}

function ReviewActions({
  p,
  w,
  submit,
  changed: staleVersions,
  refresh,
  busy,
}: Row & Omit<ReviewProps, 'projects' | 'wide' | 'scope'>) {
  const changed = staleVersions.has(reviewVersion({ p, w }))
  const older = covers(p, w).length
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
          <button className="primary review-mark" disabled={busy} onClick={() => submit(p, 'seen', withCovered(p, [w]))}>
            {older ? `Mark all ${older + 1} as reviewed` : 'Mark as reviewed'}
          </button>
          <small>
            {older ? 'This hides only these versions.' : 'This hides only this version.'} It won’t approve or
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
  rows: Row[]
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
      {rows.map(({ p, w }, i) => {
        const id = identity({ p, w })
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

function Earlier({ projects, submit, busy }: Pick<ReviewProps, 'projects' | 'submit' | 'busy'>) {
  const groups = projects
    .map((p) => ({ p, items: p.work.filter((w) => isEarlier(w) && needsReview(p, w)).sort(newestFirst) }))
    .filter(({ items }) => items.length)
  const total = groups.reduce((sum, { items }) => sum + items.length, 0)
  if (!total) return null
  return (
    <details className="saved earlier">
      <summary>Finished over a week ago · {total}</summary>
      {groups.map(({ p, items }) => (
        <section key={p.name}>
          <div className="row">
            <Heading title={p.title + ' · ' + items.length} project={p} />
            <button
              className="secondary"
              disabled={busy}
              aria-label={'Mark all reviewed · ' + p.title}
              onClick={() => submit(p, 'seen', withCovered(p, items))}
            >
              Mark all reviewed
            </button>
          </div>
          <div className="list">
            {items.map((w) => (
              <details className="fold" key={w.key}>
                <summary>
                  <div>
                    <h3>{w.title}</h3>
                  </div>
                  <Icon name="right" />
                </summary>
                <section>
                  {w.description && <p className="context">{w.description}</p>}
                  <ReviewEvidence p={p} work={w} />
                  <Covers p={p} w={w} />
                </section>
              </details>
            ))}
          </div>
        </section>
      ))}
    </details>
  )
}

const positions = new Map<string | undefined, { selected?: string; focused: boolean }>()

export function Reviews({ projects, wide, scope, ...actions }: ReviewProps) {
  const rows = reviewRows(projects)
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
  const earlier = <Earlier projects={projects} submit={actions.submit} busy={actions.busy} />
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
    const group = (label: string, items: Row[]) =>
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
