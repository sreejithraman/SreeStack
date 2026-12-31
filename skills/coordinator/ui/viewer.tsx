import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent, ReactNode } from 'react'
import { Control, Icon, mediaUrl, More, recording } from './shared'
import type { Link, Media, Option } from './types'

export interface Slide {
  media: Media
  item?: string
  option?: Option
  title?: string
  facts?: string
  text?: string
  links?: Link[]
  reveal?: () => void
}
type Shown = { slides: Slide[]; start: number }

const Album = createContext<Slide[]>([])
export const AlbumProvider = Album.Provider
export const OpenImage = createContext<(slides: Slide[], start: number) => void>(() => {})
export const useAlbum = () => useContext(Album)

const clamp = (value: number, limit: number) => Math.max(-limit, Math.min(limit, value))
const reduced = () => matchMedia('(prefers-reduced-motion:reduce)').matches

type PhotoProps = {
  slide: Slide
  active: boolean
  zoomed: boolean
  setZoomed: (zoomed: boolean) => void
  tap: () => void
  pull: (direction: 'up' | 'down') => void
}

function Photo({ slide, active, zoomed, setZoomed, tap, pull }: PhotoProps) {
  const box = useRef<HTMLDivElement>(null)
  const image = useRef<HTMLImageElement>(null)
  const view = useRef({ scale: 1, x: 0, y: 0 })
  const fingers = useRef(new Map<number, { x: number; y: number }>())
  const gesture = useRef({ x: 0, y: 0, moved: false, pinched: false })
  const lastTap = useRef({ at: 0, x: 0, y: 0 })
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)

  function place(scale: number, x: number, y: number) {
    const img = image.current!
    const frame = box.current!
    const next = Math.max(1, Math.min(scale, 2 * closeUp()))
    view.current = {
      scale: next,
      x: clamp(x, Math.max(0, (img.offsetWidth * next - frame.clientWidth) / 2)),
      y: clamp(y, Math.max(0, (img.offsetHeight * next - frame.clientHeight) / 2)),
    }
    img.style.transform = `translate(${view.current.x}px,${view.current.y}px) scale(${next})`
    setZoomed(next > 1.01)
  }
  /* Zoom far enough to read: at least double, the full width, or the original pixels. */
  function closeUp() {
    const img = image.current!
    return Math.max(2, box.current!.clientWidth / img.offsetWidth, img.naturalWidth / img.offsetWidth) || 2
  }
  function zoomAt(scale: number, clientX: number, clientY: number) {
    const frame = box.current!.getBoundingClientRect()
    const { scale: from, x, y } = view.current
    const px = clientX - frame.left - frame.width / 2
    const py = clientY - frame.top - frame.height / 2
    const ratio = Math.max(1, Math.min(scale, 2 * closeUp())) / from
    place(scale, px - (px - x) * ratio, py - (py - y) * ratio)
  }
  const toggle = (x: number, y: number) =>
    view.current.scale > 1.01 ? place(1, 0, 0) : zoomAt(closeUp(), x, y)

  useLayoutEffect(() => {
    if (zoomed && view.current.scale <= 1.01) {
      const frame = box.current!.getBoundingClientRect()
      zoomAt(closeUp(), frame.left + frame.width / 2, frame.top)
    } else if (!zoomed && view.current.scale !== 1) place(1, 0, 0)
  }, [zoomed])

  useEffect(() => {
    if (!active) return
    const frame = box.current!
    function wheel(event: WheelEvent) {
      const { scale, x, y } = view.current
      if (event.ctrlKey) zoomAt(scale * Math.exp(-event.deltaY / 100), event.clientX, event.clientY)
      else if (scale > 1.01) place(scale, x - event.deltaX, y - event.deltaY)
      else return
      event.preventDefault()
    }
    const observer = new ResizeObserver(() => {
      if (view.current.scale > 1) place(view.current.scale, view.current.x, view.current.y)
    })
    frame.addEventListener('wheel', wheel, { passive: false })
    observer.observe(frame)
    return () => {
      frame.removeEventListener('wheel', wheel)
      observer.disconnect()
      clearTimeout(timer.current)
    }
  }, [active])

  function down(event: PointerEvent) {
    if (event.button) return
    fingers.current.set(event.pointerId, { x: event.clientX, y: event.clientY })
    if (fingers.current.size === 1)
      gesture.current = { x: event.clientX, y: event.clientY, moved: false, pinched: false }
    else {
      gesture.current.pinched = true
      clearTimeout(timer.current)
    }
    if (view.current.scale > 1.01 || fingers.current.size > 1)
      box.current!.setPointerCapture(event.pointerId)
  }
  function move(event: PointerEvent) {
    const before = fingers.current.get(event.pointerId)
    if (!before) return
    const now = { x: event.clientX, y: event.clientY }
    const other = [...fingers.current].find(([id]) => id !== event.pointerId)?.[1]
    fingers.current.set(event.pointerId, now)
    if (Math.hypot(now.x - gesture.current.x, now.y - gesture.current.y) > 8) gesture.current.moved = true
    const { scale, x, y } = view.current
    if (other) {
      const spread = Math.hypot(now.x - other.x, now.y - other.y)
      const was = Math.hypot(before.x - other.x, before.y - other.y) || 1
      zoomAt((scale * spread) / was, (now.x + other.x) / 2, (now.y + other.y) / 2)
      const { x: zx, y: zy } = view.current
      place(view.current.scale, zx + (now.x - before.x) / 2, zy + (now.y - before.y) / 2)
    } else if (scale > 1.01) place(scale, x + now.x - before.x, y + now.y - before.y)
  }
  function up(event: PointerEvent) {
    if (!fingers.current.delete(event.pointerId) || fingers.current.size) return
    const { x, y, moved, pinched } = gesture.current
    if (pinched) return
    const dy = event.clientY - y
    if (moved) {
      if (
        event.pointerType !== 'mouse' &&
        view.current.scale <= 1.01 &&
        Math.abs(dy) > 70 &&
        Math.abs(dy) > 2 * Math.abs(event.clientX - x)
      )
        pull(dy < 0 ? 'up' : 'down')
      return
    }
    if (event.pointerType === 'mouse') {
      if (event.target === image.current) toggle(event.clientX, event.clientY)
      return
    }
    const last = lastTap.current
    if (
      event.timeStamp - last.at < 300 &&
      Math.hypot(event.clientX - last.x, event.clientY - last.y) < 40
    ) {
      clearTimeout(timer.current)
      lastTap.current = { at: 0, x: 0, y: 0 }
      toggle(event.clientX, event.clientY)
    } else {
      lastTap.current = { at: event.timeStamp, x: event.clientX, y: event.clientY }
      timer.current = setTimeout(tap, 300)
    }
  }
  return (
    <div
      ref={box}
      className={zoomed ? 'viewer-photo zoomed' : 'viewer-photo'}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={(event) => fingers.current.delete(event.pointerId)}
    >
      <img
        ref={image}
        loading="lazy"
        draggable={false}
        src={mediaUrl(slide.media)}
        alt={slide.media.caption || 'Image'}
      />
    </div>
  )
}

function Recording({ slide, active }: { slide: Slide; active: boolean }) {
  const video = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    if (!active) video.current?.pause()
  }, [active])
  return (
    <div className="viewer-photo">
      <video
        ref={video}
        controls
        playsInline
        preload={active ? 'metadata' : 'none'}
        src={mediaUrl(slide.media)}
        aria-label={slide.media.caption || 'Recording'}
      />
    </div>
  )
}

function Viewer({ slides, start, close }: Shown & { close: () => void }) {
  const [index, setIndex] = useState(start)
  const [zoomed, setZoomed] = useState(false)
  const [open, setOpen] = useState(false)
  const [quiet, setQuiet] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const track = useRef<HTMLDivElement>(null)
  const current = useRef(start)
  const target = useRef<number>(undefined)
  const slide = slides[index]
  const caption = slide.media.caption
  const photo = !recording(slide.media.file)
  const more = !!(slide.text || slide.facts || slide.links?.length)

  function show(i: number) {
    current.current = i
    setIndex(i)
    setZoomed(false)
    /* A recording has no tap gesture to bring hidden details back. */
    if (recording(slides[i].media.file)) setQuiet(false)
  }
  function go(i: number) {
    const box = track.current!
    if (i < 0 || i >= slides.length || i === current.current) return
    target.current = i
    show(i)
    box.scrollTo({ left: i * box.clientWidth, behavior: reduced() ? 'instant' : 'smooth' })
  }
  function follow() {
    const box = track.current!
    const at = box.scrollLeft / box.clientWidth
    if (target.current !== undefined) {
      if (Math.abs(at - target.current) < 0.02) target.current = undefined
      return
    }
    const i = Math.round(at)
    if (i !== current.current && slides[i]) show(i)
  }
  const release = () => {
    target.current = undefined
  }
  useLayoutEffect(() => {
    const box = track.current!
    dialog.current!.showModal()
    dialog.current!.focus()
    const observer = new ResizeObserver(() => {
      const left = current.current * box.clientWidth
      if (Math.abs(box.scrollLeft - left) < 1) return
      target.current = current.current
      box.scrollTo({ left, behavior: 'instant' })
    })
    observer.observe(box)
    box.scrollTo({ left: start * box.clientWidth, behavior: 'instant' })
    return () => observer.disconnect()
  }, [])

  function keys(event: KeyboardEvent) {
    if (event.ctrlKey || event.metaKey || event.altKey) return
    if (event.target instanceof HTMLVideoElement) return
    if (event.key === 'ArrowRight') go(current.current + 1)
    else if (event.key === 'ArrowLeft') go(current.current - 1)
    else if (event.key === 'Home') go(0)
    else if (event.key === 'End') go(slides.length - 1)
    else return
    event.preventDefault()
  }
  function closed() {
    close()
    const ended = slides[current.current]
    if (ended.item !== slides[start].item) ended.reveal?.()
    if (current.current === start) return
    requestAnimationFrame(() => {
      const file = CSS.escape(ended.media.file)
      const item = ended.item ? `[data-item="${CSS.escape(ended.item)}"]` : ''
      const figure = `figure[data-slide="${current.current}"][data-file="${file}"]${item}`
      const button = document.querySelector<HTMLElement>(figure + ' button')
      button?.focus({ preventScroll: true })
      button?.scrollIntoView({ block: 'center' })
    })
  }
  return (
    <dialog
      ref={dialog}
      aria-label="Image viewer"
      tabIndex={-1}
      className={'viewer' + (quiet ? ' quiet' : '')}
      onClose={closed}
      onKeyDown={keys}
    >
      <div className="viewer-bar">
        <span className="viewer-count" role="status">
          {slides.length > 1 && index + 1 + ' of ' + slides.length}
        </span>
        {photo && (
          <Control
            label={zoomed ? 'Fit image to screen' : 'Zoom in'}
            symbol={zoomed ? 'minus' : 'plus'}
            onClick={() => setZoomed(!zoomed)}
          />
        )}
        <Control label="Close image" symbol="close" onClick={() => dialog.current?.close()} />
      </div>
      <div className="viewer-stage">
        <div
          ref={track}
          className={zoomed ? 'viewer-track held' : 'viewer-track'}
          onScroll={follow}
          onPointerDown={release}
          onWheel={release}
        >
          {slides.map((s, i) => (
            <div className="viewer-slide" key={i} aria-hidden={i !== index} inert={i !== index}>
              {recording(s.media.file) ? (
                <Recording slide={s} active={i === index} />
              ) : (
                <Photo
                  slide={s}
                  active={i === index}
                  zoomed={i === index && zoomed}
                  setZoomed={(value) => {
                    if (i === current.current) setZoomed(value)
                  }}
                  tap={() => setQuiet((value) => !value)}
                  pull={(direction) => {
                    if (direction === 'up') {
                      setQuiet(false)
                      setOpen(true)
                    } else if (open) setOpen(false)
                    else dialog.current?.close()
                  }}
                />
              )}
            </div>
          ))}
        </div>
        {slides.length > 1 && (
          <>
            <Control
              className="viewer-step"
              label="Previous image"
              symbol="left"
              disabled={index === 0}
              onClick={() => go(index - 1)}
            />
            <Control
              className="viewer-step next"
              label="Next image"
              symbol="right"
              disabled={index === slides.length - 1}
              onClick={() => go(index + 1)}
            />
          </>
        )}
      </div>
      {(slide.title || caption || more) && (
        <section className={open ? 'viewer-details open' : 'viewer-details'} aria-label="Image details">
          <button aria-expanded={open} disabled={!more} onClick={() => setOpen(!open)}>
            <span>
              {slide.title && <b>{slide.title}</b>}
              {caption && <span className="viewer-caption">{caption}</span>}
            </span>
            {more && (
              <span className="viewer-toggle">
                {open ? 'Less' : 'Details'}
                <Icon name={open ? 'down' : 'up'} />
              </span>
            )}
          </button>
          {more && (
            <div className="viewer-more">
              {slide.facts && <small>{slide.facts}</small>}
              {slide.text && <p>{slide.text}</p>}
              <More item={{ links: slide.links }} inline />
            </div>
          )}
        </section>
      )}
    </dialog>
  )
}

export function ImageViewer({ children }: { children: ReactNode }) {
  const [shown, setShown] = useState<Shown>()
  const open = (slides: Slide[], start: number) => {
    document.querySelectorAll('video').forEach((video) => video.pause())
    setShown({ slides, start })
  }
  return (
    <OpenImage.Provider value={open}>
      {children}
      {shown && <Viewer {...shown} close={() => setShown(undefined)} />}
    </OpenImage.Provider>
  )
}
