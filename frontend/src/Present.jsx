import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { ChevronLeft, ChevronRight, Close, Grid, Pointer } from './Icons.jsx'

const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

/** The slides on the whole screen. Works like PowerPoint: arrows, space, a number and Enter, B for black. */
export default function Present({ job, start, onClose }) {
  const count = job.slides
  const [n, setN] = useState(start) // count + 1 = after the last slide
  const [cover, setCover] = useState('') // '' | black | white
  const [grid, setGrid] = useState(false)
  const [laser, setLaser] = useState(false)
  const [bar, setBar] = useState(true)
  const [sharp, setSharp] = useState(false)
  const [time, setTime] = useState(0)
  const [typed, setTyped] = useState('')
  const box = useRef(null)
  const dot = useRef(null)
  const hide = useRef(0)
  const now = useRef(n)
  now.current = n

  const close = useCallback(() => {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {})
    onClose(Math.min(count, now.current))
  }, [onClose, count])

  // whole screen, and the screen stays on
  useEffect(() => {
    let lock = null
    let was = false
    box.current.focus()
    box.current.requestFullscreen?.().catch(() => {})
    navigator.wakeLock?.request('screen').then((l) => (lock = l)).catch(() => {})
    const changed = () => {
      if (document.fullscreenElement) was = true
      else if (was) close()
    }
    document.addEventListener('fullscreenchange', changed)
    return () => {
      document.removeEventListener('fullscreenchange', changed)
      lock?.release().catch(() => {})
    }
  }, [close])

  // the pictures of the window are small, so sharp ones are drawn in the meantime
  useEffect(() => {
    let live = true
    let timer = 0
    const ask = () =>
      api
        .present(job.id)
        .then(({ ready }) => {
          if (!live) return
          if (ready) setSharp(true)
          else timer = setTimeout(ask, 1200)
        })
        .catch(() => {})
    ask()
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [job.id])

  useEffect(() => {
    const timer = setInterval(() => setTime((t) => t + 1), 1000)
    return () => clearInterval(timer)
  }, [])

  const wake = useCallback(() => {
    setBar(true)
    clearTimeout(hide.current)
    hide.current = setTimeout(() => setBar(false), 2200)
  }, [])
  useEffect(() => {
    wake()
    return () => clearTimeout(hide.current)
  }, [wake])

  const go = (to) => {
    setCover('')
    setGrid(false)
    setN(Math.min(count + 1, Math.max(1, to)))
  }

  const onKey = (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return
    const { key } = e
    e.preventDefault()
    e.stopPropagation()
    if (key === 'Escape') {
      if (grid) setGrid(false)
      else close()
      return
    }
    if (/^\d$/.test(key)) {
      setTyped((t) => `${t}${key}`.slice(-3))
      return
    }
    if (key === 'Enter' && typed) {
      setTyped('')
      go(Math.min(count, Number(typed)))
      return
    }
    setTyped('')
    if (cover && !['b', 'B', 'w', 'W'].includes(key)) setCover('')
    else if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter', 'n', 'N'].includes(key)) n > count ? close() : go(n + 1)
    else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace', 'p', 'P'].includes(key)) go(n - 1)
    else if (key === 'Home') go(1)
    else if (key === 'End') go(count)
    else if (key === 'b' || key === 'B' || key === '.') setCover(cover ? '' : 'black')
    else if (key === 'w' || key === 'W') setCover(cover ? '' : 'white')
    else if (key === 'g' || key === 'G') setGrid(!grid)
    else if (key === 'l' || key === 'L') setLaser(!laser)
  }

  const picture = (i) => (sharp ? api.fullUrl(job.id, i, job.version) : api.slideUrl(job.id, i, job.drawn))
  const near = [n, n + 1, n - 1].filter((i) => i >= 1 && i <= count)

  return (
    <div
      ref={box}
      className="present"
      role="dialog"
      aria-modal="true"
      aria-label={`Presentation, slide ${Math.min(n, count)} of ${count}`}
      tabIndex={-1}
      data-bar={bar || undefined}
      data-laser={laser || undefined}
      onKeyDown={onKey}
      onPointerMove={(e) => {
        wake()
        if (dot.current) dot.current.style.transform = `translate(${e.clientX}px, ${e.clientY}px)`
      }}
      onClickCapture={() => box.current.focus()} // a button that is gone afterwards would take the keyboard with it
      onClick={() => {
        if (grid) return
        if (cover) setCover('')
        else if (n > count) close()
        else go(n + 1)
      }}
      onContextMenu={(e) => {
        e.preventDefault()
        if (!grid) go(n - 1)
      }}
    >
      {near.map((i) => (
        <img key={i} src={picture(i)} alt={i === n ? `Slide ${i}` : ''} data-now={i === n || undefined} />
      ))}
      {n > count && <p className="present-end">End of the presentation. Click to close.</p>}
      {cover && <div className="present-cover" style={{ background: cover }} />}
      {typed && <p className="present-typed">Slide {typed}, then Enter</p>}
      {laser && <span ref={dot} className="present-dot" />}

      {grid && (
        <ol className="present-grid" onClick={(e) => e.stopPropagation()}>
          {[...Array(count).keys()].map((i) => (
            <li key={i}>
              <button type="button" aria-label={`Slide ${i + 1}`} data-now={i + 1 === n || undefined} onClick={() => go(i + 1)}>
                <img src={api.slideUrl(job.id, i + 1, job.drawn)} alt="" />
                <span>{i + 1}</span>
              </button>
            </li>
          ))}
        </ol>
      )}

      <div className="present-bar" onClick={(e) => e.stopPropagation()}>
        <button type="button" className="icon-btn" onClick={() => go(n - 1)} disabled={n === 1} aria-label="Previous slide">
          <ChevronLeft />
        </button>
        <span className="present-count">
          {Math.min(n, count)} of {count}
        </span>
        <button type="button" className="icon-btn" onClick={() => go(n + 1)} disabled={n > count} aria-label="Next slide">
          <ChevronRight />
        </button>
        <button type="button" className="icon-btn" aria-pressed={grid} onClick={() => setGrid(!grid)} aria-label="All slides" title="All slides (G)">
          <Grid />
        </button>
        <button type="button" className="icon-btn" aria-pressed={laser} onClick={() => setLaser(!laser)} aria-label="Pointer" title="Pointer (L)">
          <Pointer />
        </button>
        <button type="button" className="present-time" onClick={() => setTime(0)} title="Time since the start. Click to begin at zero.">
          {clock(time)}
        </button>
        <button type="button" className="icon-btn" onClick={close} aria-label="End the presentation" title="End (Esc)">
          <Close />
        </button>
      </div>
    </div>
  )
}
