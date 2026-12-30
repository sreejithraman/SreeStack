import { Fragment, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { ModelIcon, ProjectIcon } from './identity'
import { ChangeLink, State, workRole } from './shared'
import type { Layer, Project, Work } from './types'
import { agentKey, Gates } from './work'

type Kind = 'wait' | 'trial' | 'stack'
type Link = { from?: Card; kind: Kind; label: string; layer?: Layer }
type Edge = { from: Card; to: Card; kind: Kind }
type Card = {
  p: Project
  w: Work
  key: string
  links: Link[]
  next: Card[]
  team: Card[]
  pending: number
  col: number
  x: number
  y: number
  lane: number
}
type Jump = (card: Card) => void
const cardWidth = 192,
  cardHeight = 108,
  stride = 252,
  pitch = 148
const steps = new Map([
  ['ArrowLeft', -1],
  ['ArrowUp', -1],
  ['ArrowDown', 1],
  ['ArrowRight', 1],
])

function topology(projects: Project[]) {
  const edges: Edge[] = []
  const groups = []
  let width = 0,
    height = 0
  for (const p of projects) {
    const cards: Card[] = p.work
      .filter((w) => w.state !== 'scrapped')
      .map((w, i) => ({
        p,
        w,
        key: JSON.stringify([p.name, w.id ?? w.key ?? i]),
        links: [],
        next: [],
        team: [],
        pending: 0,
        col: 0,
        x: 0,
        y: 0,
        lane: 0,
      }))
    if (!cards.length) continue
    const ids = new Map(cards.map((card) => [card.w.id, card]))
    const layers = new Map<string, Card>()
    const teams = new Map<string, Card[]>()
    for (const card of cards) {
      for (const layer of card.w.layers ?? []) layers.set(layer.id, card)
      const owner = agentKey(card.w.activity)
      if (owner) {
        card.team = teams.get(owner) ?? []
        card.team.push(card)
        teams.set(owner, card.team)
      }
    }
    for (const to of cards) {
      function link(from: Card | undefined, kind: Kind, label: string, layer?: Layer) {
        to.links.push({ from, kind, label, layer })
        if (!from || from === to) return
        edges.push({ from, to, kind })
        from.next.push(to)
        to.pending++
      }
      for (const id of to.w.blockedBy ?? [])
        link(ids.get(id), 'wait', 'Waiting on ' + (ids.get(id)?.w.title || id))
      for (const id of to.w.provisionalOn ?? [])
        link(ids.get(id), 'trial', 'Provisional on ' + (ids.get(id)?.w.title || id))
      for (const layer of to.w.layers ?? []) {
        if (layer.stackedOn)
          link(layers.get(layer.stackedOn), 'stack', 'Stacked on ' + layer.stackedOn, layer)
      }
    }
    // Cycles and their dependents share the last column.
    const queue = cards.filter((card) => !card.pending)
    let end = 0
    for (const card of queue) {
      end = Math.max(end, card.col + 1)
      for (const next of card.next) {
        next.col = Math.max(next.col, card.col + 1)
        if (!--next.pending) queue.push(next)
      }
    }
    const columns: Card[][] = []
    for (const card of cards) {
      if (card.pending) card.col = end
      const column = (columns[card.col] ??= [])
      column.push(card)
    }
    const rows = Math.max(...columns.map((column) => column.length))
    columns.forEach((column, i) =>
      column.forEach((card, j) => {
        card.x = 36 + i * stride
        card.y = height + 20 + (j + (rows - column.length) / 2) * pitch
        card.lane = height + 10
      })
    )
    width = Math.max(width, columns.length * stride + 12)
    height += rows * pitch
    groups.push({ p, cards, agents: teams.size })
  }
  return { groups, cards: groups.flatMap((g) => g.cards), edges, width, height }
}

type Graph = ReturnType<typeof topology>

function wire({ from, to, kind }: Edge) {
  const offset = { wait: 0, trial: -14, stack: 14 }[kind]
  const x = from.x + cardWidth,
    y = from.y + cardHeight / 2 + offset
  const target = to.y + cardHeight / 2 + offset
  const lane = to.lane + offset / 2
  const path =
    to.col === from.col + 1
      ? `M${x} ${y} C${x + 38} ${y} ${to.x - 38} ${target} ${to.x} ${target}`
      : `M${x} ${y} H${x + 22} V${lane} H${to.x - 22} V${target} H${to.x}`
  return path + ' m-7 -4 l6 4 -6 4'
}

function Relations({ card, jump, wide }: { card: Card; jump: Jump; wide: boolean }) {
  const { p, w, team } = card
  const peers = team.filter((other) => other !== card)
  function link(target: Card | undefined, label: string) {
    if (!target || target === card) return <small>{label}</small>
    return (
      <button className="relation" onClick={() => jump(target)}>
        {label}
      </button>
    )
  }
  const related = peers.map((peer) => <Fragment key={peer.key}>{link(peer, peer.w.title)}</Fragment>)
  const agent = w.activity?.agent
  return (
    <>
      {w.blocked && <p className="reply">{w.blocked}</p>}
      <Gates p={p} w={w} />
      {card.links
        .filter((l) => !l.layer)
        .map(({ from, label, kind }) => (
          <Fragment key={kind + ':' + (from?.key ?? label)}>{link(from, label)}</Fragment>
        ))}
      {wide &&
        [...new Set(card.next)].map((target) => (
          <Fragment key={target.key}>{link(target, 'Leads to ' + target.w.title)}</Fragment>
        ))}
      {w.layers?.map((layer) => {
        const base = card.links.find((l) => l.layer === layer)
        const detail = wide ? layer.id : base?.from !== card && base?.from?.w.title
        return (
          <div className="branch" key={layer.id}>
            <b>{[layer.id, layer.status].filter(Boolean).join(' · ')}</b>
            {layer.head && <code>{layer.head.slice(0, 8)}</code>}
            {base && link(base.from, base.label + (detail ? ' · ' + detail : ''))}
            <ChangeLink layer={layer} />
          </div>
        )
      })}
      {wide && agent && (
        <>
          <small>{peers.length ? 'Also with ' + agent : agent}</small>
          {related}
        </>
      )}
      {!wide && peers.length > 0 && (
        <details>
          <summary>
            Also with {agent} · {peers.length}
          </summary>
          {related}
        </details>
      )}
    </>
  )
}

function CompactTopology({ groups }: Pick<Graph, 'groups'>) {
  const refs = useRef(new Map<string, HTMLElement>())
  function jump(target: Card) {
    const node = refs.current.get(target.key)
    node?.focus({ preventScroll: true })
    node?.scrollIntoView({ block: 'center' })
  }
  return (
    <>
      <h2>Topology</h2>
      {groups.map(({ p, cards, agents }) => (
        <section key={p.name} className="diagram">
          <p className="eyebrow">
            <ProjectIcon project={p} />
            {p.title} · {cards.length} {cards.length === 1 ? 'outcome' : 'outcomes'} · {agents}{' '}
            {agents === 1 ? 'agent' : 'agents'}
          </p>
          {cards.map((card) => {
            const { w } = card
            return (
              <section
                className="outcome node"
                key={card.key}
                tabIndex={-1}
                ref={(node) => {
                  if (node) refs.current.set(card.key, node)
                  else refs.current.delete(card.key)
                }}
              >
                <div className="row">
                  <small className="graph-identity">
                    <ModelIcon model={w.activity?.model} />
                    {[w.id, w.activity?.agent].filter(Boolean).join(' · ')}
                  </small>
                  <State role={workRole(w)} text={w.state} />
                </div>
                <h3>{w.title}</h3>
                <Relations card={card} jump={jump} wide={false} />
              </section>
            )
          })}
        </section>
      ))}
    </>
  )
}

type Camera = { x: number; y: number; scale: number }
type View = { scope?: string; selection: string; bounds: string; camera: Camera }
let previousView: View | undefined

function DesktopTopology({ graph, scope }: { graph: Graph; scope?: string }) {
  const { cards, edges, width, height } = graph
  const viewport = useRef<HTMLDivElement>(null)
  const scene = useRef<HTMLDivElement>(null)
  const drag = useRef<{ id: number; left: number; top: number } | null>(null)
  const [selection, setSelection] = useState(() =>
    previousView?.scope === scope ? previousView?.selection : undefined
  )
  const selected = cards.find((card) => card.key === selection) ?? cards[0]!
  const [camera, setCamera] = useState<Camera>({ x: 0, y: 0, scale: 1 })

  function fit() {
    const box = viewport.current!
    return Math.min(1, box.clientWidth / width, box.clientHeight / height)
  }
  function center(scale: number, card?: Card) {
    const box = viewport.current!
    let x = (box.clientWidth - width * scale) / 2,
      y = (box.clientHeight - height * scale) / 2
    if (card && x < 0) x = box.clientWidth / 2 - (card.x + cardWidth / 2) * scale
    if (card && y < 0) y = box.clientHeight / 2 - (card.y + cardHeight / 2) * scale
    return { x, y, scale }
  }
  const bounds = width + 'x' + height
  useLayoutEffect(() => {
    const saved = previousView
    setCamera(
      saved && saved.scope === scope && saved.bounds === bounds && saved.selection === selected.key
        ? saved.camera
        : center(Math.max(0.6, fit()), selected)
    )
  }, [scope, bounds])
  useLayoutEffect(() => {
    previousView = { scope, selection: selected.key, bounds, camera }
  }, [scope, bounds, selected.key, camera])

  function zoom(factor: number) {
    const box = viewport.current!
    const { x, y, scale } = camera
    const next = Math.max(fit(), Math.min(2, scale * factor))
    setCamera({
      x: x + (box.clientWidth / 2 - x) * (1 - next / scale),
      y: y + (box.clientHeight / 2 - y) * (1 - next / scale),
      scale: next,
    })
  }
  function jump(card: Card) {
    setSelection(card.key)
    setCamera(center(camera.scale, card))
    scene.current?.querySelectorAll('button')[cards.indexOf(card)]?.focus({ preventScroll: true })
  }
  const { p, w } = selected
  return (
    <>
      <div className="graph-bar">
        <h2>Topology</h2>
        <button aria-label="Zoom out" onClick={() => zoom(0.8)}>
          −
        </button>
        <button aria-label="Zoom in" onClick={() => zoom(1.25)}>
          +
        </button>
        <button aria-label="Fit graph" onClick={() => setCamera(center(fit()))}>
          Fit
        </button>
        <span className="graph-scale">{Math.max(1, Math.round(100 * camera.scale))}%</span>
      </div>
      <div
        className="graph-window"
        ref={viewport}
        onPointerDown={(e) => {
          if (e.button || !e.isPrimary || (e.target as Element).closest('button')) return
          drag.current = { id: e.pointerId, left: e.clientX - camera.x, top: e.clientY - camera.y }
          e.currentTarget.setPointerCapture(e.pointerId)
        }}
        onPointerMove={(e) => {
          const start = drag.current
          if (start && start.id === e.pointerId)
            setCamera({ x: e.clientX - start.left, y: e.clientY - start.top, scale: camera.scale })
        }}
        onLostPointerCapture={() => {
          drag.current = null
        }}
      >
        <div
          className="graph-scene"
          ref={scene}
          style={{ transform: `translate(${camera.x}px,${camera.y}px) scale(${camera.scale})` }}
        >
          <svg width={width} height={height} aria-hidden="true">
            {edges.map((edge, i) => (
              <path
                key={i}
                d={wire(edge)}
                className={
                  'graph-edge graph-' +
                  edge.kind +
                  (edge.from === selected || edge.to === selected ? ' near' : '')
                }
              />
            ))}
          </svg>
          {cards.map((card, i) => (
            <button
              key={card.key}
              className="graph-node"
              data-work={card.w.id}
              data-focus={card.key}
              aria-pressed={card === selected}
              tabIndex={card === selected ? 0 : -1}
              style={{ left: card.x, top: card.y, width: cardWidth, height: cardHeight }}
              onClick={() => setSelection(card.key)}
              onKeyDown={(e) => {
                if (e.altKey || e.ctrlKey || e.metaKey) return
                const step = steps.get(e.key)
                if (!step) return
                e.stopPropagation()
                e.preventDefault()
                const next = cards[i + step]
                if (next) jump(next)
              }}
            >
              <small className="graph-identity">
                <ProjectIcon project={card.p} />
                <span>{[card.p.title, card.w.id].filter(Boolean).join(' · ')}</span>
                <ModelIcon model={card.w.activity?.model} />
              </small>
              <b>{card.w.title}</b>
              <State
                role={workRole(card.w)}
                text={[card.w.state, card.w.activity?.agent].filter(Boolean).join(' · ')}
              />
            </button>
          ))}
        </div>
      </div>
      <div className="graph-legend">
        <span className="graph-wait">Dependency</span>
        <span className="graph-trial">Provisional</span>
        <span className="graph-stack">PR stack</span>
      </div>
      {createPortal(
        <div className="graph-details">
          <small className="graph-identity">
            <ProjectIcon project={p} />
            {p.title} · {w.id}
          </small>
          <h3>{w.title}</h3>
          <State role={workRole(w)} text={w.state} />
          {w.activity?.model && (
            <small className="graph-identity">
              <ModelIcon model={w.activity.model} />
              {w.activity.model}
            </small>
          )}
          {w.description && <p>{w.description}</p>}
          <Relations card={selected} jump={jump} wide />
        </div>,
        document.getElementById('inspector')!
      )}
    </>
  )
}

export function Topology({
  projects,
  project,
  wide,
}: {
  projects: Project[]
  project?: Project
  wide: boolean
}) {
  const graph = useMemo(() => topology(projects), [projects])
  if (!graph.cards.length)
    return (
      <>
        <h2>Topology</h2>
        <p className="context">No work recorded yet.</p>
      </>
    )
  return wide ? (
    <DesktopTopology key={project?.name} graph={graph} scope={project?.name} />
  ) : (
    <CompactTopology groups={graph.groups} />
  )
}
