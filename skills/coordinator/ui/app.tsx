import { useLayoutEffect, useRef, useState } from 'react'
import { accept, canAccept, load, notify, submit, useBoard } from './board'
import {
  currentProject,
  inboxRoute,
  laterKey,
  messageURL,
  navigate,
  queueName,
  queues,
  suffix,
  toggleLater,
  wakeTime,
} from './routes'
import { BatchReview, DecisionView, Progress } from './details'
import { Browse, Home } from './inbox'
import { Ago, Icon, Control, Evidence, answerFor, confirmsInT3, optionMedia } from './shared'
import { ProjectIcon } from './identity'
import { Topology } from './graph'
import { Shell } from './shell'
import { Reviews } from './reviews'
import { WorkView } from './work'
import type { Batch, Entry, Project } from './types'

const excluded = new Set<string>()
function Offer({ entries, project }: { entries: Entry[]; project?: Project }) {
  const [batch, setBatch] = useState<Entry[]>([])
  const [skip, setSkip] = useState(() => new Set(excluded))
  const dialog = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    if (batch.length) dialog.current?.showModal()
  }, [batch])
  const picks = batch.filter((entry) => !skip.has(laterKey(entry)))
  return (
    <>
      {entries.some(canAccept) && (
        <button
          className="accept-all"
          aria-haspopup="dialog"
          onClick={() => {
            const eligible = entries.filter(canAccept)
            if (eligible.length) setBatch(eligible)
            else notify('No recommendations left to accept together.')
          }}
        >
          Review recommendations
          <Icon name="right" />
        </button>
      )}
      <dialog
        id="recommendations"
        ref={dialog}
        aria-labelledby="recommendation-title"
        onClose={() => {
          if (!dialog.current?.open) setBatch([])
        }}
      >
        {batch.length > 0 && (
          <>
            <div className="row">
              <h3 id="recommendation-title">Send these answers?</h3>
              <Control label="Close" symbol="close" onClick={() => dialog.current?.close()} />
            </div>
            <p className="summary">You can change these choices later. Uncheck any you want to skip.</p>
            <div>
              {batch.map((entry) => {
                const { p, d } = entry
                const index = d.batchChoice!
                const option = d.options![index]
                const attached = d.options!.map((o) => optionMedia(d, o))
                const key = laterKey(entry)
                return (
                  <div key={key} className="pick">
                    <label>
                      <input
                        type="checkbox"
                        checked={!skip.has(key)}
                        onChange={(event) => {
                          if (event.target.checked) excluded.delete(key)
                          else excluded.add(key)
                          setSkip(new Set(excluded))
                        }}
                      />
                      <span>
                        <small>
                          <ProjectIcon project={p} />
                          {p.title}
                        </small>
                        <b>{d.question}</b>
                        <strong>{option.label}</strong>
                        <span>{option.effect}</span>
                      </span>
                    </label>
                    <Evidence
                      item={{ media: d.media?.filter((m) => m === attached[index] || !attached.includes(m)) }}
                    />
                  </div>
                )
              })}
            </div>
            <div className="row">
              <button className="cancel" onClick={() => dialog.current?.close()}>
                Cancel
              </button>
              <button
                className="primary"
                disabled={!picks.length}
                onClick={() => {
                  dialog.current?.close()
                  void accept(picks, project)
                }}
              >
                Accept {picks.length}
              </button>
            </div>
          </>
        )}
      </dialog>
    </>
  )
}

function Pager({
  entries,
  entry,
  project,
}: {
  entries: (Entry | Batch)[]
  entry: Entry | Batch
  project?: Project
}) {
  if (entries.length < 2) return null
  const index = entries.indexOf(entry)
  function open(i: number) {
    const next = entries[i]
    navigate(
      'd' in next ? messageURL(next.id, project) : '#review/' + encodeURIComponent(next.id) + suffix(project),
      true
    )
  }
  return (
    <div className="steps">
      <Control label="Previous" symbol="left" onClick={() => open(index - 1)} disabled={index === 0} />
      <span>
        {index + 1} / {entries.length}
      </span>
      <Control
        label="Next"
        symbol="right"
        onClick={() => open(index + 1)}
        disabled={index === entries.length - 1}
      />
    </div>
  )
}

function Stamp() {
  const { offline, deferred, pages } = useBoard()
  const oldest = Math.min(...pages.map((p) => p.synced ?? Infinity))
  const age = Math.floor((Date.now() / 1000 - oldest) / 60)
  return (
    <footer id="stamp" className={offline || age > 5 ? 'stale' : ''}>
      {offline ? (
        'Offline · can’t refresh'
      ) : deferred ? (
        <button onClick={() => load(true)}>Refresh to see updates</button>
      ) : !Number.isFinite(oldest) ? (
        ''
      ) : (
        <span>
          Synced <Ago at={oldest * 1000} />
        </span>
      )}
    </footer>
  )
}

export function App() {
  const { pages, loaded, offline, deferred, busy, notice, error, wide, changed, visit } = useBoard()
  const project = currentProject(pages)
  const [path] = location.hash.split('?')
  const projects = project ? [project] : pages
  const lists = queues(projects)
  const [, refresh] = useState(0)
  useLayoutEffect(() => {
    const wake = () => refresh((n) => n + 1)
    const next = Math.min(...lists.Inbox.map(wakeTime).filter((at) => at > Date.now()))
    const timer = Number.isFinite(next)
      ? setTimeout(wake, Math.min(2147483647, next - Date.now() + 1))
      : undefined
    window.addEventListener('focus', wake)
    return () => {
      clearTimeout(timer)
      window.removeEventListener('focus', wake)
    }
  })
  const selected = useRef<string>(undefined)
  const detail = path.startsWith(inboxRoute() + '/')
  const review = path === '#review' || path.startsWith('#review/')
  const lookup = path === '#search' || path === '#history'
  const progress = path === '#progress' && !!project
  const active = progress
    ? '#work'
    : review
      ? '#reviews'
      : ['#work', '#reviews', '#topology'].includes(path)
        ? path
        : '#inbox'
  const matches = ({ id }: { id: string }) => path.split('/')[1] === encodeURIComponent(id)
  const entry = detail ? lists.Inbox.find(matches) : undefined
  const batch = review ? (path === '#review' ? lists.Review[0] : lists.Review.find(matches)) : undefined
  const group = entry && queueName(entry)
  const reserved = lists.Inbox.filter(({ d }) => confirmsInT3(d))
  const ready = reserved.every(({ d }) => answerFor(d)?.sent)
  const focused = path === '#confirm'
  const missing = pages.length > 0 && ((detail && !entry) || (review && !batch))
  useLayoutEffect(() => {
    if (missing) navigate('#inbox' + suffix(project), true)
    if (entry) selected.current = entry.id
    const title = batch?.title || entry?.d.question
    document.title = title ? title + ' · Coordinator' : 'Coordinator'
  }, [missing, entry, batch, project])
  useLayoutEffect(() => {
    if (!visit) return
    const box = document.getElementById('content')!
    const target =
      box.querySelector<HTMLElement>('input[type=search],.message[aria-current]') || box.querySelector('h2')
    if (target?.tagName === 'H2') target.tabIndex = -1
    target?.focus({ preventScroll: true })
    window.scrollTo(0, 0)
    if (target?.matches('.message')) target.scrollIntoView({ block: 'nearest' })
  }, [visit])
  const offer = <Offer entries={lists.Inbox} project={project} />
  const later = entry && !answerFor(entry.d) && (
    <>
      <select
        className="snooze"
        aria-label="Snooze decision"
        value=""
        onChange={(e) => {
          if (toggleLater(entry, project, Number(e.target.value)))
            notify('Reloading this page will end the snooze.')
        }}
      >
        <option value="" disabled>
          Snooze
        </option>
        <option value="60">1 hour</option>
        <option value="240">4 hours</option>
        <option value="1440">24 hours</option>
      </select>
      <button
        className="later"
        onClick={() => {
          if (toggleLater(entry, project)) notify('This change lasts until you reload the page.')
        }}
      >
        {group === 'later' ? 'Bring back' : 'Later'}
      </button>
    </>
  )
  function view() {
    if (!loaded && offline)
      return (
        <div className="empty">
          <h2>Can’t reach Coordinator</h2>
          <p>Connect to your private network and try again.</p>
          <button className="primary" onClick={() => load(true)}>
            Try again
          </button>
        </div>
      )
    if (!loaded)
      return (
        <div className="loading" role="status">
          <span className="sr">Loading projects</span>
        </div>
      )
    if (!pages.length)
      return (
        <div className="empty">
          <h2>No projects yet</h2>
          <p>Start a project with Coordinator in T3 to see decisions, work and reviews here.</p>
        </div>
      )
    if (lookup)
      return <Browse key={visit} lists={lists} project={project} historyOnly={path === '#history'} />
    if (progress)
      return (
        <article>
          <h2>{project!.title}</h2>
          <Progress p={project!} submit={submit} />
        </article>
      )
    if (entry)
      return (
        <>
          <article className="letter" key={entry.id}>
            <DecisionView p={entry.p} d={entry.d} submit={submit} later={later} />
          </article>
          {group === 'open' && offer}
        </>
      )
    if (batch)
      return (
        <article className="review">
          <BatchReview
            p={batch.p}
            batch={batch}
            submit={submit}
            changed={changed}
            refresh={() => load(true)}
          />
        </article>
      )
    if (active === '#work') return <WorkView projects={projects} project={project} wide={wide} />
    if (active === '#topology') return <Topology projects={projects} project={project} wide={wide} />
    if (active === '#reviews')
      return (
        <Reviews
          key={project?.name}
          scope={project?.name}
          projects={projects}
          wide={wide}
          busy={busy}
          submit={submit}
          changed={changed}
          refresh={() => load(true)}
        />
      )
    return (
      <>
        {(reserved.length > 0 || focused) && (
          <button
            id="focus-confirm"
            aria-pressed={focused}
            onClick={() => navigate((focused ? '#inbox' : '#confirm') + suffix(project))}
          >
            {focused
              ? 'Show all decisions'
              : (ready ? 'Confirm in T3 · ' : 'Show T3 decisions · ') + reserved.length}
          </button>
        )}
        <Home
          key={location.hash}
          current={!offline && !deferred && !changed.size && !(error && notice)}
          lists={lists}
          project={project}
          selected={selected.current}
          offer={offer}
        />
      </>
    )
  }
  return (
    <main className="inbox">
      <Shell {...{ project, active, path, projects }} />
      <nav aria-label="Views">
        {(entry || batch || lookup || progress) && (
          <button
            className="back"
            onClick={() => navigate(inboxRoute() + suffix(progress ? undefined : project), true)}
          >
            <Icon name="left" />
            {progress ? 'All projects' : 'Inbox'}
          </button>
        )}
        {entry && (
          <Pager
            entries={lists.Inbox.filter((x) => queueName(x) === group)}
            entry={entry}
            project={project}
          />
        )}
        {batch && <Pager entries={lists.Review} entry={batch} project={project} />}
      </nav>
      <div id="status" role="status" className={error ? 'error' : ''}>
        {notice}
      </div>
      <div id="content" aria-label="Current view" inert={busy}>
        {view()}
      </div>
      <Stamp />
    </main>
  )
}
