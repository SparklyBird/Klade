import { useEffect, useId, useRef, useState } from 'react'
import { api } from './api.js'
import { date } from './Helpers.jsx'
import { Alert, Glass } from './Icons.jsx'

const KEY = 'klade.folders'
const KINDS = { pdf: 'PDF', word: 'Word', excel: 'Excel', slides: 'PowerPoint', mail: 'E-mail', picture: 'Pictures', text: 'Text' }

export function lastFolders() {
  try {
    const kept = JSON.parse(localStorage.getItem(KEY) || '[]')
    return Array.isArray(kept) ? kept.filter((x) => typeof x === 'string').slice(0, 5) : []
  } catch {
    return []
  }
}
const remember = (folder) => {
  try {
    localStorage.setItem(KEY, JSON.stringify([folder, ...lastFolders().filter((x) => x !== folder)].slice(0, 5)))
  } catch {
    /* next time it has to be chosen again */
  }
}

/** Before it starts: in which folder, and for what. */
export function FolderForm({ opts, set, onGo }) {
  const id = useId()
  const [wrong, setWrong] = useState('')
  const [open, setOpen] = useState(false)
  const known = lastFolders().filter((x) => x !== opts.folder)
  useEffect(() => {
    if (!opts.folder && known.length) set({ folder: known[0] })
  }, [])
  const choose = async () => {
    setWrong('')
    setOpen(true)
    try {
      const { path } = await api.pickFolder()
      if (path) set({ folder: path })
    } catch (e) {
      setWrong(e.message)
    } finally {
      setOpen(false)
    }
  }
  const enter = (e) => e.key === 'Enter' && onGo()
  return (
    <div className="find-form">
      <div className="field">
        <label className="label" htmlFor={`${id}-folder`}>In which folder?</label>
        <div className="find-folder">
          <input id={`${id}-folder`} value={opts.folder || ''} maxLength={900} translate="no" spellCheck={false} autoFocus placeholder="C:\Users\Anna\Documents" onChange={(e) => set({ folder: e.target.value })} onKeyDown={enter} />
          <button type="button" className="btn ghost" disabled={open} onClick={choose}>
            {open ? 'A window is open' : 'Choose a folder'}
          </button>
        </div>
        {known.length > 0 && (
          <div className="find-known">
            {known.slice(0, 3).map((x) => (
              <button key={x} type="button" className="link" translate="no" title={x} onClick={() => set({ folder: x })}>
                {x.split(/[\\/]/).filter(Boolean).pop() || x}
              </button>
            ))}
          </div>
        )}
        {wrong && <p className="field-err">{wrong}</p>}
      </div>
      <label className="field">
        <span className="label">What are you looking for?</span>
        <input value={opts.request} maxLength={300} onChange={(e) => set({ request: e.target.value })} onKeyDown={enter} placeholder="A name, an amount, a date, some words" />
      </label>
      <label className="ledger-tick">
        <input type="checkbox" checked={opts.scans !== false} onChange={(e) => set({ scans: e.target.checked })} />
        <span>Read scans and photos too. The first time that takes longer.</span>
      </label>
    </div>
  )
}

/** A line of a file with the words that were looked for */
function Marked({ text, marks }) {
  const out = []
  let at = 0
  marks.forEach(([a, b], i) => {
    out.push(text.slice(at, a), <mark key={i} translate="no">{text.slice(a, b)}</mark>)
    at = b
  })
  return (
    <span translate="no">
      {out}
      {text.slice(at)}
    </span>
  )
}

/** Pictures nobody has read yet: because it was not wanted, or because the text recognition is not on this computer. */
function Scans({ n, send, busy }) {
  const [ocr, setOcr] = useState(null)
  const go = useRef(null)
  go.current = (s) => {
    setOcr(s)
    if (s.ready && ocr && ocr.working) send({ do: 'scans' })
  }
  useEffect(() => {
    api.ocr().then(setOcr).catch(() => {})
  }, [])
  useEffect(() => {
    if (!ocr || !ocr.working) return undefined
    const timer = setInterval(() => api.ocr().then((s) => go.current(s)).catch(() => {}), 500)
    return () => clearInterval(timer)
  }, [ocr && ocr.working])
  if (!ocr) return null
  const start = () => (ocr.ready ? send({ do: 'scans' }) : api.getOcr().then((s) => go.current({ ...s, working: s.working || s.ready })).catch((e) => setOcr({ ...ocr, error: e.message })))
  return (
    <div className="notice find-scans" data-tone="warn">
      <Alert width={16} height={16} />
      <div>
        <span>{n === 1 ? '1 scan was not read. Only its name can be found.' : `${n} scans were not read. Only their names can be found.`}</span>{' '}
        {ocr.working ? (
          <span role="status">Downloading, {Math.round((ocr.share || 0) * 100)}%</span>
        ) : (
          <button type="button" className="link" disabled={busy} onClick={start}>
            {ocr.ready ? 'Read them too' : `Get the text recognition (${ocr.megabytes} MB, once) and read them`}
          </button>
        )}
        {ocr.error && <p>{ocr.error}</p>}
      </div>
    </div>
  )
}

/** What was found: the file, the place in it, and the line. */
export default function Found({ job, view, send, busy }) {
  const id = useId()
  const [words, setWords] = useState(view.query)
  const [kind, setKind] = useState('')
  const [newest, setNewest] = useState(false)
  const [wrong, setWrong] = useState('')
  const [gone, setGone] = useState(false)
  useEffect(() => setWords(view.query), [view.query])
  useEffect(() => remember(view.folder), [view.folder])
  useEffect(() => setKind(''), [view.query])
  const { report } = view
  const kinds = [...new Set(view.hits.map((h) => h.kind))]
  const list = view.hits.map((h, n) => ({ ...h, n })).filter((h) => !kind || h.kind === kind)
  if (newest) list.sort((a, b) => b.day.localeCompare(a.day))
  const open = (n, folder) => {
    setWrong('')
    api.openFound(job.id, n, folder).catch((e) => setWrong(e.message))
  }
  const left = [
    report.old > 0 && (report.old === 1 ? '1 file of an old Office (.doc, .xls) was not read. Save it in the new format.' : `${report.old} files of an old Office (.doc, .xls) were not read. Save them in the new format.`),
    report.cloud > 0 && (report.cloud === 1 ? '1 file is only in the cloud and was not read.' : `${report.cloud} files are only in the cloud and were not read.`),
    report.wrong > 0 && (report.wrong === 1 ? '1 file could not be opened. Only its name can be found.' : `${report.wrong} files could not be opened. Only their names can be found.`),
    report.large > 0 && (report.large === 1 ? '1 file is too large and was not read.' : `${report.large} files are too large and were not read.`),
    report.more > 0 && `The folder is very large. ${report.more} files were left out, choose a smaller folder for them.`,
  ].filter(Boolean)
  const search = () => words.trim() !== view.query && send({ do: 'find', text: words })
  return (
    <div className="find">
      <form
        className="find-bar"
        role="search"
        onSubmit={(e) => {
          e.preventDefault()
          search()
        }}
      >
        <Glass width={18} height={18} />
        <input value={words} maxLength={300} aria-label="What are you looking for?" placeholder="A name, an amount, a date, some words" autoFocus onChange={(e) => setWords(e.target.value)} />
        <button type="submit" className="btn primary" disabled={busy || words.trim() === view.query}>
          Search
        </button>
      </form>
      <div className="find-tools">
        <span>
          {report.files === 1 ? '1 file in' : `${report.files} files in`} <b translate="no" title={view.folder}>{view.folder.split(/[\\/]/).filter(Boolean).pop() || view.folder}</b>
        </span>
        <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'again' })}>
          Read the folder again
        </button>
        {view.query && !view.also.length && (
          <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'wider' })} title="The AI adds words that mean the same, in Latvian, English and Russian. It sees only your words, not your files.">
            Search for similar words too
          </button>
        )}
        {view.also.length > 0 && (
          <span>
            <span>Also: </span>
            <b translate="no">{view.also.join(', ')}</b>{' '}
            <button type="button" className="link" disabled={busy} onClick={() => send({ do: 'exact' })}>
              Only my words
            </button>
          </span>
        )}
        {gone ? (
          <span>Forgotten</span>
        ) : (
          <button type="button" className="link" onClick={() => api.forgetFound().then(() => setGone(true), (e) => setWrong(e.message))} title="What Klade has read in all folders is deleted from this computer. Your files stay.">
            Forget what was read
          </button>
        )}
      </div>
      {view.helping && view.helping.status === 'working' && (
        <div role="status">
          <p className="run-msg note">{view.helping.message}</p>
          <span className="ledger-bar">
            <span style={{ width: `${Math.max(3, Math.round(100 * (view.helping.share || 0)))}%` }} />
          </span>
        </div>
      )}
      {wrong && (
        <p className="notice" data-tone="error" role="alert">
          <Alert width={16} height={16} />
          <span>{wrong}</span>
        </p>
      )}
      {report.scans > 0 && <Scans n={report.scans} send={send} busy={busy} />}
      {left.length > 0 && (
        <details className="find-left">
          <summary>{left.length === 1 ? '1 note about this folder' : `${left.length} notes about this folder`}</summary>
          <ul>
            {left.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </details>
      )}
      {!view.query ? (
        <p className="find-none">Everything is read. Type what you are looking for.</p>
      ) : view.count === 0 ? (
        <div className="find-none">
          <p>
            <span>Nothing found for </span>
            <b translate="no">{view.query}</b>
          </p>
          <p className="note">All words have to be in one file. Try fewer words, or only a part of the name.</p>
        </div>
      ) : (
        <>
          {(kinds.length > 1 || list.length > 1) && (
            <div className="find-sort">
              {kinds.length > 1 && (
                <select aria-label="Kind of file" value={kind} onChange={(e) => setKind(e.target.value)}>
                  <option value="">All files</option>
                  {kinds.map((k) => (
                    <option key={k} value={k}>{KINDS[k]}</option>
                  ))}
                </select>
              )}
              <select aria-label="Order" value={newest ? 'new' : 'best'} onChange={(e) => setNewest(e.target.value === 'new')}>
                <option value="best">Best first</option>
                <option value="new">Newest first</option>
              </select>
              {view.count > view.hits.length && <span className="note">{`The first ${view.hits.length} are shown.`}</span>}
            </div>
          )}
          <ol className="find-hits" aria-labelledby={`${id}-h`}>
            {list.map((h) => (
              <li key={h.path} data-kind={h.kind}>
                <div>
                  <button type="button" className="find-name" translate="no" title={h.path} onClick={() => open(h.n, false)}>
                    {h.name}
                  </button>
                  <span className="find-about">
                    <i>{KINDS[h.kind]}</i>
                    {h.folder && <span translate="no">{h.folder}</span>}
                    <span translate="no">{date(h.day)}</span>
                    <button type="button" className="link" onClick={() => open(h.n, true)}>
                      Show in folder
                    </button>
                  </span>
                </div>
                {h.places.length > 0 ? (
                  <ul>
                    {h.places.map((p, i) => (
                      <li key={i}>
                        {p.at && <small translate="no">{p.at}</small>}
                        <Marked {...p} />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="note">Its name fits.</p>
                )}
                {h.count > h.places.length && <p className="note">{h.count - h.places.length === 1 ? 'and 1 more place' : `and ${h.count - h.places.length} more places`}</p>}
              </li>
            ))}
          </ol>
        </>
      )}
    </div>
  )
}
