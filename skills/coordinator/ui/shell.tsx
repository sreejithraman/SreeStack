import { useEffect, useRef, useState } from 'react'
import { Ago, complete, Control, Icon, needsUser, workRole } from './shared'
import { ProjectIcon, ThreadLink } from './identity'
import { activeAgents, runningCount, usd } from './work'
import { reviewRows, stepReview } from './reviews'
import { currentProject, navigate, suffix } from './routes'
import { useBoard } from './board'
import type { Project } from './types'

const views = ['Inbox', 'Work', 'Reviews', 'Topology']
const routeFor = (label: string) => '#' + label.toLowerCase()
type Scope = { project?: Project; active: string }

function Picker({ project, active }: Scope) {
  const { pages } = useBoard()
  const dialog = useRef<HTMLDialogElement>(null)
  const [query, setQuery] = useState('')
  const name = project?.title || 'All projects'
  const options = [undefined, ...pages].filter((p) =>
    (p?.title || 'All projects').toLowerCase().includes(query.trim().toLowerCase())
  )
  const label = (
    <>
      {project && <ProjectIcon project={project} />}
      <span className="name">{project?.title || 'Projects'}</span>
    </>
  )
  return (
    <div id="scope">
      {pages.length > 0 && (!project || pages.length > 1) ? (
        <button
          aria-label={'Switch projects · ' + name}
          onClick={() => {
            setQuery('')
            dialog.current!.showModal()
            dialog.current!.querySelector('input')!.focus()
          }}
        >
          {label}
          <Icon name="down" />
        </button>
      ) : (
        label
      )}
      <dialog id="picker" ref={dialog} aria-label="Switch project">
        <div className="row">
          <h3>Switch project</h3>
          <Control label="Close" symbol="close" onClick={() => dialog.current?.close()} />
        </div>
        <input
          type="search"
          placeholder="Find a project"
          aria-label="Find a project"
          value={query}
          onInput={(e) => setQuery(e.currentTarget.value)}
        />
        <div>
          {options.map((p) => (
            <button key={p?.name ?? ''} onClick={() => navigate(active + suffix(p))}>
              {p && <ProjectIcon project={p} />}
              <span>{p?.title || 'All projects'}</span>
              {p === project && <Icon name="check" />}
            </button>
          ))}
          {!options.length && <p>No matches</p>}
        </div>
      </dialog>
    </div>
  )
}

function Rail({ project, active }: Scope) {
  const { pages } = useBoard()
  return (
    <>
      <h2>Projects</h2>
      {[undefined, ...pages].map((p) => {
        const count = (p ? [p] : pages).reduce((n, x) => n + x.decisions.filter(needsUser).length, 0)
        return (
          <a key={p?.name ?? ''} href={active + suffix(p)} aria-current={p === project ? 'page' : undefined}>
            {p && <ProjectIcon project={p} />}
            <span>{p?.title || 'All projects'}</span>
            {count > 0 && <b title="Needs you">{count}</b>}
          </a>
        )
      })}
      <div className="shortcuts">
        <small>Keyboard shortcuts</small>
        {Object.entries({
          '1 – 4': /^#(inbox|confirm)\//.test(location.hash) ? 'Select an answer' : 'Switch view',
          'J / K': 'Next / previous',
          '/': 'Search',
        }).map(([key, label]) => (
          <div key={key}>
            <kbd>{key}</kbd>
            <span>{label}</span>
          </div>
        ))}
      </div>
    </>
  )
}

function Metrics({ projects, project }: { projects: Project[]; project?: Project }) {
  const work = projects.flatMap((p) => p.work.filter((w) => w.state !== 'scrapped'))
  const decisions = projects.flatMap((p) => p.decisions)
  const agents = projects.flatMap(activeAgents)
  const priced = agents.filter((a) => Number.isFinite(a.costUsd))
  const total = priced.reduce((sum, a) => sum + a.costUsd!, 0)
  const cost = !priced.length
    ? 'Unavailable'
    : usd.format(total) + (priced.length < agents.length ? ' partial' : '')
  const cells = [
    ['needs', 'Needs you', decisions.filter(needsUser).length, '#inbox'],
    ['running', 'Agents running', runningCount(projects), '#work'],
    [
      'blocked',
      'On hold or blocked',
      work.filter(
        (w) =>
          !complete(w) &&
          (workRole(w) === 'blocked' || w.held || (w.blockedBy?.length && w.state !== 'planned'))
      ).length,
      '#topology',
    ],
    ['reviews', 'Ready to review', reviewRows(projects).length, '#reviews'],
    ...(projects.length === 1 ? [['cost', 'Agent cost', cost, '#work'] as const] : []),
  ] as const
  return cells.map(([id, label, value, route]) => (
    <a
      key={id}
      data-metric={id}
      href={route + suffix(project)}
      title={id === 'cost' ? 'Includes only costs reported by active threads.' : undefined}
    >
      <span>{label}</span>
      <b>{value}</b>
    </a>
  ))
}

function useKeyboard() {
  const { wide, busy, pages } = useBoard()
  useEffect(() => {
    if (!wide || busy) return
    function handle(event: KeyboardEvent) {
      if (
        event.defaultPrevented ||
        event.isComposing ||
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        event.shiftKey ||
        (event.target instanceof Element &&
          event.target.closest('input,textarea,select,[contenteditable]')) ||
        document.querySelector('dialog[open]')
      )
        return
      const key = event.key
      const letter = document.querySelector('.letter')
      if (letter && /^[1-9]$/.test(key)) {
        const option = letter.querySelectorAll<HTMLInputElement>('.choice input')[Number(key) - 1]
        if (option && !option.disabled) {
          event.preventDefault()
          option.click()
          letter.querySelector<HTMLButtonElement>('.actions .primary')?.focus()
        }
        return
      }
      const scope = suffix(currentProject(pages))
      if (/^[1-4]$/.test(key)) navigate(routeFor(views[Number(key) - 1]) + scope)
      else if (key === '/') navigate('#search' + scope)
      else if (key === 'j' || key === 'k') {
        const delta = key === 'j' ? 1 : -1
        if (stepReview(delta)) {
          event.preventDefault()
          return
        }
        const pager = document.querySelector<HTMLButtonElement>(
          'nav [aria-label="' + (delta > 0 ? 'Next' : 'Previous') + '"]'
        )
        if (pager) pager.click()
        else {
          const rows = [
            ...document.querySelectorAll<HTMLElement>('#content .message,#content .outcome'),
          ].filter((row) => row.offsetWidth)
          if (!rows.length) return
          const index = rows.findIndex((row) => row.contains(document.activeElement))
          const next =
            rows[index < 0 ? (delta > 0 ? 0 : rows.length - 1) : (index + delta + rows.length) % rows.length]
          if (!next.matches('a')) next.tabIndex = -1
          next.focus()
          next.scrollIntoView({ block: 'nearest' })
        }
      } else return
      event.preventDefault()
    }
    document.addEventListener('keydown', handle)
    return () => document.removeEventListener('keydown', handle)
  }, [wide, busy, pages])
}

export function Shell({ project, active, path, projects }: Scope & { path: string; projects: Project[] }) {
  const { pages, busy, wide } = useBoard()
  useKeyboard()
  const show = wide && pages.length > 0
  const needed = projects.flatMap((p) => p.decisions).filter(needsUser).length
  const context =
    !['#work', '#topology'].includes(path) && (path !== '#reviews' || !reviewRows(projects).length)
  return (
    <>
      <header className={project ? 'scoped' : undefined}>
        <h1>
          <a href="#inbox" aria-label="Coordinator">
            C<span>oordinator</span>
          </a>
        </h1>
        <Picker
          project={project}
          active={['#history', '#search', '#confirm'].includes(path) ? path : active}
        />
        <div id="tools">
          <ThreadLink source={project?.thread} label="Coordinator in T3" symbol="chat" />
          {['Search', 'History'].map((label) => (
            <Control
              key={label}
              label={label}
              symbol={label.toLowerCase()}
              onClick={() => navigate(routeFor(label) + suffix(project))}
            >
              <span>{label}</span>
            </Control>
          ))}
        </div>
      </header>
      <aside id="projects" aria-label="Projects">
        {show && <Rail project={project} active={active} />}
      </aside>
      <div id="metrics" aria-label="Project summary">
        {show && <Metrics projects={projects} project={project} />}
      </div>
      <aside id="inspector" aria-label="Context" inert={busy}>
        {show && context && (
          <>
            <h2>{project?.title || 'Project updates'}</h2>
            {projects.map((p) => (
              <div className="briefing" key={p.name}>
                {!project && (
                  <a href={'#progress' + suffix(p)}>
                    <ProjectIcon project={p} />
                    <span>{p.title}</span>
                  </a>
                )}
                {!project && <ThreadLink source={p.thread} label="Coordinator in T3" />}
                {project && p.goal && <p>{p.goal}</p>}
                {p.next && path !== '#progress' && (
                  <>
                    <strong>Next</strong>
                    <p>{p.next}</p>
                  </>
                )}
                {p.synced != null && (
                  <small>
                    Synced <Ago at={p.synced * 1000} />
                  </small>
                )}
              </div>
            ))}
          </>
        )}
      </aside>
      <div id="views" role="navigation" aria-label="Coordinator views">
        {views.map((label) => {
          const route = routeFor(label)
          const count = label === 'Inbox' ? needed : label === 'Reviews' ? reviewRows(projects).length : 0
          return (
            <a
              key={route}
              href={route + suffix(project)}
              aria-current={route === active ? 'page' : undefined}
              onClick={(e) => {
                if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return
                e.preventDefault()
                navigate(e.currentTarget.hash)
              }}
            >
              {label === 'Topology' ? 'Map' : label}
              {count > 0 && (
                <span className={label === 'Inbox' ? 'badge decision' : 'badge'}>
                  {count}
                  <span className="sr">
                    {label === 'Inbox'
                      ? count === 1
                        ? ' needs your input'
                        : ' need your input'
                      : ' available for review'}
                  </span>
                </span>
              )}
            </a>
          )
        })}
      </div>
    </>
  )
}
