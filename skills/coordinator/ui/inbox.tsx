import { groupWork } from './consolidate'
import { Fragment, useLayoutEffect, useState, type ReactNode } from 'react'
import { messageURL, navigate, queueName, suffix } from './routes'
import {
  workRole,
  answerFor,
  confirmsInT3,
  workLabel,
  complete,
  Evidence,
  Heading,
  More,
  decisionTime,
  Icon,
  MessageRow,
  ProjectRow,
  recording,
} from './shared'
import type { Batch, Entry, Lists, Project } from './types'

type Scope = { project?: Project; selected?: string }

export function Messages({ list, project, selected }: Scope & { list: Entry[] }) {
  return (
    <div className="messages list">
      {list.map(({ id, p, d }) => (
        <MessageRow
          key={id}
          p={p}
          d={d}
          current={id === selected}
          scoped={!!project}
          url={messageURL(id, project)}
          onClick={(event) => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
            event.preventDefault()
            navigate(event.currentTarget.hash)
          }}
        />
      ))}
    </div>
  )
}

function Batches({ batches, project }: { batches: Batch[]; project?: Project }) {
  if (!batches.length) return null
  const rows = batches.map(({ id, p, items, title }) => {
    const photo = items.flatMap(({ w }) => w.media || []).find((m) => !recording(m.file))
    return (
      <button
        key={id}
        className="batch"
        onClick={() => navigate('#review/' + encodeURIComponent(id) + suffix(project))}
      >
        <span>
          <Heading title={p.title} project={p} />
          <b>{items.length === 1 ? items[0].w.title : title}</b>
          {items.length > 1 && <span className="summary">{items.map(({ w }) => w.title).join(' · ')}</span>}
        </span>
        {photo && <img src={'/media/' + photo.file} alt={photo.caption || ''} />}
        <Icon name="right" />
      </button>
    )
  })
  return <div className="list">{rows}</div>
}

function Projects({ projects }: { projects: Project[] }) {
  if (!projects.length) return null
  return (
    <div className="list">
      {projects.map((p) => (
        <ProjectRow key={p.name} p={p} open={() => navigate('#progress' + suffix(p))} />
      ))}
    </div>
  )
}

const filterLabels = {
  All: 'All',
  'To decide': 'Needs you',
  'To read': 'Finished',
  Working: 'In progress',
  Handled: 'Applied',
}
type InboxFilter = keyof typeof filterLabels
const inboxFilters = new Map<string, InboxFilter>()

export function Home({
  lists,
  project,
  selected,
  offer,
  current,
}: Scope & { lists: Lists; offer: ReactNode; current: boolean }) {
  const scope = location.hash || '#inbox'
  const [filter, setFilter] = useState(inboxFilters.get(scope) ?? 'All')
  const missed = lists.Progress.flatMap((p) => (p.undelivered || []).map((r) => ({ p, r })))
  const groups: Record<ReturnType<typeof queueName>, Entry[]> = { open: [], later: [], confirm: [], sent: [] }
  for (const entry of lists.Inbox) groups[queueName(entry)].push(entry)
  const { open, later, confirm, sent } = groups
  const messages = (list: Entry[]) => <Messages list={list} project={project} selected={selected} />
  const queued = sent.filter(({ d }) => !answerFor(d)?.sent)
  const answeredTitle = queued.length
    ? 'Answered'
    : sent.length === 1
      ? 'Answer received'
      : 'Answers received'
  const receipt = queued.some(({ d }) => confirmsInT3(d))
    ? 'No action yet. Confirm marked answers in T3 after delivery.'
    : queued.length
      ? 'No need to resend. Delivery to T3 is pending.'
      : 'The coordinator will ask if anything else comes up.'
  const confirmTitle = confirm.length === 1 ? 'Confirm your answer' : 'Confirm your answers'
  function heading() {
    if (open.length) return 'Needs you'
    if (confirm.length) return confirmTitle
    if (missed.length) return 'Check undelivered replies'
    if (
      lists.Progress.some((p) =>
        [...p.decisions, ...p.work].some((item) => item.replies?.some((r) => !r.sent))
      )
    )
      return 'Waiting for delivery'
    if (later.length) return 'No new decisions'
    if (!current) return 'Inbox'
    return sent.length ? 'You’re caught up' : 'No decisions waiting'
  }
  const projects: Project[] = []
  const other: Project[] = []
  for (const p of lists.Progress) {
    const group = p.work.some((w) => w.state !== 'scrapped') ? projects : other
    group.push(p)
  }
  const history = lists.Progress.flatMap((p) => (p.history ?? []).map((d) => ({ p, d }))).sort(
    (a, b) => decisionTime(b.d.date).getTime() - decisionTime(a.d.date).getTime()
  )
  const active = lists.Progress.flatMap((p) =>
    p.work.filter((w) => workRole(w) === 'active').map((w) => ({ p, w }))
  )
  const visible = history.filter(({ d }) => Boolean(d.applied) === (filter === 'Handled'))
  const filters = (
    <div className="filters triage" role="group" aria-label="Inbox filters">
      {(Object.keys(filterLabels) as InboxFilter[]).map((label) => (
        <button
          key={label}
          data-queue={label}
          aria-pressed={label === filter}
          onClick={() => {
            inboxFilters.set(scope, label)
            setFilter(label)
          }}
        >
          {filterLabels[label]}
        </button>
      ))}
    </div>
  )
  if (filter === 'To read')
    return (
      <>
        {filters}
        <h2>Optional review</h2>
        {lists.Review.length ? (
          <Batches batches={lists.Review} project={project} />
        ) : (
          <p className="context">No completed changes to review.</p>
        )}
      </>
    )
  if (filter === 'Working' || filter === 'Handled')
    return (
      <>
        {filters}
        <h2>{filter === 'Handled' ? 'Applied decisions' : 'In progress'}</h2>
        {filter === 'Working' && (
          <>
            {messages(sent)}
            {active.map(({ p, w }) => (
              <a className="resource" key={p.name + '/' + w.id} href={'#work' + suffix(p)}>
                {p.title} · {w.title}
              </a>
            ))}
          </>
        )}
        {visible.map(({ p, d }, i) => (
          <HistoryRow key={JSON.stringify([p.name, d.date, d.question, i])} p={p} d={d} />
        ))}
        {!visible.length && (filter === 'Handled' || !(sent.length + active.length)) && (
          <p className="context">
            {filter === 'Handled' ? 'No decisions applied yet.' : 'Nothing in progress.'}
          </p>
        )}
      </>
    )
  return (
    <>
      {filters}
      {missed.length > 0 && (
        <details className="reply">
          <summary>Not delivered · {missed.length}</summary>
          {missed.map(({ p, r }, index) => (
            <Fragment key={index}>
              <small>
                {p.title} · {r.item} changed
              </small>
              <p>{r.text}</p>
            </Fragment>
          ))}
        </details>
      )}
      <div className="row hero">
        <h2>{heading()}</h2>
        {open.length > 0 && (
          <button className="primary" onClick={() => navigate(messageURL(open[0].id, project))}>
            Answer {open.length}
            <Icon name="arrow" />
          </button>
        )}
      </div>
      {open.length > 0 && (
        <>
          {messages(open)}
          {offer}
        </>
      )}
      {confirm.length > 0 && (
        <>
          {open.length > 0 && <h2 className="group">{confirmTitle}</h2>}
          <p className="summary">
            {confirm.length === 1
              ? 'Your answer won’t take effect until you confirm it in T3.'
              : 'These answers won’t take effect until you confirm them in T3.'}
          </p>
          {messages(confirm)}
        </>
      )}
      {later.length > 0 && (
        <details className="saved">
          <summary>Later · {later.length}</summary>
          {messages(later)}
        </details>
      )}
      {filter === 'All' && (
        <>
          {sent.length > 0 && (
            <>
              <h2 className="group">{answeredTitle}</h2>
              <p className="summary">{receipt}</p>
              {messages(sent)}
            </>
          )}
          {projects.length > 0 && (
            <>
              <h2 className="group">Project progress</h2>
              <Projects projects={projects} />
            </>
          )}
          {lists.Review.length > 0 && (
            <>
              <div className="row group">
                <h2>Recently finished</h2>
                <small>Optional review</small>
              </div>
              <Batches batches={lists.Review} project={project} />
            </>
          )}
          {other.length > 0 && (
            <details className="saved">
              <summary>Other projects · {other.length}</summary>
              <Projects projects={other} />
            </details>
          )}
          <button className="history-link" onClick={() => navigate('#history' + suffix(project))}>
            Decision history
          </button>
        </>
      )}
    </>
  )
}

type RecordItem = NonNullable<Project['history']>[number]
const authorOf = (d: RecordItem) => (d.status === 'answered' ? 'You' : 'Coordinator')

function HistoryRow({ p, d }: { p: Project; d: RecordItem }) {
  const [copy, setCopy] = useState<'ready' | 'copied' | 'manual'>('ready')
  async function reopen() {
    if (!d.reopen) return
    try {
      await navigator.clipboard.writeText(d.reopen)
      setCopy('copied')
    } catch {
      setCopy('manual')
    }
  }
  return (
    <div className="receipt">
      <Heading title={p.title} project={p} />
      <h3>{d.question}</h3>
      <p>{d.answer}</p>
      {d.blocks?.map(({ id }) => {
        const w = p.work.find((item) => item.id === id)
        return (
          w && (
            <div className="decision-result" key={id}>
              <strong>
                {w.title} · {workLabel(p, w)}
              </strong>
              {complete(w) && (
                <>
                  <Evidence item={{ media: w.media }} />
                  <More item={w} inline />
                </>
              )}
            </div>
          )
        )
      })}
      <small>
        {authorOf(d)} · {d.applied ? 'Applied' : 'Not yet applied'} · Asked{' '}
        {decisionTime(d.date).toLocaleDateString(undefined, {
          month: 'short',
          day: 'numeric',
          year: 'numeric',
        })}
      </small>
      {d.reopen &&
        (copy === 'manual' ? (
          <textarea
            readOnly
            value={d.reopen}
            aria-label="Copy this request and paste it in T3"
            ref={(field) => field?.select()}
          />
        ) : (
          <button onClick={reopen}>
            {copy === 'copied' ? 'Copied · paste in T3 to reopen' : 'Copy to reopen in T3'}
          </button>
        ))}
    </div>
  )
}

const filters = new Map<string, { search: string; author: string }>()

export function Browse({
  lists,
  project,
  historyOnly,
}: {
  lists: Lists
  project?: Project
  historyOnly: boolean
}) {
  const scope = JSON.stringify([project?.name, historyOnly])
  const [search, setSearch] = useState(filters.get(scope)?.search ?? '')
  const [author, setAuthor] = useState(filters.get(scope)?.author ?? 'All')
  useLayoutEffect(() => {
    filters.set(scope, { search, author })
  }, [scope, search, author])
  const placeholder = historyOnly ? 'Find a decision or answer' : 'Search projects and decisions'
  const query = search.trim().toLowerCase()
  const has = (...terms: unknown[]) => terms.join(' ').toLowerCase().includes(query)
  const asks = historyOnly
    ? []
    : lists.Inbox.filter(({ p, d }) => has(p.title, d.question, d.context, d.recommendation))
  const projects = historyOnly
    ? []
    : lists.Progress.filter((p) =>
        has(p.title, p.goal, p.next, ...p.work.flatMap((w) => [w.title, w.blocked]))
      )
  const batches = historyOnly
    ? []
    : lists.Review.filter(({ p, title, items }) => has(p.title, title, ...groupWork(items).map((w) => w.title)))
  const records = lists.Progress.flatMap((p) => (p.history || []).map((d, index) => ({ p, d, index })))
    .filter(
      ({ p, d }) =>
        (!historyOnly || author === 'All' || author === authorOf(d)) && has(p.title, d.question, d.answer)
    )
    .sort((a, b) => decisionTime(b.d.date).getTime() - decisionTime(a.d.date).getTime())
  return (
    <>
      <h2>{historyOnly ? 'Decision history' : 'Search'}</h2>
      <input
        type="search"
        aria-label={placeholder}
        placeholder={placeholder}
        value={search}
        onInput={(event) => setSearch(event.currentTarget.value)}
      />
      <div className="filters">
        {historyOnly &&
          ['All', 'You', 'Coordinator'].map((label) => (
            <button key={label} aria-pressed={author === label} onClick={() => setAuthor(label)}>
              {label}
            </button>
          ))}
      </div>
      <div>
        {asks.length > 0 && <Messages list={asks} project={project} />}
        <Projects projects={projects} />
        <Batches batches={batches} project={project} />
        {records.map(({ p, d, index }) => (
          <HistoryRow key={JSON.stringify([p.name, index, d.reopen])} p={p} d={d} />
        ))}
        {!asks.length && !projects.length && !batches.length && !records.length && (
          <p className="summary">
            {search ? 'No matches' : historyOnly ? 'No past decisions' : 'Nothing to search yet'}
          </p>
        )}
      </div>
    </>
  )
}
