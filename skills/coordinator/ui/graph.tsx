import { graph, sugiyama, layeringLongestPath, coordGreedy, tweakDirection } from 'd3-dag'
import { hierarchy, tree } from 'd3-hierarchy'
import { select } from 'd3-selection'
import {
  zoom,
  zoomIdentity,
  zoomTransform,
  type D3ZoomEvent,
  type ZoomBehavior,
  type ZoomTransform,
} from 'd3-zoom'
import { Fragment, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { ModelIcon, ProjectIcon, ThreadLink } from './identity'
import { ChangeLink, Icon, State, workLabel, workRole } from './shared'
import type { Layer, Project, Work } from './types'
import { agentKey, Gates } from './work'

type Kind = 'wait' | 'trial' | 'stack'
type Link = { from?: Card; kind: Kind; label: string; layer?: Layer }
type Edge = { from: Card; to: Card; kind: Kind; path?: string }
type Card = {
  p: Project
  w: Work
  key: string
  links: Link[]
  next: Card[]
  team: Card[]
  x: number
  y: number
}
type Jump = (card: Card) => void
const cardWidth = 192,
  cardHeight = 108
const steps = new Map([
  ['ArrowLeft', -1],
  ['ArrowUp', -1],
  ['ArrowDown', 1],
  ['ArrowRight', 1],
])

type Group = { x: number; y: number; label: string; project?: Project; model?: string }
type Branch = { label: string; card?: Card; children?: Branch[] }
const groupWidth = 144
function ownership(
  p: Project,
  cards: Card[],
  top: number,
  groups: Group[],
  lines: string[],
  vertical: boolean
) {
  const owners = new Map<string, Branch>()
  for (const card of cards) {
    const activity = card.w.activity
    const key = agentKey(activity) || ''
    const owner = owners.get(key) ?? { label: activity?.agent || 'Unassigned', children: [] as Branch[] }
    owner.children!.push({ label: card.w.title, card })
    owners.set(key, owner)
  }
  const parents = new Map<string, string>()
  for (const {
    w: { activity },
  } of cards) {
    const key = agentKey(activity)
    const parent = activity?.parentAlias
    if (!key || !parent || !owners.has(parent) || parents.has(key)) continue
    let ancestor: string | undefined = parent
    while (ancestor && ancestor !== key) ancestor = parents.get(ancestor)
    if (ancestor !== key) parents.set(key, parent)
  }
  const children: Branch[] = []
  for (const [key, owner] of owners) {
    const parent = parents.get(key)
    if (parent) owners.get(parent)!.children!.push(owner)
    else children.push(owner)
  }
  const root = hierarchy<Branch>({ label: p.title, children })
  const nodes = tree<Branch>()
    .nodeSize(vertical ? [cardWidth + 28, cardHeight + 40] : [cardHeight + 36, groupWidth + 52])
    .separation(() => 1)(root)
    .descendants()
  const min = Math.min(...nodes.map((n) => n.x))
  for (const node of nodes) {
    const x = 20 + (vertical ? node.x - min : node.y)
    const y = top + 20 + (vertical ? node.y : node.x - min)
    if (node.data.card) Object.assign(node.data.card, { x, y })
    else
      groups.push({
        x: vertical ? x + (cardWidth - groupWidth) / 2 : x,
        y: y + 32,
        label: node.data.label,
        project: node.depth === 0 ? p : undefined,
        model: node.depth > 0 ? node.children?.[0].data.card?.w.activity?.model : undefined,
      })
    if (node.parent && vertical) {
      const from = 20 + node.parent.x - min + cardWidth / 2
      const to = x + cardWidth / 2
      const end = node.data.card ? y : y + 32
      lines.push(`M${from} ${y - 72} C${from} ${y - 20} ${to} ${y - 20} ${to} ${end}`)
    } else if (node.parent) {
      const from = top + 20 + node.parent.x - min + cardHeight / 2
      const to = y + cardHeight / 2
      lines.push(`M${x - 52} ${from} C${x - 26} ${from} ${x - 26} ${to} ${x} ${to}`)
    }
  }
  if (vertical)
    return {
      width: Math.max(...nodes.map((n) => n.x)) - min + cardWidth + 40,
      height: root.height * (cardHeight + 40) + cardHeight + 40,
    }
  return {
    width: root.height * (groupWidth + 52) + cardWidth + 40,
    height: Math.max(...nodes.map((n) => n.x)) - min + cardHeight + 40,
  }
}

function dependencies(cards: Card[], edges: Edge[], top: number, vertical: boolean) {
  const connected = new Set(edges.flatMap(({ from, to }) => [from, to]))
  const linked = connected.size
    ? connectedLayout(
        cards.filter((card) => connected.has(card)),
        edges,
        top,
        vertical
      )
    : { width: 0, height: 0 }
  // Unconnected work has no rank, so pack it below instead of stretching the last one.
  const loose = cards.filter((card) => !connected.has(card))
  const columns = Math.min(loose.length, vertical ? 2 : 3)
  const gap = 28
  const start = top + (linked.height || 20)
  loose.forEach((card, i) => {
    card.x = 20 + (i % columns) * (cardWidth + gap)
    card.y = start + Math.floor(i / columns) * (cardHeight + gap)
  })
  const rows = columns ? Math.ceil(loose.length / columns) : 0
  return {
    width: Math.max(linked.width, columns * (cardWidth + gap) - gap + 40),
    height: rows ? start - top + rows * (cardHeight + gap) - gap + 20 : linked.height,
  }
}

function connectedLayout(cards: Card[], edges: Edge[], top: number, vertical: boolean) {
  const dag = graph<Card, Edge>()
  const nodes = new Map(cards.map((card) => [card, dag.node(card)]))
  for (const edge of edges) dag.link(nodes.get(edge.from)!, nodes.get(edge.to)!, edge)
  const bounds = sugiyama()
    .layering(layeringLongestPath())
    .coord(coordGreedy())
    .nodeSize(vertical ? [cardWidth, cardHeight] : [cardHeight, cardWidth])
    .gap([40, 60])
    .tweaks([tweakDirection(vertical ? 'TB' : 'LR')] as const)(dag)
  const ranks = new Set<number>()
  for (const node of dag.nodes()) {
    ranks.add(vertical ? node.y : node.x)
    node.data.x = node.x - cardWidth / 2 + 20
    node.data.y = node.y - cardHeight / 2 + top + 20
  }
  for (const link of dag.links()) {
    const axis = vertical ? 'y' : 'x'
    const direction = link.source[axis] < link.target[axis] ? 1 : -1
    const half = (direction * (vertical ? cardHeight : cardWidth)) / 2
    // Stay on D3's reserved track through each intermediate rank.
    const points = link.points.flatMap(([x, y], i) => {
      const point = (offset: number) => [
        x + 20 + (vertical ? 0 : offset),
        y + top + 20 + (vertical ? offset : 0),
      ]
      if (!ranks.has(vertical ? y : x)) return [point(0)]
      if (i === 0) return [point(half)]
      if (i === link.points.length - 1) return [point(-half)]
      return [point(-half), point(half)]
    })
    const arrow = vertical
      ? ` m-4 ${-7 * direction} l4 ${6 * direction} 4 ${-6 * direction}`
      : ` m${-7 * direction} -4 l${6 * direction} 4 ${-6 * direction} 4`
    link.data.path = 'M' + points.join(' L') + arrow
  }
  return { width: bounds.width + 40, height: bounds.height + 40 }
}

type Mode = 'dependencies' | 'agents'
function topology(projects: Project[], mode: Mode, interactive: boolean, vertical: boolean) {
  const labels: Group[] = [],
    lines: string[] = []
  const edges: Edge[] = []
  const groups = []
  let width = 0,
    height = 0
  for (const p of projects) {
    const start = edges.length
    const cards: Card[] = p.work
      .filter((w) => w.state !== 'scrapped')
      .map((w, i) => ({
        p,
        w,
        key: JSON.stringify([p.name, w.id ?? w.key ?? i]),
        links: [],
        next: [],
        team: [],
        x: 0,
        y: 0,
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
    if (interactive) {
      const bounds =
        mode === 'agents'
          ? ownership(p, cards, height, labels, lines, vertical)
          : dependencies(cards, edges.slice(start), height, vertical)
      width = Math.max(width, bounds.width)
      height += bounds.height
    }
    groups.push({ p, cards, agents: teams.size })
  }
  return { labels, lines, groups, cards: groups.flatMap((g) => g.cards), edges, width, height }
}

type Graph = ReturnType<typeof topology>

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
      {w.blocked && <p className="reason blocked">{w.blocked}</p>}
      <ThreadLink source={w.activity?.thread} />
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
                  <State role={workRole(w)} text={workLabel(p, w)} />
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

type View = { scope?: string; selection: string; bounds: string; camera: ZoomTransform }
let previousView: View | undefined

function GraphView({
  mobile,
  expand,
  full,
  graph,
  scope,
  mode,
  setMode,
}: {
  mobile: boolean
  full: boolean
  expand: () => void
  graph: Graph
  scope?: string
  mode: Mode
  setMode: (m: Mode) => void
}) {
  const { cards, edges, width, height } = graph
  const viewport = useRef<HTMLDivElement>(null)
  const scene = useRef<HTMLDivElement>(null)
  const behavior = useRef<ZoomBehavior<HTMLDivElement, unknown> | null>(null)
  const [selection, setSelection] = useState(() =>
    previousView?.scope === scope ? previousView?.selection : undefined
  )
  const selected = cards.find((card) => card.key === selection) ?? cards[0]!
  const [camera, setCamera] = useState(zoomIdentity)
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
    if (card) {
      if (width * scale > box.clientWidth) x = Math.min(0, Math.max(box.clientWidth - width * scale, x))
      if (height * scale > box.clientHeight) y = Math.min(0, Math.max(box.clientHeight - height * scale, y))
    }
    return zoomIdentity.translate(x, y).scale(scale)
  }
  const sheet = useRef<HTMLDialogElement>(null)
  const bounds =
    (full ? 'fullscreen' : mobile ? 'vertical' : 'horizontal') + mode + ':' + width + 'x' + height
  useLayoutEffect(() => {
    const box = viewport.current!
    const target = select(box)
    const controller = zoom<HTMLDivElement, unknown>()
      .filter(
        (e) =>
          !e.button &&
          (e.type === 'wheel' ||
            (mobile && e.touches) ||
            e.touches?.length > 1 ||
            !e.target.closest('button'))
      )
      .on('zoom', (e: D3ZoomEvent<HTMLDivElement, unknown>) => setCamera(e.transform))
    behavior.current = controller
    if (mobile) controller.touchable(true)
    target.call(controller)
    if (mobile) target.on('dblclick.zoom', null)
    return () => {
      target.on('.zoom', null)
      controller.on('zoom', null)
    }
  }, [mobile])
  useLayoutEffect(() => {
    const box = viewport.current!
    const target = select(box)
    const controller = behavior.current!
    const saved = previousView
    const initial =
      saved && saved.scope === scope && saved.bounds === bounds && saved.selection === selected.key
        ? saved.camera
        : center(Math.max(mobile ? 0.8 : 0.6, fit()), selected)
    controller.scaleExtent([fit(), 2]).transform(target, initial)
    let lastWidth = box.clientWidth,
      lastHeight = box.clientHeight
    const observer = new ResizeObserver(() => {
      if (lastWidth === box.clientWidth && lastHeight === box.clientHeight) return
      const current = zoomTransform(box)
      const [x, y] = current.invert([lastWidth / 2, lastHeight / 2])
      lastWidth = box.clientWidth
      lastHeight = box.clientHeight
      const minimum = fit()
      const next =
        mobile && current.k >= minimum
          ? zoomIdentity
              .translate(lastWidth / 2, lastHeight / 2)
              .scale(current.k)
              .translate(-x, -y)
          : center(minimum)
      controller.scaleExtent([minimum, 2]).transform(target, next)
    })
    observer.observe(box)
    return () => observer.disconnect()
  }, [scope, bounds])
  useLayoutEffect(() => {
    previousView = { scope, selection: selected.key, bounds, camera }
  }, [scope, bounds, selected.key, camera])
  function scaleBy(factor: number) {
    behavior.current?.scaleBy(select(viewport.current!), factor)
  }
  function jump(card: Card) {
    setSelection(card.key)
    behavior.current?.transform(select(viewport.current!), center(camera.k, card))
    if (sheet.current?.open) {
      sheet.current.scrollTop = 0
      sheet.current.querySelector('button')?.focus()
      return
    }
    scene.current?.querySelectorAll('button')[cards.indexOf(card)]?.focus({ preventScroll: true })
  }
  const { p, w } = selected
  const details = (
    <div className="graph-details">
      <small className="graph-identity">
        <ProjectIcon project={p} />
        {p.title} · {w.id}
      </small>
      <h3 id="graph-title">{w.title}</h3>
      <State role={workRole(w)} text={workLabel(p, w)} />
      {w.activity?.model && (
        <small className="graph-identity">
          <ModelIcon model={w.activity.model} />
          {w.activity.model}
        </small>
      )}
      {w.description && <p>{w.description}</p>}
      <Relations card={selected} jump={jump} wide />
    </div>
  )
  return (
    <>
      <div className="graph-bar">
        {!mobile && <h2>Topology</h2>}
        <div className="graph-modes" role="group" aria-label="Layout">
          <button
            aria-label="Show dependencies"
            aria-pressed={mode === 'dependencies'}
            onClick={() => setMode('dependencies')}
          >
            Dependencies
          </button>
          <button
            aria-label="Group by agent"
            aria-pressed={mode === 'agents'}
            onClick={() => setMode('agents')}
          >
            Agents
          </button>
        </div>
        {mobile && (
          <button
            className="graph-expand"
            aria-label={full ? 'Exit full screen' : 'Full screen'}
            onClick={expand}
          >
            {full ? 'Done' : <Icon name="expand" />}
          </button>
        )}
      </div>
      <div className="graph-stage">
        <div
          className="graph-window"
          ref={viewport}
          style={mobile && !full ? { maxHeight: Math.max(280, height * 0.8 + 48) } : undefined}
        >
          <div
            className="graph-scene"
            ref={scene}
            style={{ transform: `translate(${camera.x}px,${camera.y}px) scale(${camera.k})` }}
          >
            <svg width={width} height={height} aria-hidden="true">
              {graph.lines.map((path, i) => (
                <path key={'branch' + i} className="graph-edge graph-owner" d={path} />
              ))}
              {mode === 'dependencies' &&
                edges.map((edge, i) => (
                  <path
                    key={i}
                    d={edge.path}
                    className={
                      'graph-edge graph-' +
                      edge.kind +
                      (edge.from === selected || edge.to === selected ? ' near' : '')
                    }
                  />
                ))}
            </svg>
            {graph.labels.map((g, i) => (
              <div key={i} className="graph-group" style={{ left: g.x, top: g.y, width: groupWidth }}>
                {g.project ? <ProjectIcon project={g.project} /> : <ModelIcon model={g.model} />}
                <span>{g.label}</span>
              </div>
            ))}
            {cards.map((card, i) => (
              <button
                key={card.key}
                className="graph-node"
                data-work={card.w.id}
                aria-pressed={card === selected}
                tabIndex={card === selected ? 0 : -1}
                style={{ left: card.x, top: card.y, width: cardWidth, height: cardHeight }}
                onClick={() => {
                  setSelection(card.key)
                  sheet.current?.showModal()
                }}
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
                  text={[workLabel(card.p, card.w), card.w.activity?.agent].filter(Boolean).join(' · ')}
                />
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="graph-foot">
        {mode === 'dependencies' && (
          <div className="graph-legend">
            <span className="graph-wait">Dependency</span>
            <span className="graph-trial">Provisional</span>
            <span className="graph-stack">PR stack</span>
          </div>
        )}
        <div className="graph-zoom" role="group" aria-label="Zoom">
          <button aria-label="Zoom out" onClick={() => scaleBy(0.8)}>
            −
          </button>
          <span className="graph-scale">{Math.max(1, Math.round(100 * camera.k))}%</span>
          <button aria-label="Zoom in" onClick={() => scaleBy(1.25)}>
            +
          </button>
          <button
            aria-label="Fit graph"
            onClick={() => behavior.current?.transform(select(viewport.current!), center(fit()))}
          >
            Fit
          </button>
        </div>
      </div>
      {mobile ? (
        <dialog
          ref={sheet}
          className="graph-sheet"
          onClose={() => {
            scene.current
              ?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')
              ?.focus({ preventScroll: true })
          }}
          aria-labelledby="graph-title"
          onClick={(e) => {
            if (e.target === e.currentTarget) e.currentTarget.close()
          }}
        >
          <div className="sheet-body">
            <div className="row">
              <small>Work details</small>
              <button aria-label="Close details" onClick={() => sheet.current?.close()}>
                Close
              </button>
            </div>
            {details}
          </div>
        </dialog>
      ) : (
        createPortal(details, document.getElementById('inspector')!)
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
  const [mode, setMode] = useState<Mode>('dependencies')
  const [list, setList] = useState(false)
  const [full, setFull] = useState(false)
  const overlay = useRef<HTMLDialogElement>(null)
  const restoreFocus = useRef(false)
  const supported = typeof Reflect.get(new Set().values(), 'map') === 'function'
  const interactive = supported && (wide || !list)
  const graph = useMemo(
    () => topology(projects, mode, interactive, !wide),
    [projects, mode, interactive, wide]
  )
  const expanded = full && !wide && graph.cards.length > 0
  useLayoutEffect(() => {
    if (!expanded && full) setFull(false)
    if (expanded) overlay.current?.querySelector<HTMLButtonElement>('.graph-expand')?.focus()
    else if (restoreFocus.current) {
      overlay.current?.parentElement?.querySelector<HTMLButtonElement>('.graph-expand')?.focus()
      restoreFocus.current = false
    }
  }, [expanded, full])
  if (!graph.cards.length)
    return (
      <>
        <h2>Topology</h2>
        <p className="context">No work recorded yet.</p>
      </>
    )
  if (!supported)
    return (
      <>
        <h2>Topology</h2>
        <CompactTopology groups={graph.groups} />
      </>
    )
  function expand() {
    if (full) overlay.current?.close()
    else {
      overlay.current?.showModal()
      setFull(true)
    }
  }
  const view = (
    <GraphView
      mobile={!wide}
      full={expanded}
      expand={expand}
      mode={mode}
      setMode={setMode}
      key={project?.name}
      graph={graph}
      scope={project?.name}
    />
  )
  if (wide) return view
  return (
    <>
      <div className="row topology-heading">
        <h2>Topology</h2>
        <div className="graph-modes" role="group" aria-label="View">
          <button aria-label="Graph view" aria-pressed={!list} onClick={() => setList(false)}>
            Graph
          </button>
          <button aria-label="List view" aria-pressed={list} onClick={() => setList(true)}>
            List
          </button>
        </div>
      </div>
      {!interactive ? <CompactTopology groups={graph.groups} /> : !expanded && view}
      <dialog
        className="graph-full"
        aria-label="Full screen topology"
        ref={overlay}
        onClose={(e) => {
          if (e.target === e.currentTarget && !e.currentTarget.open) {
            restoreFocus.current = true
            setFull(false)
          }
        }}
      >
        {expanded && view}
      </dialog>
    </>
  )
}
