import { useEffect, useId, useRef, useState } from 'react'
import { api } from './api.js'
import { Alert, Check, ChevronLeft, ChevronRight, Download, Page, Undo } from './Icons.jsx'
import { OpenResult } from './Sheets.jsx'

const COUNTED = [
  ['totals', 'total', 'totals'],
  ['rows', 'calculated row', 'calculated rows'],
  ['balance', 'balance sheet year', 'balance sheet years'],
  ['same', 'amount in both statements', 'amounts in both statements'],
  ['carried', 'carried over profit', 'carried over profits'],
  ['notes', 'amount against its note', 'amounts against their notes'],
  ['text', 'amount in sentences', 'amounts in sentences'],
  ['dates', 'date', 'dates'],
  ['words', 'word', 'words'],
  ['contents', 'page number in the contents', 'page numbers in the contents'],
]

export const many = (n, one, more) => `${n} ${n === 1 ? one : more}`

/** While it runs, or when it did not work. */
export function RunView({ job, running, failure, onReset, onCancel, onRetry }) {
  const stopped = job && job.status === 'cancelled'
  const failed = stopped || (job && job.status === 'error')
  const other = failed && !stopped && /^(This looks like |Nothing is hidden )/.test(job.error || '') // the same again would end the same way
  return (
    <section className="check-run" role="status" aria-live="polite">
      <p className="run-title">{stopped ? 'Stopped' : failed ? failure : running}</p>
      {stopped ? null : failed ? (
        <p className="notice" data-tone="error">
          <Alert width={16} height={16} />
          <span>{job.error}</span>
        </p>
      ) : (
        <>
          <div className="bar" aria-hidden="true">
            <span style={{ width: `${Math.max(4, Math.round(((job && job.progress) || 0) * 100))}%` }} />
          </div>
          <p className="run-msg">{(job && job.message) || 'Starting'}</p>
        </>
      )}
      <div className="row">
        {failed && !other && (
          <button type="button" className="btn primary" onClick={onRetry}>
            Try again
          </button>
        )}
        <button type="button" className={other ? 'btn primary' : 'btn ghost'} onClick={failed ? onReset : onCancel}>
          {other ? 'Choose another job' : failed ? 'Take another file' : 'Cancel'}
        </button>
      </div>
    </section>
  )
}

/** On a high screen the whole page is readable, on a small one it is shown as wide as there is room. */
function wholePage() {
  try {
    const kept = localStorage.getItem('klade.page')
    if (kept) return kept === 'fit'
  } catch {
    /* then the screen decides */
  }
  return window.innerHeight >= 900
}

/** The page a finding is on, with a mark at the place. count: all pages, when only the first ones are drawn already. */
export function PagePanel({ job, found, now, onPick, count }) {
  const [wanted, setPage] = useState(1)
  const pages = count || job.slides
  const page = Math.max(1, Math.min(wanted, pages || 1))
  const mark = useRef(null)
  const [fit, setFit] = useState(wholePage)
  const zoom = () => {
    setFit(!fit)
    try {
      localStorage.setItem('klade.page', fit ? 'wide' : 'fit')
    } catch {
      /* it is used until the window is closed */
    }
  }
  useEffect(() => {
    if (now && now.page) setPage(now.page)
  }, [now])
  const show = () => {
    const box = mark.current && mark.current.parentElement.parentElement
    if (box) box.scrollTo({ top: mark.current.offsetTop - box.clientHeight / 2, behavior: 'smooth' })
  }
  useEffect(show, [now, page, job.slides, fit])
  if (!job.slides) return job.preview === 'working' ? <p className="note">Drawing the pages</p> : null
  return (
    <div className="check-page" data-fit={fit || undefined}>
      <div className="check-scroll">
        <div className="check-sheet">
          <img src={api.slideUrl(job.id, page, job.drawn)} alt={`Page ${page}`} onLoad={show} />
          {found
            .filter((f) => f.page === page && f.box)
            .map((f, i) => (
              <button
                key={i}
                type="button"
                ref={f === now ? mark : null}
                className="check-mark"
                data-level={f.level}
                data-on={f === now || undefined}
                translate={f.own ? 'no' : undefined}
                title={f.title}
                aria-label={f.title}
                onClick={() => onPick(found.indexOf(f))}
                style={{ left: `${f.box[0]}%`, top: `${f.box[1]}%`, width: `${f.box[2]}%`, height: `${f.box[3]}%` }}
              />
            ))}
        </div>
      </div>
      <div className="page-bar">
        <button type="button" className="icon-btn" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page">
          <ChevronLeft />
        </button>
        <span>
          {page} of {pages}
        </span>
        <button type="button" className="icon-btn" disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label="Next page">
          <ChevronRight />
        </button>
        <button type="button" className="link check-zoom" onClick={zoom}>
          {fit ? 'Larger' : 'Whole page'}
        </button>
      </div>
    </div>
  )
}

/** The places of a finding that can be corrected in the Word file, with what stands there now. */
function FixForm({ finding, busy, onFix }) {
  const { spots, sure } = finding
  const id = useId()
  const [texts, setTexts] = useState(() => spots.map((s) => s.text))
  const changes = spots.map((s, i) => ({ src: s.src, text: texts[i] })).filter((c, i) => c.text.trim() !== spots[i].text)
  const set = (i, text) => setTexts(texts.map((t, k) => (k === i ? text : t)))
  return (
    <form
      className="fix"
      onSubmit={(e) => {
        e.preventDefault()
        if (changes.length && !busy) onFix(changes)
      }}
    >
      {sure && <p>The same total stands in another table, so probably one of the rows is wrong.</p>}
      {spots.map((s, i) => {
        const long = s.text.length > 48
        const Field = long ? 'textarea' : 'input'
        return (
          <div key={s.src} className="fix-spot" data-long={long || undefined}>
            <label htmlFor={`${id}-${i}`} translate={s.label ? 'no' : undefined}>
              {s.label || 'Sentence'}
            </label>
            <Field id={`${id}-${i}`} value={texts[i]} rows={long ? Math.min(6, Math.ceil(s.text.length / 60)) : undefined} onChange={(e) => set(i, e.target.value)} spellCheck={false} data-changed={texts[i].trim() !== s.text || undefined} />
            {s.suggest && texts[i] !== s.suggest && (
              <button type="button" className="fix-idea" onClick={() => set(i, s.suggest)} title={s.suggest}>
                {long ? 'Use the proposal' : `Use ${s.suggest}`}
              </button>
            )}
            {s.suggest && texts[i] !== s.suggest && long && <small translate="no">{s.suggest}</small>}
          </div>
        )
      })}
      <div className="row">
        <button type="submit" className="btn primary" disabled={!changes.length || busy}>
          {busy ? 'Checking again' : 'Correct in the Word file'}
        </button>
      </div>
      <small>Klade cannot know which number is right. Your own file stays as it is, the correction goes into a copy.</small>
    </form>
  )
}

/** The list of findings. One of them is chosen. onFix: for Word files, whose numbers can be corrected here. */
export function Findings({ found, at, onPick, busy, onFix, onOkay }) {
  return (
    <ol>
      {found.map((f, i) => (
        <li key={i}>
          <button type="button" data-level={f.level} aria-pressed={i === at} onClick={() => onPick(i)}>
            <b>{f.title}</b>
            <span>{f.detail}</span>
            {f.quote && <q translate="no">{f.quote}</q>}
            <small>{[f.place, f.page && `page ${f.page}`].filter(Boolean).join(', ')}</small>
          </button>
          {i === at && onFix && f.spots && f.spots.length > 0 && <FixForm key={`${f.title}${f.detail}`} finding={f} busy={busy} onFix={onFix} />}
          {i === at && onOkay && (
            <button type="button" className="link check-okay" disabled={busy} onClick={() => onOkay(f.key)}>
              This is right, leave it out
            </button>
          )}
        </li>
      ))}
    </ol>
  )
}

/** What a check found: the list on the left, the page with the place on the right. */
export default function CheckView({ job, onJob, onReset, onCancel, onRetry }) {
  const [at, setAt] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const audit = job && job.status === 'done' ? job.audit : null
  const found = audit ? audit.findings : []
  const fixes = (audit && audit.fixes) || []
  const now = found[at]
  useEffect(() => setAt(0), [job && job.id])
  const correct = async (send) => {
    setBusy(true)
    setError('')
    try {
      const view = await send()
      onJob(view)
      setAt((i) => Math.max(0, Math.min(i, view.audit.findings.length - 1)))
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!audit) return <RunView job={job} running="Checking" failure="The check did not work" onReset={onReset} onCancel={onCancel} onRetry={onRetry} />

  const wrong = found.filter((f) => f.level === 'wrong').length
  const look = found.length - wrong
  const summary = found.length === 0 ? 'Nothing found' : [wrong && many(wrong, 'mistake', 'mistakes'), look && `${look} to look at`].filter(Boolean).join(', ')
  const counted = COUNTED.filter(([k]) => audit.counts[k]).map(([k, one, more]) => many(audit.counts[k], one, more))
  return (
    <>
      <div className="slim check-top">
        <section className="slim-part" data-role="source" aria-label="Report">
          <Page width={18} height={18} />
          <span className="slim-name" translate={job.source ? 'no' : undefined} title={job.source}>
            {job.source || 'Report'}
          </span>
          <button type="button" className="link" onClick={onReset}>
            Start over
          </button>
        </section>
        <section className="slim-part slim-style check-sum" data-role={found.length ? 'warn' : 'result'} aria-label="Result of the check">
          {found.length ? <Alert width={18} height={18} /> : <Check width={18} height={18} />}
          <b>{summary}</b>
        </section>
        <section className="slim-part slim-result" data-role="result" aria-label="File">
          <OpenResult key={`${job.id}-${job.version}`} job={job} short />
        </section>
      </div>
      <p className="note check-file">
        {fixes.length ? 'The file is a copy of your Word document with your corrections. Your own file is not changed.' : audit.comments ? 'The file is your Word document with a comment at every place. Nothing else in it is changed.' : found.length ? 'The file is a list of these places in Word.' : 'The file says what was checked.'}
      </p>
      <div className="check" data-pages={job.slides > 0 || job.preview === 'working' || undefined}>
        <div className="check-list">
          {fixes.length > 0 && (
            <section className="fixes" aria-label="Your corrections">
              <h3>
                Corrected: {fixes.length}
                <button type="button" className="btn ghost" disabled={busy} onClick={() => correct(() => api.unfix(job.id))}>
                  <Undo width={16} height={16} /> Undo
                </button>
                <a className="btn ghost" href={api.downloadUrl(job.id, 'comments')} download>
                  <Download width={16} height={16} /> With comments
                </a>
              </h3>
              <ul>
                {fixes.map((x, i) => (
                  <li key={i}>
                    {x.label && <small translate="no">{x.label}</small>}
                    <del translate="no">{x.before}</del> <ins translate="no">{x.after}</ins>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {error && (
            <p className="field-err" role="alert">
              {error}
            </p>
          )}
          {found.length === 0 && <p className="check-none">{fixes.length ? 'Nothing is left to correct.' : audit.okay && audit.okay.length ? 'Nothing else was found.' : 'All numbers that could be compared agree with each other.'}</p>}
          <Findings found={found} at={at} onPick={setAt} busy={busy} onFix={(changes) => correct(() => api.fix(job.id, changes))} onOkay={(key) => correct(() => api.okay(job.id, key))} />
          {audit.okay && audit.okay.length > 0 && (
            <details className="helper-left check-fine">
              <summary>{`Left out as right: ${audit.okay.length}`}</summary>
              <ul>
                {audit.okay.map((f) => (
                  <li key={f.key}>
                    <b>{f.title}</b>
                    <span>{f.detail}</span>
                    <button type="button" className="link" disabled={busy} onClick={() => correct(() => api.okay(job.id, f.key, true))}>
                      Show it again
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          )}
          <div className="check-done">
            <h3>What was checked</h3>
            <p>{counted.length ? `${counted.join(', ')}.` : 'There are no totals, balance sheets or amounts to compare in this file.'}</p>
            <p>Klade compares numbers with each other. It cannot know whether a number is true, and it does not read for grammar.</p>
          </div>
          {job.warnings && job.warnings.length > 0 && (
            <div className="notice" data-tone="warn">
              <Alert width={16} height={16} />
              <span>{job.warnings.join(' ')}</span>
            </div>
          )}
        </div>
        <PagePanel job={job} found={found} now={now} onPick={setAt} />
      </div>
    </>
  )
}
