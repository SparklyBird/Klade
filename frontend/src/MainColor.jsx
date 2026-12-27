import { useEffect, useRef } from 'react'
import Popover from './Popover.jsx'

const COLORS = [
  ['#1F5FBF', 'Blue'],
  ['#0E7C86', 'Teal'],
  ['#2E7D32', 'Green'],
  ['#F2B705', 'Yellow'],
  ['#E4572E', 'Orange'],
  ['#C62828', 'Red'],
  ['#C2185B', 'Pink'],
  ['#6A3FB5', 'Violet'],
  ['#455A64', 'Gray'],
]

/** "tide#1F5FBF" is the design Tide with an own main color. */
export const splitDesign = (design = '') => {
  const [name, color] = design.split('#')
  return { name, color: color ? `#${color.toUpperCase()}` : '' }
}
export const joinDesign = (name, color) => `${name}${color ? `#${color.replace('#', '').toUpperCase()}` : ''}`

function Colors({ value, onChange, close }) {
  const custom = useRef(null)
  const latest = useRef(onChange)
  latest.current = onChange
  useEffect(() => {
    // "change" comes once, when the color window closes
    const el = custom.current
    const done = () => latest.current(el.value.toUpperCase())
    el.addEventListener('change', done)
    return () => el.removeEventListener('change', done)
  }, [value])
  const known = !value || COLORS.some(([c]) => c === value)
  const pick = (color) => {
    onChange(color)
    close()
  }
  return (
    <>
      <p className="pop-title">Main color of the design</p>
      <div className="colors main-colors" role="group" aria-label="Main color">
        {COLORS.map(([c, name]) => (
          <button key={c} type="button" className="color" style={{ '--c': c }} aria-label={name} title={name} aria-pressed={value === c} onClick={() => pick(c)} />
        ))}
        <label className="color custom" data-on={!known || undefined} style={known ? undefined : { '--c': value }} title="Any color">
          <input ref={custom} type="color" key={value} defaultValue={(value || '#1F5FBF').toLowerCase()} aria-label="Any color" />
        </label>
      </div>
      <p className="note">The other colors follow, so everything stays readable.</p>
      {value && (
        <button type="button" className="link" onClick={() => pick('')}>
          Colors of the design
        </button>
      )}
    </>
  )
}

/** An own main color for the built-in designs. */
export default function MainColor({ value, onChange, short }) {
  return (
    <Popover
      label={value ? `Main color ${value}` : 'Choose a main color'}
      className={short ? 'main-color' : 'main-color with-name'}
      button={
        <>
          <span className="color-dot" style={value ? { '--c': value } : undefined} />
          {!short && <span>{value ? `Main color ${value}` : 'Own main color'}</span>}
        </>
      }
    >
      {(close) => <Colors value={value} onChange={onChange} close={close} />}
    </Popover>
  )
}
