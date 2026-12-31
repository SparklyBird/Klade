import { useEffect, useId, useRef, useState } from 'react'
import { api } from './api.js'
import { Value } from './CalcView.jsx'
import { PagePanel } from './CheckView.jsx'
import { Choice, NONE, Tick } from './Helpers.jsx'
import { Alert } from './Icons.jsx'

const KINDS = [
  ['copy', 'True copy'],
  ['paid', 'Paid'],
  ['received', 'Received'],
  ['approved', 'Approved'],
  ['booked', 'Entered in the books'],
  ['own', 'My own text'],
]
const COLORS = [
  ['blue', 'Blue', '#1F3FA8'],
  ['red', 'Red', '#B3261E'],
  ['green', 'Green', '#1F7A3D'],
  ['black', 'Black', '#1A1A1A'],
]
const LANGS = [
  ['lv', 'Latviešu'],
  ['en', 'English'],
  ['ru', 'Русский'],
]
const LAID = { stamp: 'Stamp', sign: 'Signature' }

/** On which pages something stands: three usual answers, or numbers */
function Pages({ value, part, send, busy }) {
  const id = useId()
  const usual = ['last', 'first', 'all'].includes(value)
  const [own, setOwn] = useState(!usual)
  return (
    <div className="calc-part">
      <label htmlFor={id}>On which pages</label>
      <div className="stamp-pages">
        <select id={id} value={own ? 'some' : value} disabled={busy} onChange={(e) => (e.target.value === 'some' ? setOwn(true) : (setOwn(false), send({ do: 'pages', field: part, text: e.target.value })))}>
          <option value="last">On the last page</option>
          <option value="first">On the first page</option>
          <option value="all">On all pages</option>
          <option value="some">On some pages</option>
        </select>
        {own && <Value kind="text" value={usual ? '' : value} placeholder="1-3, 5" translate="no" aria-label="Pages" onSave={(text) => text.trim() && send({ do: 'pages', field: part, text })} />}
      </div>
    </div>
  )
}

/** A value between two ends. It is sent when the mouse lets go of it. */
function Slide({ label, value, min, max, step, onSave }) {
  const id = useId()
  const [now, setNow] = useState(null)
  useEffect(() => setNow(null), [value])
  const done = () => now !== null && now !== value && onSave(now)
  return (
    <div className="calc-part">
      <label htmlFor={id}>{label}</label>
      <input id={id} type="range" min={min} max={max} step={step} value={now ?? value} onChange={(e) => setNow(Number(e.target.value))} onPointerUp={done} onKeyUp={done} onBlur={done} />
    </div>
  )
}

/** The stamp and the signature on the page can be pulled somewhere else, also with the arrow keys. */
function Handles({ places, send }) {
  const [pull, setPull] = useState(null) // { what, x, y }: how far, in shares of the page
  const start = useRef(null)
  useEffect(() => setPull(null), [places])
  const to = (p, x, y) => {
    const [w, h] = [p[3] - p[1], p[4] - p[2]]
    const at = (a, size, by) => Math.min(1 - size / 2, Math.max(size / 2, a + size / 2 + by))
    return `${at(p[1], w, x).toFixed(4)};${at(p[2], h, y).toFixed(4)}`
  }
  return places
    .filter(([what]) => LAID[what])
    .map((p) => {
      const moved = pull && pull.what === p[0] ? pull : { x: 0, y: 0 }
      return (
        <button
          key={p[0]}
          type="button"
          className="stamp-handle"
          data-moved={moved.x || moved.y ? true : undefined}
          aria-label={`${LAID[p[0]]}: pull it to another place`}
          title="Pull it to another place"
          style={{ left: `${(p[1] + moved.x) * 100}%`, top: `${(p[2] + moved.y) * 100}%`, width: `${(p[3] - p[1]) * 100}%`, height: `${(p[4] - p[2]) * 100}%` }}
          onPointerDown={(e) => {
            const page = e.currentTarget.parentElement.getBoundingClientRect()
            start.current = { x: e.clientX, y: e.clientY, page }
            e.currentTarget.setPointerCapture(e.pointerId)
          }}
          onPointerMove={(e) => {
            const s = start.current
            if (s) setPull({ what: p[0], x: (e.clientX - s.x) / s.page.width, y: (e.clientY - s.y) / s.page.height })
          }}
          onPointerUp={() => {
            start.current = null
            if (moved.x || moved.y) send({ do: 'move', field: p[0], text: to(p, moved.x, moved.y) })
          }}
          onPointerCancel={() => ((start.current = null), setPull(null))}
          onKeyDown={(e) => {
            const by = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]
            if (!by) return
            e.preventDefault()
            const step = e.shiftKey ? 0.05 : 0.01
            send({ do: 'move', field: p[0], text: to(p, by[0] * step, by[1] * step) })
          }}
        />
      )
    })
}

/** Stamps, a signature, page numbers and a watermark: on the left what, on the right how it looks. */
export default function Stamped({ job, view, send, busy }) {
  const id = useId()
  const file = useRef(null)
  const [wrong, setWrong] = useState('')
  const [reading, setReading] = useState(false)
  const { stamp, sign, water, numbers, who } = view
  const first = useRef(Math.max(1, view.places.findIndex((p) => p.some(([w]) => LAID[w])) + 1))
  const usual = stamp.kind === 'copy' || stamp.kind === 'approved'
  const head = (part, name) => (
    <label className="ledger-tick stamp-head">
      <Tick on={view[part].on} busy={busy} onChange={() => send({ do: 'on', field: part })} />
      <b>{name}</b>
    </label>
  )
  const keep = async (picture) => {
    if (!picture) return
    setWrong('')
    setReading(true)
    try {
      await api.keepSignature(picture)
      send(sign.on ? { do: 'size', field: 'sign', text: String(sign.size) } : { do: 'on', field: 'sign' })
    } catch (e) {
      setWrong(e.message)
    } finally {
      setReading(false)
    }
  }
  const forget = async () => {
    await api.forgetSignature().catch(() => {})
    send(sign.on ? { do: 'on', field: 'sign' } : { do: 'size', field: 'sign', text: String(sign.size) })
  }
  return (
    <div className="calc stamp">
      <div className="calc-side">
        <section className="calc-box">
          {head('stamp', 'Stamp')}
          {stamp.on && (
            <>
              <select className="calc-which" aria-label="Stamp" value={stamp.kind} disabled={busy} onChange={(e) => send({ do: 'kind', field: 'stamp', text: e.target.value })}>
                {KINDS.map(([k, name]) => (
                  <option key={k} value={k}>{name}</option>
                ))}
              </select>
              {stamp.kind !== 'own' && !view.typed && (
                <div className="hours-two">
                  <div className="calc-part" data-both={usual || undefined}>
                    <label htmlFor={`${id}-firm`}>Company</label>
                    <Value id={`${id}-firm`} kind="text" value={view.firm.name} maxLength={70} translate="no" onSave={(text) => send({ do: 'firm', field: 'name', text })} />
                  </div>
                  {usual && (
                    <>
                      <div className="calc-part">
                        <label htmlFor={`${id}-name`}>Name and surname</label>
                        <Value id={`${id}-name`} kind="text" value={who.name} maxLength={80} translate="no" onSave={(text) => send({ do: 'who', field: 'name', text })} />
                      </div>
                      <div className="calc-part">
                        <label htmlFor={`${id}-job`}>Position</label>
                        <Value id={`${id}-job`} kind="text" value={who.job} maxLength={80} translate="no" onSave={(text) => send({ do: 'who', field: 'job', text })} />
                      </div>
                      <div className="calc-part">
                        <label htmlFor={`${id}-city`}>Place</label>
                        <Value id={`${id}-city`} kind="text" value={who.city} maxLength={80} placeholder="Rīgā" translate="no" onSave={(text) => send({ do: 'who', field: 'city', text })} />
                      </div>
                    </>
                  )}
                  <div className="calc-part">
                    <label htmlFor={`${id}-day`}>Date</label>
                    <Value id={`${id}-day`} kind="date" value={view.day} onSave={(text) => send({ do: 'day', text })} />
                  </div>
                </div>
              )}
              <div className="calc-part">
                <label htmlFor={`${id}-text`}>Text of the stamp</label>
                <Words key={`${stamp.kind}-${view.text}`} id={`${id}-text`} value={view.text} onSave={(text) => send({ do: 'text', field: 'stamp', text })} />
              </div>
              <div className="stamp-look">
                <div role="radiogroup" aria-label="Color" className="stamp-colors">
                  {COLORS.map(([k, name, color]) => (
                    <button key={k} type="button" role="radio" aria-checked={stamp.color === k} aria-label={name} title={name} disabled={busy} style={{ background: color }} onClick={() => send({ do: 'color', field: 'stamp', text: k })} />
                  ))}
                </div>
                <label className="ledger-tick">
                  <Tick on={stamp.frame} busy={busy} onChange={() => send({ do: 'frame', field: 'stamp' })} />
                  <span>Frame</span>
                </label>
                {stamp.kind !== 'own' && <Choice name="Language of the stamp" options={LANGS} value={view.lang} disabled={busy} onChange={(text) => send({ do: 'lang', text })} />}
              </div>
              <div className="hours-two">
                <Slide label="Size" value={stamp.size} min={0.6} max={2.4} step={0.1} onSave={(v) => send({ do: 'size', field: 'stamp', text: String(v) })} />
                <Slide label="Slant" value={stamp.turn} min={-30} max={30} step={2} onSave={(v) => send({ do: 'turn', field: 'stamp', text: String(v) })} />
              </div>
              <Pages value={stamp.pages} part="stamp" send={send} busy={busy} />
            </>
          )}
        </section>
        <section className="calc-box">
          {view.signature ? head('sign', 'Signature') : <h2>Signature</h2>}
          {view.signature > 0 && (
            <div className="stamp-ink">
              <img src={api.signatureUrl(view.signature)} alt="Your signature" />
            </div>
          )}
          <input ref={file} className="vh" type="file" tabIndex={-1} aria-hidden="true" accept="image/*" onChange={(e) => (keep(e.target.files[0]), (e.target.value = ''))} />
          <div className="row">
            <button type="button" className={view.signature ? 'link' : 'btn ghost'} disabled={busy || reading} onClick={() => file.current.click()}>
              {view.signature ? 'Another picture' : 'Add a photo of the signature'}
            </button>
            {view.signature > 0 && (
              <button type="button" className="link" disabled={busy} onClick={forget}>
                Delete it
              </button>
            )}
          </div>
          {wrong && <p className="field-err">{wrong}</p>}
          {!view.signature && <p className="note">Sign on white paper and take a photo. Klade keeps only the ink, and only on this computer.</p>}
          {sign.on && (
            <>
              <Slide label="Size" value={sign.size} min={0.5} max={2.5} step={0.1} onSave={(v) => send({ do: 'size', field: 'sign', text: String(v) })} />
              <Pages value={sign.pages} part="sign" send={send} busy={busy} />
              <p className="note">This is a picture. Where the law asks for an electronic signature, sign the finished file with eParaksts.</p>
            </>
          )}
        </section>
        <section className="calc-box">
          {head('numbers', 'Page numbers')}
          {numbers.on && (
            <>
              <Choice name="Style" options={[['1', '1'], ['1/5', '1 / 5'], ['-1-', '- 1 -']]} value={numbers.style} disabled={busy} onChange={(text) => send({ do: 'style', field: 'numbers', text })} />
              <Choice name="Place" options={[['bottom', 'Bottom middle'], ['right', 'Bottom right'], ['top', 'Top right']]} value={numbers.place} disabled={busy} onChange={(text) => send({ do: 'place', field: 'numbers', text })} />
              <div className="calc-part">
                <label htmlFor={`${id}-first`}>First number</label>
                <Value id={`${id}-first`} value={String(numbers.first)} maxLength={4} onSave={(text) => send({ do: 'first', field: 'numbers', text })} />
              </div>
            </>
          )}
        </section>
        <section className="calc-box">
          {head('water', 'Watermark')}
          {water.on && (
            <>
              <div className="calc-part">
                <label htmlFor={`${id}-water`}>Words</label>
                <Value id={`${id}-water`} kind="text" value={water.text} maxLength={40} translate="no" onSave={(text) => send({ do: 'text', field: 'water', text })} />
              </div>
              <Pages value={water.pages} part="water" send={send} busy={busy} />
            </>
          )}
        </section>
      </div>
      <div className="calc-result" aria-busy={busy || undefined}>
        {view.nothing && (
          <p className="notice" data-tone="warn">
            <Alert width={16} height={16} />
            <span>Nothing is on the pages yet. Choose something on the left.</span>
          </p>
        )}
        {view.covers.length > 0 && (
          <p className="notice" data-tone="warn">
            <Alert width={16} height={16} />
            <span>{view.covers.length === 1 ? `The stamp covers something on page ${view.covers[0]}. Pull it to a free place.` : `The stamp covers something on ${view.covers.length} pages. Pull it to a free place, or make it smaller.`}</span>
          </p>
        )}
        <PagePanel whole job={job} found={NONE} first={first.current} over={(page) => <Handles places={view.places[page - 1] || NONE} send={send} />} />
        {view.places.some((p) => p.some(([w]) => LAID[w])) && (
          <p className="note stamp-how">
            <span>Pull the stamp or the signature to where it should stand.</span>{' '}
            {(stamp.at || sign.at) && (
              <button type="button" className="link" disabled={busy} onClick={() => ['stamp', 'sign'].filter((k) => view[k].at).forEach((k) => send({ do: 'move', field: k, text: 'free' }))}>
                Let Klade find a free place
              </button>
            )}
          </p>
        )}
      </div>
    </div>
  )
}

function Words({ value, onSave, id }) {
  const [draft, setDraft] = useState(value)
  return <textarea id={id} rows={Math.min(7, Math.max(2, value.split('\n').length))} value={draft} maxLength={600} translate="no" onChange={(e) => setDraft(e.target.value)} onBlur={() => draft !== value && onSave(draft)} />
}
