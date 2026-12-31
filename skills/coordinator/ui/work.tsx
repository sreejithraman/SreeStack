import { Fragment, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { ModelIcon, ProjectIcon, ThreadLink } from './identity'
import { messageURL, queueName, suffix } from './routes'
import {
  Ago,
  answerFor,
  complete,
  deliveryLabel,
  Hold,
  Icon,
  More,
  State,
  workLabel,
  workRole,
} from './shared'
import type { Activity, Project, Work } from './types'

type Row = { p: Project; w: Work }

const phaseLabels: Record<string, string> = {
  start: 'work starts',
  access: 'granting access',
  proof: 'verification',
  acceptance: 'acceptance',
  landing: 'merging',
}

export function Gates({ p, w, review }: Row & { review?: boolean }) {
  const several = p.decisions.filter((d) => d.blocks?.some((b) => b.id === w.id)).length > 1
  return (
    <>
      {p.decisions.map((d) => {
        const block = d.blocks?.find((b) => b.id === w.id)
        if (!block) return null
        const answer = answerFor(d)
        const approval = review && ['acceptance', 'landing'].includes(block.phase) && !answer
        const id = p.name + '/' + (d.id || d.key)
        const queue = queueName({ id, p, d })
        const phase = phaseLabels[block.phase] ?? block.phase
        const label =
          queue === 'sent'
            ? answer?.sent
              ? 'Answer received'
              : deliveryLabel(false)
            : (queue === 'confirm' ? 'Confirm in T3 before ' : 'Decide before ') + phase
        return (
          <a
            key={id}
            className={approval ? 'gate approve' : 'gate'}
            href={messageURL(id, p)}
            title={d.question}
          >
            {approval ? (
              <>
                <strong>{label} ·</strong> {d.question}
              </>
            ) : (
              label + (review || several ? ' · ' + d.question : '')
            )}
          </a>
        )
      })}
    </>
  )
}

export const usd = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 4,
})
export const agentKey = (a?: Activity) => a?.alias || a?.agent
const channel = (name: string, agent?: string) => JSON.stringify([name, agent])

export function activeAgents(p: Project): Activity[] {
  const agents = new Map<string, Activity>()
  for (const w of p.work) {
    const key = agentKey(w.activity)
    if (key && w.activity && !complete(w) && w.state !== 'scrapped') agents.set(key, w.activity)
  }
  return [...agents.values()]
}

export function runningCount(projects: Project[]) {
  const now = Date.now() / 1000
  return projects
    .filter((p) => p.synced == null || now - p.synced < 360)
    .flatMap(activeAgents)
    .filter((a) => !a.stale && a.state === 'running').length
}

type Observation = {
  id: number
  name: string
  title: string
  work: string
  label: string
  at: number
  usage?: Activity
}

let observations: Observation[] = []
let sequence = 0

function facts(w: Work) {
  const a = w.activity
  return JSON.stringify([
    w.state,
    w.blocked,
    w.failing,
    agentKey(a),
    a?.state,
    a?.approvals,
    a?.updatedAt,
    a?.model,
    a?.durationMs,
    a?.costUsd,
    a?.stale,
  ])
}

export function recordActivity(before: Project[], after: Project[]) {
  const names = new Set(after.map((p) => p.name))
  observations = observations.filter((item) => names.has(item.name))
  for (const p of after) {
    const previous = before.find((x) => x.name === p.name)
    const prior = new Map(previous?.work.map((w) => [w.id, w]))
    for (const w of p.work) {
      const old = prior.get(w.id)
      const a = w.activity
      if (!old && (!a?.state || complete(w) || w.state === 'scrapped')) continue
      if (old && facts(old) === facts(w)) continue
      observations.push({
        id: ++sequence,
        name: p.name,
        title: p.title,
        work: w.title,
        usage: a && { ...a },
        label: a?.state && !complete(w) ? a.state : workLabel(p, w),
        at: Date.parse(a?.at || a?.updatedAt || '') || (p.synced || 0) * 1000 || Date.now(),
      })
    }
  }
  observations = observations.sort((a, b) => a.at - b.at).slice(-200)
}

function elapsed(ms: number) {
  const seconds = Math.floor(ms / 1000)
  if (seconds < 60) return seconds + 's'
  if (seconds < 3600) return Math.floor(seconds / 60) + 'm ' + (seconds % 60) + 's'
  return Math.floor(seconds / 3600) + 'h ' + (Math.floor(seconds / 60) % 60) + 'm'
}

function Usage({ activity: a, history = false }: { activity: Activity; history?: boolean }) {
  const parts: string[] = []
  const created = Date.parse(a.createdAt || '')
  const duration = a.durationMs
  if (a.model) parts.push(a.model)
  if (duration != null && Number.isFinite(duration)) parts.push(elapsed(duration))
  if (a.stale) parts.push('Status may be out of date')
  if (history && a.approvals) parts.push('Pending approvals · ' + a.approvals)
  if (a.costUsd != null && Number.isFinite(a.costUsd)) parts.push(usd.format(a.costUsd))
  return (
    <>
      {!history && !Number.isFinite(duration) && created <= Date.now() && (
        <small>Thread started {elapsed(Date.now() - created)} ago</small>
      )}
      {parts.length > 0 && (
        <p className="meta">
          {history && <ModelIcon model={a.model} />}
          {parts.join(' · ')}
        </p>
      )}
    </>
  )
}

function ActivityFeed({ projects, selected }: { projects: Project[]; selected: string }) {
  const scope = new Map(projects.map((p) => [p.name, p]))
  const entries = observations
    .filter(
      (item) => scope.has(item.name) && (!selected || channel(item.name, agentKey(item.usage)) === selected)
    )
    .slice(-40)
    .reverse()
  return (
    <>
      <h2>Recent activity</h2>
      <div className="observations">
        {entries.map((item) => {
          const p = scope.get(item.name)!
          const key = agentKey(item.usage)
          const owner = p.work.find((w) => agentKey(w.activity) === key)
          const agent = owner?.activity?.agent || 'Previous agent'
          return (
            <div className="briefing" key={item.id}>
              <strong>
                {key && agent + ' · '}
                {item.label}
              </strong>
              {item.usage && <Usage activity={item.usage} history />}
              <span>{item.work}</span>
              <small>
                <ProjectIcon project={p} />
                <span>{item.title}</span> · <Ago at={item.at} />
              </small>
            </div>
          )
        })}
        {!entries.length && <p className="context">No updates yet.</p>}
      </div>
    </>
  )
}

const observed = (w: Work) => Date.parse(w.activity?.at || '') || 0

function WorkCard({ p, w, scoped }: Row & { scoped: boolean }) {
  const a = complete(w) ? undefined : w.activity
  return (
    <section className="outcome" tabIndex={-1}>
      <details className="fold">
        <summary>
          <div>
            <h3>{w.title}</h3>
            <Hold p={p} w={w} />
            {!!a?.approvals && (
              <p className="reason decision">
                {a.stale ? 'Pending approvals at last update' : 'Pending approvals'} · {a.approvals}
              </p>
            )}
            {(a || !scoped) && (
              <p className="facts">
                {!scoped && (
                  <span className="kicker">
                    <ProjectIcon project={p} />
                    <span>{p.title}</span>
                  </span>
                )}
                {a && (
                  <span>
                    <ModelIcon model={a.model} />
                    {a.agent} ·{' '}
                    {a.state && a.state !== 'unknown' ? (a.stale ? 'was ' : '') + a.state : 'status unknown'}
                  </span>
                )}
              </p>
            )}
          </div>
          <State role={workRole(w)} text={workLabel(p, w)} />
          <Icon name="right" />
        </summary>
        <div className="outcome-details">
          {w.description && <p>{w.description}</p>}
          {a && (
            <>
              <Usage activity={a} />
              {!!observed(w) && (
                <small>
                  Last update <Ago at={observed(w)} />
                </small>
              )}
            </>
          )}
          <More item={w} inline />
          <div className="tools">
            <ThreadLink source={w.activity?.thread} />
            {!scoped && (
              <a className="quiet-link" href={'#progress' + suffix(p)}>
                Project overview
              </a>
            )}
          </div>
        </div>
      </details>
      <Gates p={p} w={w} />
    </section>
  )
}

export const heldWorkTitle = 'Decisions and blockers'

const groups: [string, string[]][] = [
  [heldWorkTitle, ['decision', 'blocked']],
  ['In progress', ['active']],
  ['Ready to try', ['shared']],
  ['Waiting', ['waiting']],
  ['Planned', ['planned']],
  ['Completed', ['finished']],
]

let lastAgent = ''

export function WorkView({
  projects,
  project,
  wide,
}: {
  projects: Project[]
  project?: Project
  wide: boolean
}) {
  const [filter, setFilter] = useState(lastAgent)
  const rows = projects.flatMap((p) => p.work.filter((w) => w.state !== 'scrapped').map((w) => ({ p, w })))
  const agents = new Map<string, string>()
  for (const { p, w } of rows) {
    if (w.activity?.agent)
      agents.set(channel(p.name, agentKey(w.activity)), p.title + ' · ' + w.activity.agent)
  }
  const selected = agents.has(filter) ? filter : ''
  useEffect(() => {
    lastAgent = selected
  }, [selected])
  const visible = rows
    .filter(({ p, w }) => !selected || channel(p.name, agentKey(w.activity)) === selected)
    .sort((a, b) => observed(b.w) - observed(a.w))
  return (
    <>
      <div className="row page-title">
        <h2>Work</h2>
        {project && (
          <a className="quiet-link" href={'#progress' + suffix(project)}>
            Project overview
          </a>
        )}
      </div>
      {agents.size > 0 && (
        <select
          className="agent-picker"
          aria-label="Filter work by agent"
          value={selected}
          onChange={(event) => setFilter(event.target.value)}
        >
          <option value="">All agents</option>
          {[...agents].map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      )}
      {wide &&
        createPortal(
          <ActivityFeed projects={projects} selected={selected} />,
          document.getElementById('inspector')!
        )}
      {!visible.length && <p className="context">No work yet.</p>}
      {groups.map(([title, roles]) => {
        const group = visible.filter(({ w }) => roles.includes(workRole(w)))
        if (!group.length) return null
        const list = (
          <div className="list">
            {group.map(({ p, w }) => (
              <WorkCard key={JSON.stringify([p.name, w.id])} p={p} w={w} scoped={!!project} />
            ))}
          </div>
        )
        return title === 'Completed' ? (
          <details className="saved" key={title}>
            <summary>
              {title} · {group.length}
            </summary>
            {list}
          </details>
        ) : (
          <Fragment key={title}>
            <p className="eyebrow">
              {title} · {group.length}
            </p>
            {list}
          </Fragment>
        )
      })}
    </>
  )
}
