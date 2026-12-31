import { useContext } from 'react'
import type { ButtonHTMLAttributes, MouseEventHandler, ReactNode } from 'react'
import type { Attachments, Decision, Layer, Media, Option, Project, Work } from './types'
import { ProjectIcon } from './identity'
import { AlbumProvider, OpenImage, useAlbum, type Slide } from './viewer'

const icons: Record<string, string> = {
  decision: 'M6 18H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-7l-6 4z M12 8v3m0 3v.1',
  review: 'M2 12Q12 -3 22 12Q12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  active: 'M3 12h4l3-8 4 16 3-8h4',
  blocked: 'M5 5l14 14 M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20',
  history: 'M3 10a9 9 0 1 1 2 8M3 4v6h6M12 7v5l4 2',
  search: 'M20 20l-5-5M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0',
  down: 'M6 9l6 6 6-6',
  shared: 'M3 5h18v12H3zM8 21h8M12 17v4',
  plus: 'M12 5v14 M5 12h14',
  minus: 'M5 12h14',
  up: 'M6 15l6-6 6 6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  right: 'M9 5l7 7-7 7',
  left: 'M15 5l-7 7 7 7',
  check: 'M4 12l5 5L20 6',
  close: 'M6 6l12 12M18 6 6 18',
  link: 'M6 18 18 6M8 6h10v10',
  chat: 'M20 15a2 2 0 0 1-2 2H9l-5 4V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2z',
  expand: 'M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7',
  dot: 'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
}

export function Icon({ name }: { name: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="17"
      height="17"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={icons[name]} />
    </svg>
  )
}

type ControlProps = ButtonHTMLAttributes<HTMLButtonElement> & { label: string; symbol: string }

export function Control({ label, symbol, children, ...props }: ControlProps) {
  return (
    <button type="button" aria-label={label} {...props}>
      <Icon name={symbol} />
      {children}
    </button>
  )
}

export function Callout({ title, text }: { title: string; text?: ReactNode }) {
  if (!text) return null
  return (
    <div className="callout">
      <strong>{title}</strong>
      <p>{text}</p>
    </div>
  )
}

export function Heading({ title, project }: { title: string; project?: Project }) {
  return (
    <p className="kicker">
      {project && <ProjectIcon project={project} />}
      <span>{title}</span>
    </p>
  )
}

export const mediaUrl = (m: Media) => '/media/' + encodeURIComponent(m.file)
export const recording = (file: string) => /\.(mp4|mov|webm)$/.test(file)

function MediaFigure({ media, bare = false }: { media: Media; bare?: boolean }) {
  const open = useContext(OpenImage)
  const album = useAlbum()
  const index = album.findIndex((slide) => slide.media === media)
  return (
    <figure data-file={media.file} data-slide={index} data-item={album[index]?.item}>
      {recording(media.file) ? (
        <>
          <video
            controls
            playsInline
            preload="none"
            src={mediaUrl(media)}
            aria-label={media.caption || 'Recording'}
            ref={(video) => {
              if (video && !video.closest('details')) video.preload = 'metadata'
            }}
          />
          <Control
            className="recording-open"
            label={'Open ' + (media.caption || 'recording') + ' in viewer'}
            symbol="expand"
            onClick={() => open(album, index)}
          >
            Open in viewer
          </Control>
        </>
      ) : (
        <button aria-label={'Expand ' + (media.caption || 'image')} onClick={() => open(album, index)}>
          <img loading="lazy" src={mediaUrl(media)} alt={media.caption || 'Image'} />
        </button>
      )}
      {media.caption && !bare && <figcaption>{media.caption}</figcaption>}
    </figure>
  )
}

export function webLink(value?: string) {
  const url = typeof value === 'string' ? value.replace(/^<(.+)>$/, '$1') : ''
  return /^https?:\/\//i.test(url) ? url : ''
}

export function ChangeLink({ layer }: { layer: Layer }) {
  const url = webLink(layer.url)
  if (!url) return null
  const github = /^https:\/\/github\.com\/[^/]+\/[^/]+\/pull\/\d+\/?$/i.test(url)
  return (
    <a
      className="resource"
      href={github ? url.replace(/\/$/, '') + '/files' : url}
      target="_blank"
      rel="noreferrer"
    >
      {github ? 'View changes' : 'Open PR'} · {layer.id} · {layer.status}
      <Icon name="link" />
    </a>
  )
}

function Patch({ diff }: { diff: string }) {
  return (
    <details className="patch">
      <summary>Code changes</summary>
      <pre tabIndex={0}>
        {diff.split('\n').map((line, index) => {
          const style = line.startsWith('+') ? 'add' : line.startsWith('-') ? 'remove' : ''
          return (
            <span key={index} className={style}>
              {line + '\n'}
            </span>
          )
        })}
      </pre>
    </details>
  )
}

export function Evidence({ item }: { item: Attachments }) {
  const outer = useAlbum()
  const album = item.media?.every((m) => outer.some((s) => s.media === m))
    ? outer
    : (item.media ?? []).map((media) => ({ media }))
  return (
    <AlbumProvider value={album}>
      {!!item.media?.length && (
        <div className="gallery">
          {item.media.map((media, i) => (
            <MediaFigure key={media.file + '/' + i} media={media} />
          ))}
        </div>
      )}
      <Callout title="Reply" text={item.explanation} />
    </AlbumProvider>
  )
}

function reviewMedia(work: Work) {
  const media = work.media ?? []
  const side = (pattern: RegExp) => media.filter((m) => !recording(m.file) && pattern.test(m.caption ?? ''))
  const before = side(/^(?:\d+[ ._-]*)?before(?:$|\W|_)/i)
  const after = side(/^(?:\d+[ ._-]*)?after(?:$|\W|_)/i)
  const pair = before.length === 1 && after.length === 1 ? [before[0], after[0]] : []
  return { pair, rest: media.filter((m) => !pair.includes(m)) }
}

function reviewLinks(work: Work) {
  const links = [...(work.results ?? []), ...(work.evidence ?? []), ...(work.links ?? [])]
  const previews = links.filter(
    (link) => webLink(link.url) && /\b(preview|demo|try|prototype)\b/i.test(link.label ?? '')
  )
  return { previews, others: links.filter((link) => !previews.includes(link)) }
}

export function workSlides(p: Project, w: Work, reveal?: () => void): Slide[] {
  const { pair, rest } = reviewMedia(w)
  const { previews, others } = reviewLinks(w)
  const changes = (w.layers ?? []).map((l) => ({ label: 'Pull request · ' + l.status, url: l.url ?? '' }))
  return [...pair, ...rest].map((media) => ({
    media,
    item: p.name + '/' + (w.id || w.key),
    title: w.title,
    facts: [p.title, workLabel(p, w)].join(' · '),
    text: [w.description, w.explanation].filter(Boolean).join('\n\n'),
    links: [...previews, ...others, ...changes],
    reveal,
  }))
}

export function ReviewEvidence({ p, work }: { p: Project; work: Work }) {
  const { pair, rest } = reviewMedia(work)
  const { previews, others } = reviewLinks(work)
  const outer = useAlbum()
  const inside = work.media?.every((m) => outer.some((s) => s.media === m))
  return (
    <AlbumProvider value={inside ? outer : workSlides(p, work)}>
      {!!pair.length && (
        <div className="gallery comparison">
          {pair.map((media, index) => (
            <div key={index}>
              <strong>{index ? 'After' : 'Before'}</strong>
              <MediaFigure media={media} bare={/^[\d ._-]*(before|after)$/i.test(media.caption ?? '')} />
            </div>
          ))}
        </div>
      )}
      <Evidence item={{ media: rest, explanation: work.explanation }} />
      {previews.map((link, i) => (
        <a
          key={i}
          className="resource preview-link"
          target="_blank"
          rel="noreferrer"
          href={webLink(link.url)}
        >
          {link.label} <Icon name="link" />
        </a>
      ))}
      <More item={{ links: others }} inline />
      {!!work.layers?.length && (
        <details className="review-code">
          <summary>Pull requests and changes</summary>
          {work.layers.map((layer) => (
            <ChangeLink key={layer.id} layer={layer} />
          ))}
        </details>
      )}
      {work.diff && <Patch diff={work.diff} />}
    </AlbumProvider>
  )
}

type MoreProps = { item: Attachments; notes?: ReactNode[]; inline?: boolean }

export function More({ item, notes = [], inline = false }: MoreProps) {
  const links = [...(item.results ?? []), ...(item.evidence ?? []), ...(item.links ?? [])]
    .map((link) => ({ ...link, url: webLink(link.url) }))
    .filter((link) => link.url)
  if (!notes.some(Boolean) && !links.length) return null
  const Panel = inline ? 'div' : 'details'
  return (
    <Panel className="more">
      {!inline && (
        <summary>
          Details
          <Icon name="right" />
        </summary>
      )}
      {notes.map((note, index) => (note ? <p key={index}>{note}</p> : null))}
      {links.map((link, index) => (
        <a className="resource" href={link.url} target="_blank" rel="noreferrer" key={index}>
          {link.label || link.url}
          <Icon name="link" />
        </a>
      ))}
    </Panel>
  )
}

export function optionMedia(d: Decision, option: Option) {
  const name = (o: Option) => o.image?.split('/').pop()
  const file = name(option)
  if (!file) return undefined
  /* Options can share one picture. Sync lists each option's copy in order, after any decision pictures. */
  const copies = d.media?.filter((media) => media.file === file) ?? []
  const sharing = d.options?.filter((o) => name(o) === file) ?? []
  return copies[copies.length - sharing.length + sharing.indexOf(option)] ?? copies[0]
}

export const deliveryLabel = (sent: boolean) => (sent ? 'Delivered to T3' : 'Saved · waiting for delivery')
export const answerFor = (d: Decision) => d.replies?.findLast((reply) => reply.action === 'answer')
export function confirmationFor(d: Decision, choice?: string) {
  if (d.blocks?.some((b) => b.phase === 'landing')) return 'required'
  if (!d.escalation) return 'none'
  if (d.escalation.class !== 'product' || !d.options?.length) return 'required'
  const answer = answerFor(d)
  if (answer || choice !== undefined) {
    const picks = d.options.filter((o) => o.label === (answer ? answer.text : choice))
    return picks.length === 1 && picks[0].reversible ? 'none' : 'required'
  }
  if (d.options.every((o) => o.reversible)) return 'none'
  return d.options.some((o) => o.reversible) ? 'some' : 'required'
}
export const confirmsInT3 = (d: Decision) => confirmationFor(d) !== 'none'
export const needsUser = (d: Decision) => {
  const answer = answerFor(d)
  return !answer || !!(answer.sent && confirmsInT3(d))
}
export const decisionTime = (value: string) =>
  new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? value + 'T00:00:00' : value)
const minute = 60000
const clock = (date: Date) => date.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
function day(date: Date) {
  const start = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const now = new Date(Date.now())
  const offset = Math.round((start(date) - start(now)) / (1440 * minute))
  if (offset === 0) return 'today'
  if (offset === 1) return 'tomorrow'
  if (offset === -1) return 'yesterday'
  return date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: date.getFullYear() === now.getFullYear() ? undefined : 'numeric',
  })
}

export function Ago({ at }: { at: number }) {
  const date = new Date(at)
  const minutes = Math.floor((Date.now() - at) / minute)
  const label =
    minutes < 1
      ? 'just now'
      : minutes < 60
        ? minutes + 'm ago'
        : minutes < 720
          ? Math.floor(minutes / 60) + 'h ago'
          : day(date)
  return (
    <time dateTime={date.toISOString()} title={date.toLocaleString()}>
      {label}
    </time>
  )
}

export function Due({ at, exact }: { at: string; exact?: boolean }) {
  const date = new Date(at)
  if (!Number.isFinite(date.getTime())) return null
  const late = date.getTime() < Date.now()
  const near = Math.abs(date.getTime() - Date.now()) < 2880 * minute
  return (
    <time className={late ? 'due late' : 'due'} dateTime={at} title={date.toLocaleString()}>
      {late ? 'Overdue · ' : 'Due '}
      {day(date)}
      {(exact || near) && ', ' + clock(date)}
    </time>
  )
}

export const syncTime = (p: Project) =>
  p.synced == null ? '' : 'Synced ' + new Date(p.synced * 1000).toLocaleString()

type MessageProps = {
  p: Project
  d: Decision
  url: string
  onClick?: MouseEventHandler<HTMLAnchorElement>
  current?: boolean
  scoped?: boolean
}

export function MessageRow({ p, d, url, onClick, current, scoped }: MessageProps) {
  const pending = answerFor(d)
  const suggestion = d.recommendation || d.options?.find((o) => o.recommended)?.label
  const lead = d.explanation || d.context?.[0] || (!suggestion && p.goal)
  const photo = d.media?.find((m) => !recording(m.file))
  return (
    <a href={url} className="message" onClick={onClick} aria-current={current || undefined}>
      <div>
        <h3>{d.question}</h3>
        {pending ? (
          <>
            <p className="preview">{pending.text}</p>
            {!pending.sent && (
              <p className="pending">
                {deliveryLabel(false)}
                {confirmsInT3(d) && ' · T3 confirmation required'}
              </p>
            )}
          </>
        ) : suggestion ? (
          <p className="preview">Recommended · {suggestion}</p>
        ) : (
          lead && <p className="preview">{lead}</p>
        )}
        <div className="facts">
          {!scoped && <Heading title={p.title} project={p} />}
          {d.dueAt ? (
            <Due at={d.dueAt} />
          ) : (
            d.date && (
              <time dateTime={d.date}>
                {decisionTime(d.date).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}
              </time>
            )
          )}
          {!!d.blocks?.length && (
            <span className="blocks">
              Affects {d.blocks.length} {d.blocks.length === 1 ? 'task' : 'tasks'}
            </span>
          )}
        </div>
      </div>
      {photo ? (
        <img loading="lazy" alt={photo.caption || 'Image'} src={mediaUrl(photo)} />
      ) : (
        !!d.media?.length && <small>{d.media.length === 1 ? 'Video' : d.media.length + ' videos'}</small>
      )}
    </a>
  )
}

const roles: Record<string, { icon: string; label: string }> = {
  decision: { icon: 'decision', label: 'Needs you' },
  review: { icon: 'review', label: 'Optional review' },
  shared: { icon: 'shared', label: 'Ready to try' },
  active: { icon: 'active', label: 'In progress' },
  finished: { icon: 'check', label: 'Completed' },
  waiting: { icon: 'dot', label: 'Waiting' },
  planned: { icon: 'dot', label: 'Planned' },
  blocked: { icon: 'blocked', label: 'Blocked' },
}

export const complete = (w: Work) => w.state === 'done' || w.state === 'landed'

const stuck = (w: Work) => (w.state === 'planned' ? !!w.failing : !complete(w) && !!w.blocked)
const obstacle = (w: Work) =>
  w.failing && w.state === 'planned' ? ['Start failed', w.blocked].filter(Boolean).join(' · ') : w.blocked

export function workRole(w: Work) {
  if (complete(w)) return 'finished'
  if (w.held) return 'decision'
  if (stuck(w)) return 'blocked'
  if (w.blockedBy?.length) return 'waiting'
  if (w.state === 'planned') return 'planned'
  if (w.state === 'shown') return 'shared'
  if (w.active ?? ['building', 'in-review', 'ready'].includes(w.state)) return 'active'
  return 'waiting'
}

const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1).replaceAll('-', ' ')

const holdLabel = (decisions: Decision[]) => (decisions.some(needsUser) ? roles.decision.label : 'On hold')

export function workLabel(p: Project, w: Work) {
  if (w.state === 'scrapped') return 'Scrapped'
  if (w.state === 'landed') return 'Merged'
  const role = workRole(w)
  if (role === 'decision') return holdLabel(p.decisions.filter((d) => d.blocks?.some((b) => b.id === w.id)))
  if (
    (role === 'active' && w.state !== 'building') ||
    (role === 'waiting' && w.state === 'unknown' && !w.blockedBy?.length)
  )
    return sentence(w.state)
  return roles[role].label
}

export function State({ role, text }: { role: string; text?: string }) {
  return (
    <span className={'state ' + role}>
      <Icon name={roles[role].icon} />
      <span>{text ?? roles[role].label}</span>
    </span>
  )
}

export function Blocker({ w }: { w: Work }) {
  const text = obstacle(w)
  if (!text) return null
  return <p className={stuck(w) ? 'reason blocked' : 'reason'}>{text}</p>
}

export function Hold({ p, w }: { p: Project; w: Work }) {
  const titles = w.blockedBy?.map((id) => p.work.find((x) => x.id === id)?.title || id)
  return (
    <>
      <Blocker w={w} />
      {!!titles?.length && <p className="reason">Waiting for {titles.join(', ')}</p>}
    </>
  )
}

export function totals(p: Project) {
  const counts = {
    total: 0,
    done: 0,
    active: 0,
    shared: 0,
    blocked: 0,
    held: 0,
    waiting: 0,
    planned: 0,
    decisions: p.decisions.length,
    reviews: 0,
  }
  for (const work of p.work) {
    if (work.state === 'scrapped') continue
    counts.total++
    const role = workRole(work)
    if (role === 'finished') {
      counts.done++
      if (!work.seen) counts.reviews++
    } else if (role === 'decision') counts.held++
    else counts[role]++
  }
  return counts
}

export function Breakdown({ p, counts = totals(p) }: { p: Project; counts?: ReturnType<typeof totals> }) {
  const rest = [
    [counts.shared, 'ready to try'],
    [counts.active, 'active'],
    [counts.blocked, 'blocked'],
    [counts.held, 'on hold'],
    [counts.waiting, 'waiting'],
    [counts.planned, 'planned'],
  ]
    .filter(([n]) => n)
    .map((pair) => pair.join(' '))
    .join(' · ')
  const idle = counts.waiting + counts.planned
  const segments = [
    ['finished', counts.done],
    ['shared', counts.shared],
    ['active', counts.active],
    ['blocked', counts.blocked],
    ['decision', counts.held],
  ] as const
  return (
    <span className="breakdown">
      <span className="meter" aria-hidden="true">
        {segments.map(([role, n]) => n > 0 && <span key={role} className={role} style={{ flexGrow: n }} />)}
        {idle > 0 && <span style={{ flexGrow: idle }} />}
      </span>
      <strong>
        {counts.done} of {counts.total} completed
      </strong>
      {rest && <small className="sr">{rest}</small>}
    </span>
  )
}

export function ProjectRow({ p, open }: { p: Project; open: () => void }) {
  const counts = totals(p)
  const role = counts.blocked
    ? 'blocked'
    : counts.held
      ? 'decision'
      : counts.active
        ? 'active'
        : counts.shared
          ? 'shared'
          : counts.done && counts.done === counts.total
            ? 'finished'
            : counts.planned && !counts.waiting
              ? 'planned'
              : 'waiting'
  const label =
    role === 'decision'
      ? holdLabel(p.decisions)
      : role === 'planned' && counts.done
        ? counts.planned + ' planned'
        : undefined
  const problem = p.work.find(stuck)
  const reason = problem && obstacle(problem)
  return (
    <button className="drill" onClick={open}>
      <span>
        <span className="row">
          <b>
            <ProjectIcon project={p} />
            <span>{p.title}</span>
          </b>
          <State role={role} text={label} />
        </span>
        {!!counts.total && <Breakdown p={p} counts={counts} />}
        <span className={reason ? 'summary blocked' : 'summary'}>{reason || p.next || p.goal}</span>
      </span>
      <Icon name="right" />
    </button>
  )
}
