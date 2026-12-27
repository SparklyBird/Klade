import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Alert } from './Icons.jsx'

/** A scan came in, but the language files of the text recognition are not there yet. */
export default function OcrNeed({ onReady, onBack }) {
  const [state, setState] = useState({ megabytes: 36, working: false, share: 0, error: '' })
  const ready = useRef(onReady)
  ready.current = onReady
  const take = (s) => {
    setState(s)
    if (s.ready) ready.current()
  }
  useEffect(() => {
    api.ocr().then(setState).catch(() => {})
  }, [])
  useEffect(() => {
    if (!state.working) return undefined
    const timer = setInterval(() => api.ocr().then(take).catch(() => {}), 500)
    return () => clearInterval(timer)
  }, [state.working])
  const start = () =>
    api
      .getOcr()
      .then(take)
      .catch((e) => setState((s) => ({ ...s, error: e.message })))
  return (
    <section className="check-run ocr" aria-live="polite">
      <h1>This is a scan or a photo</h1>
      <p>
        Klade can read the text in it. For that it needs its language files for Latvian, English and Russian: {state.megabytes} MB, downloaded once. Your files stay on this computer.
      </p>
      {state.working && (
        <>
          <div className="bar" aria-hidden="true">
            <span style={{ width: `${Math.max(3, Math.round(state.share * 100))}%` }} />
          </div>
          <p className="run-msg">Downloading, {Math.round(state.share * 100)}%</p>
        </>
      )}
      {state.error && (
        <p className="notice" data-tone="error" role="alert">
          <Alert width={16} height={16} />
          <span>{state.error}</span>
        </p>
      )}
      <div className="row">
        <button type="button" className="btn primary" disabled={state.working} onClick={start}>
          {state.error ? 'Try again' : 'Download and read'}
        </button>
        <button type="button" className="btn ghost" onClick={onBack}>
          Take another file
        </button>
      </div>
    </section>
  )
}
