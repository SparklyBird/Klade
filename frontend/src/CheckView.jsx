import { useEffect, useId, useRef, useState } from 'react'
import { api } from './api.js'
import { AskAgain, CHECK_ALL, CheckChoices } from './Asked.jsx'
import { language } from './i18n.js'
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
  ['drawn', 'note against the drawing', 'notes against the drawing'],
  ['ways', 'sentence about a rise or a fall', 'sentences about a rise or a fall'],
  ['dates', 'date', 'dates'],
  ['words', 'word', 'words'],
  ['contents', 'page number in the contents', 'page numbers in the contents'],
  ['last', 'amount of last year against last year’s report', 'amounts of last year against last year’s report'],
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
          {job && job.slow && (
            <p className="notice" data-tone="warn">
              <Alert width={16} height={16} />
              <span>{job.slow}</span>
            </p>
          )}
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
export function PagePanel({ job, found, now, onPick, count, heads, over, first = 1, whole }) {
  const [wanted, setPage] = useState(first)
  const pages = count || job.slides
  const page = Math.max(1, Math.min(wanted, pages || 1))
  const mark = useRef(null)
  const [fit, setFit] = useState(whole || wholePage)
  const zoom = () => {
    setFit(!fit)
    try {
      localStorage.setItem('klade.page', fit ? 'wide' : 'fit')
    } catch {
      /* it is used until the window is closed */
    }
  }
  const spot = now ? JSON.stringify([now.key, now.title, now.quote, now.page, now.box]) : '' // a new answer of the server is not a new place
  useEffect(() => {
    if (now && now.page) setPage(now.page)
  }, [spot])
  const show = () => {
    const box = mark.current && mark.current.parentElement.parentElement
    if (box) box.scrollTo({ top: mark.current.offsetTop - box.clientHeight / 2, behavior: 'smooth' })
  }
  useEffect(show, [spot, page, job.slides, fit])
  if (!job.slides) return job.preview === 'working' ? <p className="note">Drawing the pages</p> : null
  return (
    <div className="check-page" data-fit={fit || undefined}>
      <div className="check-scroll">
        <div className="check-sheet">
          {heads}
          <img src={api.slideUrl(job.id, page, job.drawn)} alt={`Page ${page}`} onLoad={show} />
          {over && over(page)}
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
        const long = s.text.length > 48 || !s.label // a sentence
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
      <small>{finding.pair ? 'Klade cannot know which of the two is right. Your own file stays as it is, the correction goes into a copy.' : 'Klade cannot know which number is right. Your own file stays as it is, the correction goes into a copy.'}</small>
    </form>
  )
}

const standing = (f) => <small>{[f.place, f.page && `page ${f.page}`].filter(Boolean).join(', ')}</small>

/** Two places that may contradict each other, side by side. Each of them can be looked up on its page. The second one can be a drawing. */
function Pair({ f, on, second, onPick }) {
  return (
    <div className="clash" data-level={f.level}>
      <b>{f.title}</b>
      {f.level !== 'maybe' ? <span>{f.detail}</span> : f.why && <span translate="no">{f.why}</span>}
      <div>
        {[f, f.pair].map((p, k) => (
          <button key={k} type="button" data-level={f.level} aria-pressed={on && second === (k === 1)} onClick={() => onPick(k === 1)}>
            <q translate="no">{p.quote}</q>
            {standing(p)}
          </button>
        ))}
      </div>
    </div>
  )
}

/** The list of findings. One of them is chosen. onFix: for Word files, whose numbers can be corrected here. from: how many findings stand
    above this list. second: of a pair the other place is chosen. */
export function Findings({ found, at, onPick, busy, onFix, onOkay, from = 0, second = false }) {
  return (
    <ol>
      {found.map((f, k) => [f, k + from]).map(([f, i]) => (
        <li key={i}>
          {f.pair ? (
            <Pair f={f} on={i === at} second={second} onPick={(two) => onPick(i, two)} />
          ) : (
            <button type="button" data-level={f.level} aria-pressed={i === at} onClick={() => onPick(i)}>
              <b>{f.title}</b>
              <span>{f.detail}</span>
              {f.quote && <q translate="no">{f.quote}</q>}
              {standing(f)}
            </button>
          )}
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

/** The AI reads what the text says. Only when somebody asks for it: it takes a while, and with an API key the text leaves the computer. */
function Closer({ job, audit, ready, cloud, busy, onOpenSettings, onRead, onStop }) {
  const { helping } = audit
  const working = !!helping && helping.status === 'working'
  const n = audit.findings.filter((f) => f.level === 'maybe').length
  if (working)
    return (
      <section className="closer" aria-label="Contradictions in the text" aria-live="polite">
        <h3>{helping.message}</h3>
        <div className="bar" aria-hidden="true">
          <span style={{ width: `${Math.max(3, Math.round(100 * (helping.share || 0)))}%` }} />
        </div>
        <button type="button" className="btn ghost" onClick={onStop}>
          Stop
        </button>
      </section>
    )
  return (
    <section className="closer" aria-label="Contradictions in the text">
      <h3>{!audit.read ? (audit.plan ? 'Do the other notes fit the drawing?' : 'Does the text contradict itself?') : n ? `Places that may contradict each other: ${n}` : 'The AI found no sentences that contradict each other'}</h3>
      <p>{!audit.read && audit.plan ? 'Klade has compared what stands in usual words, like “reset button”. The AI can read the other notes too and compare them with the lines.' : !audit.read ? 'The AI can read what the sentences say. It finds places that cannot both be true, like “The company has no loans” and “The bank loan is repaid every month”.' : n ? 'They stand below what is sure. The AI is wrong sometimes, so read both places.' : 'It can miss one, so read an important text yourself too.'}</p>
      {!audit.read && cloud && <p>{`The text is sent to ${cloud} for this.`}</p>}
      {helping && helping.status === 'error' && (
        <p className="field-err" role="alert">
          {helping.error}
        </p>
      )}
      <button type="button" className={audit.read ? 'link' : 'btn primary'} disabled={busy || job.chatting} onClick={ready ? onRead : onOpenSettings}>
        {!ready ? 'Set up AI' : audit.read ? 'Read it again' : 'Read the text'}
      </button>
    </section>
  )
}

/** What a check found: the list on the left, the page with the place on the right. */
export default function CheckView({ job, onJob, onReset, onCancel, onRetry, ready, cloud, onOpenSettings }) {
  const [at, setAt] = useState(0)
  const [second, setSecond] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const audit = job && job.status === 'done' ? job.audit : null
  const found = audit ? audit.findings : []
  const fixes = (audit && audit.fixes) || []
  const marks = found.flatMap((f, i) => [{ ...f, i }, ...(f.pair ? [{ ...f.pair, key: f.key, level: f.level, title: f.title, i, two: true }] : [])])
  const now = marks.find((m) => m.i === at && !!m.two === second) || marks.find((m) => m.i === at)
  const pick = (i, two = false) => {
    setAt(i)
    setSecond(two)
  }
  useEffect(() => pick(0), [job && job.id])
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

  const maybe = found.filter((f) => f.level === 'maybe')
  const sure = found.slice(0, found.length - maybe.length)
  const wrong = sure.filter((f) => f.level === 'wrong').length
  const look = sure.length - wrong
  const summary = found.length === 0 ? 'Nothing found' : [wrong && many(wrong, 'mistake', 'mistakes'), look && `${look} to look at`, maybe.length && many(maybe.length, 'hint of the AI', 'hints of the AI')].filter(Boolean).join(', ')
  const reading = !!audit.helping && audit.helping.status === 'working'
  const list = { at, second, onPick: pick, busy: busy || reading, onFix: (changes) => correct(() => api.fix(job.id, changes)), onOkay: (key) => correct(() => api.okay(job.id, key)) }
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
      {!audit.plan && (
        <AskAgain key={JSON.stringify(audit.asked)} name="Look for something else" start="Check again" value={audit.asked} busy={busy || reading || job.chatting} onAgain={(check) => correct(() => api.again(job.id, { check }))}>
          {(asked, set) => <CheckChoices value={asked} onChange={set} />}
        </AskAgain>
      )}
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
          {audit.sentences && <Closer job={job} audit={audit} ready={ready} cloud={cloud} busy={busy} onOpenSettings={onOpenSettings} onRead={() => correct(() => api.closer(job.id, language()))} onStop={() => api.stopChat(job.id).catch(() => {})} />}
          {sure.length === 0 && <p className="check-none">{fixes.length ? 'Nothing is left to correct.' : audit.okay && audit.okay.length ? 'Nothing else was found.' : audit.asked.rules.length < CHECK_ALL.length ? 'Nothing was found of what Klade looked for.' : 'All numbers that could be compared agree with each other.'}</p>}
          {sure.length > 0 && <Findings found={sure} {...list} />}
          {maybe.length > 0 && (
            <>
              <h3 className="check-maybe">Hints of the AI</h3>
              <Findings found={maybe} from={sure.length} {...list} />
            </>
          )}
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
            {audit.last && (
              <p>
                Last year’s report: <span translate="no">{audit.last}</span>
              </p>
            )}
            {audit.counts.rounded > 0 && <p>{`Taken for rounding: ${many(audit.counts.rounded, 'difference', 'differences')}.`}</p>}
            <p>{audit.read ? 'Klade compares numbers with each other, and the AI has read the text. Neither of them can know whether a number is true.' : 'Klade compares numbers with each other. It cannot know whether a number is true, and it does not read for grammar.'}</p>
          </div>
          {job.warnings && job.warnings.length > 0 && (
            <div className="notice" data-tone="warn">
              <Alert width={16} height={16} />
              <span>{job.warnings.join(' ')}</span>
            </div>
          )}
        </div>
        <PagePanel job={job} found={marks} now={now} onPick={(k) => pick(marks[k].i, !!marks[k].two)} />
      </div>
    </>
  )
}
