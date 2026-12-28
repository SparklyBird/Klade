import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { translated } from './i18n.js'
import SheetChart from './SheetChart.jsx'
import { Alert, ChevronLeft, ChevronRight, Close, Redo, Undo } from './Icons.jsx'

const letter = (c) => (c >= 26 ? String.fromCharCode(64 + Math.floor(c / 26)) : '') + String.fromCharCode(65 + (c % 26))
const PENS = { thin: '1px solid', medium: '2px solid', double: '3px double', dotted: '1px dotted', dashed: '1px dashed' }
const ALIGN = { l: 'left', c: 'center', r: 'right', j: 'justify' }

function Cell({ box, filter, grid, onSheet, room }) {
  const pen = (side) => (side ? `${PENS[side[0]]} #${side[1]}` : undefined)
  if (box.g)
    return (
      <td rowSpan={box.r} colSpan={box.c} className="chart-cell">
        <SheetChart data={box.g} {...room()} />
      </td>
    )
  const hint = [box.n, box.x && translated(`Excel calculates: ${box.x}`)].filter(Boolean).join('\n')
  return (
    <td
      translate="no"
      rowSpan={box.r}
      colSpan={box.c}
      data-note={box.n ? true : undefined}
      data-grid={grid || undefined}
      title={hint || undefined}
      style={{
        background: box.f && `#${box.f}`,
        color: `#${box.i}`,
        fontFamily: box.o ? `"${box.o}", var(--font, sans-serif)` : undefined,
        fontWeight: box.b ? 700 : undefined,
        fontSize: `${(box.s * 1.2).toFixed(1)}px`,
        textAlign: ALIGN[box.a],
        fontStyle: box.e ? 'italic' : undefined,
        textDecoration: box.u ? 'underline' : undefined,
        verticalAlign: box.h ? 'top' : box.v ? 'bottom' : undefined,
        [box.a === 'r' ? 'paddingRight' : 'paddingLeft']: box.d ? `${5 + 9 * box.d}px` : undefined,
        whiteSpace: box.a === 'j' ? 'pre-line' : box.w ? 'pre-wrap' : 'pre',
        borderTop: pen(box.T),
        borderBottom: pen(box.B),
        borderLeft: pen(box.L || box.S),
        borderRight: pen(box.R || box.S),
      }}
    >
      {box.l ? (
        <button type="button" className="link" translate="no" onClick={() => onSheet(box.l)}>
          {box.t}
        </button>
      ) : (
        box.t
      )}
      {filter && <i className="filter-mark" aria-hidden="true" />}
    </td>
  )
}

/** The workbook, near enough to how Excel shows it. */
export function Workbook({ job }) {
  const [sheets, setSheets] = useState(null)
  const [error, setError] = useState('')
  const [name, setName] = useState('')
  const before = useRef(null)
  useEffect(() => {
    let live = true
    api
      .sheets(job.id)
      .then((s) => {
        if (!live) return
        const known = before.current
        const fresh = known && s.find((x) => x.kind === 'added' && !known.includes(`${x.name} ${x.total}`))
        before.current = s.map((x) => `${x.name} ${x.total}`)
        if (fresh) setName(fresh.name) // what was just asked for is what one wants to see
        setSheets(s)
        setError('')
      })
      .catch((e) => live && setError(e.message))
    return () => {
      live = false
    }
  }, [job.id, job.version])
  const last = (job.chat || [])[(job.chat || []).length - 1]
  const there = last && last.status === 'done' && (/^The sheet “(.+)” shows this already$/.exec((last.done || [])[0]) || [])[1]
  useEffect(() => {
    if (there) setName(there)
  }, [there, last && last.id])
  if (error) return <p className="field-err">{error}</p>
  if (!sheets || sheets.length === 0) return null
  const at = Math.max(0, sheets.findIndex((s) => s.name === name))
  const s = sheets[at]
  return (
    <div className="book">
      <div className="book-view" tabIndex={0} aria-label={`Sheet ${s.name}`}>
        <table style={{ fontFamily: `"${s.font}", Carlito, Arial, sans-serif` }}>
          <colgroup>
            <col style={{ width: 38 }} />
            {s.widths.map((w, i) => (
              <col key={i} style={{ width: Math.round(w * 7.7 + 6) }} />
            ))}
          </colgroup>
          <thead>
            <tr>
              <th />
              {s.widths.map((_, i) => (
                <th key={i}>{letter(i)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {s.rows.map((row, r) => (
              <tr key={r} style={{ height: Math.round((s.heights[r] || 15) * 1.24) }}>
                <th>{r + 1}</th>
                {row.map((box, c) => box && <Cell key={c} box={box} onSheet={setName} grid={s.gridlines} room={() => ({ wide: Math.round(s.widths[c] * 7.7 + 6) - 8, high: s.heights.slice(r, r + (box.r || 1)).reduce((a, h) => a + Math.round((h || 15) * 1.24), 0) - 6 })} filter={s.filter && s.filter[0] === r && c >= s.filter[1] && c <= s.filter[3]} />)}
              </tr>
            ))}
          </tbody>
        </table>
        {s.total > s.rows.length && <p className="note">{s.total - s.rows.length} more rows are in the file.</p>}
      </div>
      <div className="book-tabs" role="tablist" aria-label="Sheets">
        {sheets.map((x, i) => (
          <button key={x.name} type="button" role="tab" translate="no" aria-selected={i === at} data-check={(x.kind === 'table' && x.notes > 0) || undefined} data-added={x.kind === 'added' || undefined} onClick={() => setName(x.name)}>
            {x.name}
          </button>
        ))}
      </div>
    </div>
  )
}

function Pages({ job }) {
  const [open, setOpen] = useState(0)
  const box = useRef(null)
  const count = job.slides
  useEffect(() => {
    if (open && !box.current.open) box.current.showModal()
    if (!open && box.current && box.current.open) box.current.close()
  }, [open])
  if (!count) return <p className="note">{job.preview === 'working' ? 'Drawing the pages' : 'The file is ready. Its pages cannot be shown here.'}</p>
  const url = (n) => api.slideUrl(job.id, n, job.drawn)
  const go = (n) => setOpen(Math.min(count, Math.max(1, n)))
  return (
    <>
      <ol className="pages" data-busy={job.preview === 'working' || undefined}>
        {[...Array(count).keys()].map((i) => (
          <li key={i}>
            <button type="button" onClick={() => setOpen(i + 1)} aria-label={`Page ${i + 1}`}>
              <img src={url(i + 1)} alt="" loading="lazy" />
              <span>{i + 1}</span>
            </button>
          </li>
        ))}
      </ol>
      <dialog
        ref={box}
        className="page-view"
        aria-label={`Page ${open} of ${count}`}
        onClose={() => setOpen(0)}
        onClick={(e) => e.target === e.currentTarget && setOpen(0)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowRight' || e.key === 'PageDown') go(open + 1)
          if (e.key === 'ArrowLeft' || e.key === 'PageUp') go(open - 1)
        }}
      >
        {open > 0 && (
          <>
            <img src={url(Math.min(open, count))} alt={`Page ${open}`} />
            <div className="page-bar">
              <button type="button" className="icon-btn" disabled={open === 1} onClick={() => go(open - 1)} aria-label="Previous page">
                <ChevronLeft />
              </button>
              <span>
                {open} of {count}
              </span>
              <button type="button" className="icon-btn" disabled={open === count} onClick={() => go(open + 1)} aria-label="Next page">
                <ChevronRight />
              </button>
              <button type="button" className="icon-btn" onClick={() => setOpen(0)} aria-label="Close">
                <Close />
              </button>
            </div>
          </>
        )}
      </dialog>
    </>
  )
}

export default function SheetPreview({ job, busy, onUndo, onRedo }) {
  const { kind, check, problems = [], sheets } = job.suit
  const notes = (job.warnings || []).filter((w) => !job.scan || !w.startsWith('The text was read'))
  return (
    <section className="preview" aria-label="Preview" data-busy={busy || undefined}>
      <div className="strip-head">
        <p className="note">
          {kind === 'pdf' ? 'Preview. Click a page to see it large.' : sheets > 1 ? 'Preview. Click the sheets below the table.' : 'Preview.'}
        </p>
        <div className="strip-tools">
          <button type="button" className="icon-btn" disabled={!job.undo || busy} onClick={onUndo} aria-label="Undo" title="Undo (Ctrl + Z)">
            <Undo />
          </button>
          <button type="button" className="icon-btn" disabled={!job.redo || busy} onClick={onRedo} aria-label="Redo" title="Redo (Ctrl + Y)">
            <Redo />
          </button>
        </div>
      </div>
      {job.scan && (
        <p className="notice" data-tone="warn">
          <Alert width={16} height={16} />
          <span>{job.warnings.find((w) => w.startsWith('The text was read')) || 'Read from a picture. Compare the numbers with the original.'}</span>
        </p>
      )}
      {notes.length > 0 && (
        <div className="notice" data-tone="warn">
          <Alert width={16} height={16} />
          <div>
            {notes.map((w) => (
              <p key={w}>{w}</p>
            ))}
          </div>
        </div>
      )}
      {check > 0 && (
        <div className="notice" data-tone="warn">
          <Alert width={16} height={16} />
          <div>
            {check === 1 ? 'One total does' : `${check} totals do`} not add up in your document. {kind === 'xlsx' ? 'Marked in red in the file.' : 'The PDF shows the numbers as written, without a mark.'}
            <ul>
              {problems.map((t) => (
                <li key={t} translate="no">{t}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {kind === 'xlsx' ? <Workbook job={job} /> : <Pages job={job} />}
    </section>
  )
}
