import { createContext, useContext, useLayoutEffect, useRef, useState } from 'react'
import type { ButtonHTMLAttributes, MouseEventHandler, ReactNode } from 'react'
import type { Attachments, Decision, Layer, Media, Option, Project, Work } from './types'
import { ProjectIcon } from './identity'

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
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  right: 'M9 5l7 7-7 7',
  left: 'M15 5l-7 7 7 7',
  check: 'M4 12l5 5L20 6',
  close: 'M6 6l12 12M18 6 6 18',
  link: 'M8 16 20 4M10 4h10v10 M4 8v12h12',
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
      {title}
    </p>
  )
}

const OpenImage = createContext<(image: Media) => void>(() => {})
const mediaUrl = (m: Media) => '/media/' + encodeURIComponent(m.file)
export const recording = (file: string) => /\.(mp4|mov|webm)$/.test(file)

export function ImageViewer({ children }: { children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [photo, setPhoto] = useState<Media>()
  const [actual, setActual] = useState(false)
  useLayoutEffect(() => {
    if (photo) dialog.current?.showModal()
  }, [photo])
  const caption = photo?.caption || 'Evidence'
  return (
    <OpenImage.Provider value={setPhoto}>
      <dialog
        ref={dialog}
        aria-label="Image viewer"
        className={actual ? 'actual' : ''}
        onClose={() => {
          setPhoto(undefined)
          setActual(false)
        }}
      >
        {photo && (
          <>
            <div className="row">
              <p>{caption}</p>
              <Control label="Close image" symbol="close" onClick={() => dialog.current?.close()} />
            </div>
            <button aria-label="Toggle original size" onClick={() => setActual((value) => !value)}>
              <img src={mediaUrl(photo)} alt={caption} />
            </button>
          </>
        )}
      </dialog>
      {children}
    </OpenImage.Provider>
  )
}

function MediaFigure({ media }: { media: Media }) {
  const open = useContext(OpenImage)
  return (
    <figure>
      {recording(media.file) ? (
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
      ) : (
        <button aria-label={'Expand ' + (media.caption || 'image')} onClick={() => open(media)}>
          <img loading="lazy" src={mediaUrl(media)} alt={media.caption || 'Evidence'} />
        </button>
      )}
      {media.caption && <figcaption>{media.caption}</figcaption>}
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
      {github ? 'View diff' : 'Open PR'} · {layer.id} · {layer.status}
      <Icon name="link" />
    </a>
  )
}

function Patch({ diff, inline }: { diff: string; inline: boolean }) {
  const Panel = inline ? 'div' : 'details'
  const Title = inline ? 'b' : 'summary'
  return (
    <Panel className="patch">
      <Title>Attached diff</Title>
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
    </Panel>
  )
}

export function Evidence({ item, inline = false }: { item: Attachments; inline?: boolean }) {
  return (
    <>
      {item.layers?.map((layer) => (
        <ChangeLink key={layer.id} layer={layer} />
      ))}
      {item.diff && <Patch diff={item.diff} inline={inline} />}
      {!!item.media?.length && (
        <div className="gallery">
          {item.media.map((media, i) => (
            <MediaFigure key={media.file + '/' + i} media={media} />
          ))}
        </div>
      )}
      <Callout title="Reply" text={item.explanation} />
    </>
  )
}

export function ReviewEvidence({ work }: { work: Work }) {
  const media = work.media ?? []
  const side = (pattern: RegExp) => media.filter((m) => !recording(m.file) && pattern.test(m.caption ?? ''))
  const before = side(/^(?:\d+[ ._-]*)?before(?:$|\W|_)/i)
  const after = side(/^(?:\d+[ ._-]*)?after(?:$|\W|_)/i)
  const pair = before.length === 1 && after.length === 1 ? [before[0], after[0]] : []
  const links = [...(work.results ?? []), ...(work.evidence ?? []), ...(work.links ?? [])]
  const previews = links.filter(
    (link) => webLink(link.url) && /\b(preview|demo|try|prototype)\b/i.test(link.label ?? '')
  )
  return (
    <>
      {!!pair.length && (
        <div className="gallery comparison">
          {pair.map((media, index) => (
            <div key={index}>
              <strong>{index ? 'After' : 'Before'}</strong>
              <MediaFigure media={media} />
            </div>
          ))}
        </div>
      )}
      <Evidence item={{ media: media.filter((m) => !pair.includes(m)), explanation: work.explanation }} />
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
      <More item={{ links: links.filter((link) => !previews.includes(link)) }} inline />
      {!!work.layers?.length && (
        <details className="review-code">
          <summary>Pull requests and diffs</summary>
          {work.layers.map((layer) => (
            <ChangeLink key={layer.id} layer={layer} />
          ))}
        </details>
      )}
      {work.diff && <Patch key={work.key} diff={work.diff} inline={false} />}
    </>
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
  const file = option.image?.split('/').pop()
  return file ? d.media?.find((media) => media.file === file) : undefined
}

export const answerFor = (d: Decision) => d.replies?.findLast((reply) => reply.action === 'answer')
export const decisionTime = (value: string) =>
  new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? value + 'T00:00:00' : value)
export const syncTime = (p: Project) =>
  p.synced == null ? '' : 'Synced ' + new Date(p.synced * 1000).toLocaleString()

type MessageProps = {
  p: Project
  d: Decision
  url: string
  onClick?: MouseEventHandler<HTMLAnchorElement>
  current?: boolean
}

export function MessageRow({ p, d, url, onClick, current }: MessageProps) {
  const pending = answerFor(d)
  const preview =
    d.explanation ||
    d.recommendation ||
    d.options?.find((o) => o.recommended)?.label ||
    (!d.context?.length && p.goal)
  const photo = d.media?.find((m) => !recording(m.file))
  return (
    <a href={url} className="message" onClick={onClick} aria-current={current || undefined}>
      <div>
        <Heading title={p.title} project={p} />
        <h3>{d.question}</h3>
        {d.dueAt && <small>Due {new Date(d.dueAt).toLocaleString()}</small>}
        {!!d.blocks?.length && (
          <small>
            Blocks {d.blocks.length} · {d.blocks.map((b) => b.id).join(', ')}
          </small>
        )}
        {pending ? (
          <>
            <p className="preview">{pending.text}</p>
            {!pending.sent && <p className="pending">Waiting for T3 delivery</p>}
            {!d.escalation && <p className="pending">Confirm reserved actions in T3</p>}
          </>
        ) : (
          Array.from(new Set([d.context?.[0], preview]), (text) =>
            text ? (
              <p key={text} className="preview">
                {text}
              </p>
            ) : null
          )
        )}
      </div>
      {(d.date || !!d.media?.length) && (
        <div className="attachments">
          {d.date && (
            <time dateTime={d.date}>
              {decisionTime(d.date).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}
            </time>
          )}
          {photo ? (
            <img loading="lazy" alt={photo.caption || 'Image'} src={mediaUrl(photo)} />
          ) : (
            !!d.media?.length && <span>{d.media.length === 1 ? 'Video' : d.media.length + ' videos'}</span>
          )}
        </div>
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
  blocked: { icon: 'blocked', label: 'Blocked' },
}

export const complete = (w: Work) => w.state === 'done' || w.state === 'landed'

export function workRole(w: Work) {
  if (complete(w)) return 'finished'
  if (w.held) return 'decision'
  if (w.blocked) return 'blocked'
  if (w.blockedBy?.length) return 'waiting'
  if (w.state === 'shown') return 'shared'
  if (w.active ?? ['building', 'in-review', 'ready'].includes(w.state)) return 'active'
  return 'waiting'
}

export function State({ role, text }: { role: string; text?: string }) {
  return (
    <span className={'state ' + role}>
      <Icon name={roles[role].icon} />
      {text ?? roles[role].label}
    </span>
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
  ]
    .filter(([n]) => n)
    .map((pair) => pair.join(' '))
    .join(' · ')
  return (
    <span className="breakdown">
      <strong>
        {counts.done} of {counts.total} completed
      </strong>
      {rest && <small>{rest}</small>}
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
            : 'waiting'
  const reason = p.work.find((w) => w.blocked)?.blocked
  return (
    <button className="drill" onClick={open}>
      <span>
        <span className="row">
          <ProjectIcon project={p} />
          <b>{p.title}</b>
          <State role={role} />
        </span>
        {!!counts.total && <Breakdown p={p} counts={counts} />}
        <span className="summary">{reason || p.next || p.goal}</span>
        {reason && p.next && p.next !== reason && <span className="summary">{p.next}</span>}
      </span>
      <Icon name="right" />
    </button>
  )
}
