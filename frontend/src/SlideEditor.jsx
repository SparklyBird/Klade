import { useEffect, useId, useRef } from 'react'
import SlidePicture from './SlidePicture.jsx'
import SlideVersions from './SlideVersions.jsx'
import SlideWords from './SlideWords.jsx'
import { FontPick, SizePick } from './TextPick.jsx'
import { PARTS, chosenFormat } from './formats.js'
import { contrast } from './theme.js'

const hexOf = (color) => color.replace('#', '').toUpperCase()

function Choice({ label, options, value, onChange }) {
  const id = useId()
  return (
    <div className="seg seg-sm" role="radiogroup" aria-label={label}>
      {options.map(([v, name]) => (
        <label key={v}>
          <input type="radio" name={id} value={v} checked={value === v} onChange={() => onChange(v)} />
          <span>{name}</span>
        </label>
      ))}
    </div>
  )
}

/** Colors of the deck, any other one, or back to the design's own. */
function ColorPick({ label, colors, value, now, onChange }) {
  const custom = useRef(null)
  const latest = useRef(onChange)
  latest.current = onChange
  const current = value ? `#${value}` : now
  useEffect(() => {
    // "change" comes once, when the color window closes. React's onChange would come with every move of the mouse.
    const el = custom.current
    const done = () => latest.current(hexOf(el.value))
    el.addEventListener('change', done)
    return () => el.removeEventListener('change', done)
  }, [current]) // the field is a new one for every color
  const known = colors.some((c) => c.toUpperCase() === current.toUpperCase())
  return (
    <div className="colors" role="group" aria-label={label}>
      {colors.map((c) => (
        <button
          key={c}
          type="button"
          className="color"
          style={{ '--c': c }}
          aria-label={c}
          title={c}
          aria-pressed={c.toUpperCase() === current.toUpperCase()}
          onClick={() => onChange(hexOf(c))}
        />
      ))}
      <label className="color custom" data-on={!known || undefined} style={known ? undefined : { '--c': current }} title="Any color">
        <input ref={custom} type="color" key={current} defaultValue={current.toLowerCase()} aria-label={`${label}: any color`} />
      </label>
      {value && (
        <button type="button" className="link" onClick={() => onChange('')}>
          Undo
        </button>
      )}
    </div>
  )
}

const ALIGN = { l: ['Left', 'M4 6h16M4 12h10M4 18h13'], ctr: ['Center', 'M4 6h16M7 12h10M5.500 18h13'], r: ['Right', 'M4 6h16M10 12h10M7 18h13'] }

/** Format of one kind of text on the slide in view, or on all slides. */
export default function SlideEditor({ view, onView, words, onEdit, job, onTake, onPeek, ready, ...look }) {
  const { number, slide, others, locked, busy, focus } = look
  const tab = words ? view : 'look' // the cover has a look and a title only
  return (
    <aside className="edit" aria-label={`Slide ${number}`}>
      <Choice
        label="What to change"
        value={tab}
        onChange={onView}
        options={[
          ['look', 'Look'],
          ['words', 'Words'],
          ...(!/^\d+$/.test(slide.key) ? [] : [
            ['visual', 'Picture'],
            ['versions', 'Versions'],
          ]),
        ]}
      />
      {tab === 'look' && <Look {...look} />}
      {tab === 'words' && <SlideWords number={number} words={words} others={others} focus={focus} onEdit={onEdit} locked={locked} />}
      {tab === 'visual' && <SlidePicture key={slide.key} job={job} number={number} visual={slide.visual} words={words} onEdit={onEdit} locked={locked || busy} />}
      {tab === 'versions' && <SlideVersions key={slide.key} job={job} number={number} ready={ready} onTake={onTake} onPeek={onPeek} locked={locked || busy} />}
    </aside>
  )
}

function Look({ number, slide, others, parts, part, onPart, scope, onScope, busy, locked, formats, fonts, onFormat, onReset }) {
  const key = scope === 'all' ? 'all' : slide.key
  const { name, limits, start, fill } = PARTS[part]
  const info = slide.parts.find((p) => p.part === part)
  const chosen = chosenFormat(formats, key, part)
  // a color for all slides is left out where it could not be read
  const kept = !busy && !!chosen.color && `#${chosen.color}` !== info.color
  if (kept && scope === 'slide') chosen.color = ''
  const set = (change) => onFormat(key, part, change)
  const color = chosen.color ? `#${chosen.color}` : info.color
  const toggle = (what, label, mark) => {
    const on = chosen[what] ?? info[what]
    return (
      <button type="button" className={`mark ${what}`} aria-pressed={on} aria-label={label} title={label} onClick={() => set({ [what]: !on })}>
        {mark}
      </button>
    )
  }

  const notes = []
  if (scope === 'slide' && others.length > 0) notes.push(`Slide ${others.join(' and ')} belongs to the same topic and changes too.`)
  if (!busy && chosen.size && info.size < chosen.size - 0.4) notes.push(`${chosen.size} points do not fit here. Shown at ${info.size}.`)
  if (!kept && contrast(color, info.paper) < 2.5) notes.push('This color is hard to read on this background.')
  if (kept) notes.push('This slide keeps its own color, because the one for all slides could not be read here.')

  return (
    <div className="edit-look" aria-label={`Format of slide ${number}`} role="group" inert={locked}>
      <Choice
        label="Which slides"
        value={scope}
        onChange={onScope}
        options={[
          ['slide', 'This slide'],
          ['all', 'All slides'],
        ]}
      />
      <Choice label="Which text" value={part} onChange={onPart} options={parts.map((p) => [p, PARTS[p].name])} />

      <div className="edit-row edit-font">
        <FontPick
          label={name}
          own={chosen.font ? '' : info.font}
          ownName="From the design"
          hint="No change"
          value={chosen.font || ''}
          fonts={fonts}
          onChange={(font) => set({ font })}
        />
        <SizePick label={name} own={chosen.size ? null : info.size} start={start} limits={limits} value={chosen.size || null} onChange={(size) => set({ size })} />
      </div>
      <div className="edit-row">
        <div className="marks" role="group" aria-label="Style">
          {toggle('bold', 'Bold', 'B')}
          {toggle('italic', 'Italic', 'I')}
          {toggle('underline', 'Underline', 'U')}
        </div>
        {part !== 'chart' && (
          <div className="marks" role="group" aria-label="Alignment">
            {Object.entries(ALIGN).map(([v, [label, path]]) => (
              <button
                key={v}
                type="button"
                className="mark"
                aria-pressed={(chosen.align || info.align) === v}
                aria-label={label}
                title={label}
                onClick={() => set({ align: v })}
              >
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                  <path d={path} />
                </svg>
              </button>
            ))}
          </div>
        )}
      </div>
      <div>
        <p className="edit-label">{fill ? 'Text color' : 'Color'}</p>
        <ColorPick label="Color" colors={slide.colors} value={chosen.color} now={info.color} onChange={(v) => set({ color: v })} />
      </div>
      {fill && (
        <div>
          <p className="edit-label">{fill}</p>
          <ColorPick label={fill} colors={slide.colors} value={chosen.fill} now={info.fill || info.color} onChange={(v) => set({ fill: v })} />
        </div>
      )}
      {notes.map((n) => (
        <p className="note" key={n}>
          {n}
        </p>
      ))}
      <p className="edit-foot" role="status">
        {busy ? 'Updating the slide' : ''}
      </p>
      {formats[key] && (
        <button type="button" className="link" onClick={() => onReset(key)}>
          {scope === 'all' ? 'Undo changes to all slides' : 'Undo changes to this slide'}
        </button>
      )}
    </div>
  )
}
