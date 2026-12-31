import { ThreadLink, threadLink } from './identity'
import { groupWork, reviewVersion, type Group } from './consolidate'
import { AlbumProvider, useAlbum, type Slide } from './viewer'
import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import type { Batch, Decision, Item, Media, Option, Project, Submit, Work } from './types'
import {
  answerFor,
  Breakdown,
  Callout,
  Due,
  deliveryLabel,
  complete,
  confirmationFor,
  Control,
  Evidence,
  ReviewEvidence,
  Heading,
  Hold,
  Icon,
  More,
  optionMedia,
  State,
  syncTime,
  workLabel,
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

const undoWarning = 'You may not be able to undo this.'
const confirmWarning = 'Your answer takes effect only after you confirm it in the T3 conversation.'

function confirmationNote(d: Decision, choice?: string) {
  const rule = confirmationFor(d)
  if (rule === 'none') return null
  if (rule === 'required') return confirmWarning
  if (!choice) return 'Some choices need confirmation in T3.'
  return confirmationFor(d, choice) === 'none'
    ? '“' + choice + '” can take effect without confirmation in T3.'
    : '“' + choice + '” won’t take effect until you confirm it in T3.'
}

function Choices({ d, index, select }: { d: Decision; index: number; select: (index: number) => void }) {
  const saved = answerFor(d)
  const album = useAlbum()
  return (
    <div className="choices" role="radiogroup" aria-label={d.question}>
      {d.options?.map((option, i) => {
        const photo = album.find((slide) => slide.option === option)?.media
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
            {photo && <Evidence item={{ media: [photo] }} />}
            <small>{option.effect}</small>
            {!option.reversible && <em>{undoWarning}</em>}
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
        Copy your draft before refreshing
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
  const note = d && confirmationNote(d, pick?.label)
  const field = useRef<HTMLTextAreaElement>(null)
  const [typed, setTyped] = useState(draft?.text?.trim() ?? '')
  const typedNeedsT3 = d && typed && note !== confirmWarning && confirmationFor(d, typed) !== 'none'
  const [expanded, setExpanded] = useState(() => Boolean(draft?.text))
  const [editing, setEditing] = useState(false)
  const placeholder = decision ? 'Write a question or answer' : 'What would you change?'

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
    if (
      pick.reversible ||
      confirm(pick.label + '\n' + pick.effect + '\n\n' + undoWarning + ' Send this answer?')
    )
      void submit(p, 'answer', [d], pick.label)
  }

  function write(text: string) {
    drafts.set(id, { ...drafts.get(id), text })
    setTyped(text.trim())
  }

  function edit(text: string) {
    const input = field.current
    if (!input || (input.value && !confirm('Replace your current draft with this reply?'))) return
    input.value = text
    write(text)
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
            <small>Not delivered · this item changed</small>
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
          onInputCapture={(e) => write(e.currentTarget.value)}
        />
        {typedNeedsT3 && (
          <p className="pending" role="status">
            {confirmWarning}
          </p>
        )}
        <div className="row">
          {decision && (
            <button className="plain" onClick={() => post('question')}>
              Ask
            </button>
          )}
          <button className="primary" onClick={() => post(decision ? 'answer' : 'feedback')}>
            {decision ? 'Send answer' : 'Send feedback'}
          </button>
        </div>
      </div>
    </>
  )
  return (
    <>
      {d && (
        <>
          {note && (
            <p className="pending" role="status">
              {note}
            </p>
          )}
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
          <small>{deliveryLabel(reply.sent)}</small>
          <p>{reply.text}</p>
        </div>
      ))}
      {saved ? (
        <p className="pending">You can change your answer in the T3 conversation.</p>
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
  const notes = [...new Set(background)].filter((text) => text !== summary)
  const answered = !!answerFor(d)
  const evidence = d.media?.filter((m) => !attached.has(m)) ?? []
  const slide = (media: Media, option?: Option): Slide => ({
    media,
    option,
    title: option?.label ?? d.question,
    facts: option ? d.question : p.title,
    text: option ? option.effect : summary || '',
    links: d.links,
  })
  const slides = [
    ...evidence.map((media) => slide(media)),
    ...(d.options ?? []).flatMap((option) => {
      const media = optionMedia(d, option)
      return media ? [slide({ ...media, caption: media.caption || option.label }, option)] : []
    }),
  ]
  const confirmation = confirmationFor(d)
  const gates = d.blocks?.map((b) =>
    [p.work.find((w) => w.id === b.id)?.title || b.id, b.phase === 'landing' ? 'merge' : b.phase]
      .filter(Boolean)
      .join(' · ')
  )
  return (
    <AlbumProvider value={slides}>
      <Heading title={p.title} project={p} />
      <h2>{d.question}</h2>
      <div className="facts">
        {d.dueAt && <Due at={d.dueAt} exact />}
        {threadLink(d.sourceThread ?? d.source) ? (
          <ThreadLink source={d.sourceThread ?? d.source} label="Open original T3 thread" />
        ) : (
          <ThreadLink source={p.thread} label="Coordinator in T3" />
        )}
      </div>
      {summary && <p className="context">{summary}</p>}
      <Evidence item={{ ...d, media: evidence }} />
      <More item={d} notes={notes} inline />
      <Callout title="Recommendation" text={d.recommendation} />
      <Respond p={p} item={d} submit={submit} later={later} />
      <div className="background">
        <Callout title="What depends on this" text={gates?.join('\n')} />
        <Callout title={answered ? 'Meanwhile' : 'While you decide'} text={d.meanwhile} />
        <Callout title="Project goal" text={p.goal !== summary && p.goal} />
        {confirmation === 'none' && (
          <small>
            {answered && 'No action needed now. '}The coordinator will ask if anything else comes up.
          </small>
        )}
      </div>
    </AlbumProvider>
  )
}

type FoldProps = { p: Project; w: Work; version?: string; children?: ReactNode }

export function ReviewFold({ p, w, version, children }: FoldProps) {
  return (
    <details className="fold" data-version={version}>
      <summary>
        <div>
          <h3>{w.title}</h3>
        </div>
        <Icon name="right" />
      </summary>
      <section>
        {w.description && <p className="context">{w.description}</p>}
        <ReviewEvidence p={p} work={w} />
        {children}
      </section>
    </details>
  )
}

/* Older results that a newer one replaces or includes. */
export function Covers({ group }: { group: Group }) {
  const { p, older } = group
  if (!older.length) return null
  return (
    <details className="saved covers" data-version={reviewVersion(group)}>
      <summary>
        Also covers {older.length} earlier {older.length === 1 ? 'result' : 'results'}
      </summary>
      <div className="list">
        {older.map((w) => (
          <ReviewFold key={w.key} p={p} w={w} />
        ))}
      </div>
    </details>
  )
}

type Stale = { changed?: ReadonlySet<string>; refresh?: () => void }

function WorkDetails({ p, w, submit, group, changed, refresh }: Context & Stale & { w: Work; group?: Group }) {
  const stale = !!group && !!changed?.has(reviewVersion(group))
  const total = group ? groupWork([group]).length : 1
  const action = total > 1 ? `Mark all ${total} as reviewed` : 'Mark as reviewed'
  return (
    <section>
      {group && (
        <div className="row">
          <h3>{w.title}</h3>
          {stale ? (
            <button className="secondary refresh-review" onClick={refresh}>
              Refresh
            </button>
          ) : (
            <Control
              className={total > 1 ? 'seen many' : 'seen'}
              title={action + ' without approving or merging'}
              label={action + ' without approving or merging · ' + w.title}
              symbol="check"
              onClick={() => submit(p, 'seen', groupWork([group]))}
            >
              {total > 1 && `Mark all ${total}`}
            </Control>
          )}
        </div>
      )}
      {w.description && <p className="context">{w.description}</p>}
      <Hold p={p} w={w} />
      <ReviewEvidence p={p} work={w} />
      {group && <Covers group={group} />}
      <ThreadLink source={w.activity?.thread} />
      <div className="tools">{complete(w) && <Respond p={p} item={w} submit={submit} />}</div>
    </section>
  )
}

export function BatchReview({ batch, submit, ...stale }: { batch: Batch; submit: Submit } & Stale) {
  const { p } = batch
  const repo = batch.items[0]?.w.repo
  const all = groupWork(batch.items)
  return (
    <>
      {repo && repo !== p.title && <Heading title={p.title} project={p} />}
      <h2>{repo || p.title}</h2>
      <div className="row">
        <p className="context">
          {all.length} completed {all.length === 1 ? 'change' : 'changes'}
        </p>
        {batch.items.length > 1 && (
          <button
            className="secondary"
            data-batch=""
            disabled={batch.items.some((group) => stale.changed?.has(reviewVersion(group)))}
            title="Mark all reviewed without approving or merging"
            onClick={() => submit(p, 'seen', all)}
          >
            Mark all {all.length} reviewed
          </button>
        )}
      </div>
      {batch.items.map((group) => (
        <WorkDetails key={group.w.key} p={p} w={group.w} submit={submit} group={group} {...stale} />
      ))}
    </>
  )
}

const order = ['decision', 'blocked', 'active', 'shared', 'waiting', 'planned']

function Outcomes({ rows, ...context }: Context & { rows: Work[] }) {
  return (
    <div className="list">
      {rows.map((w) => (
        <details className="fold" key={w.key ?? w.id}>
          <summary>
            <div>
              <h3>{w.title}</h3>
              <Hold p={context.p} w={w} />
            </div>
            {!complete(w) && <State role={workRole(w)} text={workLabel(context.p, w)} />}
            <Icon name="right" />
          </summary>
          <WorkDetails {...context} w={w} />
        </details>
      ))}
    </div>
  )
}

function Next({ text }: { text?: string }) {
  const body = useRef<HTMLParagraphElement>(null)
  const [open, setOpen] = useState(false)
  const [long, setLong] = useState(false)
  useLayoutEffect(() => {
    const p = body.current
    if (!p || open) return
    const measure = () => setLong(p.scrollHeight > p.clientHeight + 1)
    const observer = new ResizeObserver(measure)
    measure()
    observer.observe(p)
    return () => observer.disconnect()
  }, [open])
  if (!text) return null
  return (
    <div className="callout next">
      <strong>Next</strong>
      <p ref={body} className={open ? undefined : 'preview'}>
        {text}
      </p>
      {long && (
        <button className="quiet-link" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? 'Show less' : 'Read more'}
        </button>
      )}
    </div>
  )
}

export function Progress({ p, submit }: Context) {
  const included = p.work.filter((w) => w.state !== 'scrapped')
  const open = order.flatMap((role) => included.filter((w) => workRole(w) === role))
  const finished = included.filter(complete)
  return (
    <>
      <div className="overview">
        {included.length ? <Breakdown p={p} /> : <p className="context">No work yet.</p>}
      </div>
      <Next key={p.name + '/' + p.next} text={p.next} />
      {open.length > 0 && <Outcomes p={p} rows={open} submit={submit} />}
      {finished.length > 0 && (
        <details className="saved">
          <summary>Completed · {finished.length}</summary>
          <Outcomes p={p} rows={finished} submit={submit} />
        </details>
      )}
      <More item={p} notes={[p.goal, <time key="synced">{syncTime(p)}</time>]} />
    </>
  )
}
