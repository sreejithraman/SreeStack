import { ThreadLink, threadLink } from './identity'
import { Fragment, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import type { Batch, Decision, Item, Project, Submit, Work } from './types'
import {
  answerFor,
  Breakdown,
  Callout,
  complete,
  Control,
  Evidence,
  ReviewEvidence,
  Heading,
  Icon,
  More,
  optionMedia,
  State,
  syncTime,
  workRole,
} from './shared'

type Context = { p: Project; submit: Submit }
type ResponseProps = Context & { item: Item; later?: ReactNode; stale?: boolean }

const draftKey = (p: Project, item: Item) => JSON.stringify([p.name, item.key])
const drafts = new Map<string, { text?: string; choice?: number }>()

export function clearDraft(p: Project, item: Item) {
  drafts.delete(draftKey(p, item))
}

export function hasOverride(p: Project, d: Decision) {
  const draft = drafts.get(draftKey(p, d))
  return Boolean(draft?.text) || (draft?.choice != null && draft.choice !== d.batchChoice)
}

function Choices({ d, index, select }: { d: Decision; index: number; select: (index: number) => void }) {
  const saved = answerFor(d)
  return (
    <div className="choices" role="radiogroup" aria-label={d.question}>
      {d.options?.map((option, i) => {
        const photo = optionMedia(d, option)
        return (
          <div className="choice" key={i}>
            <label>
              <input
                type="radio"
                name="choice"
                disabled={!!saved}
                checked={saved ? saved.text === option.label : index === i}
                onChange={() => select(i)}
              />
              <b>
                {option.label}
                {option.recommended && <span className="recommended">Recommended</span>}
              </b>
            </label>
            {photo && <Evidence item={{ media: [{ ...photo, caption: photo.caption || option.label }] }} />}
            <small>{option.effect}</small>
            {!option.reversible && <em>Hard to undo</em>}
          </div>
        )
      })}
    </div>
  )
}

export function Respond(props: ResponseProps) {
  const { p, item } = props
  if (props.stale) {
    const text = drafts.get(draftKey(p, item))?.text
    return text ? (
      <label>
        Previous draft · copy before refreshing
        <textarea readOnly value={text} />
      </label>
    ) : null
  }
  return <Response key={draftKey(p, item) + ':' + (item.replies?.length ?? 0)} {...props} />
}

function Response({ p, item, submit, later }: ResponseProps) {
  const id = draftKey(p, item)
  const draft = drafts.get(id)
  const decision = 'question' in item
  const d = decision ? item : undefined
  const saved = d && answerFor(d)
  const [index, setIndex] = useState(
    () => draft?.choice ?? d?.options?.findIndex((o) => o.recommended && o.reversible) ?? -1
  )
  const pick = d?.options?.[index]
  const field = useRef<HTMLTextAreaElement>(null)
  const [expanded, setExpanded] = useState(() => Boolean(draft?.text))
  const [editing, setEditing] = useState(false)
  const placeholder = decision ? 'Ask a question or reply…' : 'What would you change?'

  useLayoutEffect(() => {
    if (editing) {
      field.current?.focus()
      setEditing(false)
    }
  }, [editing])

  function select(choice: number) {
    drafts.set(id, { ...drafts.get(id), choice })
    setIndex(choice)
  }

  function answer() {
    if (!d || !pick || saved) return
    if (pick.reversible || confirm('Confirm this choice? ' + pick.label + ' — ' + pick.effect))
      void submit(p, 'answer', [d], pick.label)
  }

  function edit(text: string) {
    const input = field.current
    if (!input || (input.value && !confirm('Replace this draft?'))) return
    input.value = text
    drafts.set(id, { ...drafts.get(id), text })
    setExpanded(true)
    setEditing(true)
  }

  function post(action: string) {
    const text = field.current?.value.trim()
    if (!text) return field.current?.focus()
    void submit(p, action, [item], text)
  }

  const composer = (
    <>
      {p.undelivered
        ?.filter((r) => r.item === item.id && (r.action === 'feedback') !== decision)
        .map((r, i) => (
          <div className="reply" key={i}>
            <small>Not delivered · item changed</small>
            <p>{r.text}</p>
            <button onClick={() => edit(r.text)}>Edit reply</button>
          </div>
        ))}
      <div className="composer" hidden={!!d?.options?.length && !expanded}>
        <textarea
          ref={field}
          rows={2}
          placeholder={placeholder}
          aria-label={placeholder}
          defaultValue={draft?.text}
          onInputCapture={(e) => drafts.set(id, { ...drafts.get(id), text: e.currentTarget.value })}
        />
        <div className="row">
          {decision && (
            <button className="plain" onClick={() => post('question')}>
              Ask
            </button>
          )}
          <button className="primary" onClick={() => post(decision ? 'answer' : 'feedback')}>
            {decision ? 'Answer' : 'Send'}
          </button>
        </div>
      </div>
    </>
  )
  return (
    <>
      {d && (
        <>
          <Choices d={d} index={index} select={select} />
          {!saved && (
            <div className="actions">
              {!!d.options?.length && (
                <>
                  <button className="primary" disabled={!pick} onClick={answer}>
                    {pick?.label ?? 'Choose an option'}
                  </button>
                  <button
                    className="ask"
                    aria-expanded={expanded}
                    onClick={() => {
                      setExpanded(!expanded)
                      setEditing(!expanded)
                    }}
                  >
                    Ask or reply
                  </button>
                </>
              )}
              {later}
            </div>
          )}
        </>
      )}
      {item.replies?.map((reply, i) => (
        <div className="reply" key={i}>
          <small>{reply.sent ? 'Sent to T3' : 'Saved · awaiting delivery'}</small>
          <p>{reply.text}</p>
        </div>
      ))}
      {saved ? (
        <p className="pending">To change your answer, reply directly in T3.</p>
      ) : decision ? (
        composer
      ) : (
        <details
          className="feedback"
          open={expanded}
          onToggle={(e) => {
            setExpanded(e.currentTarget.open)
            if (e.currentTarget.open && e.currentTarget.matches(':focus-within')) field.current?.focus()
          }}
        >
          <summary>
            <Icon name="plus" />
            Request changes
          </summary>
          {composer}
        </details>
      )}
    </>
  )
}

export function DecisionView({ p, d, submit, later }: Context & { d: Decision; later?: ReactNode }) {
  const [lead, ...background] = d.context ?? []
  const summary = lead || (!d.media?.length && p.goal)
  const attached = new Set(d.options?.map((option) => optionMedia(d, option)))
  const notes = [...new Set([...background, p.goal])].filter((text) => text !== summary)
  const gates = d.blocks?.map((b) =>
    [p.work.find((w) => w.id === b.id)?.title || b.id, b.phase].filter(Boolean).join(' · ')
  )
  return (
    <>
      <Heading title={p.title} project={p} />
      <h2>{d.question}</h2>
      {d.dueAt && <p className="meta">Due {new Date(d.dueAt).toLocaleString()}</p>}
      {threadLink(d.sourceThread ?? d.source) ? (
        <ThreadLink source={d.sourceThread ?? d.source} label="Open original conversation" />
      ) : (
        <ThreadLink source={p.thread} label="Open coordinator" />
      )}
      {summary && <p className="context">{summary}</p>}
      <Evidence item={{ ...d, media: d.media?.filter((m) => !attached.has(m)) }} />
      <More item={d} notes={notes} inline />
      <Callout title="What this blocks" text={gates?.join('\n')} />
      <Callout title="Recommendation" text={d.recommendation} />
      <Callout title="While you decide" text={d.meanwhile} />
      <p className="pending">
        {d.escalation ? 'Confirm this action in T3.' : 'Confirm reserved actions in T3.'}
      </p>
      <Respond p={p} item={d} submit={submit} later={later} />
    </>
  )
}

function WorkDetails({ p, w, submit, review = false }: Context & { w: Work; review?: boolean }) {
  return (
    <section>
      {review && (
        <div className="row">
          <h3>{w.title}</h3>
          <Control
            className="seen"
            title="Mark reviewed"
            label={'Mark reviewed: ' + w.title}
            symbol="check"
            onClick={() => submit(p, 'seen', [w])}
          />
        </div>
      )}
      {w.description && <p className="context">{w.description}</p>}
      {(w.blocked || !!w.blockedBy?.length) && (
        <p className="reply">{w.blocked || 'Waiting on ' + w.blockedBy?.join(', ')}</p>
      )}
      <ReviewEvidence work={w} />
      <ThreadLink source={w.activity?.thread} />
      <div className="tools">{complete(w) && <Respond p={p} item={w} submit={submit} />}</div>
    </section>
  )
}

export function BatchReview({ p, batch, submit }: Context & { batch: Batch }) {
  const repo = batch.items[0]?.repo
  return (
    <>
      {repo && repo !== p.title && <Heading title={p.title} project={p} />}
      <h2>{batch.title}</h2>
      {batch.items.length > 1 && (
        <button className="primary" data-batch="" onClick={() => submit(p, 'seen', batch.items)}>
          Mark all reviewed
        </button>
      )}
      {batch.items.map((w) => (
        <WorkDetails key={w.key} p={p} w={w} submit={submit} review />
      ))}
    </>
  )
}

const groups = {
  decision: 'Needs you',
  blocked: 'Blocked',
  active: 'In progress',
  waiting: 'Waiting',
  shared: 'Previews',
  finished: 'Completed',
}

export function Progress({ p, submit }: Context) {
  const included = p.work.filter((w) => w.state !== 'scrapped')
  const synced = <time key="synced">{syncTime(p)}</time>
  return (
    <>
      <div className="overview">
        {included.length ? <Breakdown p={p} /> : <p className="context">No work items yet</p>}
      </div>
      <Callout title="Next" text={p.next} />
      {Object.entries(groups).map(([role, group]) => {
        const rows = included.filter((w) => workRole(w) === role)
        if (!rows.length) return null
        return (
          <Fragment key={role}>
            <p className="eyebrow">{group}</p>
            {rows.map((w) => {
              const showState =
                role === 'active' ||
                (role === 'waiting' && !w.blockedBy?.length && ['planned', 'unknown'].includes(w.state))
              const label = showState
                ? w.state.charAt(0).toUpperCase() + w.state.slice(1).replaceAll('-', ' ')
                : undefined
              return (
                <details key={w.key ?? w.id}>
                  <summary>
                    <State role={workRole(w)} text={label} />
                    <span>{w.title}</span>
                    <Icon name="right" />
                  </summary>
                  <WorkDetails p={p} w={w} submit={submit} />
                </details>
              )
            })}
          </Fragment>
        )
      })}
      <More item={p} notes={[p.goal, synced]} />
    </>
  )
}
