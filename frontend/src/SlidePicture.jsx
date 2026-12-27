import { useEffect, useId, useState } from 'react'
import { api } from './api.js'

const FORMS = [
  ['bar', 'Bars'],
  ['line', 'Line'],
  ['pie', 'Pie'],
  ['table', 'Table'],
]

/** A chart or table drawn small, from its numbers. */
function VisualArt({ item }) {
  if (item.kind === 'table') {
    const rows = item.rows.slice(0, 5)
    const wide = 64 / Math.max(...rows.map((r) => r.length))
    return (
      <svg viewBox="0 0 64 36" aria-hidden="true">
        <rect width="64" height="7" fill="var(--role)" opacity=".85" />
        {rows.map((r, y) =>
          r.map((c, x) => <rect key={`${x}-${y}`} x={x * wide + 2} y={y * 7 + 2.6} width={Math.max(2, Math.min(wide - 4, c.length * 1.6))} height="1.8" fill={y ? 'currentColor' : '#fff'} opacity={y ? 0.55 : 0.95} />),
        )}
      </svg>
    )
  }
  const { type, series } = item.chart
  const top = Math.max(1e-9, ...series.flat().map(Math.abs))
  const n = series[0].length
  if (type === 'pie') {
    const sum = series[0].reduce((a, b) => a + b, 0) || 1
    let at = 0
    return (
      <svg viewBox="0 0 64 36" aria-hidden="true">
        <g transform="translate(32 18) rotate(-90)" fill="none" strokeWidth="7">
          {series[0].map((v, i) => {
            const from = at
            at += (v / sum) * 69.12
            return <circle key={i} r="11" stroke="var(--role)" opacity={1 - (0.75 * i) / n} strokeDasharray={`${(v / sum) * 69.12} 69.12`} strokeDashoffset={-from} />
          })}
        </g>
      </svg>
    )
  }
  return (
    <svg viewBox="0 0 64 36" aria-hidden="true">
      {type === 'line'
        ? series.map((s, k) => (
            <polyline key={k} points={s.map((v, i) => `${3 + (i * 58) / Math.max(1, n - 1)},${33 - (28 * Math.abs(v)) / top}`).join(' ')} fill="none" stroke="var(--role)" strokeWidth="1.800" opacity={1 - 0.3 * k} />
          ))
        : series.map((s, k) =>
            s.map((v, i) => {
              const w = 58 / n
              const one = (w * 0.76) / series.length
              const h = (28 * Math.abs(v)) / top
              return <rect key={`${k}-${i}`} x={3 + i * w + k * one} y={33 - h} width={one * 0.92} height={h} fill="var(--role)" opacity={1 - 0.3 * k} />
            }),
          )}
      <path d="M2 33.500h60" stroke="currentColor" strokeWidth=".6" opacity=".5" />
    </svg>
  )
}

/** What stands beside the text: another picture, chart or table with one click. */
export default function SlidePicture({ job, number, visual, words, onEdit, locked }) {
  const name = useId()
  const [items, setItems] = useState(null)
  const [error, setError] = useState('')
  const [taking, setTaking] = useState(false)
  useEffect(() => {
    let live = true
    api
      .visuals(job.id)
      .then((v) => live && setItems(v))
      .catch((e) => live && setError(e.message))
    return () => {
      live = false
    }
  }, [job.id, job.version])

  const at = (visual && visual.at) || 0
  const show = (what) => onEdit({ do: 'show', slide: number, what, at })
  const choose = async () => {
    setError('')
    setTaking(true)
    try {
      const { files, errors } = await api.pickFiles()
      if (errors.length) setError(errors[0])
      const picture = files.find((f) => f.kind === 'image')
      if (picture) onEdit({ do: 'show', slide: number, file: picture.id, at })
      else if (files.length) setError('Choose a picture. Documents and tables go into the chat.')
    } catch (e) {
      setError(e.message)
    } finally {
      setTaking(false)
    }
  }
  const here = (items || []).find((v) => v.on.includes(number))
  const chart = visual && visual.kind !== 'image'

  return (
    <div className="visuals" inert={locked}>
      {chart && (
        <>
          <p className="edit-label">Show it as</p>
          <div className="seg seg-sm" role="radiogroup" aria-label="Form">
            {FORMS.map(([v, label]) => (
              <label key={v}>
                <input type="radio" name={name} checked={(visual.type || visual.kind) === v} onChange={() => show(v)} />
                <span>{label}</span>
              </label>
            ))}
          </div>
        </>
      )}
      <p className="edit-label">{visual ? 'Swap it' : 'Put something beside the text'}</p>
      <div className="visual-actions">
        <button type="button" className="btn ghost" disabled={taking} onClick={choose}>
          Picture from this PC
        </button>
        {visual && words && words.lines.length > 0 && (
          <button type="button" className="btn ghost" onClick={() => show('none')}>
            Remove
          </button>
        )}
      </div>
      {error && (
        <p className="field-err" role="alert">
          {error}
        </p>
      )}
      {items === null && !error && <p className="note">Looking through the report</p>}
      {items && items.length === 0 && <p className="note">The report has no pictures or tables.</p>}
      <ul>
        {(items || []).map((v) => {
          const others = v.on.filter((n) => n !== number)
          return (
            <li key={v.id}>
              <button type="button" aria-pressed={here === v} onClick={() => here !== v && show(v.id)} title={[v.name, v.file, v.page && `Page ${v.page}`].filter(Boolean).join(', ')}>
                {v.kind === 'image' ? <img src={api.visualUrl(job.id, v.id)} alt="" loading="lazy" /> : <VisualArt item={v} />}
                <span>{v.name || 'Without a name'}</span>
                {others.length > 0 && <small>On slide {others.join(', ')}</small>}
              </button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
