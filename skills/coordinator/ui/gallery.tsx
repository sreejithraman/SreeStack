import { useState } from 'react'
import { BatchReview, clearDraft, DecisionView, Progress } from './details'
import { complete, MessageRow, ProjectRow, State, totals } from './shared'
import type { Decision, Project, Submit } from './types'

const sample = {
  name: 'library',
  title: 'Photo library',
  next: 'Test a full restore on another phone.',
  synced: Date.now() / 1000,
  decisions: [
    {
      key: 'access',
      question: 'Who can open a shared album?',
      context: ['A single rule applies to iPhone and web.'],
      replies: [],
      options: [
        {
          label: 'Invited people only',
          effect: 'Guests sign in to view photos.',
          recommended: true,
          reversible: true,
        },
        { label: 'Anyone with the link', effect: 'A forwarded link gives others access.', reversible: false },
      ],
    },
    {
      key: 'backup',
      question: 'Delete originals after upload?',
      context: ['All 12 albums uploaded. The restore is untested.'],
      replies: [],
      options: [
        {
          label: 'Keep both copies',
          effect: 'Photos remain available offline.',
          recommended: true,
          reversible: true,
        },
        { label: 'Delete local copies', effect: 'Frees 2 GB of space.', reversible: false },
      ],
    },
  ],
  work: [
    { title: 'Share albums', state: 'building', held: true, key: 'access' },
    { title: 'Remove originals', state: 'planned', held: true, key: 'backup' },
    { title: 'Verify restore', state: 'building' },
    { title: 'Monthly gallery', state: 'done', description: 'Browse one month at a time.' },
    { title: 'Full-size previews', state: 'landed', description: 'Expand a photo to view it at full size.' },
    { title: 'Offline thumbnails', state: 'done', seen: true },
    { title: 'Album search', state: 'landed', seen: true },
  ],
}

function fixture(): Project {
  return {
    ...sample,
    decisions: sample.decisions.map((d) => ({ ...d, id: d.key })),
    work: sample.work.map((item, i) => ({
      ...item,
      id: String(i),
      key: 'work-' + (item.key || i),
      replies: [],
    })),
  }
}
export function Gallery() {
  const [p, setProject] = useState(fixture)
  const [view, setView] = useState('Progress')
  const [detail, setDetail] = useState<Decision | true>()
  const [notice, setNotice] = useState('')
  const t = totals(p)
  const items = p.work.filter((w) => complete(w) && !w.seen)
  function show(tab: string, next?: Decision | true) {
    setDetail(next)
    setView(tab)
    setNotice('')
  }
  const simulate: Submit = async (p, action, items, text) => {
    const [item] = items
    clearDraft(p, item)
    if (action === 'seen') {
      setProject({ ...p, work: p.work.map((w) => (items.includes(w) ? { ...w, seen: true } : w)) })
      show('Review')
    } else if (action === 'answer') {
      setProject({
        ...p,
        decisions: p.decisions.filter((d) => d !== item),
        work: p.work.map((w) =>
          w.key === 'work-' + item.key ? { ...w, held: false, state: 'building' } : w
        ),
      })
      show('Inbox')
    }
    setNotice('Sample only · ' + (text || 'Reviewed'))
  }
  const roles = {
    decision: 'Only you can decide',
    review: 'Feedback on finished work',
    active: 'Work underway',
    finished: 'Counts toward completion',
    waiting: 'Paused or waiting on other work',
    planned: 'Not started yet',
    blocked: 'An obstacle needs attention',
  }
  return (
    <main className="catalog">
      <header>
        <h1>Coordinator</h1>
        <a href="inbox.html">Back to app</a>
      </header>
      <div id="scope">
        <h2>Components</h2>
      </div>
      <div className="row">
        <small>Sample data · Nothing sent</small>
        <button
          id="reset"
          onClick={() => {
            for (const item of [...p.decisions, ...p.work]) clearDraft(p, item)
            setProject(fixture())
            show('Progress')
          }}
        >
          Reset
        </button>
      </div>
      <nav aria-label="Sample views">
        {(
          [
            ['Inbox', 'decision', t.decisions],
            ['Review', 'review', t.reviews],
            ['Progress', '', 0],
          ] as const
        ).map(([name, role, count]) => (
          <button key={name} className={role} onClick={() => show(name)} aria-pressed={view === name}>
            {name}
            {count > 0 && <span className="count">{count}</span>}
          </button>
        ))}
      </nav>
      <div id="status" role="status">
        {notice}
      </div>
      <div id="content">
        {view === 'Progress' &&
          (detail ? (
            <>
              <button onClick={() => show(view)}>Back to projects</button>
              <article>
                <Progress p={p} submit={simulate} />
              </article>
            </>
          ) : (
            <ProjectRow p={p} open={() => show(view, true)} />
          ))}
        {view === 'Inbox' &&
          (detail && detail !== true ? (
            <>
              <button onClick={() => show(view)}>Back to Inbox</button>
              <article className="letter">
                <DecisionView p={p} d={detail} submit={simulate} />
              </article>
            </>
          ) : p.decisions.length ? (
            <div className="messages">
              {p.decisions.map((d) => (
                <MessageRow
                  key={d.key}
                  p={p}
                  d={d}
                  url={'#' + d.key}
                  onClick={(e) => {
                    e.preventDefault()
                    show(view, d)
                  }}
                />
              ))}
            </div>
          ) : (
            <p>No decisions waiting</p>
          ))}
        {view === 'Review' &&
          (items.length ? (
            <article>
              <BatchReview p={p} submit={simulate} batch={{ p, id: p.name, title: p.title, items }} />
            </article>
          ) : (
            <p>All reviewed</p>
          ))}
      </div>
      <section className="palette" aria-labelledby="roles">
        <h3 id="roles">Status</h3>
        <div id="roles-list">
          {Object.entries(roles).map(([role, label]) => (
            <div key={role} className="row">
              <State role={role} />
              <small>{label}</small>
            </div>
          ))}
        </div>
      </section>
      <section className="specimens">
        <h3>Allo</h3>
        <p className="display">Everything</p>
        <p className="title">A project title</p>
        <p>Body text and replies</p>
        <small>Labels and captions</small>
      </section>
      <section className="rhythm">
        <h3>Spacing</h3>
        <div>
          {[1, 2, 3, 4, 6].map((step) => (
            <span key={step}>
              <i style={{ width: 'var(--space-' + step + ')' }} />
              {step * 4}px
            </span>
          ))}
        </div>
      </section>
    </main>
  )
}
