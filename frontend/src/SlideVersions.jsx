import { useEffect, useState } from 'react'
import { api } from './api.js'

const NONE = { id: '', status: 'working', items: [], message: '', error: '', kinds: [] }

/** Other versions of one slide. Point at one to see it large, click it to take it. */
export default function SlideVersions({ job, number, ready, locked, onTake, onPeek }) {
  const [offer, setOffer] = useState(NONE)
  const [error, setError] = useState('')

  useEffect(() => {
    let live = true
    setOffer(NONE)
    setError('')
    api
      .offer(job.id, number, 'layout')
      .then((o) => live && setOffer(o))
      .catch((e) => {
        if (!live) return
        setError(e.message)
        setOffer({ ...NONE, status: 'ready' })
      })
    return () => {
      live = false
      onPeek('')
    }
  }, [job.id, job.version, number])

  const working = offer.status === 'working'
  useEffect(() => {
    if (!working || !offer.id) return undefined
    const timer = setInterval(() => {
      api
        .offered(job.id)
        .then((o) => o.id === offer.id && setOffer(o))
        .catch(() => {})
    }, 600)
    return () => clearInterval(timer)
  }, [working, offer.id, job.id])

  const words = () =>
    api
      .offer(job.id, number, 'words')
      .then(setOffer)
      .catch((e) => setError(e.message))

  const group = (kind) => offer.items.map((it, i) => ({ ...it, i })).filter((it) => it.kind === kind)
  const list = (items) => (
    <ul>
      {items.map((it) => {
        const url = api.offerUrl(job.id, it.i, it.print)
        return (
          <li key={it.print}>
            <button
              type="button"
              onClick={() => {
                onPeek('')
                onTake(it.i)
              }}
              onPointerEnter={() => onPeek(url)}
              onPointerLeave={() => onPeek('')}
              onFocus={() => onPeek(url)}
              onBlur={() => onPeek('')}
            >
              <img src={url} alt="" />
              <span>{it.label}</span>
            </button>
          </li>
        )
      })}
    </ul>
  )
  const layouts = group('layout')
  const wordings = group('words')
  const asked = offer.kinds.includes('words')

  return (
    <div className="versions" inert={locked}>
      <p className="edit-label">Other arrangements</p>
      {list(layouts)}
      {layouts.length === 0 && !working && !error && <p className="note">There is no other way to arrange this slide.</p>}
      {working && !asked && (
        <p className="note" role="status">
          Drawing versions
        </p>
      )}
      <p className="edit-label">Other words</p>
      {list(wordings)}
      {working && asked && (
        <p className="note" role="status">
          {offer.message || 'Writing'}
        </p>
      )}
      {!asked && (
        <button type="button" className="btn ghost" disabled={!ready || working} onClick={words}>
          Let AI write three versions
        </button>
      )}
      {!asked && <p className="note">{ready ? 'Shorter, simpler and more formal. Numbers stay as they are.' : 'This needs AI. Set it up in the settings.'}</p>}
      {(error || offer.error) && (
        <p className="field-err" role="alert">
          {error || offer.error}
        </p>
      )}
    </div>
  )
}
