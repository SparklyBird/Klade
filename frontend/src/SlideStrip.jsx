import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Bin, Close, Play, Redo, Swap, Undo } from './Icons.jsx'
import Present from './Present.jsx'
import SlideEditor from './SlideEditor.jsx'
import { PARTS } from './formats.js'

const GAP = 14
const SMALLEST = 150
const BIGGEST = 420
const KINDS = { image: 'picture', chart: 'chart', table: 'table' }

/** So many columns that all slides fit into the window. They only get too small in very long decks. */
function useColumns(list, count, bigger) {
  const [columns, setColumns] = useState(5)
  useLayoutEffect(() => {
    const el = list.current
    if (!el) return undefined
    const measure = () => {
      const width = el.clientWidth
      const top = el.getBoundingClientRect().top + window.scrollY
      const room = window.innerHeight - top - 32
      const size = (n) => (width - GAP * (n - 1)) / n
      const high = (n) => Math.ceil(count / n) * ((size(n) * 9) / 16 + GAP)
      let n = 1
      while (size(n) > BIGGEST || (high(n) > room && size(n + 1) >= SMALLEST)) n += 1
      setColumns(Math.max(1, n - bigger))
    }
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(document.body)
    watch.observe(el) // the chat got wider or narrower
    window.addEventListener('resize', measure)
    return () => {
      watch.disconnect()
      window.removeEventListener('resize', measure)
    }
  }, [list, count, bigger])
  return columns
}

const area = (p) => p.box[2] * p.box[3]

/** Dragging a slide to another place. gap: the slide it will stand behind, 0 = nowhere. */
function useDrag(count, locked, onMove) {
  const [from, setFrom] = useState(0)
  const [gap, setGap] = useState(0)
  const stop = () => {
    setFrom(0)
    setGap(0)
  }
  return {
    from,
    gap,
    item: (n) => ({
      draggable: n > 1 && !locked,
      onDragStart: (e) => {
        e.dataTransfer.effectAllowed = 'move'
        e.dataTransfer.setData('text/plain', `Slide ${n}`)
        setFrom(n)
      },
      onDragOver: (e) => {
        if (!from) return
        e.preventDefault()
        const { left, width } = e.currentTarget.getBoundingClientRect()
        const after = e.clientX > left + width / 2 ? n : n - 1
        setGap(Math.min(count, Math.max(1, after)))
      },
      onDrop: (e) => {
        if (!from) return
        e.preventDefault()
        if (gap && gap !== from && gap !== from - 1) onMove(from, gap)
        stop()
      },
      onDragEnd: stop,
    }),
  }
}

/** The finished slides. Click one to see it large and to change it. */
export default function SlideStrip({ job, opened, onOpen, part, onPart, locked, editing, onEdit, onTake, ready, onUndo, onRedo, slim, onSlim, ...letters }) {
  const [scope, setScope] = useState('slide')
  const [view, setView] = useState('look')
  const [focus, setFocus] = useState('')
  const [bigger, setBigger] = useState(0)
  const [peek, setPeek] = useState('') // a version of the slide under the mouse
  const [presenting, setPresenting] = useState(0) // the slide the presentation starts with
  const ref = useRef(null)
  const list = useRef(null)
  const count = job.slides || 0
  const columns = useColumns(list, count, bigger)
  const drag = useDrag(count, locked || editing, (slide, after) => onEdit({ do: 'move', slide, after }))
  const busy = job.preview === 'working'
  const shown = Math.min(opened, count)

  // The large slide covers only the left side. The chat stays usable, so this is no modal dialog.
  useEffect(() => {
    if (!shown) return undefined
    ref.current.focus()
    const onKey = (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('dialog[open]')) onOpen(0)
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [shown > 0])
  useEffect(() => {
    setFocus('')
    setPeek('')
  }, [shown])

  // F5 from the start, Shift + F5 from this slide, like PowerPoint
  const start = useRef(null)
  start.current = count && !presenting ? (here) => setPresenting(here && shown ? shown : 1) : null
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== 'F5' || e.ctrlKey || e.altKey || document.querySelector('dialog[open]')) return
      e.preventDefault()
      start.current?.(e.shiftKey)
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  const tools = (
    <div className="strip-tools">
      <button type="button" className="icon-btn" disabled={!job.undo || locked} onClick={onUndo} aria-label="Undo" title="Undo (Ctrl + Z)">
        <Undo />
      </button>
      <button type="button" className="icon-btn" disabled={!job.redo || locked} onClick={onRedo} aria-label="Redo" title="Redo (Ctrl + Y)">
        <Redo />
      </button>
      {count > 0 && (
        <span className="strip-size" role="group" aria-label="Size of the slides">
          <button type="button" className="icon-btn" disabled={columns >= 9} onClick={() => setBigger(bigger - 1)} aria-label="Smaller slides" title="Smaller slides">
            −
          </button>
          <button type="button" className="icon-btn" disabled={columns <= 1} onClick={() => setBigger(bigger + 1)} aria-label="Bigger slides" title="Bigger slides">
            +
          </button>
        </span>
      )}
      {!slim && (
        <button type="button" className="btn ghost" onClick={() => onSlim(true)}>
          Compact view
        </button>
      )}
      {count > 0 && (
        <button type="button" className="btn ghost" onClick={() => setPresenting(1)} title="Present on the whole screen (F5)">
          <Play /> Present
        </button>
      )}
    </div>
  )

  if (!count) {
    return (
      <section className="strip" aria-label="Slides">
        <div className="strip-head">
          <p className="strip-hint">{busy ? 'Drawing the slides' : 'No pictures of the slides. They need PowerPoint or LibreOffice on this PC.'}</p>
          {tools}
        </div>
      </section>
    )
  }

  const info = job.parts || []
  const slide = info[shown - 1] || { key: '', parts: [], colors: [] }
  const words = !busy || !job.words ? (job.words || [])[shown - 1] : job.words.find((w) => w.key === slide.key) || job.words[shown - 1]
  const there = Object.keys(PARTS).filter((p) => slide.parts.some((x) => x.part === p))
  const now = there.includes(part) ? part : there[0]
  const move = (step) => onOpen(Math.min(count, Math.max(1, shown + step)))
  const picture = (n) => api.slideUrl(job.id, n, job.drawn)
  const remove = (n) => onEdit({ do: 'delete', slides: [n] })
  const fixed = locked || editing || count < 3

  return (
    <section className="strip" aria-label="Slides" data-busy={busy || undefined}>
      <div className="strip-head">
        <p className="strip-hint">{busy ? 'Drawing the slides' : 'Click a slide to change it. Drag it to another place.'}</p>
        {tools}
      </div>
      <ol ref={list} style={{ '--columns': columns }}>
        {[...Array(count).keys()].map((i) => (
          <li
            key={i}
            data-from={drag.from === i + 1 || undefined}
            data-gap={(drag.from > 0 && drag.gap === i + 1) || undefined}
            {...drag.item(i + 1)}
          >
            <button type="button" className="strip-open" onClick={() => onOpen(i + 1)} aria-label={`Slide ${i + 1}`}>
              <img src={picture(i + 1)} alt="" loading="lazy" draggable={false} />
            </button>
            <span className="strip-number">{i + 1}</span>
            {info[i] && letters.formats[info[i].key] && <span className="changed">Changed</span>}
            {i > 0 && (
              <button type="button" className="icon-btn strip-bin" disabled={fixed} onClick={() => remove(i + 1)} aria-label={`Delete slide ${i + 1}`} title="Delete this slide">
                <Bin width={16} height={16} />
              </button>
            )}
          </li>
        ))}
      </ol>
      {shown > 0 && (
        <div
          ref={ref}
          className="stage"
          role="dialog"
          aria-label={`Slide ${shown} of ${count}`}
          tabIndex={-1}
          onClick={(e) => {
            if (e.target === ref.current) onOpen(0)
          }}
          onKeyDown={(e) => {
            if (e.target.closest('.edit')) return
            if (e.key === 'ArrowRight' || e.key === 'ArrowDown') move(1)
            if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') move(-1)
            if (e.key === 'Delete' && shown > 1 && !fixed) remove(shown)
          }}
        >
          <div className="stage-grid">
            <div className="stage-slide" data-busy={busy || undefined}>
              <img src={peek || picture(shown)} alt={`Slide ${shown}`} />
              {[...slide.parts]
                .sort((a, b) => area(b) - area(a))
                .map((p, i) => (
                  <button
                    key={i}
                    type="button"
                    className="spot"
                    tabIndex={-1}
                    aria-label={PARTS[p.part].name}
                    title={p.part === 'title' || p.part === 'text' ? `${PARTS[p.part].name}. Double-click to write.` : PARTS[p.part].name}
                    data-on={(p.part === now && view === 'look') || undefined}
                    style={{ left: `${p.box[0]}%`, top: `${p.box[1]}%`, width: `${p.box[2]}%`, height: `${p.box[3]}%` }}
                    onClick={() => onPart(p.part)}
                    onDoubleClick={() => {
                      setView('words')
                      setFocus(p.part === 'title' ? 'title' : 'text')
                    }}
                  />
                ))}
              {slide.visual && !peek && (
                <button
                  type="button"
                  className="swap"
                  data-on={view === 'visual' || undefined}
                  style={{ left: `${slide.visual.box[0]}%`, top: `${slide.visual.box[1]}%`, width: `${slide.visual.box[2]}%`, height: `${slide.visual.box[3]}%` }}
                  onClick={() => setView('visual')}
                  aria-label={`Swap this ${KINDS[slide.visual.kind] || 'picture'}`}
                >
                  <span>
                    <Swap width={16} height={16} /> Swap this {KINDS[slide.visual.kind] || 'picture'}
                  </span>
                </button>
              )}
            </div>
            <div className="stage-bar">
              <button type="button" className="btn ghost" disabled={shown === 1} onClick={() => move(-1)}>
                Previous
              </button>
              <span>
                {shown} of {count}
              </span>
              <button type="button" className="btn ghost" disabled={shown === count} onClick={() => move(1)}>
                Next
              </button>
              <button type="button" className="btn ghost" onClick={() => setPresenting(shown)} title="Present from this slide (Shift + F5)">
                <Play /> Present
              </button>
              {shown > 1 && (
                <button type="button" className="btn ghost stage-bin" disabled={fixed} onClick={() => remove(shown)}>
                  <Bin width={16} height={16} /> Delete
                </button>
              )}
            </div>
            {there.length > 0 && (
              <SlideEditor
                number={shown}
                slide={slide}
                others={info.map((s, i) => (s.key === slide.key && i !== shown - 1 ? i + 1 : 0)).filter(Boolean)}
                parts={there}
                part={now}
                onPart={onPart}
                scope={scope}
                onScope={setScope}
                busy={busy}
                locked={locked}
                view={view}
                onView={(v) => {
                  setView(v)
                  setFocus('')
                }}
                focus={focus}
                words={words}
                onEdit={onEdit}
                job={job}
                ready={ready}
                onTake={onTake}
                onPeek={setPeek}
                {...letters}
              />
            )}
            <button type="button" className="icon-btn stage-close" onClick={() => onOpen(0)} aria-label="Close">
              <Close />
            </button>
          </div>
        </div>
      )}
      {presenting > 0 && (
        <Present
          job={job}
          start={presenting}
          onClose={(last) => {
            setPresenting(0)
            if (shown) onOpen(last)
          }}
        />
      )}
    </section>
  )
}
