import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { ChevronDown } from './Icons.jsx'
import { PARTS, chosenFormat } from './formats.js'

const faceOf = (font) => (font ? { fontFamily: `"${font}", var(--font-ui)` } : undefined)

/** A font by name, each name drawn in that font. Type to search, arrows and Enter to choose. */
export function FontPick({ label, own, ownName, hint, value, fonts, onChange, look }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [at, setAt] = useState(0)
  const box = useRef(null)
  const button = useRef(null)
  const list = useRef(null)
  const shown = value || own

  const items = useMemo(() => {
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
    const found = fonts.filter((f) => words.every((w) => f.toLowerCase().includes(w)))
    return words.length ? found : ['', ...found]
  }, [fonts, query])

  useEffect(() => {
    if (!open) return undefined
    const away = (e) => {
      if (!box.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('pointerdown', away)
    return () => document.removeEventListener('pointerdown', away)
  }, [open])

  useEffect(() => {
    if (open) list.current?.children[at]?.scrollIntoView({ block: 'nearest' })
  }, [open, at, items])

  const show = () => {
    setQuery('')
    setAt(value ? Math.max(0, fonts.indexOf(value) + 1) : 0)
    setOpen(true)
  }
  const close = () => {
    setOpen(false)
    button.current?.focus()
  }
  const choose = (font) => {
    close()
    if (font !== value) onChange(font)
  }
  const onKey = (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 8, PageUp: -8 }[e.key]
    if (step) {
      e.preventDefault()
      setAt((n) => Math.min(items.length - 1, Math.max(0, n + step)))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (at < items.length) choose(items[at])
    } else if (e.key === 'Escape') {
      e.preventDefault()
      close()
    } else if (e.key === 'Tab') setOpen(false)
  }

  return (
    <div className="font" ref={box}>
      <button
        type="button"
        ref={button}
        className="font-now"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`${label} font: ${shown || ownName}`}
        onClick={() => (open ? setOpen(false) : show())}
      >
        <span className="font-name" style={{ ...faceOf(shown), ...look }}>
          {shown || ownName}
        </span>
        <ChevronDown width={16} height={16} />
      </button>
      {open && (
        <div className="font-pop">
          <input
            autoFocus
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-controls={`${id}-list`}
            aria-activedescendant={at < items.length ? `${id}-${at}` : undefined}
            aria-label={`Search fonts for ${label.toLowerCase()}`}
            placeholder={fonts.length ? `Search ${fonts.length} fonts` : 'Reading your fonts'}
            spellCheck={false}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setAt(0)
            }}
            onKeyDown={onKey}
          />
          <ul role="listbox" id={`${id}-list`} aria-label={`${label} font`} ref={list}>
            {items.map((f, i) => (
              <li
                key={f}
                id={`${id}-${i}`}
                role="option"
                aria-selected={f === value}
                data-at={i === at || undefined}
                style={faceOf(f || own)}
                onPointerDown={(e) => e.preventDefault()}
                onPointerMove={() => i !== at && setAt(i)}
                onClick={() => choose(f)}
              >
                {f || own || ownName}
                {!f && own && <small>{hint}</small>}
              </li>
            ))}
          </ul>
          {items.length === 0 && <p className="note">No font with this name on your PC.</p>}
        </div>
      )}
    </div>
  )
}

/** A size in points: type it, or go up and down. Empty means the design's own. */
export function SizePick({ label, own, value, start, limits, onChange }) {
  const [least, most] = limits
  const [text, setText] = useState(value ? String(value) : '')
  useEffect(() => setText(value ? String(value) : ''), [value])

  const set = (n) => {
    const size = Math.min(most, Math.max(least, Math.round(n * 2) / 2))
    setText(String(size))
    if (size !== value) onChange(size)
  }
  const commit = () => {
    const n = parseFloat(text.replace(',', '.'))
    if (Number.isFinite(n)) set(n)
    else {
      setText('')
      if (value) onChange(null)
    }
  }
  const now = value || own || start
  return (
    <div className="size">
      <button type="button" aria-label={`Smaller ${label.toLowerCase()}`} disabled={now <= least} onClick={() => set(Math.ceil(now) - 1)}>
        −
      </button>
      <input
        type="text"
        inputMode="decimal"
        maxLength={5}
        aria-label={`${label} size in points`}
        title={`${least} to ${most} points`}
        placeholder={own ? String(own) : 'Auto'}
        data-own={(!value && !!own) || undefined}
        value={text}
        onFocus={(e) => e.target.select()}
        onChange={(e) => setText(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') commit()
          if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
            e.preventDefault()
            set(now + (e.key === 'ArrowUp' ? 1 : -1))
          }
        }}
      />
      <button type="button" aria-label={`Bigger ${label.toLowerCase()}`} disabled={now >= most} onClick={() => set(Math.floor(now) + 1)}>
        +
      </button>
    </div>
  )
}

/** Fonts and sizes of headings and body text on all slides. `base` is what the example or design has itself. */
export default function TextPick({ base, formats, fonts, onFormat, onReset }) {
  const title = chosenFormat(formats, 'all', 'title')
  const text = chosenFormat(formats, 'all', 'text')
  const missing = [...new Set([title.font || base.major, text.font || base.minor])].filter(
    (f) => f && fonts.length > 0 && !fonts.some((x) => x.toLowerCase() === f.toLowerCase()),
  )
  const row = (label, part, chosen, font, size, look) => (
    <div className="text-row" role="group" aria-label={label}>
      <span>{label}</span>
      <FontPick
        label={label}
        own={font}
        ownName={base.unknown || 'Automatic'}
        hint={base.hint}
        value={chosen.font || ''}
        fonts={fonts}
        look={look}
        onChange={(v) => onFormat('all', part, { font: v })}
      />
      <SizePick label={label} own={size} start={PARTS[part].start} limits={PARTS[part].limits} value={chosen.size || null} onChange={(v) => onFormat('all', part, { size: v })} />
    </div>
  )
  return (
    <div className="text-pick">
      {row('Headings', 'title', title, base.major, base.headingSize, {
        fontWeight: (title.bold ?? base.headingBold) ? 700 : 400,
        fontStyle: (title.italic ?? base.headingItalic) ? 'italic' : 'normal',
      })}
      {row('Body text', 'text', text, base.minor, base.bodySize, { fontWeight: text.bold ? 700 : 400, fontStyle: text.italic ? 'italic' : 'normal' })}
      {missing.length > 0 && (
        <p className="note">
          {missing.join(' and ')} {missing.length > 1 ? 'are' : 'is'} not installed on this PC. PowerPoint may show another font.
        </p>
      )}
      {formats.all && (
        <button type="button" className="link" onClick={() => onReset('all')}>
          Undo changes to all slides
        </button>
      )}
    </div>
  )
}
