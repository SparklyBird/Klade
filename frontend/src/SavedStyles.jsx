import { useEffect, useState } from 'react'
import { api } from './api.js'
import { Close, Star } from './Icons.jsx'
import Popover from './Popover.jsx'

/** Looks the user gave a name. kind: slides or sheets. current: what "Save" would keep, {options, file, job}. */
export default function SavedStyles({ kind, current, onUse, short }) {
  const [list, setList] = useState([])
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const load = () =>
    api
      .styles()
      .then((all) => setList(all.filter((s) => s.kind === kind)))
      .catch(() => {})
  useEffect(() => {
    load()
  }, [kind])

  const save = async (e) => {
    e.preventDefault()
    if (!name.trim() || busy) return
    setBusy(true)
    setError('')
    const form = new FormData()
    form.append('name', name.trim())
    form.append('kind', kind)
    form.append('options', JSON.stringify(current.options))
    if (current.job) form.append('job_id', current.job)
    if (current.file && current.file.slice) form.append('style', current.file)
    try {
      await api.keepStyle(form)
      setName('')
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }
  const use = async (s, close) => {
    setError('')
    try {
      const file = s.example ? await api.styleExample(s) : null
      close()
      onUse(s, file)
    } catch (err) {
      setError(err.message)
    }
  }
  return (
    <Popover
      label="Your styles"
      title="Your styles: save this look and use it again"
      className="btn ghost styles-open"
      align="right"
      button={
        <>
          <Star width={16} height={16} />
          {!short && 'Your styles'}
        </>
      }
    >
      {(close) => (
        <div className="styles">
          {list.length > 0 ? (
            <ul>
              {list.map((s) => (
                <li key={s.id}>
                  <button type="button" className="styles-use" onClick={() => use(s, close)}>
                    <span className="styles-colors" aria-hidden="true">
                      {s.colors.map((c, i) => (
                        <i key={i} style={{ background: c }} />
                      ))}
                    </span>
                    <span translate="no">{s.name}</span>
                  </button>
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label={`Remove ${s.name}`}
                    title="Remove"
                    onClick={() => {
                      setList(list.filter((x) => x.id !== s.id))
                      api.forgetStyle(s.id).catch((e) => setError(e.message))
                    }}
                  >
                    <Close width={14} height={14} />
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="note">Nothing saved yet. Give the look you see now a name, then you can use it for the next file.</p>
          )}
          <form onSubmit={save}>
            <input type="text" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} placeholder="Name of this look" aria-label="Name of this look" />
            <button type="submit" className="btn" disabled={!name.trim() || busy}>
              Save
            </button>
          </form>
          {error && (
            <p className="field-err" role="alert">
              {error}
            </p>
          )}
        </div>
      )}
    </Popover>
  )
}
