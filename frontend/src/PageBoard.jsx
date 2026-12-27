import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Bin, Copy, Turn } from './Icons.jsx'

/** The pages as small pictures: drag them, turn them, leave them out, cut between them. */
export default function PageBoard({ job, view, send, busy }) {
  const { pages, cuts, names, numbers } = view
  const [picked, setPicked] = useState([]) // places in the new order
  const [drag, setDrag] = useState(null)
  const [gap, setGap] = useState(null)
  const last = useRef(0)
  const order = pages.map((x) => x.p).join()
  useEffect(() => setPicked([]), [order]) // after a turn the pages stay chosen, for one more turn
  const pick = (i, e) => {
    if (e.shiftKey) {
      const [a, b] = [Math.min(last.current, i), Math.max(last.current, i)]
      setPicked([...new Set([...picked, ...Array.from({ length: b - a + 1 }, (_, k) => a + k)])])
      return
    }
    last.current = i
    setPicked(picked.includes(i) ? picked.filter((x) => x !== i) : [...picked, i])
  }
  const some = (i) => (i !== undefined ? [i] : picked)
  const all = (what, i) => send({ do: what, some: some(i) })
  const drop = () => {
    if (drag !== null && gap !== null) send({ do: 'move', some: picked.includes(drag) ? picked : [drag], row: gap })
    setDrag(null)
    setGap(null)
  }
  // with the keyboard: arrows move a page
  const key = (i, e) => {
    if (!e.altKey || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return
    e.preventDefault()
    const to = e.key === 'ArrowLeft' ? i - 1 : i + 2
    if (to >= 0 && to <= pages.length) send({ do: 'move', some: [i], row: to })
  }
  return (
    <div className="page-board">
      <div className="page-tools">
        <button type="button" className="btn ghost" disabled={busy} onClick={() => setPicked(picked.length === pages.length ? [] : pages.map((_, i) => i))}>
          {picked.length === pages.length ? 'Choose none' : 'Choose all'}
        </button>
        <button type="button" className="btn ghost" disabled={busy || !picked.length} onClick={() => all('turn')}>
          <Turn /> Turn
        </button>
        <button type="button" className="btn ghost" disabled={busy || !picked.length} onClick={() => all('copy')}>
          <Copy /> Double
        </button>
        <button type="button" className="btn ghost" disabled={busy || !picked.length || picked.length === pages.length} onClick={() => all('drop')}>
          <Bin /> Remove
        </button>
        <span className="page-gap" />
        <label className="page-check">
          <input type="checkbox" checked={numbers} disabled={busy} onChange={() => send({ do: 'numbers' })} />
          <span>Page numbers</span>
        </label>
        {cuts.length ? (
          <button type="button" className="btn ghost" disabled={busy} onClick={() => send({ do: 'whole' })}>
            Join all parts
          </button>
        ) : (
          <button type="button" className="btn ghost" disabled={busy || pages.length < 2} onClick={() => send({ do: 'each', column: 1 })}>
            Every page on its own
          </button>
        )}
      </div>
      <p className="note">{cuts.length ? `${cuts.length + 1} parts. Open gives you all pages in one file, "The parts" one file for each.` : 'Drag pages to another place. Click the line between two pages to split the file there.'}</p>
      <ol className="page-grid" data-busy={busy || undefined} onDragOver={(e) => drag !== null && e.preventDefault()} onDrop={drop}>
        {pages.map((x, i) => (
          <li key={`${x.p}-${i}`} data-cut={cuts.includes(i) || undefined} data-gap={gap === i ? 'before' : gap === i + 1 && i === pages.length - 1 ? 'after' : undefined}>
            {i > 0 && (
              <button type="button" className="page-cut" disabled={busy} onClick={() => send({ do: 'cut', n: i })} aria-pressed={cuts.includes(i)} aria-label={`Split before page ${i + 1}`} title={cuts.includes(i) ? 'Join here' : 'Split here'}>
                <span />
              </button>
            )}
            <div
              className="page-card"
              data-on={picked.includes(i) || undefined}
              draggable={!busy}
              onDragStart={(e) => {
                e.dataTransfer.effectAllowed = 'move'
                e.dataTransfer.setData('text/plain', String(i))
                setDrag(i)
              }}
              onDragEnd={() => {
                setDrag(null)
                setGap(null)
              }}
              onDragOver={(e) => {
                if (drag === null) return
                e.preventDefault()
                const r = e.currentTarget.getBoundingClientRect()
                setGap(e.clientX > r.left + r.width / 2 ? i + 1 : i)
              }}
            >
              <button type="button" className="page-pick" aria-pressed={picked.includes(i)} aria-label={`Page ${i + 1}`} onClick={(e) => pick(i, e)} onKeyDown={(e) => key(i, e)}>
                <span className="page-paper">{job.slides > 0 && <img src={api.slideUrl(job.id, x.p, job.paper || 0)} alt="" loading="lazy" draggable={false} style={x.turn ? { transform: `rotate(${x.turn}deg)${x.turn % 180 ? ' scale(0.72)' : ''}` } : undefined} />}</span>
              </button>
              <span className="page-foot">
                <b>{i + 1}</b>
                {names.length > 1 && (
                  <small translate="no" title={names[x.file]}>
                    {names[x.file]}
                  </small>
                )}
                <button type="button" className="icon-btn" disabled={busy} onClick={() => all('turn', i)} aria-label={`Turn page ${i + 1}`} title="Turn">
                  <Turn width={15} height={15} />
                </button>
                <button type="button" className="icon-btn" disabled={busy || pages.length === 1} onClick={() => all('drop', i)} aria-label={`Remove page ${i + 1}`} title="Remove">
                  <Bin width={15} height={15} />
                </button>
              </span>
            </div>
          </li>
        ))}
      </ol>
    </div>
  )
}
