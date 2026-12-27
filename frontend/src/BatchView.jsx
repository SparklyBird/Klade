import { useState } from 'react'
import { api } from './api.js'
import { Alert, Check, Page } from './Icons.jsx'
import { many } from './CheckView.jsx'
import { SuitPick } from './LookSheet.jsx'
import { canChooseFolder } from './save.js'

const NAMES = { excel: ['Making Excel workbooks', 'workbook', 'workbooks'], pdf: ['Making PDFs', 'PDF', 'PDFs'], check: ['Checking', 'report checked', 'reports checked'] }

const running = (it) => !it.error && (!it.job || it.job.status === 'queued' || it.job.status === 'running')
const failure = (it) => it.error || (it.job && it.job.status === 'error' ? it.job.error : it.job && it.job.status === 'cancelled' ? 'Stopped' : '')

function result(job) {
  if (job.audit) {
    const wrong = job.audit.findings.filter((f) => f.level === 'wrong').length
    const look = job.audit.findings.length - wrong
    return { tone: wrong ? 'bad' : look ? 'look' : 'good', text: [wrong && many(wrong, 'mistake', 'mistakes'), look && `${look} to look at`].filter(Boolean).join(', ') || 'Nothing found' }
  }
  const { tables, check, kind } = job.suit
  const facts = [tables > 0 && many(tables, 'table', 'tables'), kind === 'pdf' && job.slides > 0 && many(job.slides, 'page', 'pages')].filter(Boolean).join(', ')
  return check ? { tone: 'look', text: `${many(check, 'number does', 'numbers do')} not add up` } : { tone: 'good', text: facts || 'Ready' }
}

/** Several files, one result for each of them. */
export default function BatchView({ door, items, suit, onSuit, looks, example, onExample, busy, onOpen, onStop, onReset }) {
  const [saved, setSaved] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const left = items.filter(running).length
  const done = items.filter((it) => it.job && it.job.status === 'done')
  const [doing, one, more] = NAMES[door]
  const sewn = done.filter((it) => it.job.suit)

  const save = async (work) => {
    setSaving(true)
    setError('')
    setSaved('')
    try {
      setSaved(await work())
    } catch (e) {
      if (e.name !== 'AbortError') setError(e.message)
    } finally {
      setSaving(false)
    }
  }
  const toDocuments = () => save(async () => `Saved in ${(await api.saveAll(done.map((it) => it.job.id))).path}`)
  const toFolder = () =>
    save(async () => {
      const folder = await window.showDirectoryPicker({ id: 'klade-results', mode: 'readwrite', startIn: 'documents' })
      const taken = new Set()
      for (const it of done) {
        const { filename } = it.job.result
        const dot = filename.lastIndexOf('.')
        let name = filename
        for (let n = 2; taken.has(name.toLowerCase()); n++) name = `${filename.slice(0, dot)}-${n}${filename.slice(dot)}`
        taken.add(name.toLowerCase())
        const res = await fetch(api.downloadUrl(it.job.id))
        if (!res.ok) throw new Error(`${name} could not be saved.`)
        const out = await (await folder.getFileHandle(name, { create: true })).createWritable()
        await out.write(await res.blob())
        await out.close()
      }
      return `${many(done.length, 'file', 'files')} saved in ${folder.name}`
    })

  return (
    <section className="batch" aria-label="Results">
      <div className="slim check-top">
        <section className="slim-part" data-role="source" aria-label="Files">
          <Page width={18} height={18} />
          <span className="slim-name">{many(items.length, 'file', 'files')}</span>
          <button type="button" className="link" onClick={onReset}>
            Start over
          </button>
        </section>
        {left > 0 ? (
          <section className="slim-part slim-style batch-run" data-role="style" role="status" aria-live="polite">
            <span>
              {doing}, {items.length - left} of {items.length} done
            </span>
            <div className="bar" aria-hidden="true">
              <span style={{ width: `${Math.max(3, Math.round((100 * items.reduce((n, it) => n + (running(it) ? (it.job && it.job.progress) || 0 : 1), 0)) / items.length))}%` }} />
            </div>
          </section>
        ) : sewn.length > 0 ? (
          <section className="slim-part slim-style slim-suit" data-role="style" aria-label="Look of all files" inert={busy}>
            <SuitPick suit={suit} onSuit={onSuit} looks={looks} example={example} onExample={onExample} same={sewn.every((it) => it.job.suit.same)} book={sewn.some((it) => it.job.suit.book)} job={sewn[0].job} />
          </section>
        ) : (
          <section className="slim-part slim-style check-sum" data-role="result" aria-label="Result">
            <Check width={18} height={18} />
            <b>{many(done.length, one, more)}</b>
          </section>
        )}
        <section className="slim-part slim-result" data-role="result" aria-label="All files">
          <div className="row">
            {left > 0 ? (
              <button type="button" className="btn ghost" onClick={onStop}>
                Stop
              </button>
            ) : (
              <>
                <button type="button" className="btn primary" disabled={!done.length || saving || busy} onClick={toDocuments} title="Into a new folder in Documents, Klade">
                  Save all
                </button>
                {canChooseFolder() && typeof window.showDirectoryPicker === 'function' && (
                  <button type="button" className="btn ghost" disabled={!done.length || saving || busy} onClick={toFolder}>
                    Choose folder
                  </button>
                )}
              </>
            )}
          </div>
        </section>
      </div>
      {(saved || error) && (
        <p className={error ? 'field-err' : 'note saved'} role="status">
          {error || saved}
        </p>
      )}
      <ol className="batch-list">
        {items.map((it, i) => {
          const failed = failure(it)
          const r = !failed && !running(it) ? result(it.job) : null
          return (
            <li key={i} data-tone={failed ? 'bad' : r ? r.tone : undefined}>
              <Page width={20} height={20} />
              <span className="batch-name" translate="no" title={it.name}>
                {it.name}
                {it.job && it.job.result && !failed && <small translate="no">{it.job.result.filename}</small>}
              </span>
              <span className="batch-state">
                {failed ? (
                  <>
                    <Alert width={16} height={16} /> {failed}
                  </>
                ) : r ? (
                  <>
                    {r.tone === 'good' ? <Check width={16} height={16} /> : <Alert width={16} height={16} />} {r.text}
                  </>
                ) : it.job && it.job.status === 'running' ? (
                  it.job.message
                ) : (
                  'Waiting'
                )}
              </span>
              <button type="button" className="btn ghost" disabled={!r} onClick={() => onOpen(i)}>
                Show
              </button>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
