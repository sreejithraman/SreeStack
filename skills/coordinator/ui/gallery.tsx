import { useState } from 'react'
import { BatchReview, clearDraft, DecisionView, Progress } from './details'
import { reviewGroups } from './consolidate'
import { complete, MessageRow, ProjectRow, State, totals } from './shared'
import type { Decision, Project, Submit } from './types'

const sample = {
  name: 'library',
  title: 'Photo library',
  next: 'Test a restore on a second phone.',
  synced: Date.now() / 1000,
  decisions: [
    {
      key: 'access',
      question: 'Who can see a shared album?',
      context: ['This setting applies on iPhone and on the web.'],
      replies: [],
      options: [
        {
          label: 'Only people I invite',
          effect: 'Guests need to sign in to see your photos.',
          recommended: true,
          reversible: true,
        },
        {
          label: 'Anyone with the link',
          effect: 'Anyone with a forwarded link can also see your photos.',
          reversible: false,
        },
      ],
    },
    {
      key: 'backup',
      question: 'Delete the originals from this phone?',
      context: ['All 12 albums are backed up. We haven’t tested restoring them yet.'],
      replies: [],
      options: [
        {
          label: 'Keep the originals',
          effect: 'You can still see full-size photos offline.',
          recommended: true,
          reversible: true,
        },
        {
          label: 'Delete from phone',
          effect: 'You’ll free up 2 GB. The backup will be your only copy.',
          reversible: false,
        },
      ],
    },
  ],
  work: [
    { title: 'Share albums', state: 'building', held: true, key: 'access' },
    { title: 'Free up space', state: 'planned', held: true, key: 'backup' },
    { title: 'Test photo recovery', state: 'building' },
    { title: 'Browse by month', state: 'done', description: 'Pick a month to see the photos you took then.' },
    { title: 'Full-size previews', state: 'landed', description: 'Open a photo to see it at full size.' },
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
  const items = reviewGroups([p]).filter(({ w }) => complete(w))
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
      show('Reviews')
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
    setNotice('Sample · ' + (text || 'Reviewed'))
  }
  const roles = {
    decision: 'Waiting for your answer',
    review: 'Feedback is optional',
    active: 'An agent is working on it',
    finished: 'Work is complete',
    waiting: 'Waiting for other work',
    planned: 'Not started yet',
    blocked: 'Work can’t continue',
  }
  return (
    <main className="catalog">
      <header>
        <h1>Coordinator</h1>
        <a href="inbox.html">Back to Inbox</a>
      </header>
      <div id="scope">
        <h2>Components</h2>
      </div>
      <div className="row">
        <small>Sample data · Replies stay here</small>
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
            ['Reviews', 'review', t.reviews],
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
        {view === 'Reviews' &&
          (items.length ? (
            <article>
              <BatchReview p={p} submit={simulate} batch={{ p, id: p.name, title: p.title, items }} />
            </article>
          ) : (
            <p>No changes to review.</p>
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
        <p className="display">All projects</p>
        <p className="title">Photo library</p>
        <p>All 12 albums are backed up.</p>
        <small>Updated just now</small>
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
