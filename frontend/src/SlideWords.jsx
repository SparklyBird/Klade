import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Close } from './Icons.jsx'

/** A text that is saved when the field is left, or with Enter. Escape brings the old one back. */
function Line({ label, value, onSave, focus, big }) {
  const [text, setText] = useState(value)
  const field = useRef(null)
  const dropped = useRef(false)
  useEffect(() => setText(value), [value])
  useEffect(() => {
    if (focus) field.current.focus()
  }, [focus])
  useLayoutEffect(() => {
    const el = field.current
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight + 2}px`
  }, [text])
  const save = () => {
    const now = text.replace(/\s+/g, ' ').trim()
    if (dropped.current || !now || now === value) setText(value)
    else onSave(now)
    dropped.current = false
  }
  return (
    <textarea
      ref={field}
      rows={1}
      className="line"
      data-big={big || undefined}
      maxLength={400}
      aria-label={label}
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={save}
      onKeyDown={(e) => {
        if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
          e.preventDefault()
          field.current.blur()
        } else if (e.key === 'Escape') {
          e.preventDefault()
          e.stopPropagation()
          dropped.current = true
          field.current.blur()
        }
      }}
    />
  )
}

/** The texts of one slide, to be changed by hand. */
export default function SlideWords({ number, words, others, focus, onEdit, locked }) {
  const [adding, setAdding] = useState(false)
  useEffect(() => setAdding(false), [number])
  const cover = words.key === 'cover'
  const { title, lines } = words
  return (
    <div className="words" inert={locked}>
      <p className="edit-label">Title</p>
      <Line big label="Title" value={title} focus={focus === 'title'} onSave={(text) => onEdit({ do: 'text', slide: number, line: 'title', text })} />
      {(lines.length > 0 || !cover) && <p className="edit-label">{cover ? 'Subtitle' : 'Lines'}</p>}
      <ol>
        {lines.map((t, i) => (
          <li key={i}>
            <Line label={`Line ${i + 1}`} value={t} focus={focus === 'text' && i === 0} onSave={(text) => onEdit({ do: 'text', slide: number, line: String(i + 1), text })} />
            {!cover && (lines.length > 1 || words.visual) && (
              <button
                type="button"
                className="icon-btn"
                aria-label={`Remove line ${i + 1}`}
                title="Remove this line"
                onClick={() => onEdit({ do: 'remove', slide: number, lines: [i + 1] })}
              >
                <Close width={14} height={14} />
              </button>
            )}
          </li>
        ))}
        {adding && (
          <li>
            <Line
              label="New line"
              value=""
              focus
              onSave={(text) => {
                setAdding(false)
                onEdit({ do: 'text', slide: number, line: String(lines.length + 1), text })
              }}
            />
          </li>
        )}
      </ol>
      {((!cover && lines.length < 12) || (cover && lines.length === 0)) && !adding && (
        <button type="button" className="link" onClick={() => setAdding(true)}>
          {cover ? 'Add a subtitle' : 'Add a line'}
        </button>
      )}
      {others.length > 0 && <p className="note">These lines continue on slide {others.join(' and ')}.</p>}
    </div>
  )
}
